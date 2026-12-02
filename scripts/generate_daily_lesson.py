"""평일 아침 자동 실행 및 로컬 실행용 반도체 시각 강좌 생성 CLI."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from semi_study.generator import LessonGenerationError, run_daily_generation  # noqa: E402

DEFAULT_CATALOG_PATH = PROJECT_ROOT / "study-site" / "lessons.json"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """CLI 명령행 인자를 파싱한다.

    Args:
        argv: 테스트 시 주입할 인자 목록.

    Returns:
        파싱된 argparse.Namespace 객체.
    """
    parser = argparse.ArgumentParser(
        description="Gemini API로 다음 반도체·테스트 시각 강좌를 생성해 study-site/lessons.json에 저장합니다."
    )
    parser.add_argument(
        "--catalog",
        type=Path,
        default=DEFAULT_CATALOG_PATH,
        help="강좌 카탈로그 JSON 파일 경로 (기본값: study-site/lessons.json)",
    )
    parser.add_argument(
        "--lesson-number",
        type=int,
        default=None,
        help="특정 강좌 번호를 지정해 생성/재생성 (생략 시 다음 미완료 강좌 자동 선택)",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="사용할 Gemini 모델명 (기본값: GEMINI_MODEL 환경변수 또는 gemini-4-hydrogen)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Gemini API를 호출하지 않고 샘플 강좌로 파이프라인을 검증",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI 메인 엔트리포인트.

    Args:
        argv: 선택적 인자 목록.

    Returns:
        프로세스 종료 코드 (성공 0, 실패 1).
    """
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    args = parse_args(argv)

    try:
        lesson = run_daily_generation(
            args.catalog,
            lesson_number=args.lesson_number,
            model=args.model,
            dry_run=args.dry_run,
        )
    except LessonGenerationError as exc:
        logging.getLogger(__name__).error("강좌 생성 실패: %s", exc)
        return 1

    print(f"생성 완료: {lesson.lesson_number:02d}강 — {lesson.title} ({lesson.published_date})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
