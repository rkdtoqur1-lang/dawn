"""study-site/lessons.json의 최신 강좌를 이메일로 발송하는 CLI."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from semi_study.generator import LessonGenerationError, load_catalog  # noqa: E402
from semi_study.notifier import (  # noqa: E402
    EmailConfig,
    EmailNotificationError,
    send_lesson_email,
)

DEFAULT_CATALOG_PATH = PROJECT_ROOT / "study-site" / "lessons.json"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """CLI 명령행 인자를 파싱한다.

    Args:
        argv: 테스트용 인자 목록.

    Returns:
        파싱된 argparse.Namespace 객체.
    """
    parser = argparse.ArgumentParser(
        description="생성된 최신 반도체 시각 강좌 요약과 웹사이트 링크를 이메일로 발송합니다."
    )
    parser.add_argument(
        "--catalog",
        type=Path,
        default=DEFAULT_CATALOG_PATH,
        help="lessons.json 파일 경로",
    )
    parser.add_argument(
        "--lesson-number",
        type=int,
        default=None,
        help="특정 강좌 번호를 발송 (생략 시 가장 마지막 강좌 발송)",
    )
    parser.add_argument(
        "--site-url",
        type=str,
        default="",
        help="GitHub Pages 배포 URL",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI 메인 엔트리포인트.

    Args:
        argv: 선택적 인자 목록.

    Returns:
        종료 코드 (성공 0, 실패 1).
    """
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    args = parse_args(argv)
    logger = logging.getLogger(__name__)

    try:
        catalog = load_catalog(args.catalog)
        if not catalog.lessons:
            logger.warning("발송할 동적 강좌가 아직 lessons.json에 없습니다.")
            return 0

        if args.lesson_number is not None:
            matched = [item for item in catalog.lessons if item.lesson_number == args.lesson_number]
            if not matched:
                raise EmailNotificationError(
                    f"{args.lesson_number}강을 카탈로그에서 찾을 수 없습니다."
                )
            target_lesson = matched[0]
        else:
            target_lesson = max(catalog.lessons, key=lambda item: item.lesson_number)

        config = EmailConfig.from_env()
        send_lesson_email(target_lesson, config, site_url=args.site_url)
    except (LessonGenerationError, EmailNotificationError) as exc:
        logger.error("이메일 알림 처리 실패: %s", exc)
        return 1

    print(f"이메일 발송 완료: {target_lesson.lesson_number:02d}강 -> {config.recipient_email}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
