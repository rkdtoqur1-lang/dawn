"""Antigravity 일일 영상 강좌 생성 및 카탈로그 관리를 위한 Pydantic 데이터 모델."""

from __future__ import annotations

from pydantic import BaseModel, Field


class AntigravityTopic(BaseModel):
    """커리큘럼상의 단일 Antigravity 강좌 주제 정의."""

    lesson_number: int = Field(ge=1)
    stage: str = Field(min_length=1)
    title: str = Field(min_length=1)
    focus: str = Field(min_length=1)
    key_terms: list[str] = Field(min_length=1)


class RealWorldUseCase(BaseModel):
    """다른 사용자·실무자가 실제로 활용하는 구체적 사례."""

    persona: str = Field(min_length=1, description="사용자 역할 예: 백엔드 개발자, 반도체 테스트 엔지니어, 1인 기획자")
    scenario: str = Field(min_length=10, description="실제 적용 워크플로우 설명")
    example_prompt: str = Field(min_length=10, description="실제로 입력하는 프롬프트 예시")


class VideoSceneDraft(BaseModel):
    """Gemini가 생성하는 단일 영상 씬(약 25~35초) 대본 및 화면 구성."""

    scene_number: int = Field(ge=1, le=8)
    badge: str = Field(min_length=1)
    heading: str = Field(min_length=1)
    key_points: list[str] = Field(min_length=2, max_length=4)
    code_title: str = Field(default="")
    code_lines: list[str] = Field(default_factory=list, max_length=10)
    tts_script: str = Field(min_length=40)
    subtitles: list[str] = Field(default_factory=list, min_length=1, max_length=5)
    subtitle_text: str = Field(default="")


class AntigravityLessonDraft(BaseModel):
    """Gemini Interactions API가 반환하는 심화 일일 Antigravity 영상 강좌 초안 스키마."""

    summary: str = Field(min_length=20)
    pro_tip: str = Field(min_length=10)
    pitfall: str = Field(min_length=10)
    prompt_before: str = Field(min_length=10)
    prompt_after: str = Field(min_length=15)
    real_world_cases: list[RealWorldUseCase] = Field(min_length=2, max_length=2)
    checklist: list[str] = Field(min_length=3, max_length=3)
    code_title: str = Field(min_length=1)
    code_snippet: str = Field(min_length=10)
    scenes: list[VideoSceneDraft] = Field(min_length=5, max_length=8)


class AntigravityChapterMarker(BaseModel):
    """웹 플레이어 챕터 이동용 타임스탬프 정보."""

    scene: str = Field(min_length=2)
    title: str = Field(min_length=1)
    start: float = Field(ge=0.0)


class GeneratedAntigravityLesson(BaseModel):
    """렌더링 및 배포가 완료된 Antigravity 영상 강좌 레코드."""

    lesson_number: int = Field(ge=1)
    stage: str = Field(min_length=1)
    title: str = Field(min_length=1)
    summary: str = Field(min_length=10)
    published_date: str = Field(min_length=10)
    duration_sec: float = Field(gt=0.0)
    video_path: str = Field(min_length=1)
    vtt_path: str = Field(min_length=1)
    poster_path: str = Field(min_length=1)
    guide_md_path: str = Field(default="")
    code_title: str = Field(min_length=1)
    code_snippet: str = Field(min_length=1)
    pro_tip: str = Field(min_length=1)
    pitfall: str = Field(min_length=1)
    prompt_before: str = Field(default="")
    prompt_after: str = Field(default="")
    real_world_cases: list[RealWorldUseCase] = Field(default_factory=list)
    checklist: list[str] = Field(min_length=1)
    chapters: list[AntigravityChapterMarker] = Field(min_length=1)


class AntigravityCatalog(BaseModel):
    """`study-site/antigravity-lessons.json` 전체 카탈로그 모델."""

    updated_at: str = Field(default="")
    lessons: list[GeneratedAntigravityLesson] = Field(default_factory=list)
