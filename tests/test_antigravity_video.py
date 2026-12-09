"""Antigravity 일일 영상 커리큘럼·생성기·렌더러 단위 및 통합 테스트."""

from __future__ import annotations

import importlib.util
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

import pytest

from semi_study.antigravity_curriculum import (
    get_antigravity_topic,
    get_next_antigravity_topic,
)
from semi_study.antigravity_generator import (
    TEXT_FALLBACK_MODELS,
    AntigravityGenerationError,
    _build_tts_payload,
    _create_genai_client,
    _save_wav_bytes,
    _strip_json_code_fence,
    ensure_seed_catalog,
    generate_lesson_draft_with_gemini,
    generate_sample_antigravity_draft,
    has_today_lesson,
    load_antigravity_catalog,
    save_antigravity_catalog,
)
from semi_study.antigravity_models import AntigravityCatalog


@dataclass
class _FakeResponse:
    output_text: str | None


class _FakeInteractions:
    def __init__(self, output_text: str | None = None, fail_first: bool = False) -> None:
        self._output_text = output_text
        self._fail_first = fail_first
        self.called_models: list[str] = []

    def create(
        self,
        *,
        model: str,
        input: str,
        system_instruction: str,
        response_format: dict[str, object],
    ) -> _FakeResponse:
        del input, system_instruction, response_format
        self.called_models.append(model)
        if self._fail_first and len(self.called_models) == 1:
            raise RuntimeError("transient quota error")
        return _FakeResponse(output_text=self._output_text)


class _FakeClient:
    def __init__(self, output_text: str | None = None, fail_first: bool = False) -> None:
        self.interactions = _FakeInteractions(output_text=output_text, fail_first=fail_first)


def _load_cli_module() -> ModuleType:
    script_path = (
        Path(__file__).resolve().parent.parent / "scripts" / "generate_daily_antigravity_video.py"
    )
    spec = importlib.util.spec_from_file_location("generate_daily_antigravity_video", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_antigravity_curriculum_progression() -> None:
    """커리큘럼이 2강~14강을 거쳐 15강 이후 심화 트랙으로 순환 확장되는지 검증한다."""
    t2 = get_next_antigravity_topic({1})
    assert t2.lesson_number == 2
    assert "GEMINI.md" in t2.title

    t15 = get_next_antigravity_topic(set(range(1, 15)))
    assert t15.lesson_number == 15
    assert "심화" in t15.stage


def test_generate_lesson_draft_with_fallback_and_error() -> None:
    """첫 모델 실패 시 폴백 모델로 재시도해 초안을 파싱하는지 검증한다."""
    topic = get_antigravity_topic(2)
    sample_json = generate_sample_antigravity_draft(topic).model_dump_json()
    client = _FakeClient(output_text=sample_json, fail_first=True)

    draft = generate_lesson_draft_with_gemini(topic, model="gemini-3.8-flash", client=client)
    assert len(draft.scenes) == 8
    assert len(draft.real_world_cases) == 2
    assert draft.prompt_before and draft.prompt_after
    assert len(client.interactions.called_models) >= 2

    empty_client = _FakeClient(output_text="")
    with pytest.raises(AntigravityGenerationError):
        generate_lesson_draft_with_gemini(topic, client=empty_client)


def test_catalog_seed_and_skip_today_guard(tmp_path: Path) -> None:
    """1강 시드와 오늘 날짜 중복 생성 방지 로직을 검증한다."""
    catalog_path = tmp_path / "antigravity-lessons.json"
    empty = load_antigravity_catalog(catalog_path)
    seeded = ensure_seed_catalog(empty)
    assert len(seeded.lessons) == 1
    assert seeded.lessons[0].lesson_number == 1
    assert has_today_lesson(seeded) is False
    save_antigravity_catalog(seeded, catalog_path)
    reloaded = load_antigravity_catalog(catalog_path)
    assert reloaded.lessons[0].lesson_number == 1


def test_generate_daily_antigravity_video_dry_run_renders_mp4(tmp_path: Path) -> None:
    """--dry-run 실행으로 2강 MP4·VTT·포스터·카탈로그가 실제로 생성되는지 검증한다."""
    cli = _load_cli_module()
    site_dir = tmp_path / "study-site"
    rc = cli.main(["--site-dir", str(site_dir), "--dry-run"])
    assert rc == 0

    mp4_path = site_dir / "assets" / "videos" / "lesson-02.mp4"
    vtt_path = site_dir / "assets" / "videos" / "lesson-02.vtt"
    poster_path = site_dir / "assets" / "videos" / "lesson-02-poster.jpg"
    catalog_path = site_dir / "antigravity-lessons.json"

    assert mp4_path.exists() and mp4_path.stat().st_size > 10_000
    assert vtt_path.exists() and "WEBVTT" in vtt_path.read_text(encoding="utf-8")
    assert poster_path.exists() and poster_path.stat().st_size > 1_000

    catalog = AntigravityCatalog.model_validate_json(catalog_path.read_text(encoding="utf-8"))
    assert [item.lesson_number for item in catalog.lessons] == [1, 2]
    assert len(catalog.lessons[1].chapters) == 8
    assert len(catalog.lessons[1].real_world_cases) == 2

    # 같은 날 --skip-if-today-exists 재실행 시 3강을 만들지 않고 건너뛰는지 검증
    rc2 = cli.main(["--site-dir", str(site_dir), "--dry-run", "--skip-if-today-exists"])
    assert rc2 == 0
    catalog_after = AntigravityCatalog.model_validate_json(catalog_path.read_text(encoding="utf-8"))
    assert [item.lesson_number for item in catalog_after.lessons] == [1, 2]


def test_genai_client_disables_sdk_retries_and_tts_wav_helper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """기본 Gemini 클라이언트의 1회 시도 설정과 TTS PCM→WAV 래핑 동작을 검증한다."""
    import json
    import wave

    monkeypatch.setenv("GEMINI_API_KEY", "dummy-key-for-unit-test")
    client = _create_genai_client()
    retry_config = client.interactions.sdk_configuration.retry_config
    assert getattr(retry_config, "max_retries", None) == 0

    payload_38 = json.loads(_build_tts_payload("gemini-3.8-flash-tts", "안녕하세요"))
    assert isinstance(payload_38["input"], list)
    payload_31 = json.loads(_build_tts_payload("gemini-3.1-flash-tts-preview", "안녕하세요"))
    assert isinstance(payload_31["input"], str)

    raw_pcm_wav = tmp_path / "pcm.wav"
    _save_wav_bytes(raw_pcm_wav, b"\x00\x01" * 100)
    with wave.open(str(raw_pcm_wav), "rb") as wf:
        assert wf.getframerate() == 24000
        assert wf.getnframes() == 100

    riff_wav = tmp_path / "riff.wav"
    existing_bytes = raw_pcm_wav.read_bytes()
    _save_wav_bytes(riff_wav, existing_bytes)
    assert riff_wav.read_bytes() == existing_bytes
    assert _strip_json_code_fence("```json\n{\"summary\": \"ok\"}\n```") == '{"summary": "ok"}'


def test_generate_lesson_draft_recovers_on_second_round_after_503() -> None:
    """1라운드에서 전 모델 503 일시 장애 발생 시 400 모델만 제외하고 2라운드에서 복구하는지 검증한다."""
    topic = get_antigravity_topic(4)
    sample_json = generate_sample_antigravity_draft(topic).model_dump_json()

    class _RoundRecoveryInteractions:
        def __init__(self) -> None:
            self.calls: list[str] = []

        def create(
            self,
            *,
            model: str,
            input: str,
            system_instruction: str,
            response_format: dict[str, object],
        ) -> _FakeResponse:
            del input, system_instruction, response_format
            self.calls.append(model)
            # 1라운드 첫 모델은 invalid_request(비재시도), 1라운드 나머지 10개는 모두 503으로 실패
            if len(self.calls) == 1:
                raise RuntimeError("Error code: 400 - invalid_request too many states for serving")
            if len(self.calls) <= 1 + len(TEXT_FALLBACK_MODELS):
                raise RuntimeError("Error code: 503 - service_unavailable high demand")
            return _FakeResponse(output_text=sample_json)

    class _RoundRecoveryClient:
        def __init__(self) -> None:
            self.interactions = _RoundRecoveryInteractions()

    recovery_client = _RoundRecoveryClient()
    draft = generate_lesson_draft_with_gemini(
        topic,
        model="bad-schema-model",
        client=recovery_client,
        max_rounds=2,
        retry_cooldown_sec=0.0,
    )
    assert len(draft.scenes) == 8
    # 2라운드에는 400 오류를 냈던 bad-schema-model은 재호출되지 않아야 함
    assert recovery_client.interactions.calls.count("bad-schema-model") == 1
    assert len(recovery_client.interactions.calls) == 2 + len(TEXT_FALLBACK_MODELS)
