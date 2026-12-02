"""반도체 시각 학습 강좌의 Pydantic 데이터 모델을 정의한다."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field, field_validator

_DANGEROUS_SVG_PATTERN = re.compile(
    r"(<script\b|javascript:|on[a-z]+\s*=|<foreignObject\b|<iframe\b)",
    re.IGNORECASE,
)


class CurriculumTopic(BaseModel):
    """커리큘럼에 등록된 단일 학습 주제 정보."""

    lesson_number: int = Field(ge=2, description="강좌 번호 (1강은 정적 인터랙티브 단면도)")
    stage: str = Field(min_length=1, description="학습 단계 라벨")
    title: str = Field(min_length=1, description="강좌 제목")
    subtitle: str = Field(min_length=1, description="한 줄 부제목")
    focus_keywords: list[str] = Field(min_length=1, description="반드시 다룰 핵심 키워드")
    diagram_idea: str = Field(min_length=1, description="시각화할 핵심 SVG 도식 설명")


class KeyMetric(BaseModel):
    """상단 요약 카드에 표시되는 핵심 지표 또는 기준값."""

    label: str = Field(min_length=1, description="지표 이름")
    value: str = Field(min_length=1, description="대표 수치 또는 핵심 개념")
    note: str = Field(min_length=1, description="Wafer DC / 테스트 관점 의미")


class VisualDiagram(BaseModel):
    """강좌 핵심 개념을 설명하는 인라인 SVG 도식."""

    title: str = Field(min_length=1, description="도식 제목")
    caption: str = Field(min_length=1, description="도식 핵심 해설")
    svg_markup: str = Field(
        min_length=20,
        description="viewBox='0 0 640 320' 규격의 깔끔한 인라인 SVG 코드 (<svg>~</svg>)",
    )

    @field_validator("svg_markup")
    @classmethod
    def validate_safe_svg(cls, value: str) -> str:
        """SVG 형식을 확인하고 XSS 위험 요소를 차단한다."""
        cleaned = value.strip()
        if not (cleaned.startswith("<svg") and cleaned.endswith("</svg>")):
            raise ValueError("svg_markup은 <svg>로 시작하고 </svg>로 끝나야 합니다.")
        if _DANGEROUS_SVG_PATTERN.search(cleaned):
            raise ValueError(
                "svg_markup에 허용되지 않는 스크립트 또는 이벤트 속성이 포함되었습니다."
            )
        return cleaned


class ComparisonRow(BaseModel):
    """비교표의 단일 행."""

    category: str = Field(min_length=1, description="비교 항목")
    left_detail: str = Field(min_length=1, description="왼쪽 대상 특성")
    right_detail: str = Field(min_length=1, description="오른쪽 대상 특성")
    test_impact: str = Field(min_length=1, description="Wafer/ATE 테스트 관점 시사점")


class ComparisonTable(BaseModel):
    """두 기술/현상/방식을 대비해 이해하는 핵심 비교표."""

    title: str = Field(min_length=1, description="비교표 제목")
    left_header: str = Field(min_length=1, description="왼쪽 컬럼 제목")
    right_header: str = Field(min_length=1, description="오른쪽 컬럼 제목")
    rows: list[ComparisonRow] = Field(min_length=2, description="비교 행 목록")


class DiagnosticCase(BaseModel):
    """Wafer/ATE 테스트 실무 트러블슈팅 사례."""

    symptom: str = Field(min_length=1, description="테스트 측정 증상 (예: V_th drift ↑)")
    suspected_fab_cause: str = Field(min_length=1, description="의심되는 팹 공정·소자 원인")
    test_engineer_action: str = Field(
        min_length=1, description="Test Engineer의 크로스체크 및 대응"
    )


class QuizItem(BaseModel):
    """자가 점검용 객관식 실무 퀴즈."""

    question: str = Field(min_length=1, description="실무형 질문")
    options: list[str] = Field(min_length=3, max_length=4, description="보기 3~4개")
    answer_index: int = Field(ge=0, le=3, description="정답 인덱스 (0부터 시작)")
    explanation: str = Field(min_length=1, description="정답 해설")

    @field_validator("answer_index")
    @classmethod
    def validate_answer_index(cls, value: int, info: object) -> int:
        """정답 인덱스가 보기 범위를 넘지 않는지 확인한다."""
        data = getattr(info, "data", {})
        options = data.get("options")
        if isinstance(options, list) and value >= len(options):
            raise ValueError("answer_index가 options 길이를 초과했습니다.")
        return value


class GeneratedLesson(BaseModel):
    """Gemini API로 생성되어 웹사이트에 렌더링되는 단일 시각 강좌."""

    lesson_number: int = Field(ge=2, description="강좌 번호")
    stage: str = Field(min_length=1, description="학습 단계")
    title: str = Field(min_length=1, description="강좌 제목")
    summary: str = Field(min_length=1, description="강좌 핵심 요약 (2~3문장)")
    published_date: str = Field(min_length=1, description="생성 날짜 (YYYY-MM-DD)")
    tags: list[str] = Field(min_length=1, description="핵심 태그 목록")
    key_metrics: list[KeyMetric] = Field(
        min_length=3, max_length=3, description="상단 핵심 카드 3개"
    )
    diagram: VisualDiagram = Field(description="핵심 개념 SVG 도식")
    comparison: ComparisonTable = Field(description="핵심 비교표")
    diagnostic_cases: list[DiagnosticCase] = Field(min_length=2, description="실무 진단 사례 목록")
    quiz: list[QuizItem] = Field(min_length=2, max_length=3, description="실무 복습 퀴즈")


class LessonsCatalog(BaseModel):
    """study-site/lessons.json에 저장되는 전체 동적 강좌 카탈로그."""

    updated_at: str = Field(min_length=1, description="최종 갱신 시각 (ISO 8601)")
    lessons: list[GeneratedLesson] = Field(
        default_factory=list, description="번호순 정렬 강좌 목록"
    )
