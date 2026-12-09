"""Gemini API를 사용해 매일 심층 Antigravity 실전 영상 대본과 음성을 생성한다."""

from __future__ import annotations

import base64
import json
import logging
import os
import time
import wave
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Protocol, cast

import requests
from google import genai
from google.genai import types
from pydantic import ValidationError

from semi_study.antigravity_curriculum import (
    get_antigravity_topic,
    get_next_antigravity_topic,
)
from semi_study.antigravity_models import (
    AntigravityCatalog,
    AntigravityChapterMarker,
    AntigravityLessonDraft,
    AntigravityTopic,
    GeneratedAntigravityLesson,
    RealWorldUseCase,
    VideoSceneDraft,
)

LOGGER = logging.getLogger(__name__)
KST = timezone(timedelta(hours=9))
DEFAULT_TEXT_MODEL = "gemini-3-flash-preview"
TEXT_FALLBACK_MODELS: tuple[str, ...] = (
    "gemini-3-flash-preview",
    "gemini-3.1-flash-lite",
    "gemini-3.6-flash",
    "gemini-flash-lite-latest",
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite-preview",
    "gemini-3.7-flash",
    "gemini-3.5-flash",
)
TTS_MODELS: tuple[str, ...] = (
    "gemini-3.8-flash-tts",
    "gemini-3.8-flash-lite-tts",
    "gemini-3.1-flash-tts-preview",
    "gemini-2.5-flash-preview-tts",
    "gemini-2.5-pro-preview-tts",
)
INTERACTIONS_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/interactions"

SYSTEM_INSTRUCTION = """당신은 Google Antigravity(AGY)와 AI 에이전트 엔지니어링 실전 멘토입니다.
사용자가 "짧은 개론이 아니라, 실전 팁과 다른 사람들은 실제로 어떻게 활용하는지 자세히 알고 싶다"고 요청했습니다.
약 3분 30초~4분 30초 분량(8개 씬 × 각 25~35초)의 고밀도 한국어 심화 강좌 대본과 화면 구성을 작성하세요.

[8개 씬 구성 필수 규칙]
반드시 `scene_number` 1~8을 순서대로 작성하세요:
- 1씬: 왜 이것이 필요한가 (현업에서 겪는 구체적 불편함, 토큰/시간 낭비 원인과 해결 가치)
- 2씬: 핵심 구조와 동작 원리 (Antigravity 내부 동작, 파일 탐색 경로, 토큰/우선순위 등 구체적 수치 포함)
- 3씬: 다른 사람들은 어떻게 쓸까? ① — 개발자·엔지니어 실전 사례 (`real_world_cases[0]`과 연결: 구체적 상황, 세팅, 실제 프롬프트)
- 4씬: 다른 사람들은 어떻게 쓸까? ② — 자동화·리서치·데이터/비개발 실전 사례 (`real_world_cases[1]`과 연결: 실제 업무 활용법)
- 5씬: 실전 코드·설정 파일 완전 해부 (`code_title`과 `code_lines`에 6~9줄의 현실적인 코드/마크다운/JSON 예시 수록)
- 6씬: 프롬프트 Before vs After 비교 (`prompt_before`의 모호한 지시 vs `prompt_after`의 구조화 지시 비교 해설)
- 7씬: 고수들의 실전 팁 & 흔한 함정 (실무자가 자주 빠지는 실수 2~3가지와 바로 써먹는 고급 팁)
- 8씬: 오늘 당장 해보는 10분 실전 미션 (3단계 체크리스트 + 내일 강좌 예고)

[tts_script & subtitles 작성 필수 규칙]
1. 각 씬의 `tts_script`는 반드시 **한국어 330~460자(4~5문장, 낭독 약 26~35초)** 로 풍부하고 구체적인 예시와 함께 작성하세요. 추상적 요약이 아니라 "실제로 이렇게 입력하고, 이런 파일에 저장하며, 이런 결과가 나온다"까지 설명하세요.
2. `tts_script` 안의 영어 약어·파일명은 TTS가 자연스럽게 읽도록 한국어 발음으로 풀어 적으세요.
   예: GEMINI.md -> 제미나이 엠디, AGENTS.md -> 에이전츠 엠디, SKILL.md -> 스킬 엠디,
   MCP -> 엠시피, CLI -> 씨엘아이, agy -> 에이지와이, API -> 에이피아이,
   ruff -> 러프, mypy -> 마이파이, pytest -> 파이테스트, 24KB -> 이십사 킬로바이트, 20k -> 이만 토큰
3. 각 씬의 `subtitles` 배열에는 `tts_script` 흐름에 맞춘 **3~4개의 짧은 자막 문장(각 35~55자)** 을 넣으세요. `subtitles`와 화면 텍스트(`heading`, `key_points`, `code_lines`, `prompt_before/after`, `real_world_cases`)에는 정확한 영문 표기(`GEMINI.md`, `/plan`, `@file`, `uv run pytest` 등)를 유지하세요.
4. `code_lines`는 화면 표시용이므로 가급적 ASCII/영문 설정·코드 6~9줄(주석 포함 시 짧게)로 작성하세요.
5. 없는 기능이나 허위 API를 지어내지 말고 Antigravity의 실제 기능과 검증된 사례만 설명하세요.
"""


class AntigravityGenerationError(RuntimeError):
    """Antigravity 일일 영상 강좌 생성 중 발생하는 오류."""


class _InteractionResponse(Protocol):
    """Gemini Interactions 응답 최소 인터페이스."""

    @property
    def output_text(self) -> str | None:
        """생성된 텍스트."""


class _InteractionsAPI(Protocol):
    """의존성 주입용 Interactions API 프로토콜."""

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


def _today_kst_date() -> str:
    return datetime.now(KST).strftime("%Y-%m-%d")


def _now_kst_iso() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


def load_antigravity_catalog(catalog_path: Path) -> AntigravityCatalog:
    """`antigravity-lessons.json` 카탈로그를 읽어 반환한다."""
    if not catalog_path.exists():
        return AntigravityCatalog(updated_at=_now_kst_iso(), lessons=[])

    try:
        raw_text = catalog_path.read_text(encoding="utf-8")
        return AntigravityCatalog.model_validate_json(raw_text)
    except (OSError, ValidationError) as exc:
        raise AntigravityGenerationError(
            f"Antigravity 카탈로그 읽기 실패 ({catalog_path}): {exc}"
        ) from exc


def save_antigravity_catalog(catalog: AntigravityCatalog, catalog_path: Path) -> None:
    """카탈로그를 UTF-8 JSON으로 원자적으로 저장한다."""
    catalog_path.parent.mkdir(parents=True, exist_ok=True)
    catalog.updated_at = _now_kst_iso()
    sorted_lessons = sorted(catalog.lessons, key=lambda item: item.lesson_number)
    payload = AntigravityCatalog(updated_at=catalog.updated_at, lessons=sorted_lessons)
    tmp_path = catalog_path.with_suffix(".tmp")
    tmp_path.write_text(payload.model_dump_json(indent=2), encoding="utf-8")
    tmp_path.replace(catalog_path)


def build_seed_lesson_one() -> GeneratedAntigravityLesson:
    """기존에 제작 완료된 1강(4분 22초 1080p 마스터 영상) 카탈로그 엔트리를 반환한다."""
    return GeneratedAntigravityLesson(
        lesson_number=1,
        stage="1단계 · 기초 패러다임",
        title="Antigravity 실전 마스터 — AI를 '도구'에서 '팀'으로 쓰는 법",
        summary=(
            "단순 질문·복붙을 넘어 GEMINI.md 규칙, .agents/skills 자산, "
            "슬래시 커맨드(/plan·/goal·/schedule·/teamwork·/learn), 서브에이전트 검증, "
            "MCP 연결까지 한 번에 익히는 4분 22초 총론 마스터 영상입니다."
        ),
        published_date="2026-12-06",
        duration_sec=261.84,
        video_path="assets/antigravity-master.mp4",
        vtt_path="assets/antigravity-master.vtt",
        poster_path="assets/antigravity-poster.jpg",
        guide_md_path="assets/antigravity-master-guide.md",
        code_title="GEMINI.md 10줄 스타터 템플릿",
        code_snippet=(
            "# Project Rules (GEMINI.md)\n"
            "- Language: Python 3.12+ / uv (`uv run` 사용)\n"
            "- 모든 함수에 Type Hint 명시, Docstring은 한국어 작성\n"
            "- 사용자 승인 없이 새 외부 패키지 설치 금지\n"
            "- .env / API 키 / 비밀번호 코드 하드코딩 금지\n\n"
            "## 작업 완료 전 필수 검증\n"
            "1. `uv run ruff check .`\n"
            "2. `uv run mypy .`\n"
            "3. `uv run pytest`"
        ),
        pro_tip="규칙(GEMINI.md)은 불변 원칙만 간결히 적고, 반복 절차는 .agents/skills/로 분리하세요.",
        pitfall="모든 지시를 채팅창에 매번 복붙하거나, 검증 명령 실행 없이 '완료' 보고만 믿지 마세요.",
        prompt_before="이 코드 좀 고쳐주고 테스트도 만들어줘",
        prompt_after="/plan 먼저 세워줘. 수정 전 기존 테스트 구조 확인하고, 완료 후 uv run ruff check . 와 uv run pytest 통과 결과까지 보여줘.",
        real_world_cases=[
            RealWorldUseCase(
                persona="풀스택 · 자동화 개발자",
                scenario="프로젝트 루트에 GEMINI.md로 스택·검증 명령을 고정해 두고, 큰 기능은 /plan으로 먼저 합의한 뒤 research 서브에이전트로 코드를 탐색하게 합니다.",
                example_prompt="/plan 결제 모듈에 환불 예외 처리를 추가할 계획부터 세워줘.",
            ),
            RealWorldUseCase(
                persona="엔지니어 · 개인 학습 허브 운영자",
                scenario="반복 학습 노트 생성과 이메일 알림, 이력서 첨삭 같은 루틴을 .agents/skills/로 패키징하고 GitHub Actions·스케줄과 연결해 매일 자동화합니다.",
                example_prompt="오늘 새로 배운 주제를 정리해서 study-site에 반영하고 검증해줘.",
            ),
        ],
        checklist=[
            "프로젝트 루트에 10줄짜리 GEMINI.md 규칙 만들기",
            "주 2회 이상 쓰는 프롬프트 1개를 .agents/skills/로 저장하기",
            "큰 작업은 /plan으로 합의한 뒤 테스트 통과까지 확인받기",
        ],
        chapters=[
            AntigravityChapterMarker(scene="01", title="패러다임 전환 — 질문 AI에서 실행 팀으로", start=0.5),
            AntigravityChapterMarker(scene="02", title="3가지 모드 (Tab · Ctrl+I · Agent)", start=31.55),
            AntigravityChapterMarker(scene="03", title="매번 반복 지시 끝내는 GEMINI.md 규칙", start=65.04),
            AntigravityChapterMarker(scene="04", title="반복 업무 자산화 (.agents/skills)", start=97.64),
            AntigravityChapterMarker(scene="05", title="슬래시 커맨드 5총사 실전 활용", start=126.67),
            AntigravityChapterMarker(scene="06", title="서브에이전트 위임 & 실행 검증 습관", start=159.67),
            AntigravityChapterMarker(scene="07", title="MCP · Plugins 연동과 안전 수칙", start=193.56),
            AntigravityChapterMarker(scene="08", title="오늘 당장 시작하는 3단계 체크리스트", start=228.21),
        ],
    )


def generate_sample_antigravity_draft(topic: AntigravityTopic) -> AntigravityLessonDraft:
    """API 호출 없이 파이프라인 검증용 8씬 샘플 Antigravity 강좌 초안을 생성한다."""
    terms = ", ".join(topic.key_terms)
    code_lines = [
        f"# {topic.key_terms[0]} Config",
        "python_version = '3.12+'",
        "package_manager = 'uv'",
        "# Verify before finishing:",
        "uv run ruff check .",
        "uv run mypy .",
        "uv run pytest",
    ]
    cases = [
        RealWorldUseCase(
            persona="백엔드 · 자동화 엔지니어",
            scenario=f"대규모 레포지토리에서 {topic.key_terms[0]} 설정을 먼저 고정해 코드 스타일 충돌과 재작업 시간을 70% 이상 줄입니다.",
            example_prompt=f"{topic.key_terms[0]} 기준으로 모듈을 분리하고 pytest 통과까지 확인해줘.",
        ),
        RealWorldUseCase(
            persona="데이터 · 리서치 실무자",
            scenario=f"반복 리포트와 자동 점검 루틴에 {topic.title} 패턴을 결합해 매일 아침 일정한 포맷의 결과물을 받아봅니다.",
            example_prompt=f"어제 변경사항을 요약하고 {topic.key_terms[-1]} 기준으로 검증 로그를 남겨줘.",
        ),
    ]
    prompt_before = f"{topic.title} 관련해서 알아서 잘 고쳐줘."
    prompt_after = (
        f"{topic.key_terms[0]} 규칙을 먼저 확인하고, 수정 전 계획부터 보여줘. "
        "작업 완료 후에는 ruff·mypy·pytest 실행 결과까지 반드시 첨부해."
    )

    return AntigravityLessonDraft(
        summary=f"{topic.title} — {topic.focus} ({terms})",
        pro_tip=f"{topic.key_terms[0]} 규칙은 짧고 강제력 있게 유지하고, 긴 절차는 별도 파일로 분리하세요.",
        pitfall="검증 명령을 빠뜨리거나, 한 파일에 모든 튜토리얼을 다 적어 20,000토큰 예산을 낭비하는 실수.",
        prompt_before=prompt_before,
        prompt_after=prompt_after,
        real_world_cases=cases,
        checklist=[
            f"내 작업 폴더에서 {topic.key_terms[0]} 설정 상태 점검하기",
            "Before/After 비교처럼 검증 조건이 포함된 프롬프트 1회 실행하기",
            "실행 후 테스트·린트 통과 로그까지 확인하고 마무리하기",
        ],
        code_title=f"{topic.lesson_number:02d}강 실전 예시",
        code_snippet="\n".join(code_lines),
        scenes=[
            VideoSceneDraft(
                scene_number=1,
                badge="01 · WHY IT MATTERS",
                heading=f"왜 {topic.key_terms[0]}부터 잡아야 할까?",
                key_points=[
                    "매번 같은 설명을 반복하면 토큰·시간 낭비와 품질 흔들림 발생",
                    topic.focus,
                ],
                tts_script=(
                    f"안녕하세요, 앤티그래비티 실전 시리즈 {topic.lesson_number}강입니다. "
                    "많은 분들이 에이아이를 쓸 때 매번 같은 조건을 채팅창에 반복 입력하다가 대화가 길어지면 규칙을 놓치는 문제를 겪습니다. "
                    f"오늘은 {topic.focus} 방법을 다른 실무자 사례와 함께 자세히 짚어드리겠습니다."
                ),
                subtitles=[
                    f"Antigravity {topic.lesson_number:02d}강: {topic.title}",
                    "채팅창 반복 지시와 맥락 유실을 막는 핵심 패턴을 알아봅니다.",
                    f"핵심 초점: {topic.focus}",
                ],
            ),
            VideoSceneDraft(
                scene_number=2,
                badge="02 · ARCHITECTURE",
                heading="내부 동작 원리와 핵심 구조",
                key_points=[
                    f"계층 탐색 및 컨텍스트 예산 관리 ({', '.join(topic.key_terms[:3])})",
                    "항상 켜 둘 제약과 필요 시 불러올 절차를 분리해야 정확도 유지",
                    "실행 후 자동 검증까지 하나의 루프로 연결",
                ],
                tts_script=(
                    "앤티그래비티는 현재 작업 폴더에서 프로젝트 루트까지 올라가며 설정과 규칙을 자동으로 합쳐 읽습니다. "
                    "다만 컨텍스트 예산이 정해져 있기 때문에, 무작정 길게 적는 것보다 핵심 원칙만 간결하게 배치하는 것이 훨씬 중요합니다."
                ),
                subtitles=[
                    "작업 폴더 → Git 루트까지 계층 탐색 및 자동 병합",
                    "컨텍스트 예산 보호를 위해 불변 원칙만 간결히 유지",
                    "규칙·스킬·검증을 역할별로 분리하면 정확도가 급상승합니다.",
                ],
            ),
            VideoSceneDraft(
                scene_number=3,
                badge="03 · CASE STUDY 1",
                heading=f"다른 사람들은 어떻게 쓸까? ① {cases[0].persona}",
                key_points=[
                    cases[0].scenario,
                    f"실제 프롬프트: \"{cases[0].example_prompt}\"",
                ],
                tts_script=(
                    "실제 현업 개발자들은 이 기능을 어떻게 활용할까요? "
                    "백엔드나 자동화 엔지니어들은 새 기능을 짜기 전에 프로젝트 핵심 제약과 테스트 명령을 먼저 고정해 두고, "
                    "수정할 때마다 에이전트가 스스로 테스트를 통과한 결과만 보고하도록 세팅해 재작업 시간을 크게 줄입니다."
                ),
                subtitles=[
                    f"실전 사례 ① {cases[0].persona}",
                    cases[0].scenario,
                    f"실제 프롬프트: {cases[0].example_prompt}",
                ],
            ),
            VideoSceneDraft(
                scene_number=4,
                badge="04 · CASE STUDY 2",
                heading=f"다른 사람들은 어떻게 쓸까? ② {cases[1].persona}",
                key_points=[
                    cases[1].scenario,
                    f"실제 프롬프트: \"{cases[1].example_prompt}\"",
                ],
                tts_script=(
                    "코드가 중심이 아닌 리서치나 자동화 업무에서도 활용도가 매우 높습니다. "
                    "예를 들어 매일 반복되는 데이터 수집이나 학습 요약 파이프라인에 고정된 출력 형식과 체크리스트를 걸어두면, "
                    "사람이 일일이 검수하지 않아도 일정한 품질의 결과물이 자동으로 쌓입니다."
                ),
                subtitles=[
                    f"실전 사례 ② {cases[1].persona}",
                    cases[1].scenario,
                    f"실제 프롬프트: {cases[1].example_prompt}",
                ],
            ),
            VideoSceneDraft(
                scene_number=5,
                badge="05 · CODE ANATOMY",
                heading="실전 설정 · 코드 라인별 해부",
                key_points=[
                    "기술 스택·버전 고정으로 불필요한 도구 선택 차단",
                    "마지막에 검증 명령을 못 박아 자율 수정 루프 유도",
                ],
                code_title=f"{topic.lesson_number:02d}강 실전 예시",
                code_lines=code_lines,
                tts_script=(
                    "화면에 보이는 설정 예시를 한 줄씩 살펴보겠습니다. "
                    "상단에는 언어 버전과 패키지 매니저를 명시해 엉뚱한 명령을 막고, "
                    "하단에는 러프와 마이파이, 파이테스트 같은 검증 명령을 배치해 작업이 끝날 때마다 자동으로 점검하게 만듭니다."
                ),
                subtitles=[
                    "상단: 언어 버전·패키지 매니저 고정으로 오류 예방",
                    "하단: ruff · mypy · pytest 검증 루프 강제",
                    "복사해 두면 모든 대화에서 동일하게 동작합니다.",
                ],
            ),
            VideoSceneDraft(
                scene_number=6,
                badge="06 · PROMPT BEFORE / AFTER",
                heading="고수의 프롬프트 Before vs After",
                key_points=[
                    f"BEFORE: {prompt_before}",
                    f"AFTER: {prompt_after}",
                ],
                tts_script=(
                    "같은 기능이라도 프롬프트를 어떻게 던지느냐에 따라 결과가 완전히 달라집니다. "
                    "단순히 알아서 고쳐달라고 하면 에이전트가 범위를 과도하게 바꿀 수 있지만, "
                    "계획 먼저 확인하고 검증 명령 통과까지 요구하면 훨씬 안전하고 정확한 결과를 얻습니다."
                ),
                subtitles=[
                    "BEFORE: '알아서 잘 고쳐줘' → 범위·품질 예측 불가",
                    "AFTER: 규칙 확인 + 계획 합의 + 검증 통과까지 명시",
                    "검증 조건 한 줄이 실무 완성도를 결정합니다.",
                ],
            ),
            VideoSceneDraft(
                scene_number=7,
                badge="07 · PRO TIPS & PITFALLS",
                heading="실전 고수들의 팁 vs 흔한 실수",
                key_points=[
                    f"PRO TIP: {topic.key_terms[0]}는 핵심만 짧게, 상세 문서는 분리 참조",
                    "흔한 실수: 인터넷 모음집 스킬·규칙을 한꺼번에 전부 복사해 넣기",
                    "대용량 규칙은 필요한 시점에만 읽히도록 구조화하는 것이 핵심",
                ],
                tts_script=(
                    "가장 흔히 하는 실수는 인터넷에 떠도는 거대한 규칙이나 스킬 모음집을 한 번에 전부 붙여넣는 것입니다. "
                    "도구와 규칙이 너무 많아지면 에이전트가 오히려 중요한 지시를 놓치게 됩니다. "
                    "지금 프로젝트에 꼭 필요한 것만 남기고, 상세 문서는 별도 경로로 분리하세요."
                ),
                subtitles=[
                    "주의: 거대한 규칙·스킬 모음집 통째 복사는 금물!",
                    "토큰 예산이 포화되면 정작 중요한 제약을 놓칩니다.",
                    "현재 프로젝트에 꼭 필요한 규칙과 검증만 남기세요.",
                ],
            ),
            VideoSceneDraft(
                scene_number=8,
                badge="08 · 10-MIN MISSION",
                heading="오늘 바로 해보는 10분 실천 미션",
                key_points=[
                    "1. 내 프로젝트 설정/규칙 점검하기",
                    "2. Before/After 스타일 프롬프트 1회 써보기",
                    "3. 검증 로그까지 확인한 뒤 다음 단계로 넘어가기",
                ],
                tts_script=(
                    "오늘 영상에서 배운 내용을 지금 작업 중인 폴더에 10분만 투자해 바로 적용해 보세요. "
                    "직접 설정 파일을 만들고 프롬프트를 한 번만 실행해 보면, 다음 작업부터 체감 속도가 확 달라질 것입니다. "
                    "내일 3강에서는 더욱 실전적인 워크플로우로 찾아오겠습니다."
                ),
                subtitles=[
                    "오늘의 10분 미션 3단계로 바로 체감해 보세요!",
                    "작은 폴더에 1회 적용해 보면 다음 작업부터 속도가 달라집니다.",
                    "내일 다음 강좌에서 실전 활용법을 이어가겠습니다.",
                ],
            ),
        ],
    )


def _create_genai_client() -> genai.Client:
    """실패 시 SDK 내부 재시도를 끄고(1회 시도) 60초 타임아웃으로 빠르게 다음 모델에 폴백한다."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise AntigravityGenerationError(
            "GEMINI_API_KEY 환경 변수가 설정되지 않았습니다."
        )
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            api_version="v1beta",
            timeout=60_000,
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    )


def _is_non_retryable_model_error(exc: Exception) -> bool:
    """모델 미지원·스키마 제약 초과·무료 한도 0처럼 재시도해도 풀리지 않는 오류인지 판별한다."""
    msg = str(exc).lower()
    return (
        "limit: 0" in msg
        or "not_found" in msg
        or "no longer available" in msg
        or "too many states for serving" in msg
        or "invalid_request" in msg
    )


def _is_transient_llm_error(exc: Exception) -> bool:
    """일시적 503 과부하·타임아웃·429 RPM 등 쿨다운 후 재시도로 회복 가능한 오류인지 판별한다."""
    if _is_non_retryable_model_error(exc):
        return False
    msg = str(exc).lower()
    transient_markers = (
        "503",
        "service_unavailable",
        "unavailable",
        "high demand",
        "timed out",
        "timeout",
        "429",
        "too_many_requests",
        "connection",
        "transient",
    )
    return any(marker in msg for marker in transient_markers)


def _strip_json_code_fence(raw_text: str) -> str:
    """마크다운 코드 펜스(```json ... ```)로 감싸진 응답에서 순수 JSON 본문만 추출한다."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if len(lines) >= 2 and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    return cleaned


def generate_lesson_draft_with_gemini(
    topic: AntigravityTopic,
    *,
    model: str | None = None,
    client: _GenAIClientProtocol | None = None,
    max_rounds: int = 2,
    retry_cooldown_sec: float = 20.0,
) -> AntigravityLessonDraft:
    """Gemini Interactions API를 사용해 심화 8씬 Antigravity 영상 대본 초안을 생성한다."""
    active_client: _GenAIClientProtocol = (
        client if client is not None else cast(_GenAIClientProtocol, _create_genai_client())
    )
    preferred = (model or os.environ.get("GEMINI_MODEL", "") or DEFAULT_TEXT_MODEL).strip()
    candidates: list[str] = []
    for name in (preferred, *TEXT_FALLBACK_MODELS):
        if name and name not in candidates:
            candidates.append(name)

    prompt = (
        f"다음 Antigravity 실전 강좌 {topic.lesson_number:02d}강 심화 대본과 화면 구성을 JSON으로 생성하세요.\n"
        f"- 단계: {topic.stage}\n"
        f"- 제목: {topic.title}\n"
        f"- 핵심 초점: {topic.focus}\n"
        f"- 반드시 다룰 키워드: {', '.join(topic.key_terms)}\n"
        "주의사항:\n"
        "1) 반드시 8개 씬(1~8)을 작성하고, 각 씬의 tts_script는 330~460자의 풍부한 설명(예시·이유·실제 사용법 포함)으로 작성해 영상 길이가 약 3.5~4.5분이 되도록 하세요.\n"
        "2) real_world_cases(2개)에는 서로 다른 직군/목적의 실제 사용자 활용 사례와 프롬프트 예시를 구체적으로 넣으세요.\n"
        "3) prompt_before / prompt_after에는 초보자와 고수의 프롬프트 차이를 명확히 보여주세요.\n"
        "4) 각 씬의 subtitles에는 tts_script 순서에 맞춘 짧은 자막 3~4줄을 넣으세요."
    )
    response_format: dict[str, object] = {
        "type": "text",
        "mime_type": "application/json",
        "schema": AntigravityLessonDraft.model_json_schema(),
    }

    last_error: Exception | None = None
    active_candidates = list(candidates)
    total_rounds = max(1, max_rounds)

    for round_idx in range(total_rounds):
        next_candidates: list[str] = []
        round_had_transient = False

        for idx, model_name in enumerate(active_candidates):
            try:
                response = active_client.interactions.create(
                    model=model_name,
                    input=prompt,
                    system_instruction=SYSTEM_INSTRUCTION,
                    response_format=response_format,
                )
                raw_text = _strip_json_code_fence(response.output_text or "")
                if not raw_text:
                    raise AntigravityGenerationError(f"모델({model_name})이 빈 응답을 반환했습니다.")
                return AntigravityLessonDraft.model_validate_json(raw_text)
            except Exception as exc:
                last_error = exc
                LOGGER.warning(
                    "Antigravity 강좌 대본 생성 실패 (round=%d/%d, model=%s, %d/%d): %s",
                    round_idx + 1,
                    total_rounds,
                    model_name,
                    idx + 1,
                    len(active_candidates),
                    exc,
                )
                if not _is_non_retryable_model_error(exc):
                    next_candidates.append(model_name)
                if _is_transient_llm_error(exc):
                    round_had_transient = True
                if idx + 1 < len(active_candidates):
                    time.sleep(1.5 if retry_cooldown_sec > 0 else 0.0)

        if (
            round_idx + 1 >= total_rounds
            or not round_had_transient
            or not next_candidates
        ):
            break

        LOGGER.info(
            "전 모델 일시 장애(503/타임아웃)로 %.1f초 대기 후 %d차 재시도를 진행합니다.",
            retry_cooldown_sec,
            round_idx + 2,
        )
        if retry_cooldown_sec > 0:
            time.sleep(retry_cooldown_sec)
        active_candidates = next_candidates

    raise AntigravityGenerationError(f"모든 Gemini 모델 대본 생성 실패: {last_error}")


def _write_silence_wav(out_wav: Path, duration_sec: float = 4.0) -> None:
    """오프라인 테스트용 무음 WAV 파일을 생성한다."""
    sample_rate = 24000
    n_frames = int(sample_rate * duration_sec)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * n_frames)


def _build_tts_payload(model_name: str, script: str) -> str:
    """TTS 모델 세대(3.8 vs 3.1/2.5)에 맞는 Interactions API 요청 본문을 직렬화한다."""
    if model_name.startswith("gemini-3.8"):
        return json.dumps(
            {
                "model": model_name,
                "input": [
                    {
                        "type": "user_input",
                        "content": [
                            {
                                "type": "text",
                                "text": script,
                                "annotations": [
                                    {
                                        "type": "speech_metadata",
                                        "style": "clear, warm, engaging Korean tech mentor, natural steady pacing",
                                    }
                                ],
                            }
                        ],
                    }
                ],
                "response_format": {"type": "audio"},
                "generation_config": {"speech_config": [{"voice": "Kore"}]},
            }
        )
    return json.dumps(
        {
            "model": model_name,
            "input": (
                "Say in a clear, warm, engaging Korean tech mentor voice "
                f"at a natural steady pace: {script}"
            ),
            "response_format": {"type": "audio"},
            "generation_config": {"speech_config": [{"voice": "Kore"}]},
        }
    )


def _save_wav_bytes(out_wav: Path, audio_bytes: bytes) -> None:
    """수신된 오디오가 WAV(RIFF)면 그대로 저장하고, 생 PCM L16이면 24kHz WAV 헤더로 감싼다."""
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    if audio_bytes.startswith(b"RIFF"):
        out_wav.write_bytes(audio_bytes)
        return
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(24000)
        wf.writeframes(audio_bytes)


def _should_rotate_tts_model(status_code: int, err_text: str) -> bool:
    """일일 할당량 소진이나 미지원 모델처럼 재시도해도 회복되지 않는 오류인지 판별한다."""
    err_lower = err_text.lower()
    return (
        status_code in (400, 404)
        or "per day" in err_lower
        or "perday" in err_lower
        or "limit: 0" in err_lower
    )


def synthesize_scene_tts(
    scenes: list[VideoSceneDraft],
    audio_dir: Path,
    *,
    dry_run: bool = False,
) -> list[Path]:
    """각 씬의 `tts_script`를 Gemini TTS(3.8 우선, 쿼터 소진 시 3.1/2.5 폴백)로 WAV 생성한다."""
    audio_dir.mkdir(parents=True, exist_ok=True)
    wav_paths: list[Path] = []

    if dry_run:
        for scene in scenes:
            out_wav = audio_dir / f"scene_{scene.scene_number:02d}.wav"
            _write_silence_wav(out_wav, duration_sec=3.5)
            wav_paths.append(out_wav)
        return wav_paths

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise AntigravityGenerationError("TTS 생성을 위한 GEMINI_API_KEY가 없습니다.")

    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
    model_idx = 0

    for idx, scene in enumerate(scenes):
        out_wav = audio_dir / f"scene_{scene.scene_number:02d}.wav"
        if out_wav.exists() and out_wav.stat().st_size > 1000:
            wav_paths.append(out_wav)
            continue

        generated = False
        while model_idx < len(TTS_MODELS) and not generated:
            model_name = TTS_MODELS[model_idx]
            payload_json = _build_tts_payload(model_name, scene.tts_script)

            for attempt in range(1, 4):
                try:
                    resp = requests.post(
                        INTERACTIONS_ENDPOINT,
                        headers=headers,
                        data=payload_json,
                        timeout=60,
                    )
                except requests.RequestException as exc:
                    LOGGER.warning(
                        "TTS 네트워크 오류 (scene=%d, model=%s, attempt=%d): %s",
                        scene.scene_number,
                        model_name,
                        attempt,
                        exc,
                    )
                    time.sleep(3 * attempt)
                    continue

                if resp.status_code == 200:
                    data = resp.json()
                    audio_b64: str | None = None
                    for step in data.get("steps", []):
                        if isinstance(step, dict) and step.get("type") == "model_output":
                            for part in step.get("content", []):
                                if (
                                    isinstance(part, dict)
                                    and part.get("type") == "audio"
                                    and part.get("data")
                                ):
                                    audio_b64 = str(part["data"])
                    if not audio_b64:
                        raise AntigravityGenerationError(
                            f"TTS 응답에 오디오가 비어 있습니다 (scene={scene.scene_number})."
                        )
                    _save_wav_bytes(out_wav, base64.b64decode(audio_b64))
                    LOGGER.info(
                        "TTS 생성 완료: scene=%02d model=%s",
                        scene.scene_number,
                        model_name,
                    )
                    wav_paths.append(out_wav)
                    generated = True
                    break

                err_preview = resp.text[:300]
                LOGGER.warning(
                    "TTS HTTP %d (scene=%d, model=%s, attempt=%d): %s",
                    resp.status_code,
                    scene.scene_number,
                    model_name,
                    attempt,
                    err_preview,
                )
                if _should_rotate_tts_model(resp.status_code, err_preview):
                    break
                time.sleep(min(25, 8 * attempt))

            if not generated:
                model_idx += 1

        if not generated:
            raise AntigravityGenerationError(
                f"모든 TTS 모델({', '.join(TTS_MODELS)}) 호출에 실패했습니다 (scene={scene.scene_number})."
            )

        if idx < len(scenes) - 1:
            time.sleep(2.5)

    return wav_paths


def select_target_topic(
    catalog: AntigravityCatalog,
    *,
    lesson_number: int | None,
) -> AntigravityTopic:
    """카탈로그 현황을 기반으로 생성할 주제를 결정한다."""
    if lesson_number is not None:
        return get_antigravity_topic(lesson_number)
    completed = {item.lesson_number for item in catalog.lessons}
    completed.add(1)
    return get_next_antigravity_topic(completed)


def build_lesson_record(
    topic: AntigravityTopic,
    draft: AntigravityLessonDraft,
    *,
    duration_sec: float,
    video_rel_path: str,
    vtt_rel_path: str,
    poster_rel_path: str,
    chapters: list[AntigravityChapterMarker],
    published_date: str | None = None,
) -> GeneratedAntigravityLesson:
    """대본과 렌더링 메타데이터를 결합해 카탈로그용 강좌 레코드를 만든다."""
    return GeneratedAntigravityLesson(
        lesson_number=topic.lesson_number,
        stage=topic.stage,
        title=topic.title,
        summary=draft.summary,
        published_date=published_date or _today_kst_date(),
        duration_sec=round(duration_sec, 2),
        video_path=video_rel_path,
        vtt_path=vtt_rel_path,
        poster_path=poster_rel_path,
        code_title=draft.code_title,
        code_snippet=draft.code_snippet,
        pro_tip=draft.pro_tip,
        pitfall=draft.pitfall,
        prompt_before=draft.prompt_before,
        prompt_after=draft.prompt_after,
        real_world_cases=draft.real_world_cases,
        checklist=draft.checklist,
        chapters=chapters,
    )


def ensure_seed_catalog(catalog: AntigravityCatalog) -> AntigravityCatalog:
    """카탈로그에 1강 총론이 없으면 기본 1강을 시드한다."""
    if any(item.lesson_number == 1 for item in catalog.lessons):
        return catalog
    seed = build_seed_lesson_one()
    return AntigravityCatalog(
        updated_at=catalog.updated_at or _now_kst_iso(),
        lessons=[seed, *catalog.lessons],
    )


def has_today_lesson(catalog: AntigravityCatalog) -> bool:
    """오늘(KST) 날짜에 새로 생성된 2강 이후 강좌가 이미 있는지 확인한다."""
    today = _today_kst_date()
    return any(
        item.lesson_number >= 2 and item.published_date == today for item in catalog.lessons
    )


def dump_draft_json(draft: AntigravityLessonDraft) -> str:
    """디버그/로그용 JSON 직렬화 문자열을 반환한다."""
    return json.dumps(draft.model_dump(), ensure_ascii=False, indent=2)
