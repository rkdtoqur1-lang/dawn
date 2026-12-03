"""GitHub Actions(rkdtoqur1-lang/dawn) 최신 실행 상태를 점검하고 실패 워크플로우를 진단하는 CLI."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from semi_study.gemini_helpers import TextFetcherProtocol  # noqa: E402

DEFAULT_REPO = "rkdtoqur1-lang/dawn"
GITHUB_API_BASE = "https://api.github.com"
KST = timezone(timedelta(hours=9))
EXPECTED_WORKFLOWS: tuple[str, ...] = (
    "Daily Semi & Test Visual Lesson",
    "Weekly Semi Paper Briefing",
    "Daily Antigravity Tip & English Speaking",
    "Semi Job Radar",
    "Daily US & KR Market Briefing",
)


def _fetch_github_json(url: str, *, timeout: float = 20.0) -> str:
    """GitHub REST API에서 JSON 문자열을 조회한다."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "semi-study-hub-watchdog/1.0",
            "Accept": "application/vnd.github+json",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw: bytes = resp.read()
            return raw.decode("utf-8", errors="replace")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"GitHub API 조회 실패 ({url}): {exc}") from exc


def _to_kst_str(iso_utc: str) -> str:
    """ISO-8601 UTC 타임스탬프를 KST 문자열로 변환한다."""
    if not iso_utc:
        return "-"
    try:
        parsed = datetime.fromisoformat(iso_utc.replace("Z", "+00:00"))
        return parsed.astimezone(KST).strftime("%Y-%m-%d %H:%M KST")
    except ValueError:
        return iso_utc


def summarize_latest_runs(
    runs_json: str,
    *,
    expected_workflows: tuple[str, ...] = EXPECTED_WORKFLOWS,
) -> list[dict[str, object]]:
    """워크플로우별 가장 최근 실행 결과를 추린다."""
    payload = json.loads(runs_json)
    runs = payload.get("workflow_runs", []) if isinstance(payload, dict) else []
    latest_by_name: dict[str, dict[str, object]] = {}

    for run in runs:
        if not isinstance(run, dict):
            continue
        name = str(run.get("name", "")).strip()
        if not name or name in latest_by_name:
            continue
        latest_by_name[name] = {
            "id": run.get("id"),
            "name": name,
            "status": str(run.get("status", "")),
            "conclusion": str(run.get("conclusion") or "running"),
            "event": str(run.get("event", "")),
            "created_at_kst": _to_kst_str(str(run.get("created_at", ""))),
            "html_url": str(run.get("html_url", "")),
            "jobs_url": str(run.get("jobs_url", "")),
        }

    ordered: list[dict[str, object]] = []
    for wf_name in expected_workflows:
        if wf_name in latest_by_name:
            ordered.append(latest_by_name[wf_name])
        else:
            ordered.append(
                {
                    "id": None,
                    "name": wf_name,
                    "status": "never_run",
                    "conclusion": "never_run",
                    "event": "-",
                    "created_at_kst": "-",
                    "html_url": "",
                    "jobs_url": "",
                }
            )
    return ordered


def extract_failed_steps(jobs_json: str) -> list[str]:
    """GitHub Actions jobs JSON에서 실패한 Job/Step 이름을 추출한다."""
    payload = json.loads(jobs_json)
    jobs = payload.get("jobs", []) if isinstance(payload, dict) else []
    failed_items: list[str] = []
    for job in jobs:
        if not isinstance(job, dict):
            continue
        job_name = str(job.get("name", "unknown"))
        steps = job.get("steps", [])
        if isinstance(steps, list):
            for step in steps:
                if isinstance(step, dict) and step.get("conclusion") == "failure":
                    failed_items.append(f"{job_name} -> {step.get('name', 'step')}")
    return failed_items


def inspect_actions_health(
    repo: str = DEFAULT_REPO,
    *,
    fetcher: TextFetcherProtocol | None = None,
) -> tuple[bool, list[str]]:
    """저장소의 최신 워크플로우 상태를 점검하고 (모두 정상 여부, 리포트 줄 목록)을 반환한다."""
    http_get = fetcher or _fetch_github_json
    runs_url = f"{GITHUB_API_BASE}/repos/{repo}/actions/runs?per_page=25"
    runs_json = http_get(runs_url, timeout=20.0)
    summaries = summarize_latest_runs(runs_json)

    lines: list[str] = [f"[GitHub Actions 점검] {repo}"]
    has_failure = False

    for entry in summaries:
        name = str(entry["name"])
        conclusion = str(entry["conclusion"])
        created = str(entry["created_at_kst"])
        html_url = str(entry["html_url"])

        if conclusion in ("failure", "timed_out"):
            has_failure = True
            failed_steps: list[str] = []
            jobs_url = str(entry["jobs_url"])
            if jobs_url:
                try:
                    failed_steps = extract_failed_steps(http_get(jobs_url, timeout=20.0))
                except Exception as exc:
                    failed_steps = [f"jobs 조회 오류: {exc}"]
            step_detail = f" ({', '.join(failed_steps)})" if failed_steps else ""
            lines.append(f"- [FAIL] {name} | {created}{step_detail} | {html_url}")
        elif conclusion == "never_run":
            lines.append(f"- [WAIT] {name} | 아직 실행 기록 없음")
        elif conclusion == "success":
            lines.append(f"- [OK]   {name} | {created}")
        else:
            lines.append(f"- [{conclusion.upper()}] {name} | {created} | {html_url}")

    return (not has_failure), lines


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """CLI 명령행 인자를 파싱한다."""
    parser = argparse.ArgumentParser(
        description="GitHub Actions 워크플로우 최신 실행 상태를 점검하고 실패 건을 보고합니다."
    )
    parser.add_argument("--repo", type=str, default=DEFAULT_REPO, help="owner/repo 형식 저장소명")
    parser.add_argument(
        "--fail-on-error",
        action="store_true",
        help="실패한 워크플로우가 있으면 종료 코드 2를 반환",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI 메인 엔트리포인트."""
    args = parse_args(argv)
    try:
        all_ok, report_lines = inspect_actions_health(args.repo)
    except Exception as exc:
        print(f"점검 실패: {exc}", file=sys.stderr)
        return 1

    print("\n".join(report_lines))
    if args.fail_on_error and not all_ok:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
