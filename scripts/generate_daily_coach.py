"""매일 Antigravity 활용 팁과 엔지니어 영어 스피킹 드릴을 생성해 Notion에 발행하는 CLI."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from semi_study.daily_coach import (  # noqa: E402
    DailyCoachError,
    generate_daily_coach_with_gemini,
    generate_sample_daily_coach,
    publish_daily_coach_to_notion,
)
from semi_study.notion_publisher import NotionConfig, NotionPublishError  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """CLI 명령행 인자를 파싱한다."""
    parser = argparse.ArgumentParser(
        description="매일 Antigravity 활용 팁과 영어 스피킹 드릴을 생성해 Notion에 발행합니다."
    )
    parser.add_argument(
        "--day-index",
        type=int,
        default=None,
        help="특정 순환 주제 인덱스를 강제 지정 (생략 시 오늘 날짜 기준 자동 선택)",
    )
    parser.add_argument("--model", type=str, default=None, help="사용할 Gemini 모델명")
    parser.add_argument("--dry-run", action="store_true", help="API 호출 없이 샘플 코치 노트 생성")
    parser.add_argument("--publish-notion", action="store_true", help="Notion 발행 필수")
    parser.add_argument(
        "--notion-optional",
        action="store_true",
        help="Notion 환경 변수가 설정되어 있을 때만 발행",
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

    try:
        note = (
            generate_sample_daily_coach(day_index=args.day_index)
            if args.dry_run
            else generate_daily_coach_with_gemini(day_index=args.day_index, model=args.model)
        )
        print(f"데일리 코치 생성 완료: {note.coach_date} | {note.antigravity_topic}")

        if args.publish_notion or (
            args.notion_optional
            and NotionConfig.is_configured(db_env_var="NOTION_DAILY_DATABASE_ID")
        ):
            notion_config = NotionConfig.from_env(db_env_var="NOTION_DAILY_DATABASE_ID")
            page_url = publish_daily_coach_to_notion(note, notion_config)
            print(f"Notion 발행 완료: {page_url}")
        elif args.notion_optional:
            logger.info("Notion 환경 변수 미설정으로 발행을 건너뜁니다.")
    except (DailyCoachError, NotionPublishError) as exc:
        logger.error("데일리 코치 실행 실패: %s", exc)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
