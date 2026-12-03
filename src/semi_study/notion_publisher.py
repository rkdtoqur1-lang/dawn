"""주간 반도체 논문 브리핑을 Notion 데이터베이스 페이지로 자동 발행하는 모듈."""

from __future__ import annotations

import json
import logging
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Protocol

from pydantic import BaseModel, Field, field_validator

from semi_study.generator import KST
from semi_study.paper_briefing import WeeklyPaperBriefing

LOGGER = logging.getLogger(__name__)

NOTION_API_BASE = "https://api.notion.com/v1"
DEFAULT_NOTION_VERSION = "2022-06-28"
REQUEST_TIMEOUT_SEC = 30.0
MAX_BLOCKS_PER_REQUEST = 100
MAX_RICH_TEXT_LENGTH = 1900
WEEKDAYS_KO: tuple[str, ...] = ("월", "화", "수", "목", "금", "토", "일")

_HEX32_PATTERN = re.compile(r"([0-9a-fA-F]{32})")
_UUID_HYPHEN_PATTERN = re.compile(
    r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})"
)


class NotionPublishError(RuntimeError):
    """Notion 설정 누락 또는 Notion API 호출 실패 시 발생하는 예외."""


def normalize_notion_id(raw_value: str) -> str:
    """Notion URL 또는 32자리 ID 문자열을 표준 UUID(8-4-4-4-12) 형식으로 정규화한다.

    Args:
        raw_value: Notion 데이터베이스 URL, 하이픈 포함 UUID 또는 32자리 16진수 ID.

    Returns:
        소문자 하이픈 UUID 문자열.

    Raises:
        NotionPublishError: 유효한 32자리 Notion ID를 추출할 수 없는 경우.
    """
    cleaned = raw_value.strip()
    if not cleaned:
        raise NotionPublishError("NOTION_DATABASE_ID가 비어 있습니다.")

    uuid_match = _UUID_HYPHEN_PATTERN.search(cleaned)
    if uuid_match:
        return uuid_match.group(1).lower()

    # URL 경로 끝에 붙는 32자리 hex ID 또는 쿼리 없는 순수 32자리 ID 추출
    without_query = cleaned.split("?")[0].split("#")[0]
    hex_matches = _HEX32_PATTERN.findall(without_query)
    if not hex_matches:
        raise NotionPublishError(
            "유효한 NOTION_DATABASE_ID 형식이 아닙니다. "
            "데이터베이스 URL 또는 32자리 ID를 입력해 주세요."
        )

    hex_id = hex_matches[-1].lower()
    return f"{hex_id[:8]}-{hex_id[8:12]}-{hex_id[12:16]}-{hex_id[16:20]}-{hex_id[20:]}"


class NotionConfig(BaseModel):
    """Notion REST API 연동 설정 모델."""

    token: str = Field(min_length=1, description="Notion Integration Secret Token")
    database_id: str = Field(min_length=1, description="정규화된 Notion 데이터베이스 UUID")
    notion_version: str = Field(default=DEFAULT_NOTION_VERSION, min_length=1)

    @field_validator("database_id")
    @classmethod
    def validate_database_id(cls, value: str) -> str:
        """데이터베이스 ID를 표준 UUID로 정규화한다."""
        return normalize_notion_id(value)

    @classmethod
    def _resolve_token_and_db(cls, db_env_var: str | None = None) -> tuple[str, str]:
        """환경 변수에서 Notion 토큰과 대상 데이터베이스 ID를 읽는다."""
        token = (
            os.environ.get("NOTION_TOKEN", "").strip()
            or os.environ.get("NOTION_API_KEY", "").strip()
        )
        specific_db = os.environ.get(db_env_var, "").strip() if db_env_var else ""
        database_id = specific_db or os.environ.get("NOTION_DATABASE_ID", "").strip()
        return token, database_id

    @classmethod
    def is_configured(cls, *, db_env_var: str | None = None) -> bool:
        """환경 변수에 Notion 연동 키와 데이터베이스 ID가 모두 설정되어 있는지 확인한다."""
        token, database_id = cls._resolve_token_and_db(db_env_var)
        return bool(token and database_id)

    @classmethod
    def from_env(cls, *, db_env_var: str | None = None) -> NotionConfig:
        """환경 변수에서 Notion 설정을 로드한다.

        Args:
            db_env_var: 기능별 전용 데이터베이스 ID 환경 변수명 (미설정 시 NOTION_DATABASE_ID 폴백).

        Returns:
            검증된 NotionConfig 객체.

        Raises:
            NotionPublishError: 필수 환경 변수가 누락되었거나 형식이 잘못된 경우.
        """
        token, database_id = cls._resolve_token_and_db(db_env_var)

        missing: list[str] = []
        if not token:
            missing.append("NOTION_TOKEN")
        if not database_id:
            missing.append(
                f"{db_env_var} 또는 NOTION_DATABASE_ID" if db_env_var else "NOTION_DATABASE_ID"
            )
        if missing:
            raise NotionPublishError(
                f"Notion 발행에 필요한 환경 변수가 누락되었습니다: {', '.join(missing)}"
            )

        return cls(token=token, database_id=database_id)


class NotionRequestExecutor(Protocol):
    """테스트 시 모킹 가능한 Notion JSON HTTP 요청 프로토콜."""

    def __call__(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        payload: dict[str, object] | None,
        timeout: float,
    ) -> dict[str, object]:
        """HTTP 요청을 실행하고 파싱된 JSON 딕셔너리를 반환한다."""


_NotionRequestExecutor = NotionRequestExecutor


def _default_notion_request(
    method: str,
    url: str,
    *,
    headers: dict[str, str],
    payload: dict[str, object] | None,
    timeout: float,
) -> dict[str, object]:
    """표준 라이브러리 urllib로 Notion API JSON 요청을 수행한다."""
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(url, data=data, headers=headers, method=method)

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body_text = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        hint = ""
        if exc.code == 401:
            hint = " (NOTION_TOKEN 값이 유효한지 확인하세요.)"
        elif exc.code == 404:
            hint = (
                " (Notion 데이터베이스 우측 상단 ··· → 연결(Connections)에서 "
                "Integration을 추가했는지 확인하세요.)"
            )
        raise NotionPublishError(
            f"Notion API 요청 실패 [{method} {url} -> HTTP {exc.code}]: {detail}{hint}"
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise NotionPublishError(f"Notion API 네트워크 오류 [{method} {url}]: {exc}") from exc

    try:
        parsed = json.loads(body_text)
    except json.JSONDecodeError as exc:
        raise NotionPublishError(f"Notion API JSON 파싱 실패: {exc}") from exc

    if not isinstance(parsed, dict):
        raise NotionPublishError("Notion API 응답 형식이 JSON 객체가 아닙니다.")
    return parsed


def _build_headers(config: NotionConfig) -> dict[str, str]:
    """Notion REST API 요청 헤더를 생성한다."""
    return {
        "Authorization": f"Bearer {config.token}",
        "Content-Type": "application/json",
        "Notion-Version": config.notion_version,
    }


def _rich_text(
    content: str,
    *,
    bold: bool = False,
    italic: bool = False,
    link_url: str | None = None,
) -> dict[str, object]:
    """Notion rich_text 단일 세그먼트를 생성한다."""
    text_obj: dict[str, object] = {"content": content[:MAX_RICH_TEXT_LENGTH]}
    if link_url:
        text_obj["link"] = {"url": link_url}

    segment: dict[str, object] = {"type": "text", "text": text_obj}
    if bold or italic:
        segment["annotations"] = {"bold": bold, "italic": italic}
    return segment


def make_callout_block(
    emoji: str,
    title: str,
    body: str = "",
) -> dict[str, object]:
    """Notion callout 블록을 생성한다."""
    segments: list[dict[str, object]] = [_rich_text(f"{title}\n" if body else title, bold=True)]
    if body:
        segments.append(_rich_text(body))
    return {
        "object": "block",
        "type": "callout",
        "callout": {
            "icon": {"type": "emoji", "emoji": emoji},
            "rich_text": segments,
        },
    }


def make_heading2_block(text: str) -> dict[str, object]:
    """Notion heading_2 블록을 생성한다."""
    return {
        "object": "block",
        "type": "heading_2",
        "heading_2": {"rich_text": [_rich_text(text)]},
    }


def make_paragraph_block(
    segments: list[tuple[str, bool, bool, str | None]],
) -> dict[str, object]:
    """여러 텍스트 세그먼트로 구성된 Notion paragraph 블록을 생성한다.

    Args:
        segments: (text, bold, italic, link_url) 튜플 리스트.
    """
    return {
        "object": "block",
        "type": "paragraph",
        "paragraph": {
            "rich_text": [
                _rich_text(text, bold=bold, italic=italic, link_url=link_url)
                for text, bold, italic, link_url in segments
            ]
        },
    }


def make_bullet_block(text: str, *, bold_prefix: str = "") -> dict[str, object]:
    """Notion bulleted_list_item 블록을 생성한다."""
    rich_segments: list[dict[str, object]] = []
    if bold_prefix:
        rich_segments.append(_rich_text(bold_prefix, bold=True))
    rich_segments.append(_rich_text(text))
    return {
        "object": "block",
        "type": "bulleted_list_item",
        "bulleted_list_item": {"rich_text": rich_segments},
    }


def make_code_block(code: str, *, language: str = "plain text") -> dict[str, object]:
    """복붙용 프롬프트/명령어를 담는 Notion code 블록을 생성한다."""
    return {
        "object": "block",
        "type": "code",
        "code": {
            "language": language,
            "rich_text": [_rich_text(code)],
        },
    }


def make_divider_block() -> dict[str, object]:
    """Notion divider 블록을 생성한다."""
    return {"object": "block", "type": "divider", "divider": {}}


def _find_title_property_name(properties: dict[str, object]) -> str:
    """데이터베이스 스키마에서 type=='title'인 속성 이름을 찾는다."""
    for prop_name, prop_meta in properties.items():
        if isinstance(prop_meta, dict) and prop_meta.get("type") == "title":
            return prop_name
    raise NotionPublishError("Notion 데이터베이스에서 title 타입 속성을 찾을 수 없습니다.")


def _find_matching_property(
    properties: dict[str, object],
    *,
    expected_type: str,
    preferred_names: tuple[str, ...],
) -> str | None:
    """타입과 선호 이름 목록에 부합하는 선택적 데이터베이스 속성 이름을 반환한다."""
    candidates: list[str] = []
    for prop_name, prop_meta in properties.items():
        if isinstance(prop_meta, dict) and prop_meta.get("type") == expected_type:
            candidates.append(prop_name)

    if not candidates:
        return None

    lower_map = {name.lower(): name for name in candidates}
    for preferred in preferred_names:
        if preferred.lower() in lower_map:
            return lower_map[preferred.lower()]

    return None


def build_entry_properties(
    schema_properties: dict[str, object],
    *,
    title: str,
    entry_date: str,
    category: str,
    tags: list[str] | None = None,
    reference_url: str = "",
) -> dict[str, object]:
    """대상 Notion 데이터베이스 스키마에 맞춰 범용 페이지 properties 페이로드를 조립한다.

    Args:
        schema_properties: GET /v1/databases/{id} 응답의 properties 딕셔너리.
        title: 페이지 제목.
        entry_date: YYYY-MM-DD 형식 날짜.
        category: select 속성('유형'/'Category' 등)에 기록할 분류 라벨.
        tags: multi_select 속성에 기록할 태그 목록 (선택).
        reference_url: url 속성에 기록할 참조 링크 (선택).

    Returns:
        POST /v1/pages의 properties 필드에 넣을 딕셔너리.
    """
    title_prop = _find_title_property_name(schema_properties)
    properties: dict[str, object] = {
        title_prop: {
            "title": [_rich_text(title)],
        }
    }

    date_prop = _find_matching_property(
        schema_properties,
        expected_type="date",
        preferred_names=("날짜", "발행일", "date", "published"),
    )
    if date_prop and entry_date:
        properties[date_prop] = {"date": {"start": entry_date}}

    tags_prop = _find_matching_property(
        schema_properties,
        expected_type="multi_select",
        preferred_names=("키워드", "태그", "tags", "keywords"),
    )
    if tags_prop and tags:
        unique_tags: list[str] = []
        for raw_tag in tags:
            cleaned_tag = raw_tag.replace(",", " ").strip()[:80]
            if cleaned_tag and cleaned_tag not in unique_tags:
                unique_tags.append(cleaned_tag)
            if len(unique_tags) >= 8:
                break
        if unique_tags:
            properties[tags_prop] = {
                "multi_select": [{"name": tag} for tag in unique_tags],
            }

    select_prop = _find_matching_property(
        schema_properties,
        expected_type="select",
        preferred_names=("유형", "구분", "분류", "category", "type"),
    )
    if select_prop and category:
        cleaned_cat = category.replace(",", " ").strip()[:80]
        if cleaned_cat:
            properties[select_prop] = {"select": {"name": cleaned_cat}}

    url_prop = _find_matching_property(
        schema_properties,
        expected_type="url",
        preferred_names=("링크", "url", "link", "원문"),
    )
    cleaned_url = reference_url.strip()
    if url_prop and cleaned_url:
        properties[url_prop] = {"url": cleaned_url}

    return properties


def build_notion_properties(
    briefing: WeeklyPaperBriefing,
    schema_properties: dict[str, object],
    *,
    reference_url: str = "",
) -> dict[str, object]:
    """주간 논문 브리핑용 Notion 페이지 properties 페이로드를 조립한다."""
    page_title = (
        f"[{briefing.week_label}] 반도체·SiC·메모리 주간 논문 브리핑 ({len(briefing.papers)}편)"
    )
    tags = [tag for paper in briefing.papers for tag in [paper.topic_group, *paper.keywords]]
    target_url = reference_url.strip() or briefing.papers[0].source_url
    return build_entry_properties(
        schema_properties,
        title=page_title,
        entry_date=briefing.briefing_date,
        category="주간 논문",
        tags=tags,
        reference_url=target_url,
    )


def build_briefing_blocks(briefing: WeeklyPaperBriefing) -> list[dict[str, object]]:
    """주간 브리핑 본문을 Notion 블록 객체 리스트로 변환한다."""
    blocks: list[dict[str, object]] = [
        make_callout_block(
            "🔬",
            "금주의 핵심 총평",
            f"{briefing.weekly_takeaway}\n"
            f"(수집 기간: 최근 {briefing.lookback_days}일 · 후보 {briefing.candidate_count}편 중 {len(briefing.papers)}편 선별)",
        ),
        make_divider_block(),
    ]

    for idx, paper in enumerate(briefing.papers, start=1):
        blocks.append(make_heading2_block(f"{idx}. [{paper.topic_group}] {paper.korean_title}"))
        blocks.append(
            make_paragraph_block(
                [
                    ("원문: ", True, False, None),
                    (
                        f"{paper.title} ({paper.published_date} · arXiv:{paper.arxiv_id})",
                        False,
                        True,
                        None,
                    ),
                ]
            )
        )
        for line in paper.five_line_summary:
            blocks.append(make_bullet_block(line))
        blocks.append(
            make_paragraph_block(
                [
                    ("원문 링크: ", True, False, None),
                    ("arXiv 초록 보기", False, False, paper.source_url),
                    ("  ·  ", False, False, None),
                    ("PDF 다운로드", False, False, paper.pdf_url),
                ]
            )
        )
        blocks.append(make_divider_block())

    return blocks


def format_daily_page_title(entry_date: str) -> str:
    """YYYY-MM-DD 날짜 문자열을 'YYYY-MM-DD (요일)' 형태의 일별 페이지 제목으로 변환한다."""
    cleaned = entry_date.strip()
    try:
        dt = datetime.strptime(cleaned, "%Y-%m-%d")
        return f"{cleaned} ({WEEKDAYS_KO[dt.weekday()]})"
    except ValueError:
        now = datetime.now(KST)
        return f"{now.strftime('%Y-%m-%d')} ({WEEKDAYS_KO[now.weekday()]})"


def _list_child_blocks(
    parent_id: str,
    *,
    headers: dict[str, str],
    executor: _NotionRequestExecutor,
    max_pages: int = 5,
) -> list[dict[str, object]]:
    """Notion 페이지/블록의 하위 블록 목록을 페이지네이션해 조회한다."""
    all_blocks: list[dict[str, object]] = []
    cursor: str | None = None

    for _ in range(max_pages):
        query = "page_size=100"
        if cursor:
            query += f"&start_cursor={urllib.parse.quote(cursor, safe='')}"
        resp = executor(
            "GET",
            f"{NOTION_API_BASE}/blocks/{parent_id}/children?{query}",
            headers=headers,
            payload=None,
            timeout=REQUEST_TIMEOUT_SEC,
        )
        results = resp.get("results")
        if isinstance(results, list):
            all_blocks.extend(item for item in results if isinstance(item, dict))
        if not resp.get("has_more"):
            break
        raw_next = resp.get("next_cursor")
        cursor = str(raw_next).strip() if raw_next else None
        if not cursor:
            break

    return all_blocks


def _create_hub_child_database(
    page_id: str,
    *,
    db_title: str = "Semi Study & Career Hub",
    headers: dict[str, str],
    executor: _NotionRequestExecutor,
) -> tuple[str, dict[str, object]]:
    """Notion 페이지 아래에 통합 브리핑 데이터베이스를 생성하고 (id, properties)를 반환한다."""
    payload: dict[str, object] = {
        "parent": {"type": "page_id", "page_id": page_id},
        "title": [{"type": "text", "text": {"content": db_title}}],
        "properties": {
            "이름": {"title": {}},
            "날짜": {"date": {}},
            "유형": {
                "select": {
                    "options": [
                        {"name": "주간 논문", "color": "blue"},
                        {"name": "맞춤 채용", "color": "purple"},
                        {"name": "주식 모닝", "color": "green"},
                        {"name": "AI 팁 & 영어", "color": "orange"},
                    ]
                }
            },
            "태그": {"multi_select": {}},
            "링크": {"url": {}},
        },
    }
    created = executor(
        "POST",
        f"{NOTION_API_BASE}/databases",
        headers=headers,
        payload=payload,
        timeout=REQUEST_TIMEOUT_SEC,
    )
    created_id = str(created.get("id", "")).strip()
    created_props = created.get("properties")
    if not created_id or not isinstance(created_props, dict):
        raise NotionPublishError(
            "Notion 페이지 내부에 하위 데이터베이스를 자동 생성하지 못했습니다."
        )
    LOGGER.info(
        "Notion 페이지(%s) 아래 데이터베이스 '%s' 생성 완료 -> %s",
        page_id,
        db_title,
        created_id,
    )
    return created_id, created_props


def _find_or_create_daily_page(
    root_page_id: str,
    daily_title: str,
    *,
    headers: dict[str, str],
    executor: _NotionRequestExecutor,
) -> tuple[str, bool]:
    """루트 페이지 아래에서 날짜·요일별 하위 페이지('YYYY-MM-DD (요일)')를 찾거나 생성한다."""
    child_blocks = _list_child_blocks(root_page_id, headers=headers, executor=executor)
    for block in child_blocks:
        if block.get("type") != "child_page":
            continue
        child_meta = block.get("child_page")
        title_text = (
            str(child_meta.get("title", "")).strip() if isinstance(child_meta, dict) else ""
        )
        block_id = str(block.get("id", "")).strip()
        if title_text == daily_title and block_id:
            LOGGER.info("기존 일별 Notion 페이지 발견 -> '%s' (%s)", daily_title, block_id)
            return block_id, False

    created_page = executor(
        "POST",
        f"{NOTION_API_BASE}/pages",
        headers=headers,
        payload={
            "parent": {"type": "page_id", "page_id": root_page_id},
            "icon": {"type": "emoji", "emoji": "📅"},
            "properties": {
                "title": {"title": [_rich_text(daily_title)]},
            },
        },
        timeout=REQUEST_TIMEOUT_SEC,
    )
    daily_page_id = str(created_page.get("id", "")).strip()
    if not daily_page_id:
        raise NotionPublishError(f"일별 Notion 페이지('{daily_title}') 생성에 실패했습니다.")
    LOGGER.info("신규 일별 Notion 페이지 생성 완료 -> '%s' (%s)", daily_title, daily_page_id)
    return daily_page_id, True


def _find_first_child_database(
    page_id: str,
    *,
    headers: dict[str, str],
    executor: _NotionRequestExecutor,
) -> tuple[str, dict[str, object]] | None:
    """페이지 내부의 첫 번째 child_database 블록을 찾아 (db_id, properties)를 반환한다."""
    child_blocks = _list_child_blocks(page_id, headers=headers, executor=executor, max_pages=2)
    for block in child_blocks:
        if block.get("type") != "child_database":
            continue
        child_id = str(block.get("id", "")).strip()
        if not child_id:
            continue
        child_meta = executor(
            "GET",
            f"{NOTION_API_BASE}/databases/{child_id}",
            headers=headers,
            payload=None,
            timeout=REQUEST_TIMEOUT_SEC,
        )
        child_props = child_meta.get("properties")
        if isinstance(child_props, dict):
            return child_id, child_props
    return None


def _resolve_database_and_schema(
    config: NotionConfig,
    *,
    entry_date: str,
    headers: dict[str, str],
    executor: _NotionRequestExecutor,
) -> tuple[str, dict[str, object]]:
    """대상 ID가 데이터베이스면 스키마를 반환하고, 일반 페이지면 날짜·요일별 하위 페이지와 DB를 찾거나 생성한다."""
    db_url = f"{NOTION_API_BASE}/databases/{config.database_id}"
    LOGGER.info("Notion 데이터베이스 스키마 조회: %s", config.database_id)
    try:
        db_meta = executor(
            "GET", db_url, headers=headers, payload=None, timeout=REQUEST_TIMEOUT_SEC
        )
    except NotionPublishError as exc:
        err_lower = str(exc).lower()
        if "is a page" not in err_lower and "not a database" not in err_lower:
            raise
        daily_title = format_daily_page_title(entry_date)
        LOGGER.info(
            "NOTION_DATABASE_ID(%s)가 루트 페이지로 확인되어 '%s' 하위 페이지/DB를 사용합니다.",
            config.database_id,
            daily_title,
        )
        daily_page_id, is_new_page = _find_or_create_daily_page(
            config.database_id,
            daily_title,
            headers=headers,
            executor=executor,
        )
        if not is_new_page:
            existing_db = _find_first_child_database(
                daily_page_id,
                headers=headers,
                executor=executor,
            )
            if existing_db is not None:
                return existing_db

        return _create_hub_child_database(
            daily_page_id,
            db_title=f"{daily_title} 브리핑",
            headers=headers,
            executor=executor,
        )

    raw_props = db_meta.get("properties")
    if not isinstance(raw_props, dict):
        raise NotionPublishError(
            "Notion 데이터베이스 스키마에서 properties 정보를 읽을 수 없습니다."
        )
    return config.database_id, raw_props


def _extract_entries_from_query_response(
    response: dict[str, object],
    titles: set[str],
    urls: set[str],
) -> None:
    """Notion databases/query 응답에서 제목과 URL을 추출해 집합에 추가한다."""
    results = response.get("results")
    if not isinstance(results, list):
        return

    for page in results:
        if not isinstance(page, dict):
            continue
        props = page.get("properties")
        if not isinstance(props, dict):
            continue
        for prop_val in props.values():
            if not isinstance(prop_val, dict):
                continue
            prop_type = prop_val.get("type")
            if prop_type == "url":
                raw_url = prop_val.get("url")
                if isinstance(raw_url, str) and raw_url.strip():
                    urls.add(raw_url.strip())
            elif prop_type == "title":
                title_items = prop_val.get("title")
                if isinstance(title_items, list):
                    joined = "".join(
                        str(item.get("plain_text", ""))
                        for item in title_items
                        if isinstance(item, dict)
                    ).strip()
                    if joined:
                        titles.add(joined)


def query_recent_database_entries(
    config: NotionConfig,
    *,
    page_size: int = 100,
    request_executor: _NotionRequestExecutor | None = None,
) -> tuple[set[str], set[str]]:
    """Notion 데이터베이스(또는 루트 페이지 내 최근 일별 DB들)에서 기존 제목과 URL 집합을 조회한다.

    Args:
        config: Notion 설정.
        page_size: 조회할 최대 페이지 수 (최대 100).
        request_executor: 테스트용 HTTP 요청 실행기.

    Returns:
        (기존 제목 집합, 기존 URL 집합) 튜플.
    """
    executor = request_executor or _default_notion_request
    headers = _build_headers(config)
    clamped_size = min(max(page_size, 1), 100)
    titles: set[str] = set()
    urls: set[str] = set()

    try:
        query_url = f"{NOTION_API_BASE}/databases/{config.database_id}/query"
        try:
            response = executor(
                "POST",
                query_url,
                headers=headers,
                payload={"page_size": clamped_size},
                timeout=REQUEST_TIMEOUT_SEC,
            )
            _extract_entries_from_query_response(response, titles, urls)
            return titles, urls
        except NotionPublishError as exc:
            err_lower = str(exc).lower()
            if "is a page" not in err_lower and "not a database" not in err_lower:
                raise

            # 루트 페이지인 경우: 직접 하위 DB와 최근 7개 일별 페이지 내 DB를 함께 조회해 중복을 방지한다.
            root_children = _list_child_blocks(
                config.database_id,
                headers=headers,
                executor=executor,
            )
            db_ids_to_scan: list[str] = []
            daily_pages: list[tuple[str, str]] = []
            for block in root_children:
                b_type = block.get("type")
                b_id = str(block.get("id", "")).strip()
                if not b_id:
                    continue
                if b_type == "child_database":
                    db_ids_to_scan.append(b_id)
                elif b_type == "child_page":
                    child_meta = block.get("child_page")
                    title_text = (
                        str(child_meta.get("title", "")).strip()
                        if isinstance(child_meta, dict)
                        else ""
                    )
                    daily_pages.append((title_text, b_id))

            daily_pages.sort(key=lambda item: item[0], reverse=True)
            for _, page_id in daily_pages[:7]:
                found_db = _find_first_child_database(
                    page_id,
                    headers=headers,
                    executor=executor,
                )
                if found_db is not None:
                    db_ids_to_scan.append(found_db[0])

            for db_id in db_ids_to_scan:
                resp = executor(
                    "POST",
                    f"{NOTION_API_BASE}/databases/{db_id}/query",
                    headers=headers,
                    payload={"page_size": clamped_size},
                    timeout=REQUEST_TIMEOUT_SEC,
                )
                _extract_entries_from_query_response(resp, titles, urls)
    except NotionPublishError as exc:
        LOGGER.warning("Notion 기존 항목 중복 조회 건너뜀: %s", exc)
        return set(), set()

    return titles, urls


def publish_notion_page(
    config: NotionConfig,
    *,
    title: str,
    entry_date: str,
    category: str,
    blocks: list[dict[str, object]],
    tags: list[str] | None = None,
    reference_url: str = "",
    request_executor: _NotionRequestExecutor | None = None,
) -> str:
    """임의의 자동화 결과를 Notion 데이터베이스(또는 일별 페이지 하위 DB)의 새 페이지로 발행한다.

    Args:
        config: Notion API 토큰 및 데이터베이스 설정.
        title: 생성할 Notion 페이지 제목.
        entry_date: YYYY-MM-DD 형식 날짜.
        category: select 속성에 기록할 유형 라벨.
        blocks: Notion 본문 블록 리스트.
        tags: multi_select 태그 목록 (선택).
        reference_url: url 속성 링크 (선택).
        request_executor: 테스트 시 주입할 HTTP 요청 실행기.

    Returns:
        생성된 Notion 페이지 URL (응답에 url이 없으면 page_id).

    Raises:
        NotionPublishError: 스키마 조회 또는 페이지 생성이 실패한 경우.
    """
    executor = request_executor or _default_notion_request
    headers = _build_headers(config)

    target_db_id, raw_props = _resolve_database_and_schema(
        config,
        entry_date=entry_date,
        headers=headers,
        executor=executor,
    )

    properties = build_entry_properties(
        raw_props,
        title=title,
        entry_date=entry_date,
        category=category,
        tags=tags,
        reference_url=reference_url,
    )

    first_batch = blocks[:MAX_BLOCKS_PER_REQUEST]
    create_payload: dict[str, object] = {
        "parent": {"database_id": target_db_id},
        "properties": properties,
        "children": first_batch,
    }
    created_page = executor(
        "POST",
        f"{NOTION_API_BASE}/pages",
        headers=headers,
        payload=create_payload,
        timeout=REQUEST_TIMEOUT_SEC,
    )

    page_id = str(created_page.get("id", "")).strip()
    page_url = str(created_page.get("url", "")).strip() or page_id

    for offset in range(MAX_BLOCKS_PER_REQUEST, len(blocks), MAX_BLOCKS_PER_REQUEST):
        if not page_id:
            break
        batch = blocks[offset : offset + MAX_BLOCKS_PER_REQUEST]
        executor(
            "PATCH",
            f"{NOTION_API_BASE}/blocks/{page_id}/children",
            headers=headers,
            payload={"children": batch},
            timeout=REQUEST_TIMEOUT_SEC,
        )

    LOGGER.info("Notion 페이지 생성 완료 [%s] -> %s", category, page_url)
    return page_url


def publish_briefing_to_notion(
    briefing: WeeklyPaperBriefing,
    config: NotionConfig,
    *,
    reference_url: str = "",
    request_executor: _NotionRequestExecutor | None = None,
) -> str:
    """주간 논문 브리핑을 Notion 데이터베이스의 새 페이지로 발행한다."""
    page_title = (
        f"[{briefing.week_label}] 반도체·SiC·메모리 주간 논문 브리핑 ({len(briefing.papers)}편)"
    )
    tags = [tag for paper in briefing.papers for tag in [paper.topic_group, *paper.keywords]]
    target_url = reference_url.strip() or briefing.papers[0].source_url
    blocks = build_briefing_blocks(briefing)
    return publish_notion_page(
        config,
        title=page_title,
        entry_date=briefing.briefing_date,
        category="주간 논문",
        blocks=blocks,
        tags=tags,
        reference_url=target_url,
        request_executor=request_executor,
    )
