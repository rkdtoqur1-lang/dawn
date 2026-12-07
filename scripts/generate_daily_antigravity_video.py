"""매일 새로운 Antigravity 활용 영상(MP4 · VTT · 포스터)을 생성해 카탈로그에 등록하는 CLI."""

from __future__ import annotations

import argparse
import logging
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from semi_study.antigravity_generator import (  # noqa: E402
    AntigravityGenerationError,
    build_lesson_record,
    ensure_seed_catalog,
    generate_lesson_draft_with_gemini,
    generate_sample_antigravity_draft,
    has_today_lesson,
    load_antigravity_catalog,
    save_antigravity_catalog,
    select_target_topic,
    synthesize_scene_tts,
)
from semi_study.antigravity_video import (  # noqa: E402
    VideoRenderError,
    render_antigravity_lesson_video,
)

DEFAULT_STUDY_SITE_DIR = PROJECT_ROOT / "study-site"
DEFAULT_CATALOG_PATH = DEFAULT_STUDY_SITE_DIR / "antigravity-lessons.json"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """CLI 명령행 인자를 파싱한다."""
    parser = argparse.ArgumentParser(
        description="다음 Antigravity 실전 영상 강좌(MP4)를 생성하고 카탈로그에 저장합니다."
    )
    parser.add_argument(
        "--site-dir",
        type=Path,
        default=DEFAULT_STUDY_SITE_DIR,
        help="GitHub Pages 루트 디렉토리 (기본값: study-site)",
    )
    parser.add_argument(
        "--catalog",
        type=Path,
        default=None,
        help="카탈로그 JSON 경로 (기본값: <site-dir>/antigravity-lessons.json)",
    )
    parser.add_argument(
        "--lesson-number",
        type=int,
        default=None,
        help="특정 강좌 번호 지정 (생략 시 다음 미완료 강좌 자동 선택)",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="텍스트 대본 생성용 Gemini 모델명",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Gemini API 호출 없이 샘플 대본·무음 오디오로 렌더링 테스트",
    )
    parser.add_argument(
        "--skip-if-today-exists",
        action="store_true",
        help="오늘(KST) 이미 새 강좌가 생성되어 있으면 건너뜀 (백업 크론 중복 방지)",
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
    catalog_path: Path = args.catalog or (args.site_dir / "antigravity-lessons.json")

    try:
        catalog = ensure_seed_catalog(load_antigravity_catalog(catalog_path))
        if args.lesson_number is None and args.skip_if_today_exists and has_today_lesson(catalog):
            save_antigravity_catalog(catalog, catalog_path)
            print("스킵: 오늘(KST) Antigravity 영상 강좌가 이미 생성되어 있습니다.")
            return 0

        topic = select_target_topic(catalog, lesson_number=args.lesson_number)
        logger.info("생성 대상: %02d강 — %s", topic.lesson_number, topic.title)

        draft = (
            generate_sample_antigravity_draft(topic)
            if args.dry_run
            else generate_lesson_draft_with_gemini(topic, model=args.model)
        )

        video_rel = f"assets/videos/lesson-{topic.lesson_number:02d}.mp4"
        vtt_rel = f"assets/videos/lesson-{topic.lesson_number:02d}.vtt"
        poster_rel = f"assets/videos/lesson-{topic.lesson_number:02d}-poster.jpg"

        with tempfile.TemporaryDirectory() as audio_tmp:
            wav_paths = synthesize_scene_tts(draft.scenes, Path(audio_tmp), dry_run=args.dry_run)
            duration_sec, chapters = render_antigravity_lesson_video(
                topic,
                draft,
                wav_paths,
                out_mp4=args.site_dir / video_rel,
                out_vtt=args.site_dir / vtt_rel,
                out_poster=args.site_dir / poster_rel,
            )

        record = build_lesson_record(
            topic,
            draft,
            duration_sec=duration_sec,
            video_rel_path=video_rel,
            vtt_rel_path=vtt_rel,
            poster_rel_path=poster_rel,
            chapters=chapters,
        )
        catalog.lessons = [
            item for item in catalog.lessons if item.lesson_number != record.lesson_number
        ]
        catalog.lessons.append(record)
        save_antigravity_catalog(catalog, catalog_path)
    except (AntigravityGenerationError, VideoRenderError) as exc:
        logger.error("Antigravity 일일 영상 생성 실패: %s", exc)
        return 1

    print(
        f"생성 완료: {record.lesson_number:02d}강 — {record.title} "
        f"({record.duration_sec:.1f}s -> {record.video_path})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
