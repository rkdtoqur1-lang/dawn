"""Antigravity 최신 영상 강좌와 HTML 가이드를 Gmail SMTP로 발송하는 CLI."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from semi_study.antigravity_generator import (  # noqa: E402
    AntigravityGenerationError,
    load_antigravity_catalog,
)
from semi_study.antigravity_mailer import (  # noqa: E402
    DEFAULT_SITE_BASE_URL,
    send_antigravity_guide_email,
)
from semi_study.antigravity_models import GeneratedAntigravityLesson  # noqa: E402
from semi_study.notifier import EmailConfig, EmailNotificationError  # noqa: E402

DEFAULT_GUIDE_HTML_PATH = PROJECT_ROOT / "study-site" / "antigravity-guide.html"
DEFAULT_CATALOG_PATH = PROJECT_ROOT / "study-site" / "antigravity-lessons.json"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """CLI 명령행 인자를 파싱한다."""
    parser = argparse.ArgumentParser(
        description="최신 Antigravity 실전 영상 강좌와 HTML 가이드를 이메일로 발송합니다."
    )
    parser.add_argument(
        "--catalog",
        type=Path,
        default=DEFAULT_CATALOG_PATH,
        help="antigravity-lessons.json 경로",
    )
    parser.add_argument(
        "--lesson-number",
        type=int,
        default=None,
        help="발송할 특정 강좌 번호 (생략 시 가장 최신 강좌 발송)",
    )
    parser.add_argument(
        "--guide-html",
        type=Path,
        default=DEFAULT_GUIDE_HTML_PATH,
        help="첨부할 antigravity-guide.html 파일 경로",
    )
    parser.add_argument(
        "--site-url",
        type=str,
        default=DEFAULT_SITE_BASE_URL,
        help="GitHub Pages 루트 URL",
    )
    parser.add_argument(
        "--recipient",
        type=str,
        default="",
        help="수신자 이메일 주소 (지정 시 MAIL_TO 환경 변수보다 우선)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI 메인 엔트리포인트."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    args = parse_args(argv)
    logger = logging.getLogger(__name__)

    if args.recipient.strip():
        os.environ["MAIL_TO"] = args.recipient.strip()

    try:
        target_lesson: GeneratedAntigravityLesson | None = None
        if args.catalog.exists():
            catalog = load_antigravity_catalog(args.catalog)
            if catalog.lessons:
                if args.lesson_number is not None:
                    matched = [
                        item for item in catalog.lessons if item.lesson_number == args.lesson_number
                    ]
                    if not matched:
                        raise EmailNotificationError(
                            f"Antigravity {args.lesson_number}강을 카탈로그에서 찾을 수 없습니다."
                        )
                    target_lesson = matched[0]
                else:
                    target_lesson = max(catalog.lessons, key=lambda item: item.lesson_number)

        config = EmailConfig.from_env()
        send_antigravity_guide_email(
            config,
            lesson=target_lesson,
            site_base_url=args.site_url,
            guide_html_path=args.guide_html,
        )
    except (AntigravityGenerationError, EmailNotificationError) as exc:
        logger.error("Antigravity 가이드 메일 발송 실패: %s", exc)
        return 1

    num_label = f"{target_lesson.lesson_number:02d}강" if target_lesson else "01강"
    print(f"이메일 발송 완료: Antigravity {num_label} -> {config.recipient_email}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
