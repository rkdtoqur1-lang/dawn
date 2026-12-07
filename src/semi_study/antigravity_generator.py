"""Gemini API를 사용해 매일 새로운 Antigravity 실전 영상 대본과 음성을 생성한다."""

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
    VideoSceneDraft,
)

LOGGER = logging.getLogger(__name__)
KST = timezone(timedelta(hours=9))
DEFAULT_TEXT_MODEL = "gemini-3.8-flash"
TEXT_FALLBACK_MODELS: tuple[str, ...] = (
    "gemini-3.8-flash",
    "gemini-4-hydrogen",
    "gemini-4-argon",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
)
TTS_MODELS: tuple[str, ...] = ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts")
INTERACTIONS_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/interactions"

SYSTEM_INSTRUCTION = """당신은 Google Antigravity(AGY)와 AI 에이전트 엔지니어링 실전 멘토입니다.
매일 약 75~90초 분량의 한국어 교육 영상 대본과 화면 구성을 작성해야 합니다.

[작성 필수 규칙]
1. 반드시 5개의 씬(scene_number 1~5)을 순서대로 작성하세요:
   - 1씬: 왜 필요한가 (현업 문제점 & 오늘 주제의 핵심 가치)
   - 2씬: 핵심 원리·구조 (반드시 알아야 할 동작 방식 2~3가지)
   - 3씬: 실전 코드·설정 예시 (code_title과 code_lines에 바로 복사해 쓸 예시 작성)
   - 4씬: 고수의 실전 팁 vs 흔한 실수 (비교 2~3개 포인트)
   - 5씬: 오늘의 5분 실천 미션 (당장 따라 할 체크리스트)
2. tts_script 규칙:
   - 각 씬당 2~3문장(한국어 130~190자, 낭독 약 14~18초)으로 자연스럽고 또렷하게 작성하세요.
   - TTS가 어색하게 읽지 않도록 영어 약어나 파일명은 한글 발음으로 풀어 적으세요.
     예: GEMINI.md -> 제미나이 엠디, SKILL.md -> 스킬 엠디, MCP -> 엠시피,
     CLI -> 씨엘아이, agy -> 에이지와이, API -> 에이피아이, ruff -> 러프, mypy -> 마이파이, pytest -> 파이테스트
3. subtitle_text와 화면 텍스트(heading, key_points, code_snippet)에는 정확한 실제 영문 파일명과 커맨드(`/plan`, `GEMINI.md` 등)를 그대로 적으세요.
4. code_lines(3씬 화면 표시용)는 가급적 영문/ASCII 코드 4~7줄로 간결하게 작성해 화면에 깨짐 없이 표시되게 하세요.
5. 없는 기능이나 허위 API를 지어내지 말고 Antigravity의 실제 기능과 원칙만 설명하세요.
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
    """`antigravity-lessons.json` 카탈로그를 읽어 반환한다.

    Args:
        catalog_path: 카탈로그 JSON 파일 경로.

    Returns:
        파싱된 AntigravityCatalog 모델.

    Raises:
        AntigravityGenerationError: JSON 파싱 또는 스키마 검증 실패 시 발생.
    """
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
    """카탈로그를 UTF-8 JSON으로 원자적으로 저장한다.

    Args:
        catalog: 저장할 AntigravityCatalog 모델.
        catalog_path: 저장 대상 파일 경로.
    """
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
        checklist=[
            "프로젝트 루트에 10줄짜리 GEMINI.md 규칙 만들기",
            "주 2회 이상 쓰는 프롬프트 1개를 .agents/skills/로 저장하기",
            "큰 작업은 /plan으로 합의한 뒤 테스트 통과까지 확인받기",
        ],
        chapters=[
            AntigravityChapterMarker(
                scene="01", title="패러다임 전환 — 질문 AI에서 실행 팀으로", start=0.5
            ),
            AntigravityChapterMarker(
                scene="02", title="3가지 모드 (Tab · Ctrl+I · Agent)", start=31.55
            ),
            AntigravityChapterMarker(
                scene="03", title="매번 반복 지시 끝내는 GEMINI.md 규칙", start=65.04
            ),
            AntigravityChapterMarker(
                scene="04", title="반복 업무 자산화 (.agents/skills)", start=97.64
            ),
            AntigravityChapterMarker(
                scene="05", title="슬래시 커맨드 5총사 실전 활용", start=126.67
            ),
            AntigravityChapterMarker(
                scene="06", title="서브에이전트 위임 & 실행 검증 습관", start=159.67
            ),
            AntigravityChapterMarker(
                scene="07", title="MCP · Plugins 연동과 안전 수칙", start=193.56
            ),
            AntigravityChapterMarker(
                scene="08", title="오늘 당장 시작하는 3단계 체크리스트", start=228.21
            ),
        ],
    )


def generate_sample_antigravity_draft(topic: AntigravityTopic) -> AntigravityLessonDraft:
    """API 호출 없이 파이프라인 검증용 샘플 Antigravity 강좌 초안을 생성한다.

    Args:
        topic: 대상 강좌 주제.

    Returns:
        검증용 AntigravityLessonDraft 객체.
    """
    terms = ", ".join(topic.key_terms)
    code_lines = [
        f"# {topic.title}",
        f"# 핵심 키워드: {', '.join(topic.key_terms[:3])}",
        "uv run ruff check .",
        "uv run mypy .",
        "uv run pytest",
    ]
    return AntigravityLessonDraft(
        summary=f"{topic.title} — {topic.focus} ({terms})",
        pro_tip=f"{topic.key_terms[0]} 설정을 프로젝트 루트에 고정하고 실행 결과로 검증하세요.",
        pitfall="설계 합의나 검증 기준 없이 한 번에 거대한 프롬프트를 던지면 수정 범위가 흔들립니다.",
        checklist=[
            f"오늘 작업 폴더에서 {topic.key_terms[0]} 설정 확인하기",
            f"작은 예시로 {topic.title} 흐름 1회 실행해 보기",
            "실행 후 테스트/린트 로그까지 확인하는 습관 들이기",
        ],
        code_title=f"{topic.lesson_number:02d}강 실전 예시",
        code_snippet="\n".join(code_lines),
        scenes=[
            VideoSceneDraft(
                scene_number=1,
                badge="01 · WHY IT MATTERS",
                heading=f"{topic.title} — 왜 지금 익혀야 할까?",
                key_points=[
                    f"반복 실수와 컨텍스트 소모를 줄이는 핵심 개념: {topic.key_terms[0]}",
                    topic.focus,
                ],
                tts_script=(
                    f"안녕하세요, 앤티그래비티 실전 시리즈 {topic.lesson_number}강입니다. "
                    f"오늘은 {topic.focus}에 대해 핵심만 빠르게 알아보겠습니다."
                ),
                subtitle_text=f"{topic.lesson_number:02d}강: {topic.title} — {topic.focus}",
            ),
            VideoSceneDraft(
                scene_number=2,
                badge="02 · CORE PRINCIPLE",
                heading="핵심 원리와 동작 구조",
                key_points=[
                    f"핵심 키워드: {', '.join(topic.key_terms[:3])}",
                    "작은 범위로 명확히 정의하고 에이전트가 자동으로 찾게 설계",
                    "실행 후 검증 명령까지 하나의 흐름으로 연결",
                ],
                tts_script=(
                    "핵심은 에이전트에게 매번 길게 설명하지 않고, "
                    "프로젝트 구조와 규칙 안에서 스스로 올바른 맥락을 찾게 만드는 것입니다."
                ),
                subtitle_text=f"핵심 원리: {', '.join(topic.key_terms[:3])} 구조를 명확히 정의하세요.",
            ),
            VideoSceneDraft(
                scene_number=3,
                badge="03 · HANDS-ON CODE",
                heading="실전 설정 · 명령어 예시",
                key_points=[
                    "복사해서 바로 적용할 수 있는 실무 패턴",
                    "불필요한 설명 없이 핵심 지시와 검증 명령 중심",
                ],
                code_title=f"{topic.lesson_number:02d}강 실전 설정",
                code_lines=code_lines,
                tts_script=(
                    "화면의 예시처럼 간결하게 규칙과 검증 명령을 배치해 두면, "
                    "에이전트가 실수 없이 일관된 품질로 작업을 끝내줍니다."
                ),
                subtitle_text="간결한 설정과 검증 명령만 배치해도 에이전트 정확도가 크게 높아집니다.",
            ),
            VideoSceneDraft(
                scene_number=4,
                badge="04 · PRO TIP VS PITFALL",
                heading="고수의 실전 팁 vs 흔한 실수",
                key_points=[
                    f"Pro Tip: {topic.key_terms[0]} 기준으로 작업 단위를 작게 쪼개기",
                    "흔한 실수: 검증 단계를 생략하거나 너무 긴 규칙을 한 파일에 몰아넣기",
                ],
                tts_script=(
                    "실전에서는 한 번에 모든 기능을 시키기보다 작은 단위로 나누고, "
                    "반드시 실제 실행 결과를 확인하는 것이 가장 중요합니다."
                ),
                subtitle_text="Tip: 작업 단위를 작게 쪼개고 매 단계 실행 결과로 검증하세요.",
            ),
            VideoSceneDraft(
                scene_number=5,
                badge="05 · TODAY MISSION",
                heading="오늘의 5분 실천 미션",
                key_points=[
                    f"1. 작업 폴더에서 {topic.key_terms[0]} 직접 점검하기",
                    "2. 오늘 배운 패턴으로 작은 작업 1회 시켜보기",
                    "3. 테스트·린트 통과 여부 확인 후 마무리하기",
                ],
                tts_script=(
                    "오늘 바로 내 프로젝트에서 5분만 투자해 이 패턴을 한 번 적용해 보세요. "
                    "내일 다음 강좌에서 더 강력한 활용법으로 이어가겠습니다."
                ),
                subtitle_text="오늘의 5분 미션: 지금 내 프로젝트에 1회 바로 적용해 보세요!",
            ),
        ],
    )


def _create_genai_client() -> genai.Client:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise AntigravityGenerationError("GEMINI_API_KEY 환경 변수가 설정되지 않았습니다.")
    return genai.Client(
        api_key=api_key,
        http_options={"api_version": "v1beta", "timeout": 60_000},
    )


def generate_lesson_draft_with_gemini(
    topic: AntigravityTopic,
    *,
    model: str | None = None,
    client: _GenAIClientProtocol | None = None,
) -> AntigravityLessonDraft:
    """Gemini Interactions API를 사용해 새 Antigravity 영상 대본 초안을 생성한다.

    Args:
        topic: 생성할 강좌 주제.
        model: 우선 사용할 모델명.
        client: 테스트용 GenAI 클라이언트.

    Returns:
        검증 완료된 AntigravityLessonDraft 객체.

    Raises:
        AntigravityGenerationError: 모든 후보 모델 호출 또는 검증에 실패한 경우.
    """
    active_client: _GenAIClientProtocol = (
        client if client is not None else cast(_GenAIClientProtocol, _create_genai_client())
    )
    preferred = (model or os.environ.get("GEMINI_MODEL", "") or DEFAULT_TEXT_MODEL).strip()
    candidates: list[str] = []
    for name in (preferred, *TEXT_FALLBACK_MODELS):
        if name and name not in candidates:
            candidates.append(name)

    prompt = (
        f"다음 Antigravity 실전 강좌 {topic.lesson_number:02d}강 대본과 화면 구성을 JSON으로 생성하세요.\n"
        f"- 단계: {topic.stage}\n"
        f"- 제목: {topic.title}\n"
        f"- 핵심 초점: {topic.focus}\n"
        f"- 반드시 다룰 키워드: {', '.join(topic.key_terms)}\n"
        "5개 씬 모두 tts_script는 낭독용 자연스러운 한국어로, code_lines는 화면에 바로 보이는 깔끔한 코드/설정 4~7줄로 작성하세요."
    )
    response_format: dict[str, object] = {
        "type": "text",
        "mime_type": "application/json",
        "schema": AntigravityLessonDraft.model_json_schema(),
    }

    last_error: Exception | None = None
    for idx, model_name in enumerate(candidates):
        try:
            response = active_client.interactions.create(
                model=model_name,
                input=prompt,
                system_instruction=SYSTEM_INSTRUCTION,
                response_format=response_format,
            )
            raw_text = (response.output_text or "").strip()
            if not raw_text:
                raise AntigravityGenerationError(f"모델({model_name})이 빈 응답을 반환했습니다.")
            return AntigravityLessonDraft.model_validate_json(raw_text)
        except Exception as exc:
            last_error = exc
            LOGGER.warning(
                "Antigravity 강좌 대본 생성 실패 (model=%s, %d/%d): %s",
                model_name,
                idx + 1,
                len(candidates),
                exc,
            )
            if idx + 1 < len(candidates):
                time.sleep(1.5)

    raise AntigravityGenerationError(f"모든 Gemini 모델 대본 생성 실패: {last_error}")


def _write_silence_wav(out_wav: Path, duration_sec: float = 4.0) -> None:
    """오프라인 테스트/긴급 폴백용 무음 WAV 파일을 생성한다."""
    sample_rate = 24000
    n_frames = int(sample_rate * duration_sec)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * n_frames)


def synthesize_scene_tts(
    scenes: list[VideoSceneDraft],
    audio_dir: Path,
    *,
    dry_run: bool = False,
) -> list[Path]:
    """각 씬의 `tts_script`를 Gemini 3.8 TTS(또는 폴백)로 WAV 파일로 생성한다.

    Args:
        scenes: 5개 씬 대본 리스트.
        audio_dir: WAV 저장 디렉토리.
        dry_run: True면 API 호출 없이 짧은 무음 WAV 생성.

    Returns:
        생성된 5개 WAV 파일 경로 리스트.

    Raises:
        AntigravityGenerationError: API 키 누락 또는 모든 TTS 모델 실패 시 발생.
    """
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
            payload_json = json.dumps(
                {
                    "model": model_name,
                    "input": [
                        {
                            "type": "user_input",
                            "content": [
                                {
                                    "type": "text",
                                    "text": scene.tts_script,
                                    "annotations": [
                                        {
                                            "type": "speech_metadata",
                                            "style": "clear, warm, confident Korean AI instructor, crisp pacing",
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

            for attempt in range(1, 4):
                try:
                    resp = requests.post(
                        INTERACTIONS_ENDPOINT,
                        headers=headers,
                        data=payload_json,
                        timeout=35,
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
                    out_wav.write_bytes(base64.b64decode(audio_b64))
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
                if resp.status_code == 429 and (
                    "per day" in err_preview.lower() or "perday" in err_preview.lower()
                ):
                    break
                time.sleep(min(20, 5 * attempt))

            if not generated:
                model_idx += 1

        if not generated:
            raise AntigravityGenerationError(
                f"모든 TTS 모델({', '.join(TTS_MODELS)}) 호출에 실패했습니다 (scene={scene.scene_number})."
            )

        if idx < len(scenes) - 1:
            time.sleep(1.5)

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
    completed.add(1)  # 1강 총론은 기본 내장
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
    return any(item.lesson_number >= 2 and item.published_date == today for item in catalog.lessons)


def dump_draft_json(draft: AntigravityLessonDraft) -> str:
    """디버그/로그용 JSON 직렬화 문자열을 반환한다."""
    return json.dumps(draft.model_dump(), ensure_ascii=False, indent=2)
