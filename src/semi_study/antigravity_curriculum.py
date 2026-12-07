"""매일 새로운 Antigravity 활용 영상을 제작하기 위한 단계별 커리큘럼 정의."""

from __future__ import annotations

from semi_study.antigravity_models import AntigravityTopic

ANTIGRAVITY_CURRICULUM: tuple[AntigravityTopic, ...] = (
    AntigravityTopic(
        lesson_number=1,
        stage="1단계 · 기초 패러다임",
        title="Antigravity 입문~실전 마스터 총론",
        focus="챗봇 복붙에서 Plan→Edit→Run→Verify 자율 에이전트 팀으로 전환하는 전체 지도",
        key_terms=["GEMINI.md", ".agents/skills", "/plan", "/goal", "MCP"],
    ),
    AntigravityTopic(
        lesson_number=2,
        stage="1단계 · 규칙과 자산화",
        title="GEMINI.md 규칙 설계 실전 — 반복 지시 영구 제거",
        focus="프로젝트 루트와 하위 폴더의 GEMINI.md/AGENTS.md 계층 병합, 불변 원칙 작성, 린트·타입·테스트 필수 검증 강제 패턴",
        key_terms=["GEMINI.md", "AGENTS.md", "Constraints", "Verification", "24KB Cap"],
    ),
    AntigravityTopic(
        lesson_number=3,
        stage="1단계 · 규칙과 자산화",
        title=".agents/skills로 반복 업무를 AI 매뉴얼로 패키징하기",
        focus="SKILL.md YAML description 트리거 설계, Progressive Disclosure 토큰 절약, scripts/와 references/ 분리 전략",
        key_terms=[
            ".agents/skills",
            "SKILL.md",
            "Progressive Disclosure",
            "scripts/",
            "references/",
        ],
    ),
    AntigravityTopic(
        lesson_number=4,
        stage="2단계 · 사고와 계획 제어",
        title="/plan & /grill-me — 코딩 전에 설계와 요구사항 합의하기",
        focus="대규모 수정 전 계획 아티팩트로 범위 합의하기, 모호한 요구사항을 질문으로 먼저 좁히는 /grill-me 활용법",
        key_terms=["/plan", "/grill-me", "Artifact", "Planning Mode", "Scope Control"],
    ),
    AntigravityTopic(
        lesson_number=5,
        stage="2단계 · 사고와 계획 제어",
        title="/goal & 자동 검증 루프 — 테스트 통과까지 자율 완주시키기",
        focus="장기 목표를 끝까지 추적·수정하는 /goal 활용법과 ruff·mypy·pytest 실행 결과 기반 검증 습관",
        key_terms=["/goal", "ruff", "mypy", "pytest", "Self-Verification"],
    ),
    AntigravityTopic(
        lesson_number=6,
        stage="2단계 · 병렬 협업과 컨텍스트",
        title="/teamwork & 서브에이전트 — 탐색·브라우저·구현 분업하기",
        focus="research·browser 서브에이전트 위임으로 메인 컨텍스트를 보호하고 /teamwork로 병렬 작업 처리하기",
        key_terms=[
            "/teamwork",
            "research subagent",
            "browser subagent",
            "Context Isolation",
            "Parallel",
        ],
    ),
    AntigravityTopic(
        lesson_number=7,
        stage="3단계 · 자동화와 확장",
        title="/schedule & hooks.json — 주기 자동화와 라이프사이클 훅",
        focus="크론/타이머 자동화 설계와 PreToolUse·PostToolUse hooks.json으로 포매터·안전 게이트 자동 실행하기",
        key_terms=["/schedule", "hooks.json", "PreToolUse", "PostToolUse", "Cron"],
    ),
    AntigravityTopic(
        lesson_number=8,
        stage="3단계 · 자동화와 확장",
        title="MCP 서버 연동 & REA — 외부 서비스·런타임 분석 연결",
        focus="mcp_config.json(Stdio/Streamable HTTP)으로 Gmail·GitHub·DB 연결 및 rea-agents MCP 활용 주의사항",
        key_terms=["mcp_config.json", "Stdio", "Streamable HTTP", "REA", "Plugins"],
    ),
    AntigravityTopic(
        lesson_number=9,
        stage="3단계 · 자동화와 확장",
        title="Antigravity Browser & UI 검증 — 웹 화면 직접 테스트하기",
        focus="내장 browser 서브에이전트로 로컬 서버·웹 UI 클릭 검증, 로그인 대기, 스크린샷 기반 디버깅",
        key_terms=["browser subagent", "browser_sandbox", "UI Verification", "Chrome DevTools"],
    ),
    AntigravityTopic(
        lesson_number=10,
        stage="4단계 · CLI & SDK 엔지니어링",
        title="agy CLI & 원샷 자동화 — 터미널과 Git 훅 연결",
        focus="Antigravity CLI(agy) TUI 단축키, agy -p 비대화형 실행을 셸 스크립트·커밋 리뷰에 결합하기",
        key_terms=["agy", "agy -p", "CLI", "settings.json", "Git Hook"],
    ),
    AntigravityTopic(
        lesson_number=11,
        stage="4단계 · CLI & SDK 엔지니어링",
        title="Antigravity Python SDK — 코드 안에서 에이전트 오케스트레이션",
        focus="google-antigravity 패키지의 Agent, LocalAgentConfig, CapabilitiesConfig로 파이프라인 자동화하기",
        key_terms=[
            "google-antigravity",
            "Agent",
            "LocalAgentConfig",
            "CapabilitiesConfig",
            "Async",
        ],
    ),
    AntigravityTopic(
        lesson_number=12,
        stage="4단계 · 컨텍스트와 성능",
        title="컨텍스트 엔지니어링 — /compact · @ 멘션 · 선별 읽기",
        focus="긴 대화 요약(/compact), @ 파일·대화 멘션으로 정확한 문맥 주입, 대용량 파일 구간 읽기 원칙",
        key_terms=["/compact", "@ mention", "Context Window", "Line Range", "Token Budget"],
    ),
    AntigravityTopic(
        lesson_number=13,
        stage="5단계 · 보안과 팀 배포",
        title="보안 · 샌드박스 · Permission 정책 안전하게 설계하기",
        focus="Terminal Sandbox, always-proceed vs proceed-in-sandbox, Command/Browser Allowlist, .env 시크릿 분리",
        key_terms=["Terminal Sandbox", "Allowlist", ".env", "Tool Policy", "Secrets"],
    ),
    AntigravityTopic(
        lesson_number=14,
        stage="5단계 · 보안과 팀 배포",
        title="/learn & 커스텀 플러그인 — 실수 교정을 팀 자산으로 만들기",
        focus="/learn으로 해결 노하우를 영구화하고 plugin.json 번들로 스킬·규칙·MCP를 한 번에 패키징하기",
        key_terms=["/learn", "plugin.json", "Plugins", "Customizations", "Team Sharing"],
    ),
)

ADVANCED_TRACK_CYCLES: tuple[tuple[str, str, list[str]], ...] = (
    (
        "데이터·리포트 자동화 파이프라인 설계",
        "Gemini API + MCP + GitHub Actions를 결합해 매일 수집·요약·이메일 발송 파이프라인 구축하기",
        ["GitHub Actions", "Gemini API", "Structured Output", "Cron", "SMTP"],
    ),
    (
        "레거시 코드베이스 안전 리팩토링 워크플로우",
        "research 서브에이전트로 의존성 지도 파악 후 /plan·pytest 회귀 테스트로 무결점 리팩토링하기",
        ["/plan", "research", "pytest", "Diff Review", "Regression"],
    ),
    (
        "문서·논문 학습 허브 및 시각화 자동화",
        "PDF·웹 리서치 자료를 구조화 JSON과 인터랙티브 HTML/SVG 학습 노트로 자동 변환하기",
        ["SVG", "Pydantic", "JSON Schema", "Study Hub", "Artifact"],
    ),
    (
        "다중 에이전트(Swarm/Workflow) 실전 패턴",
        "독립 모듈 병렬 구현과 교차 검증 파이프라인으로 대규모 작업 시간 절반으로 줄이기",
        ["/teamwork", "run_workflow", "Parallel", "Verification", "Subagents"],
    ),
)


def get_antigravity_topic(lesson_number: int) -> AntigravityTopic:
    """강좌 번호에 해당하는 Antigravity 주제를 반환한다.

    Args:
        lesson_number: 조회할 강좌 번호(1 이상).

    Returns:
        AntigravityTopic 모델.
    """
    for item in ANTIGRAVITY_CURRICULUM:
        if item.lesson_number == lesson_number:
            return item

    idx = (lesson_number - len(ANTIGRAVITY_CURRICULUM) - 1) % len(ADVANCED_TRACK_CYCLES)
    cycle_num = (lesson_number - len(ANTIGRAVITY_CURRICULUM) - 1) // len(ADVANCED_TRACK_CYCLES) + 1
    title_base, focus, key_terms = ADVANCED_TRACK_CYCLES[idx]
    return AntigravityTopic(
        lesson_number=lesson_number,
        stage="6단계 · 심화 실전 응용",
        title=f"{title_base} (심화 {cycle_num})",
        focus=focus,
        key_terms=key_terms,
    )


def get_next_antigravity_topic(completed_numbers: set[int]) -> AntigravityTopic:
    """이미 완료된 강좌 번호를 제외한 다음 학습 주제를 반환한다.

    Args:
        completed_numbers: 카탈로그에 이미 존재하는 강좌 번호 집합.

    Returns:
        다음에 제작할 AntigravityTopic 객체.
    """
    for item in ANTIGRAVITY_CURRICULUM:
        if item.lesson_number not in completed_numbers:
            return item

    next_num = max(completed_numbers, default=1) + 1
    while next_num in completed_numbers:
        next_num += 1
    return get_antigravity_topic(next_num)
