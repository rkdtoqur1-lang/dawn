"""Gemini Interactions API를 사용해 반도체 시각 강좌를 생성하고 카탈로그에 저장한다."""

from __future__ import annotations

import logging
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Protocol

from google import genai
from google.genai import types
from pydantic import ValidationError

from semi_study.curriculum import get_next_topic, get_topic_by_number
from semi_study.models import (
    ComparisonRow,
    ComparisonTable,
    CurriculumTopic,
    DiagnosticCase,
    GeneratedLesson,
    KeyMetric,
    LessonsCatalog,
    QuizItem,
    VisualDiagram,
)

LOGGER = logging.getLogger(__name__)
DEFAULT_MODEL = "gemini-3.8-flash"
REQUEST_TIMEOUT_MS = 60_000
FALLBACK_MODELS: tuple[str, ...] = (
    "gemini-3.5-flash-lite",
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.7-flash",
    "gemini-3.6-flash",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash",
)
KST = timezone(timedelta(hours=9))

SYSTEM_INSTRUCTION = """당신은 onsemi 3년차 Wafer·DC Test 엔지니어를 멘토링하는 시니어 반도체 소자·공정·ATE 아키텍트입니다.
독자는 이미 Wafer Probe(CP/EDS) 및 DC 파라미터(V_th, R_ds(on), BV_dss, I_dss, I_gss, V_sd) 실무 경험이 있으므로,
초보적인 개론보다 '공정 변수 → 소자 물리 → 테스트 검출 및 트러블슈팅'이 선명하게 연결되는 고밀도 한국어 시각 강좌를 작성하세요.

[SVG 도식 작성 필수 규칙]
1. svg_markup은 반드시 `<svg viewBox="0 0 640 320" xmlns="http://www.w3.org/2000/svg">`로 시작해 `</svg>`로 끝나야 합니다.
2. <script>, <foreignObject>, <iframe>, onclick 등 이벤트 속성은 절대 사용하지 마세요.
3. 텍스트가 서로 겹치거나 좌우 경계 밖으로 잘리지 않도록 넉넉한 여백(좌우 20px 이상)과 적절한 폰트 크기(11~14px)를 사용하세요.
4. 색상은 깔끔한 기술 도표 팔레트(#eff6ff, #dbeafe, #2563eb, #fef3c7, #d97706, #f3e8ff, #9333ea, #fef2f2, #dc2626, #ecfdf5, #059669, #0f172a)를 활용하세요.
5. 모든 설명·비교표·진단 사례·퀴즈는 자연스럽고 정확한 한국어로 작성하되 반도체 전문 용어(V_th, R_ds(on), D_it, PAT 등)는 영문을 병기하세요.
"""


class LessonGenerationError(RuntimeError):
    """강좌 생성 또는 카탈로그 저장 과정에서 발생한 오류."""


class _InteractionResponse(Protocol):
    """Gemini Interactions 응답에서 사용하는 최소 인터페이스."""

    @property
    def output_text(self) -> str | None:
        """생성된 최종 텍스트 출력."""


class _InteractionsAPI(Protocol):
    """테스트 시 의존성 주입을 위한 Interactions API 프로토콜."""

    def create(
        self,
        *,
        model: str,
        input: str,
        system_instruction: str,
        response_format: dict[str, object],
    ) -> _InteractionResponse:
        """새 인터랙션을 생성하고 응답을 반환한다."""


class _GenAIClientProtocol(Protocol):
    """테스트 시 모킹 가능한 GenAI 클라이언트 프로토콜."""

    @property
    def interactions(self) -> _InteractionsAPI:
        """Interactions API 네임스페이스."""


def _today_kst_date() -> str:
    """한국 표준시(KST) 기준 오늘 날짜 문자열(YYYY-MM-DD)을 반환한다."""
    return datetime.now(KST).strftime("%Y-%m-%d")


def _now_kst_iso() -> str:
    """한국 표준시(KST) 기준 ISO-8601 타임스탬프를 반환한다."""
    return datetime.now(KST).isoformat(timespec="seconds")


def load_catalog(catalog_path: Path) -> LessonsCatalog:
    """기존 lessons.json 카탈로그를 안전하게 불러온다.

    파일이 없으면 빈 카탈로그를 반환한다.

    Args:
        catalog_path: lessons.json 파일 경로.

    Returns:
        검증된 LessonsCatalog 객체.

    Raises:
        LessonGenerationError: 파일 읽기 또는 JSON 파싱에 실패한 경우.
    """
    if not catalog_path.exists():
        return LessonsCatalog(updated_at=_now_kst_iso(), lessons=[])

    try:
        raw_text = catalog_path.read_text(encoding="utf-8")
        return LessonsCatalog.model_validate_json(raw_text)
    except (OSError, ValidationError) as exc:
        LOGGER.error("카탈로그 파일 로드 실패: %s (%s)", catalog_path, exc)
        raise LessonGenerationError(f"카탈로그 로드 실패: {catalog_path}") from exc


def save_catalog(catalog: LessonsCatalog, catalog_path: Path) -> None:
    """카탈로그를 UTF-8 JSON으로 안전하게 저장한다.

    Args:
        catalog: 저장할 LessonsCatalog 객체.
        catalog_path: 대상 JSON 경로.

    Raises:
        LessonGenerationError: 파일 쓰기에 실패한 경우.
    """
    sorted_lessons = sorted(catalog.lessons, key=lambda item: item.lesson_number)
    updated = LessonsCatalog(updated_at=_now_kst_iso(), lessons=sorted_lessons)

    try:
        catalog_path.parent.mkdir(parents=True, exist_ok=True)
        catalog_path.write_text(
            updated.model_dump_json(indent=2) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        LOGGER.error("카탈로그 파일 저장 실패: %s (%s)", catalog_path, exc)
        raise LessonGenerationError(f"카탈로그 저장 실패: {catalog_path}") from exc


def upsert_lesson(catalog: LessonsCatalog, lesson: GeneratedLesson) -> LessonsCatalog:
    """동일 번호의 강좌를 교체하거나 새 강좌를 추가한 카탈로그를 반환한다.

    Args:
        catalog: 기존 카탈로그.
        lesson: 추가/갱신할 강좌.

    Returns:
        갱신된 LessonsCatalog 객체.
    """
    remaining = [item for item in catalog.lessons if item.lesson_number != lesson.lesson_number]
    remaining.append(lesson)
    remaining.sort(key=lambda item: item.lesson_number)
    return LessonsCatalog(updated_at=_now_kst_iso(), lessons=remaining)


def build_lesson_prompt(topic: CurriculumTopic, published_date: str) -> str:
    """Gemini API에 전달할 구조화 강좌 생성 프롬프트를 조립한다.

    Args:
        topic: 생성할 커리큘럼 주제.
        published_date: 강좌 발행 날짜(YYYY-MM-DD).

    Returns:
        완성된 프롬프트 문자열.
    """
    keywords_text = ", ".join(topic.focus_keywords)
    return (
        f"다음 반도체·테스트 주제의 시각 학습 강좌를 JSON 스키마에 맞춰 생성해 주세요.\n\n"
        f"- lesson_number: {topic.lesson_number}\n"
        f"- stage: {topic.stage}\n"
        f"- title: {topic.title}\n"
        f"- subtitle: {topic.subtitle}\n"
        f"- published_date: {published_date}\n"
        f"- 필수 키워드: {keywords_text}\n"
        f"- SVG 도식 방향: {topic.diagram_idea}\n\n"
        "요구사항:\n"
        "1. key_metrics는 현업 테스트 엔지니어가 바로 기억할 수치·기준 3개를 제시하세요.\n"
        "2. diagram.svg_markup은 실제 공학 교과서 수준의 도식(박스, 화살표, 분포곡선, 레이어 단면 등)으로 "
        "직관적으로 그려주세요.\n"
        "3. comparison은 핵심 대비 항목 4개 이상의 행으로 구성하고, 각 행마다 test_impact(Wafer/ATE 관점)를 "
        "구체적으로 적으세요.\n"
        "4. diagnostic_cases는 실제 Wafer Probe/ATE 현장에서 만날 법한 증상 3가지를 제시하세요.\n"
        "5. quiz는 단순 암기가 아닌 실무 상황 판단형 3문제를 출제하세요."
    )


def _build_model_candidates(primary_model: str) -> list[str]:
    """기본 모델과 중복 없는 폴백 모델 후보 리스트를 구성한다."""
    candidates = [primary_model]
    for fallback in FALLBACK_MODELS:
        if fallback not in candidates:
            candidates.append(fallback)
    return candidates


def _is_retryable_model_error(exc: Exception) -> bool:
    """일시적 과부하·타임아웃(503/429/timeout 등)으로 다른 모델 폴백이 유효한 오류인지 판별한다."""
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
    """타임아웃(60초)과 빠른 폴백(단일 시도)이 적용된 기본 GenAI 클라이언트를 생성한다."""
    client = genai.Client(
        http_options=types.HttpOptions(
            timeout=REQUEST_TIMEOUT_MS,
            retry_options=types.HttpRetryOptions(attempts=1),
        )
    )
    return client  # type: ignore[return-value]


def generate_lesson_with_gemini(
    topic: CurriculumTopic,
    *,
    model: str | None = None,
    client: _GenAIClientProtocol | None = None,
) -> GeneratedLesson:
    """Gemini Interactions API를 호출해 검증된 시각 강좌를 생성한다.

    기본 모델이 일시적 과부하(503/429)를 반환하면 대체 최신 모델로 자동 폴백한다.

    Args:
        topic: 생성할 학습 주제.
        model: 사용할 Gemini 모델명. 생략 시 환경변수 GEMINI_MODEL 또는 기본 모델 사용.
        client: 테스트 시 주입할 GenAI 클라이언트.

    Returns:
        Pydantic 검증을 통과한 GeneratedLesson 객체.

    Raises:
        LessonGenerationError: API 키 누락, API 호출 실패, 응답 검증 실패 시 발생.
    """
    resolved_model = model or os.environ.get("GEMINI_MODEL", "").strip() or DEFAULT_MODEL
    published_date = _today_kst_date()

    if client is None:
        if not os.environ.get("GEMINI_API_KEY"):
            LOGGER.error("GEMINI_API_KEY 환경 변수가 설정되어 있지 않습니다.")
            raise LessonGenerationError(
                "GEMINI_API_KEY 환경 변수가 필요합니다. GitHub Secrets 또는 로컬 환경 변수에 설정하세요."
            )
        api_client = _create_default_client()
    else:
        api_client = client

    prompt = build_lesson_prompt(topic, published_date)
    candidates = _build_model_candidates(resolved_model)
    max_rounds = 2 if client is None else 1
    interaction: _InteractionResponse | None = None
    last_error: Exception | None = None

    for round_idx in range(max_rounds):
        if round_idx > 0:
            LOGGER.warning("전체 모델 일시 오류로 3초 대기 후 2차 재시도를 시작합니다.")
            time.sleep(3.0)
        for idx, candidate_model in enumerate(candidates):
            LOGGER.info(
                "Gemini API 호출 시작 (model=%s, lesson=%02d, round=%d/%d, attempt=%d/%d)",
                candidate_model,
                topic.lesson_number,
                round_idx + 1,
                max_rounds,
                idx + 1,
                len(candidates),
            )
            try:
                interaction = api_client.interactions.create(
                    model=candidate_model,
                    system_instruction=SYSTEM_INSTRUCTION,
                    input=prompt,
                    response_format={
                        "type": "text",
                        "mime_type": "application/json",
                        "schema": GeneratedLesson.model_json_schema(),
                    },
                )
                break
            except Exception as exc:
                last_error = exc
                has_more_attempts = idx + 1 < len(candidates) or round_idx + 1 < max_rounds
                if has_more_attempts and _is_retryable_model_error(exc):
                    LOGGER.warning(
                        "모델 %s 일시적 과부하/오류(%s) -> 다음 후보로 전환합니다.",
                        candidate_model,
                        exc,
                    )
                    continue
                LOGGER.error("Gemini API 호출 중 오류 발생: %s", exc)
                raise LessonGenerationError(f"Gemini API 호출 실패: {exc}") from exc
        if interaction is not None:
            break

    if interaction is None:
        raise LessonGenerationError(f"Gemini API 호출 실패: {last_error}")

    raw_output = interaction.output_text
    if not raw_output:
        LOGGER.error("Gemini API가 빈 응답을 반환했습니다.")
        raise LessonGenerationError("Gemini API 응답 텍스트가 비어 있습니다.")

    try:
        lesson = GeneratedLesson.model_validate_json(raw_output)
    except ValidationError as exc:
        LOGGER.error("Gemini 응답 JSON 스키마 검증 실패: %s", exc)
        raise LessonGenerationError(f"응답 스키마 검증 실패: {exc}") from exc

    return lesson.model_copy(
        update={
            "lesson_number": topic.lesson_number,
            "stage": topic.stage,
            "published_date": published_date,
        }
    )


def generate_sample_lesson(topic: CurriculumTopic) -> GeneratedLesson:
    """API 키 없이 파이프라인을 검증하기 위한 드라이런(샘플) 강좌를 생성한다.

    Args:
        topic: 대상 학습 주제.

    Returns:
        유효한 SVG와 구조를 갖춘 샘플 GeneratedLesson 객체.
    """
    svg = (
        '<svg viewBox="0 0 640 320" xmlns="http://www.w3.org/2000/svg">'
        '<rect x="16" y="16" width="608" height="288" rx="14" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1.5"/>'
        '<rect x="44" y="54" width="160" height="84" rx="10" fill="#dbeafe" stroke="#2563eb" stroke-width="1.5"/>'
        '<text x="124" y="92" text-anchor="middle" fill="#1e3a8a" font-size="13" font-weight="700">1. 팹 공정 변수</text>'
        '<text x="124" y="112" text-anchor="middle" fill="#1d4ed8" font-size="11">Oxide · NOA · Defect</text>'
        '<rect x="240" y="54" width="160" height="84" rx="10" fill="#f3e8ff" stroke="#9333ea" stroke-width="1.5"/>'
        '<text x="320" y="92" text-anchor="middle" fill="#581c87" font-size="13" font-weight="700">2. 소자 물성 변화</text>'
        '<text x="320" y="112" text-anchor="middle" fill="#7e22ce" font-size="11">D_it · V_th Shift</text>'
        '<rect x="436" y="54" width="160" height="84" rx="10" fill="#ecfdf5" stroke="#059669" stroke-width="1.5"/>'
        '<text x="516" y="92" text-anchor="middle" fill="#065f46" font-size="13" font-weight="700">3. Wafer DC 검출</text>'
        '<text x="516" y="112" text-anchor="middle" fill="#047857" font-size="11">I_gss · High-V_gs Screen</text>'
        '<line x1="204" y1="96" x2="236" y2="96" stroke="#475569" stroke-width="2"/>'
        '<line x1="400" y1="96" x2="432" y2="96" stroke="#475569" stroke-width="2"/>'
        '<rect x="44" y="176" width="552" height="92" rx="10" fill="#eff6ff" stroke="#93c5fd" stroke-width="1.5"/>'
        '<text x="320" y="212" text-anchor="middle" fill="#1e3a8a" font-size="13" font-weight="700">'
        f"{topic.lesson_number:02d}강 드라이런 미리보기 도식</text>"
        '<text x="320" y="238" text-anchor="middle" fill="#334155" font-size="11">'
        "실제 GitHub Actions 실행 시 Gemini API가 주제 맞춤 전문 SVG 도식을 생성합니다.</text>"
        "</svg>"
    )
    return GeneratedLesson(
        lesson_number=topic.lesson_number,
        stage=topic.stage,
        title=topic.title,
        summary=f"{topic.subtitle}. 드라이런 모드로 생성된 구조 검증용 미리보기 강좌입니다.",
        published_date=_today_kst_date(),
        tags=list(topic.focus_keywords[:4]),
        key_metrics=[
            KeyMetric(
                label="핵심 대상",
                value=topic.focus_keywords[0],
                note="Wafer DC 테스트 핵심 연계 항목",
            ),
            KeyMetric(
                label="검출 포인트",
                value="Parametric + Screen",
                note="초기 DC 측정과 스트레스 스크리닝 병행",
            ),
            KeyMetric(
                label="자동화 상태",
                value="Dry-Run OK",
                note="실제 실행 시 Gemini API 본문으로 교체",
            ),
        ],
        diagram=VisualDiagram(
            title=f"{topic.title} — 핵심 메커니즘 흐름",
            caption=topic.diagram_idea,
            svg_markup=svg,
        ),
        comparison=ComparisonTable(
            title="핵심 관점 비교",
            left_header="내인성 특성 (Intrinsic)",
            right_header="외인성 결함 (Extrinsic)",
            rows=[
                ComparisonRow(
                    category="주요 원인",
                    left_detail="공정 타겟 및 소자 기본 물성",
                    right_detail="국부 박막화·파티클·결정 결함",
                    test_impact="외인성 결함은 초기 DC Pass 후 스트레스에서 조기 불량",
                ),
                ComparisonRow(
                    category="검출 전략",
                    left_detail="평균/산포 트렌드 모니터링",
                    right_detail="High-V_gs Screening 및 PAT/DPAT",
                    test_impact="차량용 Zero-Defect 달성에 필수",
                ),
            ],
        ),
        diagnostic_cases=[
            DiagnosticCase(
                symptom="초기 I_gss 정상이나 Gate Screening 후 급격한 누설 증가",
                suspected_fab_cause="산화막 국부 박막화 또는 SiC 표면 Step bunching에 의한 외인성 결함",
                test_engineer_action="Screening 전압·시간 조건 점검 및 Wafer Map 공간 분포 확인",
            ),
            DiagnosticCase(
                symptom="V_th 측정 순서에 따라 값이 소폭 달라지는 Hysteresis 발생",
                suspected_fab_cause="SiC/SiO₂ 계면 트랩(D_it)의 빠른 전자 포획·방출",
                test_engineer_action="측정 전 Pre-conditioning 펄스 조건 통일 및 테스트 순서 표준화",
            ),
        ],
        quiz=[
            QuizItem(
                question="Wafer 레벨에서 High-V_gs Gate Oxide Screening을 수행하는 가장 핵심적인 목적은 무엇인가요?",
                options=[
                    "R_ds(on)을 영구적으로 낮추기 위해",
                    "초기 저전압 DC에서 통과한 외인성 산화막 취약 칩을 양산 전 조기 선별하기 위해",
                    "Epi 두께를 두껍게 만들기 위해",
                ],
                answer_index=1,
                explanation="외인성 산화막 결함은 초기 저전압 I_gss는 통과하지만 실사용 중 조기 파괴되므로, "
                "내인성 수명을 해치지 않는 고전계 펄스로 취약 칩만 선별합니다.",
            ),
            QuizItem(
                question="V_th 측정값이 직전 바이어스 이력에 따라 미세하게 흔들릴 때 가장 먼저 검토할 테스트 대책은?",
                options=[
                    "Pre-conditioning 펄스 조건과 테스트 순서를 고정한다",
                    "BV_dss 측정 전압을 2배로 올린다",
                    "Kelvin 센싱을 2-wire로 바꾼다",
                ],
                answer_index=0,
                explanation="SiC MOSFET은 계면 트랩(D_it)에 의한 V_th hysteresis가 있으므로 "
                "측정 직전 바이어스 상태를 일정하게 맞추는 Pre-conditioning이 필수입니다.",
            ),
        ],
    )


def has_lesson_for_date(catalog: LessonsCatalog, target_date: str) -> bool:
    """카탈로그에 특정 날짜(YYYY-MM-DD)의 강좌가 이미 존재하는지 확인한다."""
    return any(item.published_date == target_date for item in catalog.lessons)


def run_daily_generation(
    catalog_path: Path,
    *,
    lesson_number: int | None = None,
    model: str | None = None,
    dry_run: bool = False,
    skip_if_today_exists: bool = False,
    client: _GenAIClientProtocol | None = None,
) -> GeneratedLesson | None:
    """다음 커리큘럼 강좌를 생성하고 lessons.json 카탈로그에 반영한다.

    Args:
        catalog_path: study-site/lessons.json 경로.
        lesson_number: 특정 강좌 번호를 지정해 생성할 때 사용 (None이면 다음 미완료 강좌 자동 선택).
        model: 사용할 Gemini 모델명.
        dry_run: True면 API 호출 없이 샘플 강좌를 생성.
        skip_if_today_exists: True면 오늘(KST) 날짜 강좌가 이미 있을 때 생성을 건너뛴다.
        client: 테스트용 GenAI 클라이언트 주입.

    Returns:
        생성되어 저장된 GeneratedLesson 객체. 오늘 강좌가 이미 있어 건너뛰면 None.
    """
    catalog = load_catalog(catalog_path)
    today = _today_kst_date()
    if skip_if_today_exists and lesson_number is None and has_lesson_for_date(catalog, today):
        LOGGER.info("오늘(%s) 날짜 강좌가 이미 존재하여 생성을 건너뜁니다.", today)
        return None

    existing_numbers = {item.lesson_number for item in catalog.lessons}
    topic = (
        get_topic_by_number(lesson_number)
        if lesson_number is not None
        else get_next_topic(existing_numbers)
    )

    lesson = (
        generate_sample_lesson(topic)
        if dry_run
        else generate_lesson_with_gemini(topic, model=model, client=client)
    )
    updated_catalog = upsert_lesson(catalog, lesson)
    save_catalog(updated_catalog, catalog_path)
    LOGGER.info(
        "강좌 %02d강('%s') 저장 완료 -> %s",
        lesson.lesson_number,
        lesson.title,
        catalog_path,
    )
    return lesson
