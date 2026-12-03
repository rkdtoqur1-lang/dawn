"""매일 Antigravity 활용 팁과 반도체 엔지니어용 영어 스피킹 드릴을 생성해 Notion에 발행하는 모듈."""

from __future__ import annotations

import logging
from datetime import datetime

from pydantic import BaseModel, Field

from semi_study.gemini_helpers import (
    AutomationHTTPMixinError,
    GenAIClientProtocol,
    call_structured_gemini,
)
from semi_study.generator import KST
from semi_study.notion_publisher import (
    NotionConfig,
    NotionPublishError,
    NotionRequestExecutor,
    make_bullet_block,
    make_callout_block,
    make_code_block,
    make_divider_block,
    make_heading2_block,
    make_paragraph_block,
    publish_notion_page,
)

LOGGER = logging.getLogger(__name__)

ANTIGRAVITY_TIP_TOPICS: tuple[tuple[str, str], ...] = (
    (
        "GEMINI.md 규칙 고정",
        "프로젝트 규칙 파일(GEMINI.md)로 코드 스타일·타입·말투를 매 세션 자동 적용하기",
    ),
    (
        "/grill-me 압박 검증",
        "설계 결정이나 이력서·경력기술서 약점을 인터랙티브 인터뷰로 미리 뚫어보기",
    ),
    (
        "@ 멘션 컨텍스트 지정",
        "@파일·@폴더·@대화 멘션으로 필요한 맥락만 정확히 꽂아 토큰과 시간 아끼기",
    ),
    (
        "커스텀 Skill(.agents/skills/)",
        "자주 반복하는 이력서 다듬기·면접관·분석 절차를 프로젝트 스킬로 저장해 재사용하기",
    ),
    (
        "/plan & /boost",
        "큰 기능 구현이나 까다로운 버그 수정 전에 계획부터 잠그고 다각도로 검증하기",
    ),
    (
        "/schedule & /automation",
        "매일·매주 돌아가는 로컬 백그라운드 자동화(크론/타이머) 직접 설계하기",
    ),
    (
        "/browser 웹 자동화",
        "자바스크립트 렌더링이 필요한 채용 사이트·웹앱 조회와 반복 클릭 작업을 위임하기",
    ),
    (
        "Subagent 병렬 탐색",
        "넓은 코드/문서 조사를 research 서브에이전트에게 맡겨 메인 대화창을 깔끔히 유지하기",
    ),
    (
        "/compact 컨텍스트 정리",
        "대화가 길어질 때 핵심 맥락만 요약·압축해 응답 품질과 속도를 유지하기",
    ),
    (
        "/learn 습관 저장",
        "AI가 실수했거나 방금 맞춘 환경 설정을 재사용 가능한 규칙/패턴으로 굳히기",
    ),
    (
        "/goal 장시간 목표 완주",
        "테스트 통과·문서 완성까지 중간에 멈추지 않고 끝까지 밀어붙여 완주시키기",
    ),
    (
        "이미지·파형 멀티모달 분석",
        "Wafer Map·오실로스코프 파형·에러 스크린샷을 채팅창에 바로 붙여넣어 원인 분석하기",
    ),
    (
        "Pydantic + Gemini 구조화 출력",
        "JSON 스키마 검증으로 깨지지 않는 파이프라인(일일 강좌·브리핑) 구축하기",
    ),
    (
        "scientific-literature 스킬",
        "arXiv·OpenAlex·논문 검증 기능을 활용해 기술 리서치와 레퍼런스 교차확인하기",
    ),
)

SPEAKING_DRILL_TOPICS: tuple[str, ...] = (
    "30-second self-introduction as a 3-year Wafer & DC Test engineer specializing in SiC MOSFETs",
    "Explaining why 4-wire Kelvin sensing is critical for low R_ds(on) wafer testing",
    "Describing V_th hysteresis and interface trap density (D_it) challenges in SiC gate oxides",
    "Why initial DC pass dies still need high-V_gs gate oxide screening for automotive reliability",
    "Troubleshooting ultra-low I_dss and I_gss leakage current noise using Triax guarding and settling time",
    "Isolating probe card contact resistance (R_contact) issues vs actual fab process shifts",
    "Explaining PAT, DPAT, and GDBN statistical outlier screening for zero-defect targets",
    "Why Known Good Die (KGD) and compound yield matter in HBM and stacked memory testing",
    "Walking through a cross-functional correlation mismatch between ATE wafer test and fab WAT data",
    "Describing a Python automation script you built to reduce wafer data analysis lead time",
    "Answering a behavioral question about a tough debugging failure using the STAR method",
    "Explaining your motivation to expand from power semiconductor DC testing toward broader ATE/memory roles",
    "Asking a remote global colleague politely to verify probe setup and re-run a lot measurement",
    "Asking two sharp, senior-level questions to the hiring manager at the end of a technical interview",
)

COACH_SYSTEM_INSTRUCTION = """당신은 반도체 엔지니어의 AI 생산성과 영어 스피킹 실력을 매일 3분 만에 끌어올려 주는 실전 코치입니다.

[작성 원칙]
1. Antigravity 팁은 과장 없이 실제 존재하는 기능/워크플로우(슬래시 명령어, GEMINI.md, .agents/skills/, @멘션, 서브에이전트 등)만 다루고, 바로 복붙해 써먹을 수 있는 실전 프롬프트를 제공하세요.
2. 영어 스피킹 스크립트는 교과서/AI 번역투("In conclusion, it is paramount that...", "leverage", "synergy")를 피하고, 실제 실무 엔지니어가 화상 회의나 기술 면접에서 자연스럽게 말하는 30~40초 구어체 영어로 작성하세요.
3. key_expressions에는 실제 입에 잘 붙는 동사구/전환 표현 3개와 한국어 뉘앙스를 적으세요.
"""


class DailyCoachError(RuntimeError):
    """데일리 코치 생성 또는 Notion 발행 중 발생한 오류."""


class DailyCoachNote(BaseModel):
    """오늘의 Antigravity 활용 팁 + 영어 스피킹 1일 1드릴 구조."""

    coach_date: str = Field(min_length=1)
    antigravity_topic: str = Field(min_length=1)
    antigravity_why: str = Field(min_length=1)
    antigravity_example_prompt: str = Field(min_length=1)
    speaking_theme: str = Field(min_length=1)
    interview_question_en: str = Field(min_length=1)
    natural_answer_en: str = Field(min_length=1)
    key_expressions: list[str] = Field(min_length=3, max_length=3)
    delivery_tip_ko: str = Field(min_length=1)
    follow_up_drill_en: str = Field(min_length=1)


def select_daily_topics(
    *,
    day_index: int | None = None,
    reference_date: datetime | None = None,
) -> tuple[tuple[str, str], str]:
    """날짜(또는 지정 인덱스)에 맞춰 오늘의 Antigravity 팁 주제와 영어 주제를 선택한다."""
    now = reference_date or datetime.now(KST)
    idx = day_index if day_index is not None else now.timetuple().tm_yday
    tip_topic = ANTIGRAVITY_TIP_TOPICS[idx % len(ANTIGRAVITY_TIP_TOPICS)]
    speaking_topic = SPEAKING_DRILL_TOPICS[idx % len(SPEAKING_DRILL_TOPICS)]
    return tip_topic, speaking_topic


def generate_daily_coach_with_gemini(
    *,
    day_index: int | None = None,
    model: str | None = None,
    client: GenAIClientProtocol | None = None,
    reference_date: datetime | None = None,
) -> DailyCoachNote:
    """Gemini API를 호출해 오늘의 Antigravity 팁과 영어 스피킹 드릴을 생성한다."""
    now = reference_date or datetime.now(KST)
    coach_date = now.strftime("%Y-%m-%d")
    (tip_title, tip_desc), speaking_theme = select_daily_topics(
        day_index=day_index,
        reference_date=now,
    )

    prompt = (
        f"날짜 {coach_date} 기준, 3년차 반도체 Wafer·DC Test 엔지니어를 위한 오늘의 코칭 노트를 JSON 스키마로 작성하세요.\n\n"
        f"1. [Antigravity 활용 팁 주제]\n"
        f"- 기능/주제: {tip_title}\n"
        f"- 핵심 포인트: {tip_desc}\n"
        f"- 요구: 반도체 공부·이직 준비(이력서/면접)·파이썬 자동화 중 실제 상황에 맞춰 바로 복사해 쓸 수 있는 프롬프트/명령어를 제안하세요.\n\n"
        f"2. [영어 스피킹 1일 1드릴 주제]\n"
        f"- 주제: {speaking_theme}\n"
        f"- 요구: AI티 나는 거창한 단어 대신, 실제 미국/글로벌 반도체 엔지니어가 말로 설명할 법한 자연스러운 구어체 30~40초 답변과 핵심 표현 3개를 주세요."
    )

    try:
        note = call_structured_gemini(
            prompt=prompt,
            system_instruction=COACH_SYSTEM_INSTRUCTION,
            schema_model=DailyCoachNote,
            model=model,
            client=client,
        )
    except AutomationHTTPMixinError as exc:
        raise DailyCoachError(f"데일리 코치 Gemini 생성 실패: {exc}") from exc

    return note.model_copy(update={"coach_date": coach_date})


def generate_sample_daily_coach(
    *,
    day_index: int | None = None,
    reference_date: datetime | None = None,
) -> DailyCoachNote:
    """드라이런(--dry-run) 검증용 샘플 데일리 코치 노트를 생성한다."""
    now = reference_date or datetime.now(KST)
    coach_date = now.strftime("%Y-%m-%d")
    (tip_title, tip_desc), speaking_theme = select_daily_topics(
        day_index=day_index,
        reference_date=now,
    )
    return DailyCoachNote(
        coach_date=coach_date,
        antigravity_topic=tip_title,
        antigravity_why=f"{tip_desc}. 이력서 점검이나 코드 변경 전 맥락 손실을 줄이는 데 효과적입니다. (드라이런)",
        antigravity_example_prompt="/grill-me 내 Wafer DC Test 경력기술서에서 근거 수치가 약한 문장 3개를 집요하게 질문해줘.",
        speaking_theme=speaking_theme,
        interview_question_en="Why is 4-wire Kelvin sensing necessary when measuring R_ds(on) at the wafer level?",
        natural_answer_en=(
            "When we measure low R_ds(on) on a wafer, the probe contact resistance and cable impedance "
            "can easily be larger than the device resistance itself. With 4-wire Kelvin sensing, "
            "we separate the force path carrying high current from the high-impedance sense path, "
            "so the meter reads only the true voltage drop across the die."
        ),
        key_expressions=[
            "be larger than the device resistance itself — 소자 자체 저항보다 더 클 수 있다 (비교 강조)",
            "separate A from B — A와 B 경로를 분리하다 (계측 원리 설명 기본기)",
            "the true voltage drop across the die — 기생 성분을 뺀 순수 칩 양단 전압 강하",
        ],
        delivery_tip_ko="'separate the force path / from the high-impedance sense path' 구간에서 한 번 끊어 읽으면 전달력이 크게 올라갑니다.",
        follow_up_drill_en="What happens to your R_ds(on) reading if one of the Kelvin sense needles gets oxidized or dirty?",
    )


def build_daily_coach_blocks(note: DailyCoachNote) -> list[dict[str, object]]:
    """DailyCoachNote를 Notion 블록 리스트로 변환한다."""
    blocks: list[dict[str, object]] = [
        make_callout_block(
            "🤖",
            f"오늘의 Antigravity 팁: {note.antigravity_topic}",
            note.antigravity_why,
        ),
        make_paragraph_block([("바로 복붙해서 써보는 프롬프트 / 명령어", True, False, None)]),
        make_code_block(note.antigravity_example_prompt),
        make_divider_block(),
        make_heading2_block("🗣️ 오늘의 엔지니어 영어 스피킹 (30초 드릴)"),
        make_paragraph_block(
            [
                ("주제: ", True, False, None),
                (note.speaking_theme, False, True, None),
            ]
        ),
        make_callout_block(
            "❓", "오늘의 질문 (입으로 30초 먼저 답해보기)", note.interview_question_en
        ),
        make_heading2_block("모범 구어체 답변 (AI티 뺀 실무 톤)"),
        make_paragraph_block([(note.natural_answer_en, False, False, None)]),
        make_heading2_block("입에 붙일 핵심 표현 3가지"),
    ]
    for expr in note.key_expressions:
        blocks.append(make_bullet_block(expr))

    blocks.extend(
        [
            make_heading2_block("발음 · 끊어읽기 포인트"),
            make_paragraph_block([(note.delivery_tip_ko, False, False, None)]),
            make_heading2_block("응용 꼬리질문 (20초 변형 말하기)"),
            make_paragraph_block([(note.follow_up_drill_en, False, True, None)]),
        ]
    )
    return blocks


def publish_daily_coach_to_notion(
    note: DailyCoachNote,
    config: NotionConfig,
    *,
    request_executor: NotionRequestExecutor | None = None,
) -> str:
    """데일리 Antigravity 팁 & 영어 스피킹 노트를 Notion에 발행한다."""
    title = f"[{note.coach_date}] AI 팁({note.antigravity_topic}) & 영어 스피킹"
    blocks = build_daily_coach_blocks(note)
    try:
        return publish_notion_page(
            config,
            title=title,
            entry_date=note.coach_date,
            category="AI 팁 & 영어",
            blocks=blocks,
            tags=["Antigravity팁", "영어스피킹", "면접준비"],
            request_executor=request_executor,
        )
    except NotionPublishError as exc:
        raise DailyCoachError(f"데일리 코치 Notion 발행 실패: {exc}") from exc
