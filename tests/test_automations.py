"""채용 레이더, 주식 모닝 요약, 데일리 코치 및 공용 Notion 퍼블리셔 단위 테스트."""

from __future__ import annotations

import importlib.util
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pytest

from semi_study.daily_coach import (
    generate_daily_coach_with_gemini,
    generate_sample_daily_coach,
    publish_daily_coach_to_notion,
    select_daily_topics,
)
from semi_study.gemini_helpers import AutomationHTTPMixinError
from semi_study.generator import KST
from semi_study.job_radar import (
    JobSourceConfig,
    evaluate_jobs_with_gemini,
    fetch_job_candidates,
    generate_sample_job_report,
    parse_greenhouse_jobs,
    parse_rss_jobs,
    parse_workday_jobs,
    publish_job_matches_to_notion,
)
from semi_study.market_briefing import (
    WatchTicker,
    build_sample_quotes_and_headlines,
    generate_sample_market_report,
    parse_news_rss,
    parse_yahoo_chart_quote,
    publish_market_briefing_to_notion,
    summarize_market_with_gemini,
)
from semi_study.notion_publisher import (
    NotionConfig,
    NotionPublishError,
    format_daily_page_title,
    publish_notion_page,
    query_recent_database_entries,
)


@dataclass
class _FakeResponse:
    """Gemini Interactions 목 응답 객체."""

    output_text: str | None


class _FakeInteractions:
    """Gemini Interactions API 목 구현체."""

    def __init__(self, output_text: str) -> None:
        self._output_text = output_text

    def create(
        self,
        *,
        model: str,
        input: str,
        system_instruction: str,
        response_format: dict[str, object],
    ) -> _FakeResponse:
        del model, input, system_instruction, response_format
        return _FakeResponse(output_text=self._output_text)


class _FakeClient:
    """GenAI 클라이언트 목 구현체."""

    def __init__(self, output_text: str) -> None:
        self.interactions = _FakeInteractions(output_text)


def _run_script_dry_run(filename: str) -> int:
    """scripts 디렉토리 내 CLI 스크립트를 로드해 --dry-run --notion-optional을 실행한다."""
    script_path = Path(__file__).resolve().parent.parent / "scripts" / filename
    spec = importlib.util.spec_from_file_location(script_path.stem, script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return int(module.main(["--dry-run", "--notion-optional"]))


def test_notion_config_override_and_query_dedup(monkeypatch: pytest.MonkeyPatch) -> None:
    """기능별 DB 환경 변수 우선순위와 기존 Notion 항목 중복 조회를 검증한다."""
    monkeypatch.setenv("NOTION_TOKEN", "secret_abc")
    monkeypatch.setenv("NOTION_DATABASE_ID", "11111111111111111111111111111111")
    monkeypatch.setenv("NOTION_JOBS_DATABASE_ID", "22222222222222222222222222222222")

    default_cfg = NotionConfig.from_env()
    jobs_cfg = NotionConfig.from_env(db_env_var="NOTION_JOBS_DATABASE_ID")
    stocks_cfg = NotionConfig.from_env(db_env_var="NOTION_STOCKS_DATABASE_ID")

    assert default_cfg.database_id == "11111111-1111-1111-1111-111111111111"
    assert jobs_cfg.database_id == "22222222-2222-2222-2222-222222222222"
    assert stocks_cfg.database_id == default_cfg.database_id

    def fake_executor(
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        payload: dict[str, object] | None,
        timeout: float,
    ) -> dict[str, object]:
        del url, headers, payload, timeout
        assert method == "POST"
        return {
            "results": [
                {
                    "properties": {
                        "이름": {"type": "title", "title": [{"plain_text": "기존 채용 공고"}]},
                        "링크": {"type": "url", "url": "https://example.com/jobs/1"},
                    }
                }
            ]
        }

    titles, urls = query_recent_database_entries(jobs_cfg, request_executor=fake_executor)
    assert "기존 채용 공고" in titles
    assert "https://example.com/jobs/1" in urls


def test_notion_page_id_creates_and_reuses_daily_page_and_db() -> None:
    """루트 페이지 ID 사용 시 날짜·요일별 페이지('YYYY-MM-DD (요일)')와 하위 DB를 자동 생성·재사용하는지 검증한다."""
    assert format_daily_page_title("2026-12-03") == "2026-12-03 (목)"
    created_schema = {
        "이름": {"type": "title", "title": {}},
        "날짜": {"type": "date", "date": {}},
        "유형": {"type": "select", "select": {}},
        "링크": {"type": "url", "url": {}},
    }
    daily_page_exists = False
    db_created = False
    calls: list[tuple[str, str]] = []

    def fake_executor(
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        payload: dict[str, object] | None,
        timeout: float,
    ) -> dict[str, object]:
        nonlocal daily_page_exists, db_created
        del headers, timeout
        calls.append((method, url))
        if method == "GET" and url.endswith("/databases/42b42a4d-d5ee-80ba-b68a-f53c8e53f9fb"):
            raise NotionPublishError(
                'Notion API 요청 실패 -> HTTP 400: {"code":"validation_error","message":"Provided ID is a page, not a database."}'
            )
        if method == "POST" and url.endswith(
            "/databases/42b42a4d-d5ee-80ba-b68a-f53c8e53f9fb/query"
        ):
            raise NotionPublishError(
                'Notion API 요청 실패 -> HTTP 400: {"code":"validation_error","message":"Provided ID is a page, not a database."}'
            )
        if method == "GET" and "/blocks/42b42a4d-d5ee-80ba-b68a-f53c8e53f9fb/children" in url:
            if daily_page_exists:
                return {
                    "results": [
                        {
                            "id": "daily-page-1",
                            "type": "child_page",
                            "child_page": {"title": "2026-12-03 (목)"},
                        }
                    ],
                    "has_more": False,
                }
            return {"results": [], "has_more": False}
        if method == "GET" and "/blocks/daily-page-1/children" in url:
            return {
                "results": [{"id": "child-db-999", "type": "child_database"}],
                "has_more": False,
            }
        if method == "GET" and url.endswith("/databases/child-db-999"):
            return {"id": "child-db-999", "properties": created_schema}
        if method == "POST" and url.endswith("/databases"):
            assert payload is not None
            assert payload["parent"] == {"type": "page_id", "page_id": "daily-page-1"}
            db_created = True
            return {"id": "child-db-999", "properties": created_schema}
        if method == "POST" and url.endswith("/databases/child-db-999/query"):
            return {
                "results": [
                    {
                        "properties": {
                            "이름": {"type": "title", "title": [{"plain_text": "기존 항목"}]},
                            "링크": {"type": "url", "url": "https://example.com/jobs/dup"},
                        }
                    }
                ]
            }
        if method == "POST" and url.endswith("/pages"):
            assert payload is not None
            parent = payload["parent"]
            if parent == {"type": "page_id", "page_id": "42b42a4d-d5ee-80ba-b68a-f53c8e53f9fb"}:
                daily_page_exists = True
                return {"id": "daily-page-1"}
            assert parent == {"database_id": "child-db-999"}
            return {"id": "row-abc", "url": "https://www.notion.so/row-abc"}
        raise AssertionError(f"예상치 못한 요청: {method} {url}")

    cfg = NotionConfig(token="secret_t", database_id="42b42a4dd5ee80bab68af53c8e53f9fb")
    first_url = publish_notion_page(
        cfg,
        title="첫 번째 항목",
        entry_date="2026-12-03",
        category="주식 모닝",
        blocks=[],
        request_executor=fake_executor,
    )
    assert first_url == "https://www.notion.so/row-abc"
    assert daily_page_exists and db_created

    # 같은 날짜로 두 번째 호출 시 새 일별 페이지나 새 DB를 중복 생성하지 않고 기존 child-db-999에 추가해야 한다.
    db_create_count_before = sum(1 for m, u in calls if m == "POST" and u.endswith("/databases"))
    second_url = publish_notion_page(
        cfg,
        title="두 번째 항목",
        entry_date="2026-12-03",
        category="AI 팁 & 영어",
        blocks=[],
        request_executor=fake_executor,
    )
    assert second_url == "https://www.notion.so/row-abc"
    db_create_count_after = sum(1 for m, u in calls if m == "POST" and u.endswith("/databases"))
    assert db_create_count_after == db_create_count_before == 1

    # 루트 페이지 기준 중복 URL 조회가 일별 페이지 내 DB까지 탐색하는지 검증한다.
    titles, urls = query_recent_database_entries(cfg, request_executor=fake_executor)
    assert "기존 항목" in titles
    assert "https://example.com/jobs/dup" in urls


def test_actions_healthcheck_reports_failed_steps() -> None:
    """check_actions_health.py가 실패한 워크플로우와 실패 단계를 정확히 탐지하는지 검증한다."""
    script_path = Path(__file__).resolve().parent.parent / "scripts" / "check_actions_health.py"
    spec = importlib.util.spec_from_file_location("check_actions_health", script_path)
    assert spec is not None and spec.loader is not None
    health_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(health_mod)

    runs_json = json.dumps(
        {
            "workflow_runs": [
                {
                    "id": 10,
                    "name": "Daily US & KR Market Briefing",
                    "status": "completed",
                    "conclusion": "failure",
                    "event": "schedule",
                    "created_at": "2026-12-03T21:18:00Z",
                    "html_url": "https://github.com/rkdtoqur1-lang/dawn/actions/runs/10",
                    "jobs_url": "https://api.github.com/repos/rkdtoqur1-lang/dawn/actions/runs/10/jobs",
                },
                {
                    "id": 9,
                    "name": "Daily Antigravity Tip & English Speaking",
                    "status": "completed",
                    "conclusion": "success",
                    "event": "schedule",
                    "created_at": "2026-12-03T21:11:00Z",
                    "html_url": "https://github.com/rkdtoqur1-lang/dawn/actions/runs/9",
                    "jobs_url": "",
                },
            ]
        }
    )
    jobs_json = json.dumps(
        {
            "jobs": [
                {
                    "name": "market-briefing",
                    "steps": [{"name": "Generate summary", "conclusion": "failure"}],
                }
            ]
        }
    )

    def fake_get(url: str, *, timeout: float) -> str:
        del timeout
        return jobs_json if url.endswith("/jobs") else runs_json

    all_ok, lines = health_mod.inspect_actions_health("rkdtoqur1-lang/dawn", fetcher=fake_get)
    assert all_ok is False
    joined = "\n".join(lines)
    assert "[FAIL] Daily US & KR Market Briefing" in joined
    assert "market-briefing -> Generate summary" in joined
    assert "[OK]   Daily Antigravity Tip & English Speaking" in joined


def test_job_radar_parsing_resilience_and_notion_publish() -> None:
    """채용 소스 파싱, 일부 소스 실패 내성, 중복 제외 및 Notion 발행을 검증한다."""
    gh_json = json.dumps(
        {
            "jobs": [
                {
                    "title": "Wafer Test Engineer (SiC MOSFET)",
                    "absolute_url": "https://boards.greenhouse.io/demo/jobs/1",
                    "location": {"name": "Seoul"},
                    "content": "<p>Wafer probe, ATE, Kelvin DC parametric test</p>",
                    "updated_at": "2026-12-02T00:00:00Z",
                }
            ]
        }
    )
    wd_payload: dict[str, object] = {
        "jobPostings": [
            {
                "title": "ATE Reliability Engineer",
                "externalPath": "/job/2",
                "locationsText": "Yongin",
                "postedOn": "Posted Today",
            }
        ]
    }
    rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>SK하이닉스 HBM 테스트 엔지니어 채용</title>
        <link>https://news.google.com/jobs/3</link>
        <description>HBM KGD 웨이퍼 테스트 경력 채용</description>
      </item>
    </channel></rss>"""

    assert len(parse_greenhouse_jobs(gh_json, "Demo (Greenhouse)")) == 1
    wd_src = JobSourceConfig(
        name="AMAT (Workday)",
        source_type="workday",
        url="https://amat.wd1.myworkdayjobs.com/wday/cxs/amat/External/jobs",
    )
    assert (
        parse_workday_jobs(wd_payload, wd_src)[0].apply_url
        == "https://amat.wd1.myworkdayjobs.com/External/job/2"
    )
    assert len(parse_rss_jobs(rss_xml, "KR RSS")) == 1

    sources = [
        JobSourceConfig(name="Broken", source_type="greenhouse", url="https://broken.invalid/gh"),
        JobSourceConfig(name="OK_GH", source_type="greenhouse", url="https://ok.invalid/gh"),
    ]

    def fake_get(url: str, *, timeout: float) -> str:
        del timeout
        if "broken" in url:
            raise AutomationHTTPMixinError("429 Too Many Requests")
        return gh_json

    candidates = fetch_job_candidates(
        sources,
        existing_urls={"https://already.seen/job"},
        http_get=fake_get,
    )
    assert len(candidates) == 1

    sample_report = generate_sample_job_report(candidates)
    evaluated = evaluate_jobs_with_gemini(
        candidates,
        client=_FakeClient(sample_report.model_dump_json()),
    )
    assert len(evaluated.matches) == 1

    posted_titles: list[str] = []

    def fake_notion(
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        payload: dict[str, object] | None,
        timeout: float,
    ) -> dict[str, object]:
        del url, headers, timeout
        if method == "GET":
            return {
                "properties": {
                    "이름": {"type": "title", "title": {}},
                    "유형": {"type": "select", "select": {}},
                    "링크": {"type": "url", "url": {}},
                }
            }
        assert payload is not None
        posted_titles.append(str(payload["properties"]))
        return {"id": "job-page-1", "url": "https://www.notion.so/job-page-1"}

    cfg = NotionConfig(token="secret_t", database_id="33333333333333333333333333333333")
    created = publish_job_matches_to_notion(
        evaluated,
        cfg,
        existing_urls=set(),
        request_executor=fake_notion,
    )
    assert created == ["https://www.notion.so/job-page-1"]
    assert len(posted_titles) == 1


def test_market_briefing_yahoo_quote_calculation_and_publish() -> None:
    """Yahoo Finance 장 마감/장중 가격 비교 로직과 Notion 발행을 검증한다."""
    # 장 마감 후: regularMarketTime 날짜 == 마지막 봉 날짜 -> 직전일(bars[-2]) 대비 등락률 계산
    closed_json = json.dumps(
        {
            "chart": {
                "result": [
                    {
                        "meta": {
                            "currency": "USD",
                            "regularMarketPrice": 150.0,
                            "regularMarketTime": 1796245200,  # 2026-12-02 UTC
                        },
                        "timestamp": [1796158800, 1796245200],  # 12-01, 12-02
                        "indicators": {"quote": [{"close": [100.0, 150.0]}]},
                    }
                ]
            }
        }
    )
    nvda = WatchTicker(symbol="NVDA", label="NVIDIA", market="US_STOCK")
    quote_closed = parse_yahoo_chart_quote(closed_json, nvda)
    assert quote_closed.prev_close == 100.0
    assert pytest.approx(quote_closed.change_pct, abs=0.01) == 50.0

    # 장중: regularMarketTime 날짜 > 마지막 봉 날짜 -> 마지막 봉(bars[-1]) 대비 등락률 계산
    intraday_json = json.dumps(
        {
            "chart": {
                "result": [
                    {
                        "meta": {
                            "currency": "USD",
                            "regularMarketPrice": 110.0,
                            "regularMarketTime": 1796331600,  # 2026-12-03 UTC
                        },
                        "timestamp": [1796158800, 1796245200],  # 12-01, 12-02
                        "indicators": {"quote": [{"close": [90.0, 100.0]}]},
                    }
                ]
            }
        }
    )
    quote_live = parse_yahoo_chart_quote(intraday_json, nvda)
    assert quote_live.prev_close == 100.0
    assert pytest.approx(quote_live.change_pct, abs=0.01) == 10.0

    rss_xml = """<rss><channel><item><title>SOX rallies 2%</title><link>https://news.example/1</link><source>Wire</source></item></channel></rss>"""
    headlines = parse_news_rss(rss_xml, region="US")
    assert len(headlines) == 1

    quotes, sample_news = build_sample_quotes_and_headlines()
    sample_report = generate_sample_market_report(quotes)
    summarized = summarize_market_with_gemini(
        quotes,
        sample_news,
        client=_FakeClient(sample_report.model_dump_json()),
    )
    assert summarized.briefing_date

    def fake_notion(
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        payload: dict[str, object] | None,
        timeout: float,
    ) -> dict[str, object]:
        del url, headers, payload, timeout
        if method == "GET":
            return {"properties": {"Name": {"type": "title", "title": {}}}}
        return {"id": "mkt-1", "url": "https://www.notion.so/mkt-1"}

    cfg = NotionConfig(token="secret_t", database_id="44444444444444444444444444444444")
    page_url = publish_market_briefing_to_notion(
        summarized,
        quotes,
        sample_news,
        cfg,
        request_executor=fake_notion,
    )
    assert page_url == "https://www.notion.so/mkt-1"


def test_daily_coach_rotation_and_notion_publish() -> None:
    """데일리 Antigravity 팁·영어 스피킹 주제 순환 및 Notion 발행을 검증한다."""
    ref_day1 = datetime(2026, 12, 3, 7, 15, tzinfo=KST)
    ref_day2 = datetime(2026, 12, 4, 7, 15, tzinfo=KST)
    assert select_daily_topics(reference_date=ref_day1) != select_daily_topics(
        reference_date=ref_day2
    )

    sample = generate_sample_daily_coach(day_index=1, reference_date=ref_day1)
    generated = generate_daily_coach_with_gemini(
        day_index=1,
        client=_FakeClient(sample.model_dump_json()),
        reference_date=ref_day1,
    )
    assert generated.coach_date == "2026-12-03"

    captured_blocks: list[object] = []

    def fake_notion(
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        payload: dict[str, object] | None,
        timeout: float,
    ) -> dict[str, object]:
        del url, headers, timeout
        if method == "GET":
            return {
                "properties": {
                    "이름": {"type": "title", "title": {}},
                    "유형": {"type": "select", "select": {}},
                }
            }
        assert payload is not None
        children = payload.get("children")
        if isinstance(children, list):
            captured_blocks.extend(children)
        return {"id": "coach-1", "url": "https://www.notion.so/coach-1"}

    cfg = NotionConfig(token="secret_t", database_id="55555555555555555555555555555555")
    page_url = publish_daily_coach_to_notion(generated, cfg, request_executor=fake_notion)
    assert page_url == "https://www.notion.so/coach-1"
    assert any(isinstance(b, dict) and b.get("type") == "code" for b in captured_blocks)


@pytest.mark.parametrize(
    "script_name",
    [
        "run_job_radar.py",
        "generate_market_briefing.py",
        "generate_daily_coach.py",
    ],
)
def test_automation_clis_dry_run_without_notion(
    script_name: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """모든 신규 CLI 스크립트가 Notion 미설정 상태에서도 --dry-run --notion-optional로 정상 종료하는지 검증한다."""
    monkeypatch.delenv("NOTION_TOKEN", raising=False)
    monkeypatch.delenv("NOTION_API_KEY", raising=False)
    monkeypatch.delenv("NOTION_DATABASE_ID", raising=False)
    monkeypatch.delenv("NOTION_JOBS_DATABASE_ID", raising=False)
    monkeypatch.delenv("NOTION_STOCKS_DATABASE_ID", raising=False)
    monkeypatch.delenv("NOTION_DAILY_DATABASE_ID", raising=False)

    assert _run_script_dry_run(script_name) == 0
