"""신규 자동화 모듈이 공용으로 사용하는 HTTP 조회 및 Gemini 구조화 호출 헬퍼."""

from __future__ import annotations

import json
import logging
import os
import time
import urllib.error
import urllib.request
from typing import Protocol

from google import genai
from google.genai import types
from pydantic import BaseModel, ValidationError

from semi_study.generator import DEFAULT_MODEL, FALLBACK_MODELS

LOGGER = logging.getLogger(__name__)
REQUEST_TIMEOUT_SEC = 30.0
GEMINI_TIMEOUT_MS = 90_000


class AutomationHTTPMixinError(RuntimeError):
    """외부 HTTP 또는 Gemini 호출 실패 시 사용하는 기본 예외."""


class InteractionResponseProtocol(Protocol):
    """Gemini Interactions 응답 최소 인터페이스."""

    @property
    def output_text(self) -> str | None:
        """생성된 텍스트 출력."""


class InteractionsAPIProtocol(Protocol):
    """테스트 시 의존성 주입용 Interactions API 프로토콜."""

    def create(
        self,
        *,
        model: str,
        input: str,
        system_instruction: str,
        response_format: dict[str, object],
    ) -> InteractionResponseProtocol:
        """새 인터랙션을 생성한다."""


class GenAIClientProtocol(Protocol):
    """테스트 시 모킹 가능한 GenAI 클라이언트 프로토콜."""

    @property
    def interactions(self) -> InteractionsAPIProtocol:
        """Interactions API 네임스페이스."""


class TextFetcherProtocol(Protocol):
    """테스트 시 모킹 가능한 HTTP GET 텍스트 조회 함수 프로토콜."""

    def __call__(self, url: str, *, timeout: float) -> str:
        """URL 응답 본문을 UTF-8 문자열로 반환한다."""


class JSONPostProtocol(Protocol):
    """테스트 시 모킹 가능한 HTTP POST JSON 함수 프로토콜."""

    def __call__(
        self,
        url: str,
        payload: dict[str, object],
        *,
        timeout: float,
    ) -> dict[str, object]:
        """JSON POST 응답을 딕셔너리로 반환한다."""


def fetch_url_text(url: str, *, timeout: float = REQUEST_TIMEOUT_SEC) -> str:
    """표준 라이브러리 urllib로 HTTP GET 요청을 수행하고 UTF-8 텍스트를 반환한다.

    Args:
        url: 요청할 대상 URL.
        timeout: 타임아웃(초).

    Returns:
        응답 본문 문자열.

    Raises:
        AutomationHTTPMixinError: HTTP/네트워크/디코딩 실패 시 발생.
    """
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; semi-study-hub/1.0; +https://github.com)"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw_bytes: bytes = response.read()
            return raw_bytes.decode("utf-8", errors="replace")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise AutomationHTTPMixinError(f"HTTP GET 요청 실패 ({url}): {exc}") from exc


def post_json_http(
    url: str,
    payload: dict[str, object],
    *,
    timeout: float = REQUEST_TIMEOUT_SEC,
) -> dict[str, object]:
    """표준 라이브러리 urllib로 HTTP POST JSON 요청을 수행하고 딕셔너리를 반환한다.

    Args:
        url: 요청할 대상 URL.
        payload: JSON 직렬화할 요청 본문.
        timeout: 타임아웃(초).

    Returns:
        파싱된 응답 JSON 딕셔너리.

    Raises:
        AutomationHTTPMixinError: HTTP/네트워크/JSON 파싱 실패 시 발생.
    """
    encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=encoded,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; semi-study-hub/1.0)",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body_text = response.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise AutomationHTTPMixinError(f"HTTP POST 요청 실패 ({url}): {exc}") from exc

    try:
        parsed = json.loads(body_text)
    except json.JSONDecodeError as exc:
        raise AutomationHTTPMixinError(f"JSON 응답 파싱 실패 ({url}): {exc}") from exc

    if not isinstance(parsed, dict):
        raise AutomationHTTPMixinError(f"JSON 응답이 객체 형식이 아닙니다 ({url}).")
    return parsed


def build_model_candidates(primary_model: str) -> list[str]:
    """기본 모델과 중복 없는 폴백 모델 후보 목록을 구성한다."""
    candidates = [primary_model]
    for fallback in FALLBACK_MODELS:
        if fallback not in candidates:
            candidates.append(fallback)
    return candidates


def is_retryable_model_error(exc: Exception) -> bool:
    """일시적 과부하·타임아웃(503/429/timeout 등)으로 폴백 재시도가 유효한지 판별한다."""
    message = str(exc).lower()
    return any(
        token in message
        for token in (
            "503",
            "502",
            "504",
            "500",
            "429",
            "404",
            "service_unavailable",
            "resource_exhausted",
            "high demand",
            "overloaded",
            "unavailable",
            "not_found",
            "timeout",
            "timed out",
        )
    )


def create_default_genai_client() -> GenAIClientProtocol:
    """기본 타임아웃이 적용된 Gemini GenAI 클라이언트를 생성한다."""
    client = genai.Client(
        http_options=types.HttpOptions(
            timeout=GEMINI_TIMEOUT_MS,
            retry_options=types.HttpRetryOptions(attempts=1),
        )
    )
    return client  # type: ignore[return-value]


def call_structured_gemini[ModelT: BaseModel](
    *,
    prompt: str,
    system_instruction: str,
    schema_model: type[ModelT],
    model: str | None = None,
    client: GenAIClientProtocol | None = None,
) -> ModelT:
    """Gemini Interactions API를 호출해 Pydantic 모델로 검증된 구조화 출력을 반환한다.

    Args:
        prompt: 사용자 입력 프롬프트.
        system_instruction: 시스템 지시문.
        schema_model: 응답을 검증할 Pydantic BaseModel 서브클래스.
        model: 사용할 Gemini 모델명 (생략 시 GEMINI_MODEL 환경변수 또는 기본 모델).
        client: 테스트 시 주입할 GenAI 클라이언트.

    Returns:
        검증된 schema_model 인스턴스.

    Raises:
        AutomationHTTPMixinError: API 키 누락, API 호출 실패, 또는 스키마 검증 실패 시 발생.
    """
    resolved_model = model or os.environ.get("GEMINI_MODEL", "").strip() or DEFAULT_MODEL
    if client is None:
        if not os.environ.get("GEMINI_API_KEY"):
            raise AutomationHTTPMixinError(
                "GEMINI_API_KEY 환경 변수가 필요합니다. GitHub Secrets 또는 로컬 환경 변수에 설정하세요."
            )
        api_client = create_default_genai_client()
    else:
        api_client = client

    candidates = build_model_candidates(resolved_model)
    max_rounds = 2 if client is None else 1
    interaction: InteractionResponseProtocol | None = None
    last_error: Exception | None = None

    for round_idx in range(max_rounds):
        if round_idx > 0:
            LOGGER.warning("전체 모델 일시 오류로 3초 대기 후 2차 재시도를 시작합니다.")
            time.sleep(3.0)
        for idx, candidate_model in enumerate(candidates):
            LOGGER.info(
                "Gemini 구조화 호출 (model=%s, schema=%s, round=%d/%d, attempt=%d/%d)",
                candidate_model,
                schema_model.__name__,
                round_idx + 1,
                max_rounds,
                idx + 1,
                len(candidates),
            )
            try:
                interaction = api_client.interactions.create(
                    model=candidate_model,
                    system_instruction=system_instruction,
                    input=prompt,
                    response_format={
                        "type": "text",
                        "mime_type": "application/json",
                        "schema": schema_model.model_json_schema(),
                    },
                )
                break
            except Exception as exc:
                last_error = exc
                has_more_attempts = idx + 1 < len(candidates) or round_idx + 1 < max_rounds
                if has_more_attempts and is_retryable_model_error(exc):
                    LOGGER.warning(
                        "모델 %s 일시 오류(%s) -> 다음 후보로 전환합니다.",
                        candidate_model,
                        exc,
                    )
                    continue
                raise AutomationHTTPMixinError(f"Gemini API 호출 실패: {exc}") from exc
        if interaction is not None:
            break

    if interaction is None:
        raise AutomationHTTPMixinError(f"Gemini API 호출 실패: {last_error}")

    raw_output = interaction.output_text
    if not raw_output:
        raise AutomationHTTPMixinError("Gemini API 응답 텍스트가 비어 있습니다.")

    try:
        return schema_model.model_validate_json(raw_output)
    except ValidationError as exc:
        raise AutomationHTTPMixinError(f"Gemini 응답 스키마 검증 실패: {exc}") from exc
