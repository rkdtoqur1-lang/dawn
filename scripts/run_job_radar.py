"""반도체·테스트 채용 공고를 수집해 적합도 평가 후 Notion에 발행하는 CLI."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from semi_study.job_radar import (  # noqa: E402
    JobRadarError,
    evaluate_jobs_with_gemini,
    fetch_job_candidates,
    generate_sample_job_report,
    load_job_sources,
    publish_job_matches_to_notion,
)
from semi_study.notion_publisher import (  # noqa: E402
    NotionConfig,
    NotionPublishError,
    query_recent_database_entries,
)

DEFAULT_LOCAL_SOURCES = PROJECT_ROOT / "config" / "job_targets.local.json"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """CLI 명령행 인자를 파싱한다."""
    parser = argparse.ArgumentParser(
        description="반도체·테스트 채용 공고를 필터링해 적합 공고만 Notion에 등록합니다."
    )
    parser.add_argument(
        "--sources",
        type=Path,
        default=DEFAULT_LOCAL_SOURCES,
        help="로컬 채용 소스 JSON 경로 (기본값: config/job_targets.local.json)",
    )
    parser.add_argument(
        "--min-fit-score",
        type=int,
        default=65,
        help="Notion 발행 최소 적합도 점수 (기본값: 65)",
    )
    parser.add_argument(
        "--max-candidates",
        type=int,
        default=15,
        help="Gemini 평가에 전달할 최대 후보 공고 수 (기본값: 15)",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="사용할 Gemini 모델명",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Gemini API 호출 없이 샘플 공고 평가 결과 확인",
    )
    parser.add_argument(
        "--live-fetch",
        action="store_true",
        help="--dry-run에서도 실제 채용 소스를 조회해 후보를 확인",
    )
    parser.add_argument(
        "--publish-notion",
        action="store_true",
        help="Notion 환경 변수를 필수로 요구하며 발행",
    )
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
        notion_config: NotionConfig | None = None
        existing_urls: set[str] = set()
        if args.publish_notion or (
            args.notion_optional
            and NotionConfig.is_configured(db_env_var="NOTION_JOBS_DATABASE_ID")
        ):
            notion_config = NotionConfig.from_env(db_env_var="NOTION_JOBS_DATABASE_ID")
            existing_urls = query_recent_database_entries(notion_config)[1]

        if args.dry_run and not args.live_fetch:
            report = generate_sample_job_report()
        else:
            sources = load_job_sources(args.sources)
            candidates = fetch_job_candidates(
                sources,
                existing_urls=existing_urls,
                max_candidates=args.max_candidates,
            )
            if not candidates:
                print("신규 적합 후보 공고가 없습니다.")
                return 0
            report = (
                generate_sample_job_report(candidates)
                if args.dry_run
                else evaluate_jobs_with_gemini(candidates, model=args.model)
            )

        recommended = [
            match
            for match in report.matches
            if match.is_recommended and match.fit_score >= args.min_fit_score
        ]
        print(
            f"평가 완료: 후보 {report.evaluated_count}건 중 조건 부합 {len(recommended)}건 ({report.checked_date})"
        )
        for item in recommended:
            print(f"  - [{item.fit_score}점] {item.company} | {item.title} -> {item.apply_url}")

        if notion_config is not None:
            created = publish_job_matches_to_notion(
                report,
                notion_config,
                min_fit_score=args.min_fit_score,
                existing_urls=existing_urls,
            )
            print(f"Notion 등록 완료: {len(created)}건")
        elif args.notion_optional:
            logger.info("Notion 환경 변수 미설정으로 발행을 건너뜁니다.")
    except (JobRadarError, NotionPublishError) as exc:
        logger.error("맞춤 채용 레이더 실행 실패: %s", exc)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
