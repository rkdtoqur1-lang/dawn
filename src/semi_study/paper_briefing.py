"""arXiv 반도체·SiC·메모리 논문을 수집하고 Gemini API로 주간 브리핑을 생성하는 모듈."""

from __future__ import annotations

import logging
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol

from google import genai
from google.genai import types
from pydantic import BaseModel, Field, ValidationError

from semi_study.generator import DEFAULT_MODEL, FALLBACK_MODELS, KST

LOGGER = logging.getLogger(__name__)

ARXIV_API_URL = "https://export.arxiv.org/api/query"
REQUEST_TIMEOUT_SEC = 30.0
GEMINI_TIMEOUT_MS = 90_000
ATOM_NS = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}

DEFAULT_CATEGORIES: tuple[str, ...] = (
    "cond-mat.mtrl-sci",
    "physics.app-ph",
    "physics.ins-det",
    "eess.SY",
)

# 반도체 공정·소자·메모리·테스트 엔지니어 관점 가중치 키워드
KEYWORD_WEIGHTS: dict[str, int] = {
    "sic mosfet": 6,
    "silicon carbide": 5,
    "4h-sic": 5,
    "sic": 3,
    "gate oxide": 5,
    "interface trap": 5,
    "d_it": 4,
    "v_th": 4,
    "vth": 4,
    "threshold voltage": 4,
    "bti": 4,
    "htgb": 4,
    "tdibd": 4,
    "tddb": 4,
    "bipolar degradation": 5,
    "stacking fault": 4,
    "double pulse": 4,
    "uis": 4,
    "short-circuit": 3,
    "short circuit": 3,
    "hbm": 5,
    "dram": 4,
    "4f2": 5,
    "feram": 3,
    "3d nand": 4,
    "nand flash": 4,
    "rowhammer": 5,
    "read disturbance": 5,
    "retention": 4,
    "hybrid bonding": 5,
    "tsv": 4,
    "wafer test": 4,
    "wafer-level": 4,
    "ate": 4,
    "known good die": 5,
    "kgd": 5,
    "parametric test": 4,
    "dpat": 4,
    "wafer map": 4,
    "leakage": 3,
    "soft error": 4,
    "mosfet": 2,
    "igbt": 2,
    "power semiconductor": 3,
    "reliability": 2,
}

# 순수 LLM 소프트웨어/가속기 아키텍처 논문 노이즈 감점 키워드
NOISE_PENALTIES: dict[str, int] = {
    "llm inference": 8,
    "large language model": 8,
    "mixture-of-experts": 8,
    "kv cache": 8,
    "softmax": 6,
    "compiler": 6,
    "transformer": 5,
}

BRIEFING_SYSTEM_INSTRUCTION = """당신은 반도체 팹 공정·소자 물성과 Wafer DC / 신뢰성 / 메모리 ATE 테스트를 연결하는 시니어 기술 리서치 아키텍트입니다.
제공된 논문 후보 목록에서 Wafer·DC Test 및 반도체 소자·메모리 엔지니어에게 실무 가치가 가장 높은 논문을 선별해 한국어로 요약하세요.

[선별 및 요약 작성 필수 원칙]
1. LLM 추론 가속기·컴파일러·소프트웨어 전용 논문은 제외하고, 공정·소자 물성·신뢰성·패키징(TSV/Hybrid Bonding)·메모리 셀/결함·Wafer/ATE 테스트와 관련된 논문만 우선 선별하세요.
2. 단순 번역이 아니라 반드시 '공정 변수 → 소자 물성 변화 → Wafer DC/신뢰성/ATE 테스트 파라미터 영향'의 인과관계를 중심으로 해석하세요.
3. five_line_summary는 정확히 5개 항목으로 작성하고, 각 항목 앞에 아래 라벨을 붙이세요:
   - [문제/배경]
   - [공정→물성]
   - [테스트/신뢰성 영향]
   - [핵심 수치/결과]
   - [엔지니어 시사점]
4. 논문 원문에 없는 수치나 실험 결과를 지어내지 마세요. 초록에 수치가 없으면 정성적 경향과 테스트 관점 체크포인트만 적으세요.
5. source_url, pdf_url, arxiv_id, published_date는 입력으로 전달된 후보 메타데이터 값을 그대로 유지하세요.
"""

_ARXIV_ID_URL_PATTERN = re.compile(r"arxiv\.org/(?:abs|pdf)/([0-9]{4}\.[0-9]{4,5})")
_ARXIV_ID_TEXT_PATTERN = re.compile(r"arXiv:\s*([0-9]{4}\.[0-9]{4,5})")


class PaperBriefingError(RuntimeError):
    """논문 수집, 분석 또는 마크다운 생성 과정에서 발생한 오류."""


class ArxivPaper(BaseModel):
    """arXiv Atom API에서 수집한 단일 논문 메타데이터 및 관련도 점수."""

    arxiv_id: str = Field(min_length=1, description="버전 제거된 arXiv ID (예: 2612.01234)")
    title: str = Field(min_length=1, description="영문 원제목")
    summary: str = Field(min_length=1, description="논문 초록")
    authors: list[str] = Field(default_factory=list, description="저자 목록")
    categories: list[str] = Field(default_factory=list, description="arXiv 카테고리 목록")
    published_at: str = Field(min_length=1, description="발행일 (YYYY-MM-DD)")
    url: str = Field(min_length=1, description="arXiv 초록 페이지 URL")
    pdf_url: str = Field(min_length=1, description="arXiv PDF URL")
    matched_keywords: list[str] = Field(default_factory=list, description="매칭된 도메인 키워드")
    relevance_score: int = Field(default=0, ge=0, description="도메인 키워드 가중치 합계")


class PaperInsight(BaseModel):
    """주간 브리핑에 포함되는 단일 논문 분석 결과."""

    arxiv_id: str = Field(min_length=1, description="arXiv ID")
    title: str = Field(min_length=1, description="원문 논문 제목")
    korean_title: str = Field(min_length=1, description="한국어 핵심 요약 제목")
    topic_group: str = Field(
        min_length=1,
        description="주제 분류 (예: SiC · Power, Memory · HBM, Wafer Test · ATE)",
    )
    published_date: str = Field(min_length=1, description="논문 발행일 (YYYY-MM-DD)")
    source_url: str = Field(min_length=1, description="원문 페이지 URL")
    pdf_url: str = Field(min_length=1, description="PDF URL")
    keywords: list[str] = Field(min_length=1, max_length=6, description="핵심 기술 키워드")
    five_line_summary: list[str] = Field(
        min_length=5,
        max_length=5,
        description="공정→물성→테스트 관점 5줄 요약",
    )


class WeeklyPaperBriefing(BaseModel):
    """주간 반도체·SiC·메모리 논문 브리핑 전체 구조."""

    briefing_date: str = Field(min_length=1, description="브리핑 발행일 (YYYY-MM-DD, KST)")
    week_label: str = Field(min_length=1, description="ISO 주차 라벨 (예: 2026-W49)")
    lookback_days: int = Field(default=7, ge=1, description="수집 기간(일)")
    candidate_count: int = Field(default=0, ge=0, description="필터링 전후 후보 논문 수")
    weekly_takeaway: str = Field(min_length=1, description="금주 핵심 기술 트렌드 2~3문장 총평")
    papers: list[PaperInsight] = Field(min_length=1, description="선별된 핵심 논문 분석 목록")


class _InteractionResponse(Protocol):
    """Gemini Interactions 응답 최소 인터페이스."""

    @property
    def output_text(self) -> str | None:
        """생성된 텍스트 출력."""


class _InteractionsAPI(Protocol):
    """테스트 시 의존성 주입용 Interactions API 프로토콜."""

    def create(
        self,
        *,
        model: str,
        input: str,
        system_instruction: str,
        response_format: dict[str, object],
    ) -> _InteractionResponse:
        """새 인터랙션을 생성한다."""


class _GenAIClientProtocol(Protocol):
    """테스트 시 모킹 가능한 GenAI 클라이언트 프로토콜."""

    @property
    def interactions(self) -> _InteractionsAPI:
        """Interactions API 네임스페이스."""


class _HTTPFetcher(Protocol):
    """테스트 시 모킹 가능한 HTTP 텍스트 조회 함수 프로토콜."""

    def __call__(self, url: str, *, timeout: float) -> str:
        """URL 응답 본문을 UTF-8 문자열로 반환한다."""


def _default_http_get(url: str, *, timeout: float) -> str:
    """표준 라이브러리 urllib로 HTTP GET 요청을 수행하고 텍스트를 반환한다."""
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "semi-study-hub/1.0 (+https://github.com)"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw_bytes: bytes = response.read()
            return raw_bytes.decode("utf-8")
    except (urllib.error.URLError, TimeoutError, OSError, UnicodeDecodeError) as exc:
        raise PaperBriefingError(f"외부 피드 조회 실패 ({url}): {exc}") from exc


def _normalize_whitespace(text: str) -> str:
    """줄바꿈과 연속 공백을 단일 공백으로 정리한다."""
    return " ".join(text.split())


def _extract_arxiv_id(raw_id_url: str) -> str:
    """arXiv entry id URL에서 버전(v1/v2)을 제외한 순수 arXiv ID를 추출한다."""
    tail = raw_id_url.strip().rstrip("/").split("/")[-1]
    return re.sub(r"v\d+$", "", tail)


def build_arxiv_query_url(
    *,
    categories: tuple[str, ...] = DEFAULT_CATEGORIES,
    max_results: int = 80,
) -> str:
    """arXiv Atom API 검색 URL을 조립한다.

    물성/응용물리(cond-mat.mtrl-sci, physics.app-ph, physics.ins-det, eess.SY)와
    하드웨어 아키텍처/신기술(cs.AR, cs.ET)의 메모리·테스트 특화 키워드를 조합한다.

    Args:
        categories: 기본 물리·소자·시스템 arXiv 카테고리 튜플.
        max_results: 한 번에 요청할 최대 논문 수.

    Returns:
        인코딩된 arXiv API 쿼리 URL 문자열.
    """
    cat_clause = " OR ".join(f"cat:{cat}" for cat in categories)
    device_terms = (
        'all:"SiC"',
        'all:"silicon carbide"',
        'all:"MOSFET"',
        'all:"gate oxide"',
        'all:"HBM"',
        'all:"DRAM"',
        'all:"3D NAND"',
        'all:"RowHammer"',
        'all:"hybrid bonding"',
        'all:"wafer test"',
    )
    arch_test_terms = (
        'all:"RowHammer"',
        'all:"read disturbance"',
        'all:"hybrid bonding"',
        'all:"wafer test"',
        'all:"known good die"',
        'all:"4F2"',
        'all:"soft error"',
    )
    search_query = (
        f"(({cat_clause}) AND ({' OR '.join(device_terms)})) "
        f"OR ((cat:cs.AR OR cat:cs.ET) AND ({' OR '.join(arch_test_terms)}))"
    )
    params = urllib.parse.urlencode(
        {
            "search_query": search_query,
            "start": 0,
            "max_results": max_results,
            "sortBy": "submittedDate",
            "sortOrder": "descending",
        }
    )
    return f"{ARXIV_API_URL}?{params}"


def score_paper_relevance(title: str, summary: str) -> tuple[int, list[str]]:
    """제목과 초록에서 도메인 키워드를 찾아 관련도 점수와 매칭 키워드를 계산한다.

    Args:
        title: 논문 영문 제목.
        summary: 논문 초록.

    Returns:
        (관련도 점수, 매칭된 키워드 목록) 튜플.
    """
    haystack = f"{title} {summary}".lower()
    total_score = 0
    matched: list[str] = []

    for keyword, weight in KEYWORD_WEIGHTS.items():
        pattern = rf"\b{re.escape(keyword)}\b" if keyword.isalnum() else re.escape(keyword)
        if re.search(pattern, haystack):
            # 제목에 직접 등장하면 가중치를 한 번 더 가산한다.
            title_bonus = weight if re.search(pattern, title.lower()) else 0
            total_score += weight + title_bonus
            matched.append(keyword)

    for noise_term, penalty in NOISE_PENALTIES.items():
        if noise_term in haystack:
            total_score -= penalty

    return max(total_score, 0), matched


def parse_arxiv_feed(xml_text: str) -> list[ArxivPaper]:
    """arXiv Atom XML 응답 문자열을 파싱해 ArxivPaper 목록으로 변환한다.

    Args:
        xml_text: arXiv Atom API XML 응답 본문.

    Returns:
        파싱 및 점수 계산이 완료된 ArxivPaper 리스트.

    Raises:
        PaperBriefingError: XML 형식이 손상되어 파싱할 수 없는 경우.
    """
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise PaperBriefingError(f"arXiv XML 응답 파싱 실패: {exc}") from exc

    papers: list[ArxivPaper] = []
    for entry in root.findall("atom:entry", ATOM_NS):
        raw_id = entry.findtext("atom:id", default="", namespaces=ATOM_NS)
        title = _normalize_whitespace(entry.findtext("atom:title", default="", namespaces=ATOM_NS))
        summary = _normalize_whitespace(
            entry.findtext("atom:summary", default="", namespaces=ATOM_NS)
        )
        published_raw = entry.findtext("atom:published", default="", namespaces=ATOM_NS).strip()

        if not raw_id or not title or not summary:
            continue

        arxiv_id = _extract_arxiv_id(raw_id)
        published_at = published_raw[:10] if len(published_raw) >= 10 else "1970-01-01"
        authors = [
            _normalize_whitespace(name.text or "")
            for name in entry.findall("atom:author/atom:name", ATOM_NS)
            if (name.text or "").strip()
        ]
        categories = [
            cat.attrib["term"]
            for cat in entry.findall("atom:category", ATOM_NS)
            if cat.attrib.get("term")
        ]

        abs_url = f"https://arxiv.org/abs/{arxiv_id}"
        pdf_url = f"https://arxiv.org/pdf/{arxiv_id}"
        for link in entry.findall("atom:link", ATOM_NS):
            href = link.attrib.get("href", "").strip()
            if not href:
                continue
            if link.attrib.get("title") == "pdf":
                pdf_url = href
            elif link.attrib.get("rel") == "alternate":
                abs_url = href

        score, matched_keywords = score_paper_relevance(title, summary)
        papers.append(
            ArxivPaper(
                arxiv_id=arxiv_id,
                title=title,
                summary=summary,
                authors=authors,
                categories=categories,
                published_at=published_at,
                url=abs_url,
                pdf_url=pdf_url,
                matched_keywords=matched_keywords,
                relevance_score=score,
            )
        )

    return papers


def collect_seen_arxiv_ids(briefings_dir: Path) -> set[str]:
    """기존 브리핑 마크다운 파일에서 이미 다룬 arXiv ID 집합을 수집한다.

    Args:
        briefings_dir: 마크다운 브리핑이 저장된 디렉토리 경로.

    Returns:
        이미 브리핑된 arXiv ID 집합.
    """
    if not briefings_dir.exists():
        return set()

    seen: set[str] = set()
    for md_path in briefings_dir.glob("*.md"):
        try:
            content = md_path.read_text(encoding="utf-8")
        except OSError as exc:
            LOGGER.warning("기존 브리핑 파일 읽기 건너뜀 (%s): %s", md_path, exc)
            continue
        seen.update(_ARXIV_ID_URL_PATTERN.findall(content))
        seen.update(_ARXIV_ID_TEXT_PATTERN.findall(content))
    return seen


def filter_recent_candidates(
    papers: list[ArxivPaper],
    *,
    lookback_days: int = 7,
    seen_ids: set[str] | None = None,
    reference_date: datetime | None = None,
    min_score: int = 2,
    max_candidates: int = 12,
) -> list[ArxivPaper]:
    """최근 기간 내 미발행 고관련도 논문만 점수 순으로 추린다.

    Args:
        papers: 파싱된 전체 논문 목록.
        lookback_days: 오늘 기준 포함할 최근 일수.
        seen_ids: 이미 브리핑에 포함된 arXiv ID 집합.
        reference_date: 기준 시각 (테스트 시 고정용).
        min_score: 최소 키워드 관련도 점수.
        max_candidates: Gemini에 전달할 최대 후보 개수.

    Returns:
        점수·최신순 정렬된 후보 논문 목록.
    """
    now = reference_date or datetime.now(KST)
    cutoff_date = (now - timedelta(days=lookback_days)).strftime("%Y-%m-%d")
    excluded = seen_ids or set()

    filtered = [
        paper
        for paper in papers
        if paper.published_at >= cutoff_date
        and paper.arxiv_id not in excluded
        and paper.relevance_score >= min_score
    ]
    filtered.sort(key=lambda item: (item.relevance_score, item.published_at), reverse=True)
    return filtered[:max_candidates]


def fetch_weekly_candidates(
    *,
    briefings_dir: Path,
    lookback_days: int = 7,
    max_candidates: int = 12,
    http_get: _HTTPFetcher | None = None,
    reference_date: datetime | None = None,
) -> list[ArxivPaper]:
    """arXiv API에서 최근 논문을 조회하고 중복·관련도 필터링을 적용한다.

    최근 7일 내 후보가 없으면 14일로 한 차례 확장해 조회한다.

    Args:
        briefings_dir: 기존 브리핑 마크다운 폴더 경로.
        lookback_days: 기본 조회 일수.
        max_candidates: 반환할 최대 후보 논문 수.
        http_get: 테스트 시 주입할 HTTP 조회 함수.
        reference_date: 기준 일시 (테스트용).

    Returns:
        선별된 후보 ArxivPaper 목록.
    """
    fetcher = http_get or _default_http_get
    query_url = build_arxiv_query_url()
    LOGGER.info("arXiv 논문 피드 조회 시작: %s", query_url)
    xml_text = fetcher(query_url, timeout=REQUEST_TIMEOUT_SEC)
    parsed = parse_arxiv_feed(xml_text)
    seen_ids = collect_seen_arxiv_ids(briefings_dir)

    candidates = filter_recent_candidates(
        parsed,
        lookback_days=lookback_days,
        seen_ids=seen_ids,
        reference_date=reference_date,
        max_candidates=max_candidates,
    )
    if not candidates and parsed:
        LOGGER.info(
            "최근 %d일 내 미발행 후보가 없어 %d일로 범위를 확장합니다.",
            lookback_days,
            lookback_days * 2,
        )
        candidates = filter_recent_candidates(
            parsed,
            lookback_days=lookback_days * 2,
            seen_ids=seen_ids,
            reference_date=reference_date,
            max_candidates=max_candidates,
        )
    return candidates


def _build_model_candidates(primary_model: str) -> list[str]:
    """기본 모델과 중복 없는 폴백 모델 후보 목록을 구성한다."""
    candidates = [primary_model]
    for fallback in FALLBACK_MODELS:
        if fallback not in candidates:
            candidates.append(fallback)
    return candidates


def _is_retryable_model_error(exc: Exception) -> bool:
    """일시적 과부하·타임아웃 오류인지 판별한다."""
    message = str(exc).lower()
    return any(
        token in message
        for token in (
            "503",
            "502",
            "504",
            "500",
            "429",
            "404",
            "service_unavailable",
            "resource_exhausted",
            "high demand",
            "overloaded",
            "unavailable",
            "not_found",
            "timeout",
            "timed out",
        )
    )


def _create_default_client() -> _GenAIClientProtocol:
    """기본 타임아웃이 적용된 Gemini GenAI 클라이언트를 생성한다."""
    client = genai.Client(
        http_options=types.HttpOptions(
            timeout=GEMINI_TIMEOUT_MS,
            retry_options=types.HttpRetryOptions(attempts=1),
        )
    )
    return client  # type: ignore[return-value]


def build_briefing_prompt(
    candidates: list[ArxivPaper],
    *,
    briefing_date: str,
    week_label: str,
    lookback_days: int,
    max_papers: int,
) -> str:
    """Gemini에 전달할 논문 분석 프롬프트를 생성한다.

    Args:
        candidates: 필터링된 후보 논문 목록.
        briefing_date: 브리핑 발행일 (YYYY-MM-DD).
        week_label: ISO 주차 라벨.
        lookback_days: 수집 기간.
        max_papers: 최종 선별할 최대 논문 수.

    Returns:
        완성된 프롬프트 문자열.
    """
    paper_blocks: list[str] = []
    for idx, paper in enumerate(candidates, start=1):
        keywords = ", ".join(paper.matched_keywords) or "general"
        paper_blocks.append(
            f"[후보 {idx}]\n"
            f"- arxiv_id: {paper.arxiv_id}\n"
            f"- published_date: {paper.published_at}\n"
            f"- title: {paper.title}\n"
            f"- source_url: {paper.url}\n"
            f"- pdf_url: {paper.pdf_url}\n"
            f"- matched_keywords: {keywords} (score={paper.relevance_score})\n"
            f"- abstract: {paper.summary}\n"
        )

    target_count = min(max_papers, len(candidates))
    return (
        f"아래 {len(candidates)}편의 반도체·소자·메모리 논문 후보 중 가장 실무 가치가 높은 "
        f"상위 {target_count}편을 선별해 JSON 스키마에 맞춰 주간 브리핑을 작성해 주세요.\n\n"
        f"- briefing_date: {briefing_date}\n"
        f"- week_label: {week_label}\n"
        f"- lookback_days: {lookback_days}\n"
        f"- candidate_count: {len(candidates)}\n\n"
        "후보 목록:\n\n" + "\n".join(paper_blocks)
    )


def analyze_papers_with_gemini(
    candidates: list[ArxivPaper],
    *,
    max_papers: int = 5,
    lookback_days: int = 7,
    model: str | None = None,
    client: _GenAIClientProtocol | None = None,
    reference_date: datetime | None = None,
) -> WeeklyPaperBriefing:
    """후보 논문을 Gemini Interactions API로 분석해 주간 브리핑 객체를 생성한다.

    Args:
        candidates: 필터링된 후보 논문 리스트.
        max_papers: 최종 선정할 최대 논문 수.
        lookback_days: 수집 기간 일수.
        model: 사용할 Gemini 모델명.
        client: 테스트 시 주입할 GenAI 클라이언트.
        reference_date: 기준 일시 (테스트용).

    Returns:
        Pydantic 검증을 통과한 WeeklyPaperBriefing 객체.

    Raises:
        PaperBriefingError: 후보가 비어 있거나 API 호출/검증에 실패한 경우.
    """
    if not candidates:
        raise PaperBriefingError("분석할 후보 논문이 없습니다.")

    now = reference_date or datetime.now(KST)
    briefing_date = now.strftime("%Y-%m-%d")
    iso_year, iso_week, _ = now.isocalendar()
    week_label = f"{iso_year}-W{iso_week:02d}"
    resolved_model = model or os.environ.get("GEMINI_MODEL", DEFAULT_MODEL)

    if client is None:
        if not os.environ.get("GEMINI_API_KEY"):
            raise PaperBriefingError(
                "GEMINI_API_KEY 환경 변수가 필요합니다. GitHub Secrets 또는 로컬 환경 변수에 설정하세요."
            )
        api_client = _create_default_client()
    else:
        api_client = client

    prompt = build_briefing_prompt(
        candidates,
        briefing_date=briefing_date,
        week_label=week_label,
        lookback_days=lookback_days,
        max_papers=max_papers,
    )
    model_candidates = _build_model_candidates(resolved_model)
    interaction: _InteractionResponse | None = None
    last_error: Exception | None = None

    for idx, candidate_model in enumerate(model_candidates):
        LOGGER.info(
            "Gemini 논문 분석 호출 (model=%s, candidates=%d, attempt=%d/%d)",
            candidate_model,
            len(candidates),
            idx + 1,
            len(model_candidates),
        )
        try:
            interaction = api_client.interactions.create(
                model=candidate_model,
                system_instruction=BRIEFING_SYSTEM_INSTRUCTION,
                input=prompt,
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": WeeklyPaperBriefing.model_json_schema(),
                },
            )
            break
        except Exception as exc:
            last_error = exc
            if idx + 1 < len(model_candidates) and _is_retryable_model_error(exc):
                LOGGER.warning(
                    "모델 %s 일시 오류(%s) -> 다음 모델(%s)로 폴백합니다.",
                    candidate_model,
                    exc,
                    model_candidates[idx + 1],
                )
                continue
            raise PaperBriefingError(f"Gemini 논문 분석 API 호출 실패: {exc}") from exc

    if interaction is None:
        raise PaperBriefingError(f"Gemini 논문 분석 API 호출 실패: {last_error}")

    raw_output = interaction.output_text
    if not raw_output:
        raise PaperBriefingError("Gemini API 응답 텍스트가 비어 있습니다.")

    try:
        briefing = WeeklyPaperBriefing.model_validate_json(raw_output)
    except ValidationError as exc:
        raise PaperBriefingError(f"브리핑 응답 스키마 검증 실패: {exc}") from exc

    return briefing.model_copy(
        update={
            "briefing_date": briefing_date,
            "week_label": week_label,
            "lookback_days": lookback_days,
            "candidate_count": len(candidates),
        }
    )


def build_sample_candidates() -> list[ArxivPaper]:
    """API 키 없이 드라이런 검증을 수행하기 위한 샘플 arXiv 논문 후보 목록을 반환한다."""
    today = datetime.now(KST).strftime("%Y-%m-%d")
    return [
        ArxivPaper(
            arxiv_id="2612.00101",
            title="Impact of NOA Post-Oxidation Annealing on Interface Trap Density and V_th Hysteresis in 4H-SiC Trench MOSFETs",
            summary=(
                "We investigate nitridation annealing effects on SiC/SiO2 interface trap density (D_it) "
                "and dynamic threshold voltage (V_th) hysteresis under high-V_gs wafer-level screening."
            ),
            authors=["J. Kim", "S. Lee"],
            categories=["cond-mat.mtrl-sci", "physics.app-ph"],
            published_at=today,
            url="https://arxiv.org/abs/2612.00101",
            pdf_url="https://arxiv.org/pdf/2612.00101",
            matched_keywords=["sic", "gate oxide", "interface trap", "d_it", "v_th"],
            relevance_score=24,
        ),
        ArxivPaper(
            arxiv_id="2612.00202",
            title="Wafer-Level Known Good Die Screening via Dynamic PAT for HBM4 Hybrid Bonding TSV Arrays",
            summary=(
                "This work analyzes TSV micro-void leakage signatures and proposes Dynamic PAT outlier "
                "limits to improve compound yield in 16-high HBM4 stacks during EDS wafer test."
            ),
            authors=["H. Park", "M. Chen"],
            categories=["physics.app-ph"],
            published_at=today,
            url="https://arxiv.org/abs/2612.00202",
            pdf_url="https://arxiv.org/pdf/2612.00202",
            matched_keywords=["hbm", "hybrid bonding", "tsv", "known good die", "dpat"],
            relevance_score=22,
        ),
    ]


def generate_sample_briefing(
    candidates: list[ArxivPaper],
    *,
    max_papers: int = 5,
    lookback_days: int = 7,
    reference_date: datetime | None = None,
) -> WeeklyPaperBriefing:
    """드라이런(--dry-run) 검증용 주간 브리핑 객체를 생성한다.

    Args:
        candidates: 후보 논문 목록.
        max_papers: 포함할 최대 논문 수.
        lookback_days: 수집 기간 일수.
        reference_date: 기준 일시.

    Returns:
        스키마 검증이 완료된 샘플 WeeklyPaperBriefing 객체.
    """
    now = reference_date or datetime.now(KST)
    briefing_date = now.strftime("%Y-%m-%d")
    iso_year, iso_week, _ = now.isocalendar()
    week_label = f"{iso_year}-W{iso_week:02d}"

    selected = candidates[:max_papers]
    insights: list[PaperInsight] = []
    for paper in selected:
        lower_title = paper.title.lower()
        topic_group = (
            "Memory · HBM"
            if any(token in lower_title for token in ("hbm", "dram", "nand", "tsv"))
            else "SiC · Power"
        )
        kw_list = paper.matched_keywords[:4] or ["Semiconductor", "Wafer Test"]
        insights.append(
            PaperInsight(
                arxiv_id=paper.arxiv_id,
                title=paper.title,
                korean_title=f"[드라이런 요약] {paper.title[:70]}",
                topic_group=topic_group,
                published_date=paper.published_at,
                source_url=paper.url,
                pdf_url=paper.pdf_url,
                keywords=kw_list,
                five_line_summary=[
                    f"[문제/배경] {', '.join(kw_list)} 영역의 양산 수율 및 신뢰성 편차 원인 규명을 다룬 연구입니다.",
                    "[공정→물성] 산화막/계면 또는 접합 공정 조건 변화가 결함 밀도 및 누설 경로 분포에 직접 영향을 줍니다.",
                    "[테스트/신뢰성 영향] 초기 DC Pass 이후 High-V_gs 스크리닝 또는 스트레스 후 파라미터 드리프트(V_th, I_dss)로 검출됩니다.",
                    "[핵심 수치/결과] 드라이런 검증 모드로 실제 Gemini API 실행 시 논문 초록의 정량 수치가 자동 추출됩니다.",
                    "[엔지니어 시사점] Wafer Test 단계의 Pre-conditioning 및 DPAT/스크리닝 컷라인 재점검 기준을 제공합니다.",
                ],
            )
        )

    return WeeklyPaperBriefing(
        briefing_date=briefing_date,
        week_label=week_label,
        lookback_days=lookback_days,
        candidate_count=len(candidates),
        weekly_takeaway=(
            f"금주({week_label}) 후보 {len(candidates)}편 기준 SiC 게이트 산화막 계면 안정성 및 "
            "HBM/첨단 패키징 KGD 스크리닝 주제가 핵심 흐름입니다. (드라이런 검증 결과)"
        ),
        papers=insights,
    )


def render_briefing_markdown(briefing: WeeklyPaperBriefing) -> str:
    """WeeklyPaperBriefing을 knowledge/ 저장용 한국어 Markdown 문서로 변환한다.

    Args:
        briefing: 주간 논문 브리핑 객체.

    Returns:
        UTF-8 Markdown 문자열.
    """
    lines: list[str] = [
        f"# 주간 반도체·SiC·메모리 논문 브리핑 ({briefing.week_label})",
        "",
        f"- **발행일:** {briefing.briefing_date} (KST)",
        f"- **수집 범위:** 최근 {briefing.lookback_days}일 arXiv (`cond-mat.mtrl-sci`, `physics.app-ph`, `eess.SY`, `cs.AR`/`cs.ET` 메모리·테스트 키워드)",
        f"- **검토 후보:** {briefing.candidate_count}편 중 핵심 {len(briefing.papers)}편 선별",
        "",
        "## 금주의 핵심 총평",
        "",
        f"> {briefing.weekly_takeaway}",
        "",
        "---",
        "",
    ]

    for idx, paper in enumerate(briefing.papers, start=1):
        keywords_text = ", ".join(f"`{kw}`" for kw in paper.keywords)
        lines.extend(
            [
                f"## {idx}. [{paper.topic_group}] {paper.korean_title}",
                "",
                f"- **원문 제목:** {paper.title}",
                f"- **arXiv ID:** `arXiv:{paper.arxiv_id}` · **발행일:** {paper.published_date}",
                f"- **키워드:** {keywords_text}",
                f"- **링크:** [초록 원문]({paper.source_url}) · [PDF 다운로드]({paper.pdf_url})",
                "",
            ]
        )
        for line in paper.five_line_summary:
            lines.append(f"- {line}")
        lines.extend(["", "---", ""])

    return "\n".join(lines).rstrip() + "\n"


def save_briefing_markdown(briefing: WeeklyPaperBriefing, output_dir: Path) -> Path:
    """주간 브리핑 Markdown 파일을 knowledge/briefings 디렉토리에 저장한다.

    Args:
        briefing: 저장할 WeeklyPaperBriefing 객체.
        output_dir: 저장 디렉토리 경로.

    Returns:
        저장된 파일의 Path 객체.

    Raises:
        PaperBriefingError: 파일 쓰기에 실패한 경우.
    """
    filename = f"{briefing.briefing_date}_weekly_briefing.md"
    target_path = output_dir / filename
    content = render_briefing_markdown(briefing)
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        target_path.write_text(content, encoding="utf-8")
    except OSError as exc:
        raise PaperBriefingError(f"브리핑 마크다운 저장 실패 ({target_path}): {exc}") from exc
    return target_path
