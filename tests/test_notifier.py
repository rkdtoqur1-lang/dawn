"""이메일 자동 발송 모듈(notifier.py) 단위 테스트."""

from __future__ import annotations

import smtplib
from email.message import EmailMessage

import pytest

from semi_study.curriculum import get_topic_by_number
from semi_study.generator import generate_sample_lesson
from semi_study.notifier import (
    EmailConfig,
    EmailNotificationError,
    build_email_message,
    build_lesson_url,
    send_lesson_email,
)


class _FakeSMTP:
    """smtplib.SMTP_SSL 모킹 객체."""

    def __init__(self, *, fail_on_send: bool = False) -> None:
        self.fail_on_send = fail_on_send
        self.logged_in: tuple[str, str] | None = None
        self.sent_messages: list[EmailMessage] = []

    def __enter__(self) -> _FakeSMTP:
        return self

    def __exit__(self, exc_type: object, exc_val: object, exc_tb: object) -> None:
        return None

    def ehlo(self, name: str = "") -> None:
        del name

    def starttls(self, *, context: object = None) -> None:
        del context

    def login(self, user: str, password: str) -> None:
        self.logged_in = (user, password)

    def send_message(self, msg: EmailMessage) -> None:
        if self.fail_on_send:
            raise smtplib.SMTPException("smtp rejected")
        self.sent_messages.append(msg)


def test_build_lesson_url_appends_query() -> None:
    """GitHub Pages 기본 URL에 ?lesson=N 쿼리가 정확히 붙는지 검증한다."""
    assert build_lesson_url("https://user.github.io/semi-study/", 2) == (
        "https://user.github.io/semi-study/?lesson=2"
    )
    assert build_lesson_url("", 2) == ""


def test_build_email_message_includes_html_and_direct_link() -> None:
    """이메일 제목, 수신자, HTML 본문, 직링크가 올바르게 생성되는지 검증한다."""
    lesson = generate_sample_lesson(get_topic_by_number(2))
    msg = build_email_message(
        lesson,
        sender="sender@gmail.com",
        recipient="rkdtoqur123@naver.com",
        site_url="https://example.github.io/semi-study",
    )

    assert msg["To"] == "rkdtoqur123@naver.com"
    assert "02강" in str(msg["Subject"])
    html_part = msg.get_body(preferencelist=("html",))
    assert html_part is not None
    assert "https://example.github.io/semi-study/?lesson=2" in html_part.get_content()


def test_send_lesson_email_success_and_error() -> None:
    """모킹된 SMTP 클라이언트로 발송 성공과 오류 예외 처리를 검증한다."""
    lesson = generate_sample_lesson(get_topic_by_number(2))
    config = EmailConfig(
        smtp_username="sender@gmail.com",
        smtp_app_password="app-password",
        recipient_email="rkdtoqur123@naver.com",
    )

    fake_ok = _FakeSMTP()
    send_lesson_email(
        lesson,
        config,
        site_url="https://example.github.io/semi-study",
        smtp_factory=lambda host, port, *, timeout: fake_ok,
    )
    assert fake_ok.logged_in == ("sender@gmail.com", "app-password")
    assert len(fake_ok.sent_messages) == 1

    fake_fail = _FakeSMTP(fail_on_send=True)
    with pytest.raises(EmailNotificationError):
        send_lesson_email(
            lesson,
            config,
            smtp_factory=lambda host, port, *, timeout: fake_fail,
        )


def test_email_config_from_env_strips_gmail_app_password_spaces(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Gmail 앱 비밀번호에 공백이 포함돼 있어도 자동 정규화되는지 검증한다."""
    monkeypatch.setenv("SMTP_USERNAME", "rkdtoqur1@gmail.com")
    monkeypatch.setenv("SMTP_APP_PASSWORD", "abcd efgh ijkl mnop")
    monkeypatch.setenv("MAIL_TO", "rkdtoqur123@naver.com")

    cfg = EmailConfig.from_env()
    assert cfg.smtp_host == "smtp.gmail.com"
    assert cfg.smtp_app_password == "abcdefghijklmnop"


def test_email_config_from_env_raises_when_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """필수 환경 변수 누락 시 EmailNotificationError가 발생하는지 검증한다."""
    monkeypatch.delenv("SMTP_USERNAME", raising=False)
    monkeypatch.delenv("SMTP_APP_PASSWORD", raising=False)
    monkeypatch.delenv("MAIL_TO", raising=False)

    with pytest.raises(EmailNotificationError):
        EmailConfig.from_env()
