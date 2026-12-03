"""미국·한국 증시 시세와 반도체 섹터 뉴스를 수집·요약해 Notion에 발행하는 모듈."""

from __future__ import annotations

import json
import logging
import os
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from semi_study.gemini_helpers import (
    AutomationHTTPMixinError,
    GenAIClientProtocol,
    TextFetcherProtocol,
    call_structured_gemini,
    fetch_url_text,
)
from semi_study.generator import KST
from semi_study.notion_publisher import (
    NotionConfig,
    NotionPublishError,
    NotionRequestExecutor,
    make_bullet_block,
    make_callout_block,
    make_divider_block,
    make_heading2_block,
    make_paragraph_block,
    publish_notion_page,
)

LOGGER = logging.getLogger(__name__)
YAHOO_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=5d&interval=1d"
REQUEST_TIMEOUT_SEC = 20.0

US_NEWS_RSS_URL = (
    "https://news.google.com/rss/search?"
    "q=(%22semiconductor%22+OR+NVDA+OR+%22Philadelphia+Semiconductor%22+OR+%22SiC%22)+stock+when:2d"
    "&hl=en-US&gl=US&ceid=US:en"
)
KR_NEWS_RSS_URL = (
    "https://news.google.com/rss/search?"
    "q=(%EC%BD%94%EC%8A%A4%ED%94%BC+OR+%EC%82%BC%EC%84%B1%EC%A0%84%EC%9E%90+OR+SK%ED%95%98%EC%9D%B4%EB%8B%89%EC%8A%A4+OR+%EB%B0%98%EB%8F%84%EC%B2%B4%EC%A3%BC)+when:2d"
    "&hl=ko&gl=KR&ceid=KR:ko"
)

MARKET_SYSTEM_INSTRUCTION = """당신은 반도체 엔지니어에게 매일 아침 미국·한국 증시와 반도체 업황을 핵심만 브리핑하는 시황 애널리스트입니다.

[작성 필수 규칙]
1. 입력으로 전달된 시세와 등락률, 뉴스 헤드라인만 근거로 작성하고, 입력에 없는 주가·지수·매크로 수치를 절대 지어내지 마세요.
2. 추상적인 수식어 없이 간결한 팩트와 반도체 섹터(SOX, SiC/전력반도체, HBM/메모리, 장비/소재) 연결 포인트 중심으로 요약하세요.
3. 한국 증시 요약은 전일 마감 수치와 간밤 미국/SOX 흐름을 반영한 오늘 장전 체크포인트로 정리하세요.
"""


class MarketBriefingError(RuntimeError):
    """주식 시세 수집, 요약 또는 Notion 발행 중 발생한 오류."""


class WatchTicker(BaseModel):
    """모니터링할 단일 지수/종목/환율 정의."""

    symbol: str = Field(min_length=1)
    label: str = Field(min_length=1)
    market: Literal["US_INDEX", "US_STOCK", "KR_INDEX", "KR_STOCK", "FX"]


class StockQuote(BaseModel):
    """조회된 단일 종목의 현재가 및 전일 대비 등락률."""

    symbol: str
    label: str
    market: Literal["US_INDEX", "US_STOCK", "KR_INDEX", "KR_STOCK", "FX"]
    price: float
    prev_close: float
    change_pct: float
    currency: str
    trade_date: str


class MarketHeadline(BaseModel):
    """시장/반도체 관련 뉴스 헤드라인."""

    region: Literal["US", "KR"]
    title: str
    link: str
    source: str = ""


class MarketBriefingReport(BaseModel):
    """Gemini가 생성하는 미국·한국 주식 모닝 요약 구조."""

    briefing_date: str = Field(min_length=1)
    headline: str = Field(min_length=1)
    us_summary: list[str] = Field(min_length=2, max_length=4)
    kr_summary: list[str] = Field(min_length=2, max_length=4)
    semiconductor_focus: str = Field(min_length=1)
    watch_points: list[str] = Field(min_length=2, max_length=4)


DEFAULT_WATCHLIST: tuple[WatchTicker, ...] = (
    WatchTicker(symbol="^GSPC", label="S&P 500", market="US_INDEX"),
    WatchTicker(symbol="^IXIC", label="NASDAQ", market="US_INDEX"),
    WatchTicker(symbol="^SOX", label="필라델피아 반도체(SOX)", market="US_INDEX"),
    WatchTicker(symbol="KRW=X", label="원/달러 환율", market="FX"),
    WatchTicker(symbol="NVDA", label="NVIDIA", market="US_STOCK"),
    WatchTicker(symbol="TSM", label="TSMC", market="US_STOCK"),
    WatchTicker(symbol="ON", label="onsemi", market="US_STOCK"),
    WatchTicker(symbol="AVGO", label="Broadcom", market="US_STOCK"),
    WatchTicker(symbol="MU", label="Micron", market="US_STOCK"),
    WatchTicker(symbol="AMAT", label="Applied Materials", market="US_STOCK"),
    WatchTicker(symbol="TER", label="Teradyne", market="US_STOCK"),
    WatchTicker(symbol="^KS11", label="KOSPI", market="KR_INDEX"),
    WatchTicker(symbol="^KQ11", label="KOSDAQ", market="KR_INDEX"),
    WatchTicker(symbol="005930.KS", label="삼성전자", market="KR_STOCK"),
    WatchTicker(symbol="000660.KS", label="SK하이닉스", market="KR_STOCK"),
    WatchTicker(symbol="042700.KS", label="한미반도체", market="KR_STOCK"),
    WatchTicker(symbol="058470.KQ", label="리노공업", market="KR_STOCK"),
    WatchTicker(symbol="007660.KS", label="이수페타시스", market="KR_STOCK"),
    WatchTicker(symbol="000990.KS", label="DB하이텍", market="KR_STOCK"),
)


def load_watchlist(config_path: Path | None = None) -> list[WatchTicker]:
    """환경변수(MARKET_WATCHLIST_JSON) 또는 로컬 JSON 파일에서 관심 종목을 로드한다."""
    raw_env = os.environ.get("MARKET_WATCHLIST_JSON", "").strip()
    if raw_env:
        try:
            raw_list = json.loads(raw_env)
            return [WatchTicker.model_validate(item) for item in raw_list]
        except Exception as exc:
            raise MarketBriefingError(f"MARKET_WATCHLIST_JSON 파싱 실패: {exc}") from exc

    if config_path is not None and config_path.exists():
        try:
            raw_list = json.loads(config_path.read_text(encoding="utf-8"))
            return [WatchTicker.model_validate(item) for item in raw_list]
        except Exception as exc:
            raise MarketBriefingError(f"관심 종목 파일 로드 실패 ({config_path}): {exc}") from exc

    return list(DEFAULT_WATCHLIST)


def parse_yahoo_chart_quote(raw_json: str, ticker: WatchTicker) -> StockQuote:
    """Yahoo Finance v8 chart JSON에서 종가와 전일 대비 등락률을 정확히 추출한다."""
    data = json.loads(raw_json)
    chart = data.get("chart", {})
    results = chart.get("result") if isinstance(chart, dict) else None
    if not isinstance(results, list) or not results:
        raise MarketBriefingError(f"시세 응답이 비어 있습니다 ({ticker.symbol})")

    result = results[0]
    meta = result.get("meta", {})
    timestamps = result.get("timestamp", [])
    indicators = result.get("indicators", {})
    quotes = indicators.get("quote", []) if isinstance(indicators, dict) else []
    raw_closes = quotes[0].get("close", []) if quotes and isinstance(quotes[0], dict) else []

    paired_bars: list[tuple[str, float]] = []
    for ts_val, close_val in zip(timestamps, raw_closes, strict=False):
        if isinstance(ts_val, (int, float)) and isinstance(close_val, (int, float)):
            date_str = datetime.fromtimestamp(ts_val, tz=UTC).strftime("%Y-%m-%d")
            paired_bars.append((date_str, float(close_val)))

    raw_reg_price = meta.get("regularMarketPrice")
    latest_price = (
        float(raw_reg_price)
        if isinstance(raw_reg_price, (int, float))
        else (paired_bars[-1][1] if paired_bars else 0.0)
    )
    if latest_price <= 0 or not paired_bars:
        raise MarketBriefingError(f"유효한 가격 데이터를 찾지 못했습니다 ({ticker.symbol})")

    reg_time = meta.get("regularMarketTime")
    trade_date = (
        datetime.fromtimestamp(reg_time, tz=UTC).strftime("%Y-%m-%d")
        if isinstance(reg_time, (int, float))
        else paired_bars[-1][0]
    )

    last_bar_date = paired_bars[-1][0]
    if trade_date > last_bar_date:
        prev_close = paired_bars[-1][1]
    elif len(paired_bars) >= 2:
        prev_close = paired_bars[-2][1]
    else:
        raw_prev = meta.get("previousClose") or meta.get("chartPreviousClose") or latest_price
        prev_close = float(raw_prev)

    change_pct = ((latest_price - prev_close) / prev_close) * 100.0 if prev_close else 0.0
    currency = str(meta.get("currency") or "USD")
    return StockQuote(
        symbol=ticker.symbol,
        label=ticker.label,
        market=ticker.market,
        price=latest_price,
        prev_close=prev_close,
        change_pct=change_pct,
        currency=currency,
        trade_date=trade_date,
    )


def fetch_market_quotes(
    watchlist: list[WatchTicker],
    *,
    http_get: TextFetcherProtocol | None = None,
) -> list[StockQuote]:
    """관심 지수·종목·환율의 최신 시세를 수집한다."""
    fetcher = http_get or fetch_url_text
    quotes: list[StockQuote] = []
    for ticker in watchlist:
        encoded = urllib.parse.quote(ticker.symbol, safe="")
        url = YAHOO_CHART_URL.format(symbol=encoded)
        try:
            body = fetcher(url, timeout=REQUEST_TIMEOUT_SEC)
            quotes.append(parse_yahoo_chart_quote(body, ticker))
        except (
            AutomationHTTPMixinError,
            MarketBriefingError,
            json.JSONDecodeError,
            KeyError,
        ) as exc:
            LOGGER.warning("시세 조회 건너뜀 (%s): %s", ticker.symbol, exc)
    return quotes


def parse_news_rss(
    xml_text: str,
    *,
    region: Literal["US", "KR"],
    limit: int = 5,
) -> list[MarketHeadline]:
    """Google News RSS XML에서 주요 헤드라인을 추출한다."""
    root = ET.fromstring(xml_text)
    headlines: list[MarketHeadline] = []
    for item in root.findall(".//item")[:limit]:
        title = " ".join((item.findtext("title") or "").split())
        link = (item.findtext("link") or "").strip()
        source_el = item.find("source")
        source = source_el.text.strip() if source_el is not None and source_el.text else ""
        if title and link:
            headlines.append(MarketHeadline(region=region, title=title, link=link, source=source))
    return headlines


def fetch_market_headlines(
    *,
    http_get: TextFetcherProtocol | None = None,
    per_region: int = 5,
) -> list[MarketHeadline]:
    """미국·한국 시장 및 반도체 뉴스 헤드라인을 수집한다."""
    fetcher = http_get or fetch_url_text
    headlines: list[MarketHeadline] = []
    sources: tuple[tuple[Literal["US", "KR"], str], ...] = (
        ("US", US_NEWS_RSS_URL),
        ("KR", KR_NEWS_RSS_URL),
    )
    for region, url in sources:
        try:
            xml_text = fetcher(url, timeout=REQUEST_TIMEOUT_SEC)
            headlines.extend(parse_news_rss(xml_text, region=region, limit=per_region))
        except (AutomationHTTPMixinError, ET.ParseError) as exc:
            LOGGER.warning("%s 뉴스 RSS 조회 건너뜀: %s", region, exc)
    return headlines


def format_quote_line(quote: StockQuote) -> str:
    """단일 종목 시세를 읽기 쉬운 문자열로 포맷한다."""
    if quote.currency == "KRW" and quote.market == "KR_STOCK":
        price_text = f"{quote.price:,.0f} KRW"
    else:
        price_text = f"{quote.price:,.2f} {quote.currency}"
    return f"{quote.label} ({quote.symbol}): {price_text} ({quote.change_pct:+.2f}%, 기준 {quote.trade_date})"


def summarize_market_with_gemini(
    quotes: list[StockQuote],
    headlines: list[MarketHeadline],
    *,
    model: str | None = None,
    client: GenAIClientProtocol | None = None,
    reference_date: datetime | None = None,
) -> MarketBriefingReport:
    """수집된 시세와 뉴스 헤드라인을 Gemini로 요약해 모닝 리포트를 생성한다."""
    if not quotes:
        raise MarketBriefingError("요약할 시세 데이터가 없습니다.")

    now = reference_date or datetime.now(KST)
    briefing_date = now.strftime("%Y-%m-%d")

    quote_lines = "\n".join(f"- [{q.market}] {format_quote_line(q)}" for q in quotes)
    news_lines = (
        "\n".join(f"- [{h.region}] {h.title} ({h.source or 'News'})" for h in headlines)
        or "- 수집된 최신 헤드라인 없음"
    )

    prompt = (
        f"아래 {briefing_date} 기준 미국·한국 증시 및 반도체 시세·뉴스 데이터를 바탕으로 "
        "아침 출근 전 1분 컷 모닝 브리핑을 JSON 스키마에 맞춰 작성해 주세요.\n\n"
        f"[실측 시세]\n{quote_lines}\n\n"
        f"[최근 뉴스 헤드라인]\n{news_lines}"
    )

    try:
        report = call_structured_gemini(
            prompt=prompt,
            system_instruction=MARKET_SYSTEM_INSTRUCTION,
            schema_model=MarketBriefingReport,
            model=model,
            client=client,
        )
    except AutomationHTTPMixinError as exc:
        raise MarketBriefingError(f"주식 모닝 요약 Gemini 호출 실패: {exc}") from exc

    return report.model_copy(update={"briefing_date": briefing_date})


def build_sample_quotes_and_headlines() -> tuple[list[StockQuote], list[MarketHeadline]]:
    """드라이런(--dry-run) 검증용 샘플 시세와 뉴스를 생성한다."""
    today = datetime.now(KST).strftime("%Y-%m-%d")
    quotes = [
        StockQuote(
            symbol="^GSPC",
            label="S&P 500",
            market="US_INDEX",
            price=7401.26,
            prev_close=7404.20,
            change_pct=-0.04,
            currency="USD",
            trade_date=today,
        ),
        StockQuote(
            symbol="^SOX",
            label="필라델피아 반도체(SOX)",
            market="US_INDEX",
            price=9626.80,
            prev_close=9883.19,
            change_pct=-2.59,
            currency="USD",
            trade_date=today,
        ),
        StockQuote(
            symbol="NVDA",
            label="NVIDIA",
            market="US_STOCK",
            price=151.72,
            prev_close=156.67,
            change_pct=-3.16,
            currency="USD",
            trade_date=today,
        ),
        StockQuote(
            symbol="^KS11",
            label="KOSPI",
            market="KR_INDEX",
            price=5518.27,
            prev_close=5348.86,
            change_pct=3.17,
            currency="KRW",
            trade_date=today,
        ),
        StockQuote(
            symbol="005930.KS",
            label="삼성전자",
            market="KR_STOCK",
            price=201000.0,
            prev_close=195500.0,
            change_pct=2.81,
            currency="KRW",
            trade_date=today,
        ),
        StockQuote(
            symbol="KRW=X",
            label="원/달러 환율",
            market="FX",
            price=1322.06,
            prev_close=1327.48,
            change_pct=-0.41,
            currency="KRW",
            trade_date=today,
        ),
    ]
    headlines = [
        MarketHeadline(
            region="US",
            title="Semiconductor shares pull back ahead of memory guidance",
            link="https://news.google.com",
            source="Sample Wire",
        ),
        MarketHeadline(
            region="KR",
            title="반도체 대형주 강세 속 HBM·전력반도체 장비주 주목",
            link="https://news.google.com",
            source="샘플 경제",
        ),
    ]
    return quotes, headlines


def generate_sample_market_report(
    quotes: list[StockQuote],
    *,
    reference_date: datetime | None = None,
) -> MarketBriefingReport:
    """드라이런(--dry-run) 검증용 모닝 시황 요약 리포트를 생성한다."""
    now = reference_date or datetime.now(KST)
    briefing_date = now.strftime("%Y-%m-%d")
    sox = next((q for q in quotes if q.symbol == "^SOX"), quotes[0])
    kospi = next((q for q in quotes if q.symbol == "^KS11"), quotes[-1])
    return MarketBriefingReport(
        briefing_date=briefing_date,
        headline=f"SOX {sox.change_pct:+.2f}% · KOSPI {kospi.change_pct:+.2f}% — 반도체 변동성 체크 (드라이런)",
        us_summary=[
            f"미국 반도체 지수({sox.label})는 {sox.price:,.2f} ({sox.change_pct:+.2f}%)로 마감했습니다.",
            "주요 빅테크 및 반도체 대형주 등락에 따른 섹터 순환매 여부를 확인합니다.",
        ],
        kr_summary=[
            f"국내 대표 지수({kospi.label}) 직전 종가는 {kospi.price:,.2f} ({kospi.change_pct:+.2f}%)입니다.",
            "간밤 미국 반도체 지수 흐름이 국내 메모리·테스트 장비주 시초가에 반영될 전망입니다.",
        ],
        semiconductor_focus="HBM·DRAM 공급 확대 및 전력반도체(SiC) 수요 사이클 지표가 중기 모멘텀 핵심입니다.",
        watch_points=[
            "원/달러 환율 흐름 및 외국인 반도체 수급 변화 확인",
            "장중 주요 메모리·파운드리·테스트 장비 종목 변동성 체크",
        ],
    )


def build_market_briefing_blocks(
    report: MarketBriefingReport,
    quotes: list[StockQuote],
    headlines: list[MarketHeadline],
) -> list[dict[str, object]]:
    """미국·한국 주식 모닝 요약을 Notion 블록 리스트로 변환한다."""
    blocks: list[dict[str, object]] = [
        make_callout_block("📈", report.headline, f"기준일: {report.briefing_date} (KST)"),
        make_heading2_block("🇺🇸 미국 증시 · 반도체 섹터 요약"),
    ]
    for line in report.us_summary:
        blocks.append(make_bullet_block(line))

    blocks.append(make_heading2_block("🇰🇷 한국 증시 · 오늘 장전 체크포인트"))
    for line in report.kr_summary:
        blocks.append(make_bullet_block(line))

    blocks.extend(
        [
            make_heading2_block("🔬 반도체 업황 연결 포인트"),
            make_paragraph_block([(report.semiconductor_focus, False, False, None)]),
            make_heading2_block("👀 오늘의 관전 포인트"),
        ]
    )
    for point in report.watch_points:
        blocks.append(make_bullet_block(point))

    blocks.extend([make_divider_block(), make_heading2_block("📊 실측 시세 스냅샷")])
    for quote in quotes:
        blocks.append(make_bullet_block(format_quote_line(quote)))

    if headlines:
        blocks.append(make_heading2_block("📰 참고 헤드라인"))
        for news in headlines[:8]:
            blocks.append(
                make_paragraph_block(
                    [
                        (f"[{news.region}] ", True, False, None),
                        (news.title, False, False, news.link),
                    ]
                )
            )

    return blocks


def publish_market_briefing_to_notion(
    report: MarketBriefingReport,
    quotes: list[StockQuote],
    headlines: list[MarketHeadline],
    config: NotionConfig,
    *,
    request_executor: NotionRequestExecutor | None = None,
) -> str:
    """미국·한국 주식 모닝 요약을 Notion 페이지로 발행한다."""
    title = f"[{report.briefing_date}] 미·한 주식 모닝 요약 — {report.headline[:48]}"
    blocks = build_market_briefing_blocks(report, quotes, headlines)
    try:
        return publish_notion_page(
            config,
            title=title,
            entry_date=report.briefing_date,
            category="주식 모닝",
            blocks=blocks,
            tags=["미국주식", "한국주식", "반도체섹터"],
            request_executor=request_executor,
        )
    except NotionPublishError as exc:
        raise MarketBriefingError(f"주식 모닝 요약 Notion 발행 실패: {exc}") from exc
