"""반도체·테스트 채용 공고를 수집해 직무/경력 적합도를 평가하고 Notion에 발행하는 모듈."""

from __future__ import annotations

import html
import json
import logging
import os
import re
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from semi_study.gemini_helpers import (
    AutomationHTTPMixinError,
    GenAIClientProtocol,
    JSONPostProtocol,
    TextFetcherProtocol,
    call_structured_gemini,
    fetch_url_text,
    post_json_http,
)
from semi_study.generator import KST
from semi_study.notion_publisher import (
    NotionConfig,
    NotionPublishError,
    NotionRequestExecutor,
    make_bullet_block,
    make_callout_block,
    make_divider_block,
    make_heading2_block,
    make_paragraph_block,
    publish_notion_page,
    query_recent_database_entries,
)

LOGGER = logging.getLogger(__name__)
REQUEST_TIMEOUT_SEC = 25.0
_HTML_TAG_PATTERN = re.compile(r"<[^>]+>")

DEFAULT_CANDIDATE_PROFILE = """- 현재 경력: 반도체 Wafer · DC Test 엔지니어 3년차 (SiC MOSFET / 전력반도체 중심)
- 핵심 경험: Wafer Probe(CP/EDS), DC 파라미터(V_th, R_ds(on), BV_dss, I_dss, I_gss, Kelvin 4-wire), Gate Oxide Screening, Yield/PAT/DPAT 분석, Python 자동화
- 희망 직무: 반도체 Test Engineer (Wafer/ATE/FT), Product/Device/Yield Engineer, 신뢰성(Reliability) 엔지니어 (SiC·파워·DRAM/NAND/HBM·AI 반도체)
- 경력 조건: 경력 1~6년 또는 경력 무관 포지션 (시니어 매니저/임원급/10년 이상 제외)"""

JOB_KEYWORD_WEIGHTS: dict[str, int] = {
    "wafer test": 6,
    "wafer probe": 6,
    "ate": 5,
    "test engineer": 5,
    "parametric": 5,
    "dc test": 5,
    "sic": 5,
    "silicon carbide": 5,
    "power semiconductor": 5,
    "mosfet": 4,
    "reliability": 4,
    "yield": 4,
    "kgd": 4,
    "hbm": 4,
    "dram": 3,
    "nand": 3,
    "device engineer": 4,
    "product engineer": 4,
    "failure analysis": 4,
    "semiconductor": 2,
    "반도체": 3,
    "테스트": 4,
    "웨이퍼": 5,
    "소자": 4,
    "신뢰성": 4,
    "수율": 4,
    "전력반도체": 5,
    "메모리": 3,
    "채용": 1,
}

JOB_FILTER_SYSTEM_INSTRUCTION = """당신은 반도체 엔지니어의 이직을 돕는 테크니컬 리크루터입니다.
주어진 지원자 프로필과 채용 공고 후보를 비교해, 실제로 지원할 가치가 있는 공고만 엄격하게 선별하세요.

[평가 기준]
1. 단순 뉴스 기사나 지원자 직무(반도체 테스트/소자/신뢰성/수율)와 무관한 IT/SW/마케팅/10년 이상 시니어 공고는 is_recommended=false, fit_score<50으로 탈락시키세요.
2. apply_url, company, title, source_name은 입력 후보의 값을 정확히 유지하고 임의로 수정하지 마세요.
3. key_requirements는 공고 본문에 있는 핵심 요건만 3줄로 정리하세요. 본문에 없는 조건을 추측해 넣지 마세요.
4. strength_connection에는 지원자의 Wafer DC Test/SiC/PAT/Python 경험 중 무엇을 강조하면 좋을지 1~2문장으로 적으세요.
"""


class JobRadarError(RuntimeError):
    """채용 공고 수집, 평가 또는 Notion 발행 중 발생한 오류."""


class JobSourceConfig(BaseModel):
    """채용 공고 수집 대상 소스 정의."""

    name: str = Field(min_length=1)
    source_type: Literal["greenhouse", "lever", "workday", "rss"]
    url: str = Field(min_length=1)
    search_text: str = ""


class JobPosting(BaseModel):
    """수집된 단일 채용 공고 원시 데이터."""

    company: str = Field(min_length=1)
    title: str = Field(min_length=1)
    location: str = ""
    apply_url: str = Field(min_length=1)
    source_name: str = Field(min_length=1)
    published_at: str = ""
    description: str = ""
    relevance_score: int = 0


class EvaluatedJobMatch(BaseModel):
    """Gemini가 적합도를 평가한 채용 공고 결과."""

    company: str = Field(min_length=1)
    title: str = Field(min_length=1)
    location: str = ""
    apply_url: str = Field(min_length=1)
    source_name: str = Field(min_length=1)
    fit_score: int = Field(ge=0, le=100)
    is_recommended: bool
    experience_summary: str = Field(min_length=1)
    key_requirements: list[str] = Field(min_length=1, max_length=4)
    strength_connection: str = Field(min_length=1)
    prep_checklist: str = Field(min_length=1)


class JobRadarReport(BaseModel):
    """채용 공고 필터링 일괄 평가 응답 스키마."""

    checked_date: str = Field(min_length=1)
    evaluated_count: int = Field(ge=0)
    matches: list[EvaluatedJobMatch] = Field(default_factory=list)


DEFAULT_JOB_SOURCES: tuple[JobSourceConfig, ...] = (
    JobSourceConfig(
        name="Applied Materials (Workday)",
        source_type="workday",
        url="https://amat.wd1.myworkdayjobs.com/wday/cxs/amat/External/jobs",
        search_text="Test",
    ),
    JobSourceConfig(
        name="Tenstorrent (Greenhouse)",
        source_type="greenhouse",
        url="https://boards-api.greenhouse.io/v1/boards/tenstorrent/jobs?content=true",
    ),
    JobSourceConfig(
        name="한국 반도체 테스트·소자 채용 뉴스 (RSS)",
        source_type="rss",
        url="https://news.google.com/rss/search?q=(%EC%B1%84%EC%9A%A9+OR+%EA%B2%BD%EB%A0%A5)+(%EB%B0%98%EB%8F%84%EC%B2%B4+%ED%85%8C%EC%8A%A4%ED%8A%B8+OR+Wafer+OR+ATE+OR+SiC+OR+%EC%8B%A0%EB%A2%B0%EC%84%B1)+when:7d&hl=ko&gl=KR&ceid=KR:ko",
    ),
    JobSourceConfig(
        name="Global Semi Test & SiC Hiring (RSS)",
        source_type="rss",
        url="https://news.google.com/rss/search?q=(%22wafer+test%22+OR+%22ATE+engineer%22+OR+%22SiC+MOSFET%22+OR+%22test+engineer%22)+semiconductor+hiring+when:7d&hl=en-US&gl=US&ceid=US:en",
    ),
)


def _strip_html(raw_text: str) -> str:
    """HTML 엔티티와 태그를 제거하고 공백을 정규화한다."""
    unescaped = html.unescape(raw_text)
    without_tags = _HTML_TAG_PATTERN.sub(" ", unescaped)
    return " ".join(without_tags.split())


def score_job_posting(title: str, description: str) -> int:
    """제목과 본문에서 반도체·테스트 키워드 가중치를 계산한다."""
    title_lower = title.lower()
    haystack = f"{title} {description}".lower()
    score = 0
    for keyword, weight in JOB_KEYWORD_WEIGHTS.items():
        if keyword in haystack:
            bonus = weight if keyword in title_lower else 0
            score += weight + bonus
    return score


def load_job_sources(config_path: Path | None = None) -> list[JobSourceConfig]:
    """환경변수(JOB_TARGETS_JSON) 또는 로컬 JSON 파일에서 채용 소스를 로드한다.

    Args:
        config_path: 선택적 로컬 설정 JSON 경로 (예: config/job_targets.local.json).

    Returns:
        검증된 JobSourceConfig 리스트.

    Raises:
        JobRadarError: JSON 파싱 또는 스키마 검증에 실패한 경우.
    """
    raw_env = os.environ.get("JOB_TARGETS_JSON", "").strip()
    if raw_env:
        try:
            raw_list = json.loads(raw_env)
            return [JobSourceConfig.model_validate(item) for item in raw_list]
        except Exception as exc:
            raise JobRadarError(f"JOB_TARGETS_JSON 파싱 실패: {exc}") from exc

    if config_path is not None and config_path.exists():
        try:
            raw_list = json.loads(config_path.read_text(encoding="utf-8"))
            return [JobSourceConfig.model_validate(item) for item in raw_list]
        except Exception as exc:
            raise JobRadarError(f"채용 소스 파일 로드 실패 ({config_path}): {exc}") from exc

    return list(DEFAULT_JOB_SOURCES)


def parse_greenhouse_jobs(raw_json: str, source_name: str) -> list[JobPosting]:
    """Greenhouse Boards API JSON을 JobPosting 목록으로 파싱한다."""
    data = json.loads(raw_json)
    jobs = data.get("jobs", []) if isinstance(data, dict) else []
    postings: list[JobPosting] = []
    for item in jobs:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title", "")).strip()
        url = str(item.get("absolute_url", "")).strip()
        if not title or not url:
            continue
        loc_obj = item.get("location")
        location = str(loc_obj.get("name", "")) if isinstance(loc_obj, dict) else ""
        desc = _strip_html(str(item.get("content", "")))[:1500]
        updated = str(item.get("updated_at", ""))[:10]
        company = source_name.split("(")[0].strip()
        postings.append(
            JobPosting(
                company=company,
                title=title,
                location=location,
                apply_url=url,
                source_name=source_name,
                published_at=updated,
                description=desc,
                relevance_score=score_job_posting(title, desc),
            )
        )
    return postings


def parse_lever_jobs(raw_json: str, source_name: str) -> list[JobPosting]:
    """Lever Postings API JSON을 JobPosting 목록으로 파싱한다."""
    items = json.loads(raw_json)
    if not isinstance(items, list):
        return []
    postings: list[JobPosting] = []
    company = source_name.split("(")[0].strip()
    for item in items:
        if not isinstance(item, dict):
            continue
        title = str(item.get("text", "")).strip()
        url = str(item.get("hostedUrl", "")).strip()
        if not title or not url:
            continue
        cats = item.get("categories")
        location = str(cats.get("location", "")) if isinstance(cats, dict) else ""
        desc = _strip_html(str(item.get("descriptionPlain", "") or item.get("description", "")))[
            :1500
        ]
        postings.append(
            JobPosting(
                company=company,
                title=title,
                location=location,
                apply_url=url,
                source_name=source_name,
                description=desc,
                relevance_score=score_job_posting(title, desc),
            )
        )
    return postings


def parse_workday_jobs(payload: dict[str, object], source: JobSourceConfig) -> list[JobPosting]:
    """Workday CXS JSON 응답을 JobPosting 목록으로 파싱한다."""
    raw_list = payload.get("jobPostings", [])
    if not isinstance(raw_list, list):
        return []
    base_origin = "/".join(source.url.split("/")[:3])
    site_parts = source.url.split("/wday/cxs/")
    site_prefix = ""
    if len(site_parts) == 2:
        segs = site_parts[1].split("/")
        if len(segs) >= 2:
            site_prefix = f"{base_origin}/{segs[1]}"

    company = source.name.split("(")[0].strip()
    postings: list[JobPosting] = []
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title", "")).strip()
        ext_path = str(item.get("externalPath", "")).strip()
        if not title or not ext_path:
            continue
        apply_url = ext_path if ext_path.startswith("http") else f"{site_prefix}{ext_path}"
        location = str(item.get("locationsText", "")).strip()
        posted = str(item.get("postedOn", "")).strip()
        desc = f"{title} | {location} | {posted}"
        postings.append(
            JobPosting(
                company=company,
                title=title,
                location=location,
                apply_url=apply_url,
                source_name=source.name,
                published_at=posted,
                description=desc,
                relevance_score=score_job_posting(title, desc),
            )
        )
    return postings


def parse_rss_jobs(xml_text: str, source_name: str) -> list[JobPosting]:
    """RSS/Atom 피드 XML을 JobPosting 목록으로 파싱한다."""
    root = ET.fromstring(xml_text)
    postings: list[JobPosting] = []

    for item in root.findall(".//item"):
        title = _strip_html(item.findtext("title", default=""))
        link = (item.findtext("link", default="") or "").strip()
        desc = _strip_html(item.findtext("description", default=""))[:1200]
        pub = (item.findtext("pubDate", default="") or "").strip()[:16]
        source_el = item.find("source")
        company = (
            source_el.text.strip()
            if source_el is not None and source_el.text
            else source_name.split("(")[0].strip()
        )
        if not title or not link:
            continue
        postings.append(
            JobPosting(
                company=company,
                title=title,
                location="공고 본문 확인",
                apply_url=link,
                source_name=source_name,
                published_at=pub,
                description=desc,
                relevance_score=score_job_posting(title, desc),
            )
        )
    return postings


def fetch_job_candidates(
    sources: list[JobSourceConfig],
    *,
    existing_urls: set[str] | None = None,
    min_score: int = 4,
    max_candidates: int = 15,
    http_get: TextFetcherProtocol | None = None,
    http_post_json: JSONPostProtocol | None = None,
) -> list[JobPosting]:
    """모든 채용 소스를 순회해 공고를 수집하고 기존 URL 제외 후 관련도 순으로 정렬한다.

    일부 소스가 일시 오류(429/403 등)를 반환해도 전체 파이프라인은 중단하지 않는다.
    """
    fetcher = http_get or fetch_url_text
    poster = http_post_json or post_json_http
    seen = existing_urls or set()
    collected: list[JobPosting] = []
    seen_in_run: set[str] = set()

    for source in sources:
        try:
            if source.source_type == "greenhouse":
                raw = fetcher(source.url, timeout=REQUEST_TIMEOUT_SEC)
                items = parse_greenhouse_jobs(raw, source.name)
            elif source.source_type == "lever":
                raw = fetcher(source.url, timeout=REQUEST_TIMEOUT_SEC)
                items = parse_lever_jobs(raw, source.name)
            elif source.source_type == "workday":
                payload: dict[str, object] = {
                    "limit": 20,
                    "offset": 0,
                    "searchText": source.search_text,
                }
                resp = poster(source.url, payload, timeout=REQUEST_TIMEOUT_SEC)
                items = parse_workday_jobs(resp, source)
            else:
                raw = fetcher(source.url, timeout=REQUEST_TIMEOUT_SEC)
                items = parse_rss_jobs(raw, source.name)
        except (AutomationHTTPMixinError, ET.ParseError, json.JSONDecodeError, ValueError) as exc:
            LOGGER.warning("채용 소스 조회 건너뜀 (%s): %s", source.name, exc)
            continue

        for job in items:
            if (
                job.apply_url in seen
                or job.apply_url in seen_in_run
                or job.relevance_score < min_score
            ):
                continue
            seen_in_run.add(job.apply_url)
            collected.append(job)

    collected.sort(key=lambda item: item.relevance_score, reverse=True)
    return collected[:max_candidates]


def evaluate_jobs_with_gemini(
    candidates: list[JobPosting],
    *,
    profile: str | None = None,
    model: str | None = None,
    client: GenAIClientProtocol | None = None,
    reference_date: datetime | None = None,
) -> JobRadarReport:
    """후보 채용 공고들을 Gemini API로 평가해 맞춤 필터링 리포트를 생성한다."""
    now = reference_date or datetime.now(KST)
    checked_date = now.strftime("%Y-%m-%d")
    if not candidates:
        return JobRadarReport(checked_date=checked_date, evaluated_count=0, matches=[])

    resolved_profile = (
        profile or os.environ.get("JOB_PROFILE_PROMPT", "").strip() or DEFAULT_CANDIDATE_PROFILE
    )
    blocks: list[str] = []
    for idx, job in enumerate(candidates, start=1):
        blocks.append(
            f"[공고 {idx}]\n"
            f"- company: {job.company}\n"
            f"- title: {job.title}\n"
            f"- location: {job.location or '미기재'}\n"
            f"- source_name: {job.source_name}\n"
            f"- apply_url: {job.apply_url}\n"
            f"- keyword_score: {job.relevance_score}\n"
            f"- description: {job.description}\n"
        )

    prompt = (
        f"지원자 프로필:\n{resolved_profile}\n\n"
        f"아래 {len(candidates)}개 채용 공고 후보의 직무/경력 적합도를 평가해 JSON으로 응답하세요.\n"
        f"- checked_date: {checked_date}\n"
        f"- evaluated_count: {len(candidates)}\n\n" + "\n".join(blocks)
    )

    try:
        report = call_structured_gemini(
            prompt=prompt,
            system_instruction=JOB_FILTER_SYSTEM_INSTRUCTION,
            schema_model=JobRadarReport,
            model=model,
            client=client,
        )
    except AutomationHTTPMixinError as exc:
        raise JobRadarError(f"채용 공고 Gemini 평가 실패: {exc}") from exc

    return report.model_copy(
        update={"checked_date": checked_date, "evaluated_count": len(candidates)}
    )


def generate_sample_job_report(
    candidates: list[JobPosting] | None = None,
    *,
    reference_date: datetime | None = None,
) -> JobRadarReport:
    """드라이런(--dry-run) 검증용 샘플 채용 필터링 리포트를 생성한다."""
    now = reference_date or datetime.now(KST)
    checked_date = now.strftime("%Y-%m-%d")
    sample_jobs = candidates or [
        JobPosting(
            company="Applied Materials",
            title="Wafer Parametric & DC Test Engineer (SiC / Power)",
            location="Hwasung / Gyeonggi",
            apply_url="https://example.com/jobs/amat-wafer-dc-test",
            source_name="Dry-Run Sample",
            description="Wafer-level DC parametric testing, Kelvin 4-wire, probe card, Python automation.",
            relevance_score=24,
        )
    ]
    matches = [
        EvaluatedJobMatch(
            company=job.company,
            title=job.title,
            location=job.location or "국내/글로벌",
            apply_url=job.apply_url,
            source_name=job.source_name,
            fit_score=88,
            is_recommended=True,
            experience_summary=f"{job.location or '위치 미기재'} · 경력 2~5년 적합 (드라이런 샘플)",
            key_requirements=[
                "Wafer-level DC 파라미터(V_th, R_ds(on), BV_dss, 누설전류) 측정 경험",
                "Kelvin 센싱 및 Probe Card 접촉 저항/Guarding 트러블슈팅",
                "Python 기반 테스트 데이터 분석 및 PAT/DPAT 스크리닝 자동화",
            ],
            strength_connection="onsemi 3년차 SiC Wafer·DC Test 및 파이썬 자동화 이력을 바로 연결 가능합니다.",
            prep_checklist="최근 수행한 Gate Oxide Screening 또는 수율 개선 사례를 수치 1~2개로 정리해 두세요.",
        )
        for job in sample_jobs[:3]
    ]
    return JobRadarReport(
        checked_date=checked_date,
        evaluated_count=len(sample_jobs),
        matches=matches,
    )


def build_job_match_blocks(match: EvaluatedJobMatch, checked_date: str) -> list[dict[str, object]]:
    """개별 추천 채용 공고를 Notion 페이지 본문 블록으로 변환한다."""
    blocks: list[dict[str, object]] = [
        make_callout_block(
            "💼",
            f"적합도 {match.fit_score}점 · {match.company} — {match.title}",
            f"{match.experience_summary} (탐색일: {checked_date} · 출처: {match.source_name})",
        ),
        make_heading2_block("핵심 직무 요건"),
    ]
    for req in match.key_requirements:
        blocks.append(make_bullet_block(req))

    blocks.extend(
        [
            make_divider_block(),
            make_heading2_block("내 강점 연결 포인트"),
            make_paragraph_block([(match.strength_connection, False, False, None)]),
            make_heading2_block("지원 전 체크리스트"),
            make_paragraph_block([(match.prep_checklist, False, False, None)]),
            make_paragraph_block(
                [
                    ("원문 지원 링크: ", True, False, None),
                    ("채용 공고 바로 열기", False, False, match.apply_url),
                ]
            ),
        ]
    )
    return blocks


def publish_job_matches_to_notion(
    report: JobRadarReport,
    config: NotionConfig,
    *,
    min_fit_score: int = 65,
    existing_urls: set[str] | None = None,
    request_executor: NotionRequestExecutor | None = None,
) -> list[str]:
    """적합 기준을 통과한 채용 공고들을 Notion 데이터베이스에 개별 페이지로 발행한다."""
    known_urls = (
        existing_urls
        if existing_urls is not None
        else query_recent_database_entries(config, request_executor=request_executor)[1]
    )
    created_pages: list[str] = []

    for match in report.matches:
        if not match.is_recommended or match.fit_score < min_fit_score:
            continue
        if match.apply_url in known_urls:
            LOGGER.info("이미 Notion에 등록된 공고 건너뜀: %s", match.apply_url)
            continue

        page_title = f"[{match.fit_score}점] {match.company} — {match.title}"
        blocks = build_job_match_blocks(match, report.checked_date)
        try:
            page_url = publish_notion_page(
                config,
                title=page_title,
                entry_date=report.checked_date,
                category="맞춤 채용",
                blocks=blocks,
                tags=[match.company, f"적합도{match.fit_score}", "반도체테스트"],
                reference_url=match.apply_url,
                request_executor=request_executor,
            )
        except NotionPublishError as exc:
            raise JobRadarError(f"채용 공고 Notion 발행 실패: {exc}") from exc
        known_urls.add(match.apply_url)
        created_pages.append(page_url)

    return created_pages
