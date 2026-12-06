"""Antigravity 실전 마스터 영상과 HTML 가이드를 매일 이메일로 발송하는 모듈."""

from __future__ import annotations

import html
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path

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


@dataclass(frozen=True)
class GuideChapter:
    """이메일 요약 카드에 포함할 Antigravity 영상 챕터 정보."""

    number: str
    timestamp: str
    title: str
    takeaway: str


GUIDE_CHAPTERS: tuple[GuideChapter, ...] = (
    GuideChapter("01", "00:00", "패러다임 전환", "질문·복붙 챗봇에서 Plan→Edit→Run→Verify 자율 실행 팀으로 전환"),
    GuideChapter("02", "00:31", "3가지 모드", "Tab(자동완성·점프) · Ctrl+I(부분 수정) · Sidebar Agent / 2.0 / agy CLI"),
    GuideChapter("03", "01:05", "GEMINI.md 규칙", "프로젝트 루트에 기술 스택·금지 사항·검증 명령만 간결히 고정"),
    GuideChapter("04", "01:37", "Skills 자산화", ".agents/skills/SKILL.md + Progressive Disclosure로 반복 업무 패키징"),
    GuideChapter("05", "02:06", "슬래시 커맨드", "/plan · /goal · /schedule · /teamwork · /learn 5총사 활용"),
    GuideChapter("06", "02:39", "서브에이전트 & 검증", "research·browser 위임으로 컨텍스트 보호 후 ruff·mypy·pytest 검증"),
    GuideChapter("07", "03:13", "MCP & 안전 수칙", "mcp_config.json 외부 연동 + Terminal Sandbox 및 .env 시크릿 분리"),
    GuideChapter("08", "03:48", "3단계 체크리스트", "10줄 GEMINI.md → 반복 프롬프트 Skill화 → /plan 후 테스트 완주"),
)


def build_guide_urls(site_base_url: str) -> tuple[str, str, str]:
    """GitHub Pages 기준 HTML 가이드, MP4 영상, 요약 MD URL을 생성한다.

    Args:
        site_base_url: GitHub Pages 루트 URL.

    Returns:
        `(guide_url, mp4_url, md_url)` 튜플.
    """
    base = site_base_url.strip().rstrip("/")
    if not base:
        return ("", "", "")
    return (
        f"{base}/{GUIDE_PAGE_FILENAME}",
        f"{base}/assets/antigravity-master.mp4",
        f"{base}/assets/antigravity-master-guide.md",
    )


def prepare_standalone_html(html_text: str, *, site_base_url: str) -> bytes:
    """첨부파일 단독 실행 시에도 영상·스타일이 동작하도록 `<base>` 태그를 보강한다.

    Args:
        html_text: 원본 `antigravity-guide.html` 문자열.
        site_base_url: GitHub Pages 루트 URL.

    Returns:
        UTF-8 인코딩된 첨부용 HTML 바이트열.
    """
    base = site_base_url.strip().rstrip("/")
    if not base or "<base " in html_text:
        return html_text.encode("utf-8")

    base_tag = f'  <base href="{html.escape(base)}/" />\n'
    if "<head>" in html_text:
        patched = html_text.replace("<head>", f"<head>\n{base_tag}", 1)
    else:
        patched = f"{base_tag}{html_text}"
    return patched.encode("utf-8")


def build_antigravity_guide_email(
    *,
    sender: str,
    recipient: str,
    site_base_url: str = DEFAULT_SITE_BASE_URL,
    guide_html_path: Path | None = None,
    send_date: str | None = None,
) -> EmailMessage:
    """Gmail 호환 인라인 HTML 요약 카드와 HTML 첨부가 포함된 이메일을 생성한다.

    Args:
        sender: 발신자 Gmail 주소.
        recipient: 수신자 이메일 주소.
        site_base_url: GitHub Pages 루트 URL.
        guide_html_path: 첨부할 `antigravity-guide.html` 경로 (없으면 본문만 발송).
        send_date: 제목 표기용 날짜 문자열(`YYYY-MM-DD`). 생략 시 현재 KST 날짜 사용.

    Returns:
        전송 준비가 완료된 EmailMessage 객체.

    Raises:
        EmailNotificationError: 지정된 HTML 첨부 파일 읽기에 실패한 경우.
    """
    date_label = send_date or datetime.now(KST).strftime("%Y-%m-%d")
    guide_url, mp4_url, md_url = build_guide_urls(site_base_url)
    subject = f"[Antigravity 마스터] AI 활용능력 극대화 영상 & 가이드 ({date_label})"

    plain_lines = [
        f"Antigravity 실전 마스터 영상 & 가이드 ({date_label})",
        "",
        "AI를 '질문하는 챗봇'에서 '규칙·스킬·도구로 완주하는 AI 팀'으로 쓰는 핵심 요약입니다.",
        "",
        f"- 웹 플레이어 바로 보기: {guide_url}" if guide_url else "- 웹 플레이어 URL 미지정",
        f"- 1080p MP4 바로 보기: {mp4_url}" if mp4_url else "",
        f"- NotebookLM 요약 MD: {md_url}" if md_url else "",
        "",
        "[8개 챕터 핵심 요약]",
        *[f"- {c.number} ({c.timestamp}) {c.title}: {c.takeaway}" for c in GUIDE_CHAPTERS],
        "",
        "[오늘 바로 적용 3단계]",
        "1. 프로젝트 루트에 10줄짜리 GEMINI.md 규칙 파일 만들기",
        "2. 주 2회 이상 반복하는 프롬프트 1개를 .agents/skills/<이름>/SKILL.md로 저장하기",
        "3. 큰 작업은 /plan으로 설계 합의 후 ruff·mypy·pytest 검증까지 끝내기",
    ]

    chapter_rows_html = "".join(
        f"""
        <tr>
          <td style="padding:10px 12px; border-bottom:1px solid #e2e8f0; width:64px; font-family:Consolas,monospace; font-weight:700; color:#0284c7; font-size:12px;">
            {html.escape(c.number)}<br/><span style="color:#64748b; font-weight:500;">{html.escape(c.timestamp)}</span>
          </td>
          <td style="padding:10px 12px; border-bottom:1px solid #e2e8f0;">
            <div style="font-size:14px; font-weight:700; color:#0f172a; margin-bottom:2px;">{html.escape(c.title)}</div>
            <div style="font-size:13px; color:#475569; line-height:1.45;">{html.escape(c.takeaway)}</div>
          </td>
        </tr>
        """
        for c in GUIDE_CHAPTERS
    )

    cta_buttons = ""
    if guide_url:
        cta_buttons = f"""
        <div style="margin:22px 0; text-align:center;">
          <a href="{html.escape(guide_url)}"
             style="display:inline-block; background:#0284c7; color:#ffffff; text-decoration:none;
                    font-weight:700; font-size:15px; padding:13px 24px; border-radius:10px; margin:4px;">
            1080p 마스터 영상 바로 시청하기 →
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
        DAILY ANTIGRAVITY MASTER · {html.escape(date_label)}
      </div>
      <h1 style="margin:0 0 8px; font-size:21px; line-height:1.38; color:#ffffff;">
        Antigravity 실전 마스터 — AI를 '도구'에서 '팀'으로 쓰는 법
      </h1>
      <p style="margin:0; font-size:13px; color:#cbd5e1; line-height:1.55;">
        Gmail 보안 정책상 이메일 본문에서는 <code>&lt;video&gt;</code>가 재생되지 않아,
        깔끔한 요약 카드와 바로보기 링크 및 첨부파일(<code>antigravity-guide.html</code>)로 함께 전달합니다.
      </p>
    </div>

    <div style="padding:24px 26px;">
      {cta_buttons}

      <div style="background:#f8fafc; border:1px solid #cbd5e1; border-radius:12px; padding:16px; margin-bottom:20px;">
        <div style="font-size:14px; font-weight:800; color:#0f172a; margin-bottom:10px;">
          오늘 바로 AI 활용능력 2배 올리는 3단계 체크리스트
        </div>
        <ol style="margin:0; padding-left:20px; font-size:13px; color:#334155; line-height:1.65;">
          <li><strong>GEMINI.md 10줄 작성:</strong> 기술 스택·금지 사항·필수 검증(<code>ruff</code>, <code>mypy</code>, <code>pytest</code>) 고정</li>
          <li><strong>반복 업무 Skill화:</strong> 주 2회 이상 쓰는 프롬프트를 <code>.agents/skills/&lt;이름&gt;/SKILL.md</code>로 저장</li>
          <li><strong>설계 합의 + 실행 검증:</strong> 큰 작업은 <code>/plan</code>으로 먼저 맞추고 테스트 통과까지 확인받기</li>
        </ol>
      </div>

      <div style="font-size:14px; font-weight:800; color:#0f172a; margin-bottom:8px;">
        영상 8개 챕터 타임라인 요약 (총 4분 22초)
      </div>
      <table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse; border:1px solid #e2e8f0; border-radius:10px; overflow:hidden; margin-bottom:20px;">
        {chapter_rows_html}
      </table>

      <div style="background:#eff6ff; border:1px solid #bfdbfe; border-radius:10px; padding:14px 16px; font-size:13px; color:#1e3a8a; line-height:1.55;">
        <strong>슬래시 커맨드 5총사 치트시트:</strong>
        <code>/plan</code>(설계 먼저) · <code>/goal</code>(끝까지 완주) · <code>/schedule</code>(주기 자동화) ·
        <code>/teamwork</code>(병렬 협업) · <code>/learn</code>(교정 노하우 영구 저장)
        {f'<br/><strong>NotebookLM 학습용 MD:</strong> <a href="{html.escape(md_url)}" style="color:#0284c7;">antigravity-master-guide.md 다운로드</a>' if md_url else ''}
      </div>
    </div>

    <div style="background:#f8fafc; border-top:1px solid #e2e8f0; padding:14px 26px; font-size:12px; color:#64748b; text-align:center;">
      첨부된 <code>antigravity-guide.html</code>을 브라우저로 열어도 웹 플레이어와 템플릿 복사 기능을 바로 이용하실 수 있습니다.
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
    site_base_url: str = DEFAULT_SITE_BASE_URL,
    guide_html_path: Path | None = None,
    send_date: str | None = None,
    smtp_factory: _SMTPFactory | None = None,
) -> None:
    """Antigravity 마스터 HTML 가이드를 SMTP를 통해 발송한다.

    Args:
        config: SMTP 인증 및 수신자 설정.
        site_base_url: GitHub Pages 루트 URL.
        guide_html_path: 첨부할 `antigravity-guide.html` 파일 경로.
        send_date: 제목에 표시할 날짜(`YYYY-MM-DD`).
        smtp_factory: 단위 테스트용 SMTP 생성 팩토리.

    Raises:
        EmailNotificationError: 파일 읽기 실패 또는 모든 SMTP 전송 시도가 실패한 경우.
    """
    message = build_antigravity_guide_email(
        sender=config.smtp_username,
        recipient=config.recipient_email,
        site_base_url=site_base_url,
        guide_html_path=guide_html_path,
        send_date=send_date,
    )
    deliver_email_message(
        message,
        config,
        log_label="Antigravity 마스터 가이드 메일",
        smtp_factory=smtp_factory,
    )
