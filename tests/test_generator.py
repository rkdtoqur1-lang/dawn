"""반도체 일일 시각 강좌 생성기 단위 테스트."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest
from pydantic import ValidationError

from semi_study.curriculum import get_next_topic, get_topic_by_number
from semi_study.generator import (
    LessonGenerationError,
    generate_lesson_with_gemini,
    generate_sample_lesson,
    load_catalog,
    run_daily_generation,
    save_catalog,
)
from semi_study.models import LessonsCatalog, VisualDiagram


@dataclass
class _FakeResponse:
    """Gemini Interactions 응답 목 객체."""

    output_text: str | None


class _FakeInteractions:
    """Gemini Interactions API 목 구현체."""

    def __init__(self, output_text: str | None = None, error: Exception | None = None) -> None:
        self._output_text = output_text
        self._error = error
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
        if self._error is not None:
            raise self._error
        return _FakeResponse(output_text=self._output_text)


class _FakeClient:
    """GenAI 클라이언트 목 구현체."""

    def __init__(self, output_text: str | None = None, error: Exception | None = None) -> None:
        self.interactions = _FakeInteractions(output_text=output_text, error=error)


def test_curriculum_progresses_in_order_and_extends() -> None:
    """기존 강좌 번호에 따라 다음 커리큘럼 주제가 순차적으로 선택되는지 검증한다."""
    first = get_next_topic(set())
    assert first.lesson_number == 2

    second = get_next_topic({2, 3})
    assert second.lesson_number == 4

    extended = get_next_topic(set(range(2, 13)))
    assert extended.lesson_number == 13


def test_svg_validator_blocks_unsafe_markup() -> None:
    """SVG 검증기가 스크립트 및 인라인 이벤트 속성을 차단하는지 검증한다."""
    with pytest.raises(ValidationError):
        VisualDiagram(
            title="위험한 SVG",
            caption="스크립트 포함",
            svg_markup='<svg viewBox="0 0 100 100"><script>alert(1)</script></svg>',
        )

    with pytest.raises(ValidationError):
        VisualDiagram(
            title="이벤트 핸들러 포함",
            caption="onclick 차단",
            svg_markup='<svg viewBox="0 0 100 100" onclick="alert(1)"><rect width="10" height="10"/></svg>',
        )


def test_dry_run_creates_and_updates_catalog(tmp_path: Path) -> None:
    """드라이런 실행 시 lessons.json 생성, 순차 누적, 동일 번호 갱신이 동작하는지 검증한다."""
    catalog_path = tmp_path / "lessons.json"

    lesson_2 = run_daily_generation(catalog_path, dry_run=True)
    assert lesson_2 is not None
    assert lesson_2.lesson_number == 2

    # 오늘 날짜 강좌가 이미 존재할 때 skip_if_today_exists=True면 건너뛴다.
    skipped = run_daily_generation(catalog_path, dry_run=True, skip_if_today_exists=True)
    assert skipped is None

    lesson_3 = run_daily_generation(catalog_path, dry_run=True)
    assert lesson_3 is not None
    assert lesson_3.lesson_number == 3

    # 2강을 지정 재생성해도 중복되지 않아야 한다.
    regenerated_2 = run_daily_generation(catalog_path, lesson_number=2, dry_run=True)
    assert regenerated_2 is not None
    assert regenerated_2.lesson_number == 2

    loaded = load_catalog(catalog_path)
    assert [item.lesson_number for item in loaded.lessons] == [2, 3]


def test_generate_lesson_with_mock_gemini_client() -> None:
    """모킹된 Gemini 클라이언트 응답이 Pydantic 모델로 정확히 파싱되는지 검증한다."""
    topic = get_topic_by_number(2)
    sample = generate_sample_lesson(topic)
    fake_client = _FakeClient(output_text=sample.model_dump_json())

    result = generate_lesson_with_gemini(topic, model="gemini-4-hydrogen", client=fake_client)
    assert result.lesson_number == 2
    assert fake_client.interactions.called_models == ["gemini-4-hydrogen"]
    assert result.diagram.svg_markup.startswith("<svg")


def test_generate_lesson_raises_on_api_error_or_empty_output() -> None:
    """API 예외 또는 빈 응답 시 LessonGenerationError가 발생하는지 검증한다."""
    topic = get_topic_by_number(2)

    with pytest.raises(LessonGenerationError):
        generate_lesson_with_gemini(topic, client=_FakeClient(error=RuntimeError("network error")))

    with pytest.raises(LessonGenerationError):
        generate_lesson_with_gemini(topic, client=_FakeClient(output_text=""))


def test_generate_lesson_falls_back_on_503_high_demand() -> None:
    """기본 모델이 503 과부하 또는 타임아웃 오류를 반환하면 다음 대체 모델로 폴백해 성공하는지 검증한다."""
    topic = get_topic_by_number(2)
    sample = generate_sample_lesson(topic)

    class _FallbackInteractions:
        def __init__(self) -> None:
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
            if model == "gemini-4-argon":
                raise RuntimeError("Error code: 503 - service_unavailable (high demand)")
            if model == "gemini-3.5-flash-lite":
                raise TimeoutError("Request timed out after 60s")
            return _FakeResponse(output_text=sample.model_dump_json())

    class _FallbackClient:
        def __init__(self) -> None:
            self.interactions = _FallbackInteractions()

    fake_client = _FallbackClient()
    result = generate_lesson_with_gemini(topic, model="gemini-4-argon", client=fake_client)
    assert result.lesson_number == 2
    assert fake_client.interactions.called_models == [
        "gemini-4-argon",
        "gemini-3.5-flash-lite",
        "gemini-4-hydrogen",
    ]


def test_save_and_load_empty_catalog(tmp_path: Path) -> None:
    """빈 카탈로그 저장 및 로드가 정상 동작하는지 검증한다."""
    catalog_path = tmp_path / "nested" / "lessons.json"
    save_catalog(LessonsCatalog(updated_at="2026-12-02T07:00:00+09:00", lessons=[]), catalog_path)
    loaded = load_catalog(catalog_path)
    assert loaded.lessons == []
