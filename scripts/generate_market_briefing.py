"""평일 장전 미국·한국 주식 및 반도체 섹터 시황을 요약해 Notion에 발행하는 CLI."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from semi_study.market_briefing import (  # noqa: E402
    MarketBriefingError,
    build_sample_quotes_and_headlines,
    fetch_market_headlines,
    fetch_market_quotes,
    generate_sample_market_report,
    load_watchlist,
    publish_market_briefing_to_notion,
    summarize_market_with_gemini,
)
from semi_study.notion_publisher import NotionConfig, NotionPublishError  # noqa: E402

DEFAULT_WATCHLIST_PATH = PROJECT_ROOT / "config" / "market_watchlist.local.json"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """CLI 명령행 인자를 파싱한다."""
    parser = argparse.ArgumentParser(
        description="미국·한국 주식 및 반도체 종목 시세를 요약해 Notion에 발행합니다."
    )
    parser.add_argument(
        "--watchlist",
        type=Path,
        default=DEFAULT_WATCHLIST_PATH,
        help="로컬 관심 종목 JSON 경로",
    )
    parser.add_argument("--model", type=str, default=None, help="사용할 Gemini 모델명")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Gemini API 호출 없이 샘플 요약 생성",
    )
    parser.add_argument(
        "--live-quotes",
        action="store_true",
        help="--dry-run에서도 실제 Yahoo Finance/RSS 시세 조회",
    )
    parser.add_argument("--publish-notion", action="store_true", help="Notion 발행 필수")
    parser.add_argument(
        "--notion-optional",
        action="store_true",
        help="Notion 설정이 있을 때만 발행",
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
        if args.dry_run and not args.live_quotes:
            quotes, headlines = build_sample_quotes_and_headlines()
        else:
            watchlist = load_watchlist(args.watchlist)
            quotes = fetch_market_quotes(watchlist)
            headlines = fetch_market_headlines()

        report = (
            generate_sample_market_report(quotes)
            if args.dry_run
            else summarize_market_with_gemini(quotes, headlines, model=args.model)
        )
        print(f"시황 요약 완료: {report.briefing_date} | {report.headline}")

        if args.publish_notion or (
            args.notion_optional
            and NotionConfig.is_configured(db_env_var="NOTION_STOCKS_DATABASE_ID")
        ):
            notion_config = NotionConfig.from_env(db_env_var="NOTION_STOCKS_DATABASE_ID")
            page_url = publish_market_briefing_to_notion(report, quotes, headlines, notion_config)
            print(f"Notion 발행 완료: {page_url}")
        elif args.notion_optional:
            logger.info("Notion 환경 변수 미설정으로 발행을 건너뜁니다.")
    except (MarketBriefingError, NotionPublishError) as exc:
        logger.error("주식 모닝 요약 실행 실패: %s", exc)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
