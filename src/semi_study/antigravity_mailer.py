"""Antigravity 일일 실전 영상과 HTML 가이드를 Gmail SMTP로 발송하는 모듈."""

from __future__ import annotations

import html
import logging
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path

from semi_study.antigravity_generator import build_seed_lesson_one
from semi_study.antigravity_models import GeneratedAntigravityLesson
from semi_study.notifier import (
    EmailConfig,
    EmailNotificationError,
    _SMTPFactory,
    deliver_email_message,
)

LOGGER = logging.getLogger(__name__)
KST = timezone(timedelta(hours=9))
DEFAULT_SITE_BASE_URL = "https://rkdtoqur1-lang.github.io/dawn/"
GUIDE_PAGE_FILENAME = "antigravity-guide.html"


def build_lesson_urls(
    site_base_url: str,
    lesson: GeneratedAntigravityLesson,
) -> tuple[str, str]:
    """GitHub Pages 기준 특정 강좌 플레이어 URL과 MP4 직링크를 생성한다."""
    base = site_base_url.strip().rstrip("/")
    if not base:
        return ("", "")
    return (
        f"{base}/{GUIDE_PAGE_FILENAME}?lesson={lesson.lesson_number}",
        f"{base}/{lesson.video_path.lstrip('/')}",
    )


def prepare_standalone_html(html_text: str, *, site_base_url: str) -> bytes:
    """첨부파일 단독 실행 시에도 웹 자산이 로드되도록 `<base>` 태그를 보강한다."""
    base = site_base_url.strip().rstrip("/")
    if not base or "<base " in html_text:
        return html_text.encode("utf-8")

    base_tag = f'  <base href="{html.escape(base)}/" />\n'
    if "<head>" in html_text:
        patched = html_text.replace("<head>", f"<head>\n{base_tag}", 1)
    else:
        patched = f"{base_tag}{html_text}"
    return patched.encode("utf-8")


def _fmt_mmss(seconds: float) -> str:
    total = int(round(seconds))
    return f"{total // 60:02d}:{total % 60:02d}"


def build_antigravity_guide_email(
    *,
    sender: str,
    recipient: str,
    lesson: GeneratedAntigravityLesson | None = None,
    site_base_url: str = DEFAULT_SITE_BASE_URL,
    guide_html_path: Path | None = None,
    send_date: str | None = None,
) -> EmailMessage:
    """최신 Antigravity 영상 강좌 요약, 실전 사례, HTML 첨부가 포함된 이메일을 생성한다."""
    target = lesson or build_seed_lesson_one()
    date_label = send_date or datetime.now(KST).strftime("%Y-%m-%d")
    player_url, mp4_url = build_lesson_urls(site_base_url, target)
    subject = f"[Antigravity {target.lesson_number:02d}강] {target.title} ({date_label})"

    plain_lines = [
        f"Antigravity 실전 영상 {target.lesson_number:02d}강 ({target.stage})",
        target.title,
        "",
        target.summary,
        "",
        f"- 웹 플레이어 바로 보기: {player_url}" if player_url else "",
        f"- MP4 영상 바로 열기: {mp4_url}" if mp4_url else "",
        "",
        "[다른 사람들은 어떻게 활용할까?]",
        *[
            f"- {c.persona}: {c.scenario} (예: {c.example_prompt})"
            for c in target.real_world_cases
        ],
        "",
        f"[Pro Tip] {target.pro_tip}",
        f"[흔한 실수] {target.pitfall}",
        "",
        "[오늘의 실천 체크리스트]",
        *[f"{idx + 1}. {item}" for idx, item in enumerate(target.checklist)],
    ]

    chapter_rows_html = "".join(
        f"""
        <tr>
          <td style="padding:9px 12px; border-bottom:1px solid #e2e8f0; width:72px; font-family:Consolas,monospace; font-weight:700; color:#0284c7; font-size:12px;">
            {html.escape(c.scene)}<br/><span style="color:#64748b; font-weight:500;">{_fmt_mmss(c.start)}</span>
          </td>
          <td style="padding:9px 12px; border-bottom:1px solid #e2e8f0; font-size:13px; font-weight:600; color:#0f172a;">
            {html.escape(c.title)}
          </td>
        </tr>
        """
        for c in target.chapters
    )

    cases_html = "".join(
        f"""
        <div style="background:#f8fafc; border:1px solid #cbd5e1; border-radius:10px; padding:12px 14px; margin-bottom:10px;">
          <div style="font-size:12px; font-weight:800; color:#0284c7; margin-bottom:4px;">{html.escape(c.persona)}</div>
          <div style="font-size:13px; color:#334155; line-height:1.5; margin-bottom:6px;">{html.escape(c.scenario)}</div>
          <div style="font-size:12px; color:#0f172a; background:#e2e8f0; padding:6px 10px; border-radius:6px; font-family:Consolas,monospace;">"{html.escape(c.example_prompt)}"</div>
        </div>
        """
        for c in target.real_world_cases
    )

    prompt_compare_html = ""
    if target.prompt_before and target.prompt_after:
        prompt_compare_html = f"""
        <table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse; margin-bottom:18px;">
          <tr>
            <td style="width:49%; vertical-align:top; background:#fff1f2; border:1px solid #fecdd3; border-radius:10px; padding:12px;">
              <div style="font-size:12px; font-weight:800; color:#be123c; margin-bottom:4px;">BEFORE · 모호한 지시</div>
              <div style="font-size:13px; color:#881337; line-height:1.5;">"{html.escape(target.prompt_before)}"</div>
            </td>
            <td style="width:2%;"></td>
            <td style="width:49%; vertical-align:top; background:#eff6ff; border:1px solid #bfdbfe; border-radius:10px; padding:12px;">
              <div style="font-size:12px; font-weight:800; color:#1d4ed8; margin-bottom:4px;">AFTER · 고수의 지시</div>
              <div style="font-size:13px; color:#1e3a8a; line-height:1.5;">"{html.escape(target.prompt_after)}"</div>
            </td>
          </tr>
        </table>
        """

    checklist_html = "".join(
        f"<li style='margin-bottom:4px;'>{html.escape(item)}</li>" for item in target.checklist
    )

    cta_buttons = ""
    if player_url:
        cta_buttons = f"""
        <div style="margin:20px 0; text-align:center;">
          <a href="{html.escape(player_url)}"
             style="display:inline-block; background:#0284c7; color:#ffffff; text-decoration:none;
                    font-weight:700; font-size:15px; padding:13px 24px; border-radius:10px; margin:4px;">
            {target.lesson_number:02d}강 영상 바로 시청하기 ({_fmt_mmss(target.duration_sec)}) →
          </a>
          <a href="{html.escape(mp4_url)}"
             style="display:inline-block; background:#0f172a; color:#38bdf8; text-decoration:none;
                    font-weight:700; font-size:14px; padding:12px 18px; border-radius:10px; border:1px solid #38bdf8; margin:4px;">
            MP4 직접 열기
          </a>
        </div>
        """

    html_body = f"""<!DOCTYPE html>
<html lang="ko">
<body style="margin:0; padding:24px; background:#0b1120; font-family:'Malgun Gothic','Apple SD Gothic Neo',sans-serif; color:#0f172a;">
  <div style="max-width:660px; margin:0 auto; background:#ffffff; border-radius:16px; overflow:hidden; border:1px solid #1e293b;">
    <div style="background:#0f172a; color:#f8fafc; padding:26px 28px; border-bottom:3px solid #38bdf8;">
      <div style="font-size:12px; color:#38bdf8; font-weight:700; letter-spacing:0.04em; margin-bottom:8px;">
        ANTIGRAVITY DAILY MASTER · {target.lesson_number:02d}강 · {html.escape(target.stage)} · {html.escape(date_label)}
      </div>
      <h1 style="margin:0 0 8px; font-size:20px; line-height:1.4; color:#ffffff;">
        {html.escape(target.title)}
      </h1>
      <p style="margin:0; font-size:13px; color:#cbd5e1; line-height:1.55;">
        {html.escape(target.summary)}
      </p>
    </div>

    <div style="padding:24px 26px;">
      {cta_buttons}

      {f'<div style="font-size:14px; font-weight:800; color:#0f172a; margin-bottom:8px;">다른 사람들은 어떻게 활용할까?</div>{cases_html}' if cases_html else ''}

      {prompt_compare_html}

      <table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse; margin-bottom:18px;">
        <tr>
          <td style="width:49%; vertical-align:top; background:#ecfdf5; border:1px solid #a7f3d0; border-radius:10px; padding:12px;">
            <div style="font-size:12px; font-weight:800; color:#047857; margin-bottom:4px;">PRO TIP</div>
            <div style="font-size:13px; color:#065f46; line-height:1.5;">{html.escape(target.pro_tip)}</div>
          </td>
          <td style="width:2%;"></td>
          <td style="width:49%; vertical-align:top; background:#fef2f2; border:1px solid #fecaca; border-radius:10px; padding:12px;">
            <div style="font-size:12px; font-weight:800; color:#b91c1c; margin-bottom:4px;">흔한 실수</div>
            <div style="font-size:13px; color:#7f1d1d; line-height:1.5;">{html.escape(target.pitfall)}</div>
          </td>
        </tr>
      </table>

      <div style="background:#f8fafc; border:1px solid #cbd5e1; border-radius:12px; padding:16px; margin-bottom:18px;">
        <div style="font-size:13px; font-weight:800; color:#0f172a; margin-bottom:8px;">
          오늘의 10분 실천 체크리스트
        </div>
        <ol style="margin:0; padding-left:20px; font-size:13px; color:#334155; line-height:1.6;">
          {checklist_html}
        </ol>
      </div>

      <div style="font-size:13px; font-weight:800; color:#0f172a; margin-bottom:8px;">
        실전 코드 · 설정 ({html.escape(target.code_title)})
      </div>
      <pre style="margin:0 0 18px; padding:14px; background:#0f172a; color:#e2e8f0; border-radius:10px; font-family:Consolas,monospace; font-size:12px; line-height:1.5; white-space:pre-wrap;">{html.escape(target.code_snippet)}</pre>

      <div style="font-size:13px; font-weight:800; color:#0f172a; margin-bottom:8px;">
        영상 챕터 타임라인
      </div>
      <table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse; border:1px solid #e2e8f0; border-radius:10px; overflow:hidden;">
        {chapter_rows_html}
      </table>
    </div>

    <div style="background:#f8fafc; border-top:1px solid #e2e8f0; padding:14px 26px; font-size:12px; color:#64748b; text-align:center;">
      첨부된 <code>antigravity-guide.html</code>을 열면 1강부터 최신 강좌까지 영상·자막·사례를 모두 보실 수 있습니다.
    </div>
  </div>
</body>
</html>
"""

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = recipient
    msg.set_content("\n".join(line for line in plain_lines if line is not None))
    msg.add_alternative(html_body, subtype="html")

    if guide_html_path is not None:
        try:
            raw_html = guide_html_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise EmailNotificationError(
                f"첨부용 HTML 파일을 읽을 수 없습니다 ({guide_html_path}): {exc}"
            ) from exc
        attachment_bytes = prepare_standalone_html(raw_html, site_base_url=site_base_url)
        msg.add_attachment(
            attachment_bytes,
            maintype="text",
            subtype="html",
            filename=GUIDE_PAGE_FILENAME,
        )

    return msg


def send_antigravity_guide_email(
    config: EmailConfig,
    *,
    lesson: GeneratedAntigravityLesson | None = None,
    site_base_url: str = DEFAULT_SITE_BASE_URL,
    guide_html_path: Path | None = None,
    send_date: str | None = None,
    smtp_factory: _SMTPFactory | None = None,
) -> None:
    """Antigravity 영상 강좌 요약 메일을 SMTP를 통해 발송한다."""
    message = build_antigravity_guide_email(
        sender=config.smtp_username,
        recipient=config.recipient_email,
        lesson=lesson,
        site_base_url=site_base_url,
        guide_html_path=guide_html_path,
        send_date=send_date,
    )
    target_num = lesson.lesson_number if lesson is not None else 1
    deliver_email_message(
        message,
        config,
        log_label=f"Antigravity {target_num:02d}강 영상 가이드 메일",
        smtp_factory=smtp_factory,
    )
