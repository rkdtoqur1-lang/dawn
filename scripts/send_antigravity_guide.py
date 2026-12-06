"""Antigravity 마스터 HTML 가이드를 Gmail SMTP로 발송하는 CLI."""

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

from semi_study.antigravity_mailer import (  # noqa: E402
    DEFAULT_SITE_BASE_URL,
    send_antigravity_guide_email,
)
from semi_study.notifier import EmailConfig, EmailNotificationError  # noqa: E402

DEFAULT_GUIDE_HTML_PATH = PROJECT_ROOT / "study-site" / "antigravity-guide.html"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """CLI 명령행 인자를 파싱한다.

    Args:
        argv: 테스트용 인자 목록.

    Returns:
        파싱된 argparse.Namespace 객체.
    """
    parser = argparse.ArgumentParser(
        description="Antigravity 실전 마스터 영상·HTML 가이드를 이메일로 발송합니다."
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

    if args.recipient.strip():
        os.environ["MAIL_TO"] = args.recipient.strip()

    try:
        config = EmailConfig.from_env()
        send_antigravity_guide_email(
            config,
            site_base_url=args.site_url,
            guide_html_path=args.guide_html,
        )
    except EmailNotificationError as exc:
        logger.error("Antigravity 가이드 메일 발송 실패: %s", exc)
        return 1

    print(f"이메일 발송 완료: Antigravity 가이드 -> {config.recipient_email}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
