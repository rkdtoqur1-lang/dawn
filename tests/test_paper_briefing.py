"""주간 반도체 논문 브리핑(paper_briefing.py) 및 Notion 발행(notion_publisher.py) 단위 테스트."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pytest

from semi_study.generator import KST
from semi_study.notion_publisher import (
    NotionConfig,
    NotionPublishError,
    build_briefing_blocks,
    build_notion_properties,
    normalize_notion_id,
    publish_briefing_to_notion,
)
from semi_study.paper_briefing import (
    PaperBriefingError,
    PaperInsight,
    WeeklyPaperBriefing,
    analyze_papers_with_gemini,
    build_sample_candidates,
    collect_seen_arxiv_ids,
    fetch_weekly_candidates,
    filter_recent_candidates,
    generate_sample_briefing,
    parse_arxiv_feed,
    save_briefing_markdown,
)

SAMPLE_ATOM_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
  <entry>
    <id>http://arxiv.org/abs/2612.11111v2</id>
    <published>2026-12-01T10:00:00Z</published>
    <title>Gate Oxide Reliability and V_th Instability in 4H-SiC MOSFETs</title>
    <summary>We investigate D_it and gate oxide reliability during wafer-level HTGB screening.</summary>
    <author><name>A. Kim</name></author>
    <link rel="alternate" type="text/html" href="https://arxiv.org/abs/2612.11111"/>
    <link title="pdf" rel="related" type="application/pdf" href="https://arxiv.org/pdf/2612.11111"/>
    <category term="cond-mat.mtrl-sci"/>
  </entry>
  <entry>
    <id>http://arxiv.org/abs/2611.22222v1</id>
    <published>2026-11-23T08:00:00Z</published>
    <title>HBM4 Hybrid Bonding TSV Defect Screening via Dynamic PAT</title>
    <summary>Known Good Die screening using DPAT for HBM4 DRAM stacks.</summary>
    <author><name>B. Lee</name></author>
    <category term="physics.app-ph"/>
  </entry>
  <entry>
    <id>http://arxiv.org/abs/2612.33333v1</id>
    <published>2026-12-02T12:00:00Z</published>
    <title>Optical Properties of Organic Dye Thin Films</title>
    <summary>Fluorescence spectroscopy of polymer layers under visible light.</summary>
    <author><name>C. Park</name></author>
    <category term="cond-mat.mtrl-sci"/>
  </entry>
</feed>
"""


@dataclass
class _FakeResponse:
    """Gemini Interactions 목 응답 객체."""

    output_text: str | None


class _FakeInteractions:
    """Gemini Interactions API 목 구현체."""

    def __init__(self, responses: list[str | Exception]) -> None:
        self._responses = list(responses)
        self.called_models: list[str] = []

    def create(
        self,
        *,
        model: str,
        input: str,
        system_instruction: str,
        response_format: dict[str, object],
    ) -> _FakeResponse:
        del input, system_instruction, response_format
        self.called_models.append(model)
        current = self._responses.pop(0)
        if isinstance(current, Exception):
            raise current
        return _FakeResponse(output_text=current)


class _FakeClient:
    """GenAI 클라이언트 목 구현체."""

    def __init__(self, responses: list[str | Exception]) -> None:
        self.interactions = _FakeInteractions(responses)


def test_parse_arxiv_feed_and_filter_seen_papers(tmp_path: Path) -> None:
    """arXiv Atom XML 파싱, 키워드 점수 산정, 기간/중복 필터링을 검증한다."""
    papers = parse_arxiv_feed(SAMPLE_ATOM_XML)
    assert len(papers) == 3
    assert papers[0].arxiv_id == "2612.11111"
    assert papers[0].relevance_score > papers[2].relevance_score
    assert papers[2].relevance_score == 0

    existing_md = tmp_path / "2026-11-30_weekly_briefing.md"
    existing_md.write_text("참고: https://arxiv.org/abs/2612.11111", encoding="utf-8")
    seen_ids = collect_seen_arxiv_ids(tmp_path)
    assert "2612.11111" in seen_ids

    ref_date = datetime(2026, 12, 3, 7, 0, tzinfo=KST)
    # 7일 이내에는 2612.11111이 이미 seen 처리되어 0편이므로, fetch_weekly_candidates가 14일로 자동 확장해 2611.22222를 반환한다.
    strict_7d = filter_recent_candidates(
        papers,
        lookback_days=7,
        seen_ids=seen_ids,
        reference_date=ref_date,
    )
    assert strict_7d == []

    expanded = fetch_weekly_candidates(
        briefings_dir=tmp_path,
        lookback_days=7,
        http_get=lambda url, *, timeout: SAMPLE_ATOM_XML,
        reference_date=ref_date,
    )
    assert [item.arxiv_id for item in expanded] == ["2611.22222"]


def test_analyze_papers_with_gemini_fallback_and_markdown_save(tmp_path: Path) -> None:
    """503 모델 폴백 및 Markdown 저장 결과를 검증한다."""
    candidates = build_sample_candidates()
    ref_date = datetime(2026, 12, 7, 7, 0, tzinfo=KST)
    sample = generate_sample_briefing(candidates, reference_date=ref_date)

    fake_client = _FakeClient(
        responses=[
            RuntimeError("503 SERVICE_UNAVAILABLE"),
            sample.model_dump_json(),
        ]
    )
    result = analyze_papers_with_gemini(
        candidates,
        model="gemini-4-argon",
        client=fake_client,
        reference_date=ref_date,
    )

    assert len(fake_client.interactions.called_models) == 2
    assert result.briefing_date == "2026-12-07"
    assert result.candidate_count == 2

    saved_path = save_briefing_markdown(result, tmp_path)
    assert saved_path.exists()
    content = saved_path.read_text(encoding="utf-8")
    assert "금주의 핵심 총평" in content
    assert "https://arxiv.org/abs/2612.00101" in content


def test_analyze_papers_raises_on_empty_candidates() -> None:
    """후보 논문이 비어 있을 때 PaperBriefingError가 발생하는지 검증한다."""
    with pytest.raises(PaperBriefingError):
        analyze_papers_with_gemini([])


def test_normalize_notion_id_accepts_url_uuid_and_hex() -> None:
    """Notion URL, 하이픈 UUID, 32자리 16진수 문자열이 동일하게 정규화되는지 검증한다."""
    expected = "12345678-90ab-cdef-1234-567890abcdef"
    assert normalize_notion_id("1234567890ABCDEF1234567890abcdef") == expected
    assert normalize_notion_id(expected.upper()) == expected
    assert (
        normalize_notion_id(
            "https://www.notion.so/myteam/Paper-Briefing-1234567890abcdef1234567890abcdef?v=999"
        )
        == expected
    )

    with pytest.raises(NotionPublishError):
        normalize_notion_id("not-a-valid-notion-id")


def test_publish_briefing_to_notion_maps_korean_schema_and_chunks_blocks() -> None:
    """한국어 제목 컬럼('이름') 자동 매핑 및 100개 초과 블록 분할 전송을 검증한다."""
    many_papers = [
        PaperInsight(
            arxiv_id=f"2612.000{idx:02d}",
            title=f"SiC Gate Oxide Study {idx}",
            korean_title=f"SiC 게이트 산화막 연구 {idx}",
            topic_group="SiC · Power",
            published_date="2026-12-01",
            source_url=f"https://arxiv.org/abs/2612.000{idx:02d}",
            pdf_url=f"https://arxiv.org/pdf/2612.000{idx:02d}",
            keywords=["SiC, MOSFET", "D_it"],
            five_line_summary=[
                "[문제/배경] 1",
                "[공정→물성] 2",
                "[테스트/신뢰성 영향] 3",
                "[핵심 수치/결과] 4",
                "[엔지니어 시사점] 5",
            ],
        )
        for idx in range(15)
    ]
    briefing = WeeklyPaperBriefing(
        briefing_date="2026-12-07",
        week_label="2026-W50",
        lookback_days=7,
        candidate_count=15,
        weekly_takeaway="금주 총평 테스트",
        papers=many_papers,
    )

    schema_props: dict[str, object] = {
        "이름": {"id": "title", "type": "title", "title": {}},
        "날짜": {"id": "date", "type": "date", "date": {}},
        "태그": {"id": "tags", "type": "multi_select", "multi_select": {}},
        "유형": {"id": "type", "type": "select", "select": {}},
        "링크": {"id": "url", "type": "url", "url": {}},
    }
    props_payload = build_notion_properties(
        briefing,
        schema_props,
        reference_url="https://github.com/user/repo/tree/main/knowledge/briefings",
    )
    assert "이름" in props_payload
    assert "날짜" in props_payload
    # 쉼표(,)가 포함된 태그명이 공백으로 정규화되는지 확인한다.
    tags_value = props_payload["태그"]
    assert isinstance(tags_value, dict)
    multi = tags_value["multi_select"]
    assert isinstance(multi, list)
    assert all("," not in str(item) for item in multi)

    blocks = build_briefing_blocks(briefing)
    assert len(blocks) > 100

    recorded_calls: list[tuple[str, str, dict[str, object] | None]] = []

    def fake_executor(
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        payload: dict[str, object] | None,
        timeout: float,
    ) -> dict[str, object]:
        del headers, timeout
        recorded_calls.append((method, url, payload))
        if method == "GET":
            return {"object": "database", "properties": schema_props}
        if method == "POST":
            return {"id": "page-123", "url": "https://www.notion.so/page-123"}
        return {"object": "list"}

    config = NotionConfig(
        token="secret_test_token",
        database_id="1234567890abcdef1234567890abcdef",
    )
    page_url = publish_briefing_to_notion(briefing, config, request_executor=fake_executor)

    assert page_url == "https://www.notion.so/page-123"
    assert [call[0] for call in recorded_calls] == ["GET", "POST", "PATCH"]
    post_payload = recorded_calls[1][2]
    patch_payload = recorded_calls[2][2]
    assert post_payload is not None
    assert patch_payload is not None
    post_children = post_payload["children"]
    patch_children = patch_payload["children"]
    assert isinstance(post_children, list)
    assert isinstance(patch_children, list)
    assert len(post_children) == 100
    assert len(patch_children) == len(blocks) - 100


def test_notion_config_from_env_raises_when_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Notion 환경 변수가 누락되면 NotionPublishError가 발생하는지 검증한다."""
    monkeypatch.delenv("NOTION_TOKEN", raising=False)
    monkeypatch.delenv("NOTION_API_KEY", raising=False)
    monkeypatch.delenv("NOTION_DATABASE_ID", raising=False)

    assert not NotionConfig.is_configured()
    with pytest.raises(NotionPublishError):
        NotionConfig.from_env()


def test_weekly_briefing_cli_dry_run_writes_markdown(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CLI --dry-run 실행 시 Markdown 파일이 생성되고 Notion 미설정 시 정상 스킵되는지 검증한다."""
    import importlib.util

    script_path = Path(__file__).resolve().parent.parent / "scripts" / "generate_weekly_briefing.py"
    spec = importlib.util.spec_from_file_location("generate_weekly_briefing", script_path)
    assert spec is not None and spec.loader is not None
    cli_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli_module)

    monkeypatch.delenv("NOTION_TOKEN", raising=False)
    monkeypatch.delenv("NOTION_API_KEY", raising=False)
    monkeypatch.delenv("NOTION_DATABASE_ID", raising=False)

    exit_code = cli_module.main(
        [
            "--output-dir",
            str(tmp_path),
            "--dry-run",
            "--notion-optional",
        ]
    )
    assert exit_code == 0
    generated_files = list(tmp_path.glob("*_weekly_briefing.md"))
    assert len(generated_files) == 1
    assert "금주의 핵심 총평" in generated_files[0].read_text(encoding="utf-8")
