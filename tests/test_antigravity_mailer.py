"""Antigravity HTML 가이드 이메일 발송 모듈(antigravity_mailer.py) 단위 테스트."""

from __future__ import annotations

import importlib.util
import smtplib
from email.message import EmailMessage
from pathlib import Path
from types import ModuleType

import pytest

from semi_study.antigravity_generator import build_seed_lesson_one, save_antigravity_catalog
from semi_study.antigravity_mailer import (
    build_antigravity_guide_email,
    build_lesson_urls,
    prepare_standalone_html,
    send_antigravity_guide_email,
)
from semi_study.antigravity_models import AntigravityCatalog
from semi_study.notifier import EmailConfig, EmailNotificationError


class _FakeSMTP:
    """smtplib SMTP 모킹 객체."""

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
            raise smtplib.SMTPException("smtp error")
        self.sent_messages.append(msg)


def _load_cli_module() -> ModuleType:
    script_path = Path(__file__).resolve().parent.parent / "scripts" / "send_antigravity_guide.py"
    spec = importlib.util.spec_from_file_location("send_antigravity_guide", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_build_lesson_urls_and_standalone_html() -> None:
    """강좌별 URL 생성과 첨부용 HTML <base> 태그 삽입을 검증한다."""
    lesson = build_seed_lesson_one()
    player_url, mp4_url = build_lesson_urls("https://example.github.io/dawn/", lesson)
    assert player_url == "https://example.github.io/dawn/antigravity-guide.html?lesson=1"
    assert mp4_url == "https://example.github.io/dawn/assets/antigravity-master.mp4"

    raw = "<!DOCTYPE html><html><head><title>Test</title></head><body>Hi</body></html>"
    patched = prepare_standalone_html(raw, site_base_url="https://example.github.io/dawn").decode(
        "utf-8"
    )
    assert '<base href="https://example.github.io/dawn/" />' in patched
    assert (
        prepare_standalone_html(patched, site_base_url="https://example.github.io/dawn")
        .decode("utf-8")
        .count("<base ")
        == 1
    )


def test_build_antigravity_guide_email_with_attachment(tmp_path: Path) -> None:
    """인라인 HTML 본문과 첨부파일(antigravity-guide.html)이 정상 생성되는지 검증한다."""
    html_file = tmp_path / "antigravity-guide.html"
    html_file.write_text(
        "<!DOCTYPE html><html><head><meta charset='UTF-8'></head><body><h1>Guide</h1></body></html>",
        encoding="utf-8",
    )
    lesson = build_seed_lesson_one().model_copy(
        update={
            "lesson_number": 2,
            "title": "GEMINI.md 규칙 설계 실전",
            "video_path": "assets/videos/lesson-02.mp4",
        }
    )

    msg = build_antigravity_guide_email(
        sender="rkdtoqur1@gmail.com",
        recipient="rkdtoqur123@naver.com",
        lesson=lesson,
        site_base_url="https://rkdtoqur1-lang.github.io/dawn/",
        guide_html_path=html_file,
        send_date="2026-12-07",
    )

    assert msg["To"] == "rkdtoqur123@naver.com"
    assert "02강" in str(msg["Subject"])
    assert "2026-12-07" in str(msg["Subject"])
    html_part = msg.get_body(preferencelist=("html",))
    assert html_part is not None
    html_content = html_part.get_content()
    assert "https://rkdtoqur1-lang.github.io/dawn/antigravity-guide.html?lesson=2" in html_content
    assert "https://rkdtoqur1-lang.github.io/dawn/assets/videos/lesson-02.mp4" in html_content
    assert "다른 사람들은 어떻게 활용할까?" in html_content
    assert "BEFORE" in html_content and "AFTER" in html_content

    attachments = list(msg.iter_attachments())
    assert len(attachments) == 1
    assert attachments[0].get_filename() == "antigravity-guide.html"
    attached_payload = attachments[0].get_content()
    assert '<base href="https://rkdtoqur1-lang.github.io/dawn/" />' in attached_payload


def test_build_antigravity_guide_email_missing_file_raises(tmp_path: Path) -> None:
    """존재하지 않는 첨부 파일 경로 전달 시 EmailNotificationError가 발생하는지 검증한다."""
    missing = tmp_path / "missing.html"
    with pytest.raises(EmailNotificationError):
        build_antigravity_guide_email(
            sender="a@gmail.com",
            recipient="b@naver.com",
            guide_html_path=missing,
        )


def test_send_antigravity_guide_email_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """메일 발송 성공/실패 및 CLI 최신 강좌 선택·수신자 오버라이드를 검증한다."""
    html_file = tmp_path / "antigravity-guide.html"
    html_file.write_text("<html><head></head><body>ok</body></html>", encoding="utf-8")
    catalog_path = tmp_path / "antigravity-lessons.json"
    lesson2 = build_seed_lesson_one().model_copy(update={"lesson_number": 2, "title": "2강 테스트"})
    save_antigravity_catalog(
        AntigravityCatalog(lessons=[build_seed_lesson_one(), lesson2]), catalog_path
    )

    config = EmailConfig(
        smtp_username="rkdtoqur1@gmail.com",
        smtp_app_password="app-password",
        recipient_email="rkdtoqur123@naver.com",
    )
    fake_ok = _FakeSMTP()
    send_antigravity_guide_email(
        config,
        lesson=lesson2,
        guide_html_path=html_file,
        send_date="2026-12-07",
        smtp_factory=lambda host, port, *, timeout: fake_ok,
    )
    assert len(fake_ok.sent_messages) == 1
    assert fake_ok.logged_in == ("rkdtoqur1@gmail.com", "app-password")

    fake_fail = _FakeSMTP(fail_on_send=True)
    with pytest.raises(EmailNotificationError):
        send_antigravity_guide_email(
            config,
            lesson=lesson2,
            guide_html_path=html_file,
            smtp_factory=lambda host, port, *, timeout: fake_fail,
        )

    cli = _load_cli_module()
    captured_lessons: list[int] = []
    monkeypatch.setenv("SMTP_USERNAME", "rkdtoqur1@gmail.com")
    monkeypatch.setenv("SMTP_APP_PASSWORD", "app-password")
    monkeypatch.delenv("MAIL_TO", raising=False)
    monkeypatch.setattr(
        cli,
        "send_antigravity_guide_email",
        lambda *a, **kw: captured_lessons.append(kw["lesson"].lesson_number),
    )
    rc = cli.main(
        [
            "--catalog",
            str(catalog_path),
            "--guide-html",
            str(html_file),
            "--recipient",
            "rkdtoqur123@naver.com",
        ]
    )
    assert rc == 0
    assert captured_lessons == [2]
