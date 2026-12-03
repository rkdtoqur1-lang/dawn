"""매주 월요일 아침 반도체·SiC·메모리 논문 브리핑을 생성해 knowledge/ 및 Notion에 발행하는 CLI."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from semi_study.notion_publisher import (  # noqa: E402
    NotionConfig,
    NotionPublishError,
    publish_briefing_to_notion,
)
from semi_study.paper_briefing import (  # noqa: E402
    PaperBriefingError,
    analyze_papers_with_gemini,
    build_sample_candidates,
    fetch_weekly_candidates,
    generate_sample_briefing,
    save_briefing_markdown,
)

DEFAULT_BRIEFINGS_DIR = PROJECT_ROOT / "knowledge" / "briefings"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """CLI 명령행 인자를 파싱한다.

    Args:
        argv: 테스트 시 주입할 인자 목록.

    Returns:
        파싱된 argparse.Namespace 객체.
    """
    parser = argparse.ArgumentParser(
        description="arXiv 반도체·SiC·메모리 논문을 수집·요약해 Markdown 저장 및 Notion 발행을 수행합니다."
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_BRIEFINGS_DIR,
        help="주간 브리핑 Markdown 저장 디렉토리 (기본값: knowledge/briefings)",
    )
    parser.add_argument(
        "--lookback-days",
        type=int,
        default=7,
        help="최근 며칠 이내의 논문을 수집할지 지정 (기본값: 7)",
    )
    parser.add_argument(
        "--max-papers",
        type=int,
        default=5,
        help="최종 브리핑에 포함할 최대 논문 수 (기본값: 5)",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="사용할 Gemini 모델명 (기본값: GEMINI_MODEL 환경변수 또는 gemini-4-argon)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Gemini API 호출 없이 샘플 요약으로 Markdown/파이프라인을 검증",
    )
    parser.add_argument(
        "--live-arxiv",
        action="store_true",
        help="--dry-run에서도 실제 arXiv API를 조회해 최신 후보로 미리보기 생성",
    )
    parser.add_argument(
        "--publish-notion",
        action="store_true",
        help="NOTION_TOKEN과 NOTION_DATABASE_ID를 필수로 요구하며 Notion에 발행",
    )
    parser.add_argument(
        "--notion-optional",
        action="store_true",
        help="Notion 환경 변수가 설정되어 있을 때만 Notion 발행을 수행",
    )
    parser.add_argument(
        "--reference-url",
        type=str,
        default="",
        help="Notion 페이지 URL 속성에 기록할 GitHub 저장소/PR 링크 (선택)",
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
    logger = logging.getLogger(__name__)

    try:
        if args.dry_run and not args.live_arxiv:
            candidates = build_sample_candidates()
        else:
            candidates = fetch_weekly_candidates(
                briefings_dir=args.output_dir,
                lookback_days=args.lookback_days,
                max_candidates=max(args.max_papers * 2, 10),
            )

        if not candidates:
            logger.info("새로 브리핑할 관련 arXiv 논문이 없어 종료합니다.")
            print("스킵: 금주 신규 관련 논문이 없습니다.")
            return 0

        briefing = (
            generate_sample_briefing(
                candidates,
                max_papers=args.max_papers,
                lookback_days=args.lookback_days,
            )
            if args.dry_run
            else analyze_papers_with_gemini(
                candidates,
                max_papers=args.max_papers,
                lookback_days=args.lookback_days,
                model=args.model,
            )
        )

        saved_path = save_briefing_markdown(briefing, args.output_dir)
        print(f"Markdown 저장 완료: {saved_path} ({len(briefing.papers)}편)")

        should_publish_notion = args.publish_notion or (
            args.notion_optional and NotionConfig.is_configured()
        )
        if should_publish_notion:
            notion_config = NotionConfig.from_env()
            page_url = publish_briefing_to_notion(
                briefing,
                notion_config,
                reference_url=args.reference_url,
            )
            print(f"Notion 발행 완료: {page_url}")
        elif args.notion_optional:
            logger.info("NOTION_TOKEN 또는 NOTION_DATABASE_ID 미설정으로 Notion 발행을 건너뜁니다.")
    except (PaperBriefingError, NotionPublishError) as exc:
        logger.error("주간 논문 브리핑 처리 실패: %s", exc)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
