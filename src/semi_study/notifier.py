"""새로 생성된 반도체 시각 강좌를 SMTP(SSL 465 / STARTTLS 587)로 자동 발송하는 모듈."""

from __future__ import annotations

import html
import logging
import os
import smtplib
import ssl
from email.message import EmailMessage
from typing import Protocol

from pydantic import BaseModel, Field

from semi_study.models import GeneratedLesson

LOGGER = logging.getLogger(__name__)
DEFAULT_SMTP_HOST = "smtp.gmail.com"
DEFAULT_SMTP_PORT = 465
FALLBACK_STARTTLS_PORT = 587


class EmailNotificationError(RuntimeError):
    """이메일 설정 누락 또는 SMTP 전송 실패 시 발생하는 예외."""


class EmailConfig(BaseModel):
    """SMTP 이메일 발송 설정 모델."""

    smtp_host: str = Field(default=DEFAULT_SMTP_HOST, min_length=1)
    smtp_port: int = Field(default=DEFAULT_SMTP_PORT, ge=1, le=65535)
    smtp_username: str = Field(min_length=1, description="발신자 이메일 (예: Gmail 주소)")
    smtp_app_password: str = Field(min_length=1, description="Gmail 앱 비밀번호")
    recipient_email: str = Field(min_length=1, description="수신자 이메일 주소")

    @classmethod
    def from_env(cls) -> EmailConfig:
        """환경 변수에서 SMTP 설정을 로드한다.

        Returns:
            검증된 EmailConfig 객체.

        Raises:
            EmailNotificationError: 필수 환경 변수가 비어 있거나 포트 값이 잘못된 경우.
        """
        username = os.environ.get("SMTP_USERNAME", "").strip()
        raw_password = os.environ.get("SMTP_APP_PASSWORD", "").strip()
        recipient = os.environ.get("MAIL_TO", "").strip()

        default_host = (
            "smtp.naver.com" if username.lower().endswith("@naver.com") else DEFAULT_SMTP_HOST
        )
        host = os.environ.get("SMTP_HOST", default_host).strip() or default_host
        raw_port = os.environ.get("SMTP_PORT", str(DEFAULT_SMTP_PORT)).strip()

        # Google 앱 비밀번호("abcd efgh ijkl mnop") 복사 시 포함된 공백/줄바꿈 제거
        compact_password = "".join(raw_password.split())
        password = (
            compact_password
            if host == DEFAULT_SMTP_HOST and len(compact_password) == 16
            else raw_password
        )

        missing = [
            name
            for name, value in (
                ("SMTP_USERNAME", username),
                ("SMTP_APP_PASSWORD", password),
                ("MAIL_TO", recipient),
            )
            if not value
        ]
        if missing:
            raise EmailNotificationError(
                f"이메일 발송에 필요한 환경 변수가 누락되었습니다: {', '.join(missing)}"
            )

        try:
            port = int(raw_port)
        except ValueError as exc:
            raise EmailNotificationError(f"SMTP_PORT 값이 올바르지 않습니다: {raw_port}") from exc

        return cls(
            smtp_host=host,
            smtp_port=port,
            smtp_username=username,
            smtp_app_password=password,
            recipient_email=recipient,
        )


class _SMTPClientProtocol(Protocol):
    """테스트 시 모킹 가능한 SMTP 컨텍스트 매니저 프로토콜."""

    def __enter__(self) -> _SMTPClientProtocol:
        """컨텍스트 진입."""

    def __exit__(self, exc_type: object, exc_val: object, exc_tb: object) -> None:
        """컨텍스트 종료."""

    def ehlo(self, name: str = "") -> object:
        """SMTP EHLO 인사."""

    def starttls(self, *, context: ssl.SSLContext | None = None) -> object:
        """STARTTLS 보안 업그레이드."""

    def login(self, user: str, password: str) -> object:
        """SMTP 서버 로그인."""

    def send_message(self, msg: EmailMessage) -> object:
        """이메일 메시지 전송."""


class _SMTPFactory(Protocol):
    """SMTP 클라이언트 생성 팩토리 프로토콜."""

    def __call__(self, host: str, port: int, *, timeout: float) -> _SMTPClientProtocol:
        """SMTP 클라이언트를 생성한다."""


def build_lesson_url(base_url: str, lesson_number: int) -> str:
    """특정 강좌로 바로 열리는 GitHub Pages URL을 생성한다.

    Args:
        base_url: GitHub Pages 기본 주소.
        lesson_number: 강좌 번호.

    Returns:
        `?lesson=N` 쿼리가 붙은 URL 문자열.
    """
    trimmed = base_url.strip().rstrip("/")
    if not trimmed:
        return ""
    return f"{trimmed}/?lesson={lesson_number}"


def build_email_message(
    lesson: GeneratedLesson,
    *,
    sender: str,
    recipient: str,
    site_url: str = "",
) -> EmailMessage:
    """강좌 요약과 바로가기 버튼이 포함된 HTML/텍스트 멀티파트 이메일을 구성한다.

    Args:
        lesson: 발송할 강좌 모델.
        sender: 발신자 이메일 주소.
        recipient: 수신자 이메일 주소.
        site_url: GitHub Pages 배포 URL (선택).

    Returns:
        전송 준비가 완료된 EmailMessage 객체.
    """
    direct_url = build_lesson_url(site_url, lesson.lesson_number)
    subject = f"[Semi & Test Lab] {lesson.lesson_number:02d}강: {lesson.title}"

    plain_lines = [
        f"{lesson.lesson_number:02d}강 ({lesson.stage})",
        lesson.title,
        "",
        lesson.summary,
        "",
        "[핵심 지표]",
        *[f"- {m.label}: {m.value} ({m.note})" for m in lesson.key_metrics],
        "",
        "[Wafer / ATE 실무 진단 포인트]",
        *[f"- 증상: {c.symptom} -> 원인: {c.suspected_fab_cause}" for c in lesson.diagnostic_cases],
    ]
    if direct_url:
        plain_lines.extend(["", f"웹사이트에서 도식·퀴즈 바로 보기: {direct_url}"])

    metrics_html = "".join(
        f"""
        <td style="width:33%; padding:10px; background:#f8fafc; border:1px solid #e2e8f0; border-radius:8px; vertical-align:top;">
          <div style="font-size:11px; color:#64748b; font-weight:600;">{html.escape(m.label)}</div>
          <div style="font-size:15px; color:#2563eb; font-weight:800; margin:4px 0;">{html.escape(m.value)}</div>
          <div style="font-size:12px; color:#475569;">{html.escape(m.note)}</div>
        </td>
        """
        for m in lesson.key_metrics
    )

    cases_html = "".join(
        f"""
        <li style="margin-bottom:10px;">
          <strong style="color:#b91c1c;">증상:</strong> {html.escape(c.symptom)}<br/>
          <span style="color:#334155;"><strong>의심 원인:</strong> {html.escape(c.suspected_fab_cause)}</span><br/>
          <span style="color:#1d4ed8;"><strong>테스트 대응:</strong> {html.escape(c.test_engineer_action)}</span>
        </li>
        """
        for c in lesson.diagnostic_cases
    )

    cta_html = (
        f"""
        <div style="margin:22px 0; text-align:center;">
          <a href="{html.escape(direct_url)}"
             style="display:inline-block; background:#2563eb; color:#ffffff; text-decoration:none;
                    font-weight:700; font-size:15px; padding:12px 24px; border-radius:10px;">
            웹페이지에서 SVG 도식 &amp; 퀴즈 바로 보기 →
          </a>
        </div>
        """
        if direct_url
        else ""
    )

    html_body = f"""<!DOCTYPE html>
<html lang="ko">
<body style="margin:0; padding:24px; background:#f1f5f9; font-family:'Malgun Gothic','Apple SD Gothic Neo',sans-serif; color:#0f172a;">
  <div style="max-width:640px; margin:0 auto; background:#ffffff; border:1px solid #e2e8f0; border-radius:16px; overflow:hidden;">
    <div style="background:#0f172a; color:#ffffff; padding:22px 26px;">
      <div style="font-size:12px; color:#93c5fd; font-weight:700; margin-bottom:6px;">
        {lesson.lesson_number:02d}강 · {html.escape(lesson.stage)} · {html.escape(lesson.published_date)}
      </div>
      <h1 style="margin:0; font-size:20px; line-height:1.4;">{html.escape(lesson.title)}</h1>
    </div>

    <div style="padding:24px 26px;">
      <p style="margin:0 0 18px; font-size:14px; line-height:1.6; color:#334155;">
        {html.escape(lesson.summary)}
      </p>

      <table width="100%" cellspacing="6" cellpadding="0" style="border-collapse:separate; margin-bottom:18px;">
        <tr>{metrics_html}</tr>
      </table>

      {cta_html}

      <div style="background:#f8fafc; border:1px solid #e2e8f0; border-radius:10px; padding:16px;">
        <div style="font-size:13px; font-weight:700; color:#0f172a; margin-bottom:10px;">
          Wafer / ATE 실무 진단 포인트
        </div>
        <ul style="margin:0; padding-left:18px; font-size:13px; line-height:1.55;">
          {cases_html}
        </ul>
      </div>
    </div>
  </div>
</body>
</html>
"""

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = recipient
    msg.set_content("\n".join(plain_lines))
    msg.add_alternative(html_body, subtype="html")
    return msg


def _send_once(
    message: EmailMessage,
    config: EmailConfig,
    *,
    port: int,
    use_starttls: bool,
    factory: _SMTPFactory,
) -> None:
    """단일 포트/방식으로 SMTP 연결, 인증, 전송을 수행한다."""
    phase = "connect"
    try:
        with factory(config.smtp_host, port, timeout=30.0) as server:
            phase = "ehlo"
            server.ehlo()
            if use_starttls:
                phase = "starttls"
                server.starttls(context=ssl.create_default_context())
                server.ehlo()
            phase = "login"
            server.login(config.smtp_username, config.smtp_app_password)
            phase = "send_message"
            server.send_message(message)
    except smtplib.SMTPServerDisconnected as exc:
        hint = (
            " (인증 정보 불일치 시 Gmail이 AUTH LOGIN 재시도 중 연결을 종료할 수 있습니다. "
            "SMTP_USERNAME과 16자리 앱 비밀번호를 확인하세요.)"
            if phase == "login"
            else ""
        )
        raise EmailNotificationError(
            f"SMTP {config.smtp_host}:{port} [{phase}] 단계 실패: {exc}{hint}"
        ) from exc
    except (smtplib.SMTPException, OSError) as exc:
        raise EmailNotificationError(
            f"SMTP {config.smtp_host}:{port} [{phase}] 단계 실패: {exc}"
        ) from exc


def deliver_email_message(
    message: EmailMessage,
    config: EmailConfig,
    *,
    log_label: str = "이메일",
    smtp_factory: _SMTPFactory | None = None,
) -> None:
    """구성된 EmailMessage를 SMTP(SSL 465 및 STARTTLS 587 폴백)로 전송한다.

    Args:
        message: 전송할 EmailMessage 객체.
        config: SMTP 인증 및 수신자 설정.
        log_label: 로그 출력용 식별 문구.
        smtp_factory: 단위 테스트용 SMTP 생성 팩토리.

    Raises:
        EmailNotificationError: 모든 연결·인증·전송 시도가 실패한 경우 발생.
    """
    if smtp_factory is not None:
        _send_once(
            message,
            config,
            port=config.smtp_port,
            use_starttls=config.smtp_port != DEFAULT_SMTP_PORT,
            factory=smtp_factory,
        )
        LOGGER.info("%s 발송 완료", log_label)
        return

    attempts: list[tuple[int, bool, _SMTPFactory]] = [
        (
            config.smtp_port,
            config.smtp_port != DEFAULT_SMTP_PORT,
            smtplib.SMTP if config.smtp_port != DEFAULT_SMTP_PORT else smtplib.SMTP_SSL,
        ),  # type: ignore[list-item]
    ]
    if config.smtp_port == DEFAULT_SMTP_PORT:
        attempts.append((FALLBACK_STARTTLS_PORT, True, smtplib.SMTP))  # type: ignore[arg-type]

    last_error: EmailNotificationError | None = None
    for idx, (port, use_starttls, factory) in enumerate(attempts):
        try:
            _send_once(
                message,
                config,
                port=port,
                use_starttls=use_starttls,
                factory=factory,
            )
            LOGGER.info(
                "%s 발송 완료 (host=%s, port=%d)",
                log_label,
                config.smtp_host,
                port,
            )
            return
        except EmailNotificationError as exc:
            last_error = exc
            LOGGER.warning("시도 %d/%d 실패: %s", idx + 1, len(attempts), exc)
            # 인증 오류(535) 또는 로그인 단계 연결 종료는 포트를 바꿔도 동일하므로 즉시 중단한다.
            err_lower = str(exc).lower()
            if "535" in err_lower or "authentication" in err_lower or "[login]" in err_lower:
                break

    assert last_error is not None
    raise last_error


def send_lesson_email(
    lesson: GeneratedLesson,
    config: EmailConfig,
    *,
    site_url: str = "",
    smtp_factory: _SMTPFactory | None = None,
) -> None:
    """SMTP(SSL 465 및 실패 시 STARTTLS 587 폴백)를 통해 강좌 알림 이메일을 발송한다.

    Args:
        lesson: 발송할 강좌 모델.
        config: SMTP 인증 및 수신자 설정.
        site_url: GitHub Pages 배포 URL.
        smtp_factory: 단위 테스트용 SMTP 생성 팩토리.

    Raises:
        EmailNotificationError: 모든 연결·인증·전송 시도가 실패한 경우 발생.
    """
    message = build_email_message(
        lesson,
        sender=config.smtp_username,
        recipient=config.recipient_email,
        site_url=site_url,
    )
    deliver_email_message(
        message,
        config,
        log_label=f"강좌 {lesson.lesson_number:02d}강 알림 메일",
        smtp_factory=smtp_factory,
    )
