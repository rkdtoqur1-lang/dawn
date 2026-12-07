"""Antigravity 일일 심화 영상 강좌(720p MP4, 문장별 VTT 자막, 포스터) 렌더링 모듈."""

from __future__ import annotations

import logging
import math
import re
import shutil
import subprocess
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from semi_study.antigravity_models import (
    AntigravityChapterMarker,
    AntigravityLessonDraft,
    AntigravityTopic,
    RealWorldUseCase,
    VideoSceneDraft,
)

LOGGER = logging.getLogger(__name__)
WIDTH = 1280
HEIGHT = 720
FPS = 24
SAMPLE_RATE = 48_000

# Palette
CYAN = (56, 189, 248)
INDIGO = (129, 140, 248)
EMERALD = (52, 211, 153)
AMBER = (251, 191, 36)
ROSE = (248, 113, 113)
WHITE = (248, 250, 252)
SLATE_200 = (226, 232, 240)
SLATE_300 = (203, 213, 225)


@dataclass(frozen=True)
class FontBundle:
    """운영체제에 맞춰 선택된 한국어·고정폭 폰트 경로 묶음."""

    bold: str
    medium: str
    regular: str
    mono: str


@dataclass(frozen=True)
class SubtitleCue:
    """음성 길이에 비례 배분된 문장 단위 자막 구간."""

    start: float
    end: float
    text: str


@dataclass(frozen=True)
class SceneTiming:
    """타임라인상의 단일 씬 시작·음성·자막·종료 시각."""

    scene: VideoSceneDraft
    wav_path: Path
    start: float
    speech_start: float
    speech_end: float
    end: float
    cues: tuple[SubtitleCue, ...]


class VideoRenderError(RuntimeError):
    """영상 인코딩 또는 폰트/FFmpeg 준비 실패 시 발생하는 예외."""


def resolve_ffmpeg_binary() -> str:
    """PATH 또는 Windows WinGet 설치 경로에서 ffmpeg 실행 파일을 찾는다."""
    on_path = shutil.which("ffmpeg")
    if on_path:
        return on_path

    winget_root = Path.home() / "AppData" / "Local" / "Microsoft" / "WinGet" / "Packages"
    if winget_root.exists():
        for candidate in winget_root.rglob("ffmpeg.exe"):
            return str(candidate)

    raise VideoRenderError("ffmpeg 실행 파일을 찾을 수 없습니다.")


def _first_existing(candidates: tuple[str, ...]) -> str | None:
    for item in candidates:
        if Path(item).exists():
            return item
    return None


def resolve_font_bundle() -> FontBundle:
    """Windows 및 Linux(Ubuntu) 환경에서 사용 가능한 한국어·모노 폰트를 탐색한다."""
    bold = _first_existing(
        (
            r"C:\Windows\Fonts\NotoSansKR-Bold.ttf",
            r"C:\Windows\Fonts\NanumGothicBold.ttf",
            r"C:\Windows\Fonts\malgunbd.ttf",
            "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf",
            "/usr/share/fonts/truetype/nanum/NanumGothicExtraBold.ttf",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansKR-Bold.ttf",
        )
    )
    medium = _first_existing(
        (
            r"C:\Windows\Fonts\NotoSansKR-Medium.ttf",
            r"C:\Windows\Fonts\NanumGothicBold.ttf",
            r"C:\Windows\Fonts\malgun.ttf",
            "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Medium.ttc",
            "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
        )
    )
    regular = _first_existing(
        (
            r"C:\Windows\Fonts\NotoSansKR-Regular.ttf",
            r"C:\Windows\Fonts\NanumGothic.ttf",
            r"C:\Windows\Fonts\malgun.ttf",
            "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansKR-Regular.ttf",
        )
    )
    mono = _first_existing(
        (
            r"C:\Windows\Fonts\consolab.ttf",
            r"C:\Windows\Fonts\consola.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
        )
    )

    if not bold or not regular:
        raise VideoRenderError("한국어 렌더링용 시스템 폰트를 찾을 수 없습니다.")

    return FontBundle(
        bold=bold,
        medium=medium or bold,
        regular=regular,
        mono=mono or bold,
    )


def _load_font(
    cache: dict[tuple[str, int], ImageFont.FreeTypeFont],
    path: str,
    size: int,
) -> ImageFont.FreeTypeFont:
    key = (path, size)
    if key not in cache:
        cache[key] = ImageFont.truetype(path, size)
    return cache[key]


def _is_pure_ascii(text: str) -> bool:
    return all(ord(ch) < 128 for ch in text)


def _clamp01(val: float) -> float:
    return max(0.0, min(1.0, val))


def _ease_out(t: float) -> float:
    t = _clamp01(t)
    return 1.0 - (1.0 - t) ** 3


def _text_width(font: ImageFont.FreeTypeFont, text: str) -> int:
    if not text:
        return 0
    box = font.getbbox(text)
    return int(box[2] - box[0])


def _wrap_text(font: ImageFont.FreeTypeFont, text: str, max_w: int) -> list[str]:
    words = text.split(" ")
    lines: list[str] = []
    cur = ""
    for word in words:
        candidate = word if not cur else f"{cur} {word}"
        if _text_width(font, candidate) <= max_w:
            cur = candidate
        else:
            if cur:
                lines.append(cur)
                cur = word
            else:
                buf = ""
                for ch in word:
                    if _text_width(font, buf + ch) <= max_w:
                        buf += ch
                    else:
                        lines.append(buf)
                        buf = ch
                cur = buf
    if cur:
        lines.append(cur)
    return lines


def _draw_wrapped(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, ...],
    max_w: int,
    line_gap: int = 6,
) -> int:
    x, y = xy
    lines = _wrap_text(font, text, max_w)
    ascent, descent = font.getmetrics()
    line_h = ascent + descent + line_gap
    for idx, line in enumerate(lines):
        draw.text((x, y + idx * line_h), line, font=font, fill=fill)
    return len(lines) * line_h


def _draw_glass(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    *,
    radius: int = 18,
    fill: tuple[int, int, int, int] = (16, 25, 48, 224),
    outline: tuple[int, int, int, int] = (56, 189, 248, 100),
    width: int = 2,
) -> None:
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def _draw_pill(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    label: str,
    font: ImageFont.FreeTypeFont,
    *,
    bg: tuple[int, int, int, int],
    fg: tuple[int, int, int],
    border: tuple[int, int, int, int] | None = None,
    px: int = 14,
    py: int = 5,
) -> None:
    x, y = xy
    tw = _text_width(font, label)
    ascent, descent = font.getmetrics()
    th = ascent + descent
    box = (x, y, x + tw + px * 2, y + th + py * 2)
    draw.rounded_rectangle(
        box,
        radius=(th + py * 2) // 2,
        fill=bg,
        outline=border,
        width=2 if border else 0,
    )
    draw.text((x + px, y + py - 1), label, font=font, fill=fg)


def _split_subtitle_sentences(scene: VideoSceneDraft) -> list[str]:
    if scene.subtitles:
        cleaned = [item.strip() for item in scene.subtitles if item.strip()]
        if cleaned:
            return cleaned
    fallback = scene.subtitle_text.strip() or scene.tts_script.strip()
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", fallback) if p.strip()]
    return parts or [fallback]


def _build_scene_cues(
    scene: VideoSceneDraft, sp_start: float, sp_end: float
) -> tuple[SubtitleCue, ...]:
    sentences = _split_subtitle_sentences(scene)
    weights = [max(1, len(s)) for s in sentences]
    total_w = float(sum(weights))
    span = max(0.5, sp_end - sp_start)
    cues: list[SubtitleCue] = []
    cur = sp_start
    for idx, (text, w) in enumerate(zip(sentences, weights, strict=True)):
        seg_dur = span * (w / total_w)
        nxt = sp_end if idx == len(sentences) - 1 else cur + seg_dur
        cues.append(SubtitleCue(start=cur, end=nxt, text=text))
        cur = nxt
    return tuple(cues)


def _load_wav_48k(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as wf:
        sr = wf.getframerate()
        n_ch = wf.getnchannels()
        raw = wf.readframes(wf.getnframes())

    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if n_ch > 1:
        samples = samples.reshape(-1, n_ch).mean(axis=1)

    non_silent = np.where(np.abs(samples) > 0.008)[0]
    if len(non_silent) > 0:
        end_idx = min(len(samples), int(non_silent[-1] + sr * 0.14))
        start_idx = max(0, int(non_silent[0] - sr * 0.04))
        samples = samples[start_idx:end_idx]

    if sr != SAMPLE_RATE and len(samples) > 0:
        old_len = len(samples)
        new_len = int(round(old_len * SAMPLE_RATE / sr))
        x_old = np.linspace(0.0, 1.0, old_len, endpoint=False)
        x_new = np.linspace(0.0, 1.0, new_len, endpoint=False)
        samples = np.interp(x_new, x_old, samples).astype(np.float32)

    rms = float(np.sqrt(np.mean(samples**2))) if len(samples) > 0 else 0.0
    if rms > 1e-4:
        samples = samples * (0.17 / rms)
    peak = float(np.max(np.abs(samples))) if len(samples) > 0 else 0.0
    if peak > 0.90:
        samples = samples * (0.90 / peak)

    fade = min(int(SAMPLE_RATE * 0.015), len(samples) // 4)
    if fade > 0:
        ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
        samples[:fade] *= ramp
        samples[-fade:] *= ramp[::-1]
    return samples


def _synth_ambient_bgm(total_sec: float) -> np.ndarray:
    n_samples = int(math.ceil(total_sec * SAMPLE_RATE))
    t = np.arange(n_samples, dtype=np.float32) / SAMPLE_RATE
    chords = [
        [261.63, 329.63, 392.00, 493.88, 587.33],
        [220.00, 261.63, 329.63, 392.00, 493.88],
        [174.61, 220.00, 261.63, 329.63, 392.00],
        [196.00, 246.94, 293.66, 329.63, 440.00],
    ]
    basses = [130.81, 110.00, 87.31, 98.00]
    chord_dur = 4.0

    left = np.zeros(n_samples, dtype=np.float32)
    right = np.zeros(n_samples, dtype=np.float32)
    bar_idx = (t / chord_dur).astype(np.int32)
    local_t = t - bar_idx * chord_dur
    env = np.sin(np.pi * np.clip(local_t / chord_dur, 0.0, 1.0)) ** 0.45

    for idx in range(4):
        mask = (bar_idx % 4) == idx
        if not np.any(mask):
            continue
        tm = t[mask]
        em = env[mask]
        pad_l = np.zeros_like(tm)
        pad_r = np.zeros_like(tm)
        for j, freq in enumerate(chords[idx]):
            detune = 1.0 + (j - 2) * 0.0016
            osc1 = np.sin(2.0 * np.pi * freq * tm)
            osc2 = np.sin(2.0 * np.pi * (freq * detune) * tm)
            w = 0.14 if j < 3 else 0.08
            pan = 0.35 + 0.3 * (j / 4.0)
            pad_l += w * (osc1 * (1.0 - pan) + osc2 * pan)
            pad_r += w * (osc2 * (1.0 - pan) + osc1 * pan)
        bass_pulse = 0.18 * np.sin(2.0 * np.pi * basses[idx] * tm) * (
            0.75 + 0.25 * np.sin(2.0 * np.pi * 0.75 * local_t[mask])
        )
        left[mask] = (pad_l + bass_pulse) * em
        right[mask] = (pad_r + bass_pulse) * em

    bgm = np.stack([left, right], axis=1)
    fi = min(int(SAMPLE_RATE * 1.0), n_samples // 4)
    fo = min(int(SAMPLE_RATE * 2.0), n_samples // 4)
    if fi > 0:
        bgm[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)[:, None]
    if fo > 0:
        bgm[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)[:, None]
    return bgm


def _build_timeline_and_mix(
    scenes: list[VideoSceneDraft],
    wav_paths: list[Path],
    out_wav: Path,
    out_vtt: Path,
) -> tuple[list[SceneTiming], float]:
    timings: list[SceneTiming] = []
    speech_clips: list[tuple[float, np.ndarray]] = []
    cur_t = 0.40

    for idx, (scene, wav_path) in enumerate(zip(scenes, wav_paths, strict=True)):
        clip = _load_wav_48k(wav_path)
        clip_dur = max(3.5, len(clip) / float(SAMPLE_RATE))
        lead_in = 0.30
        tail_pad = 0.85 if idx == len(scenes) - 1 else 0.45
        seg_start = cur_t
        sp_start = cur_t + lead_in
        sp_end = sp_start + clip_dur
        seg_end = sp_end + tail_pad

        speech_clips.append((sp_start, clip))
        cues = _build_scene_cues(scene, sp_start, sp_end)
        timings.append(
            SceneTiming(
                scene=scene,
                wav_path=wav_path,
                start=seg_start,
                speech_start=sp_start,
                speech_end=sp_end,
                end=seg_end,
                cues=cues,
            )
        )
        cur_t = seg_end

    total_sec = cur_t + 0.50
    n_total = int(math.ceil(total_sec * SAMPLE_RATE))

    speech_track = np.zeros(n_total, dtype=np.float32)
    duck_mask = np.ones(n_total, dtype=np.float32)
    for sp_start, clip in speech_clips:
        s0 = int(round(sp_start * SAMPLE_RATE))
        s1 = min(n_total, s0 + len(clip))
        if s1 > s0:
            speech_track[s0:s1] += clip[: s1 - s0]
        d0 = max(0, s0 - int(0.15 * SAMPLE_RATE))
        d1 = min(n_total, s1 + int(0.20 * SAMPLE_RATE))
        duck_mask[d0:d1] = 0.62

    kernel = int(0.08 * SAMPLE_RATE)
    if kernel > 1:
        duck_mask = np.convolve(
            duck_mask, np.ones(kernel, dtype=np.float32) / kernel, mode="same"
        ).astype(np.float32)

    bgm = _synth_ambient_bgm(total_sec)
    mix = bgm[:n_total] * (0.20 * duck_mask[:, None]) + np.stack(
        [speech_track, speech_track], axis=1
    )
    peak = float(np.max(np.abs(mix))) if len(mix) > 0 else 0.0
    if peak > 0.94:
        mix = mix * (0.94 / peak)

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    pcm16 = (np.clip(mix, -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm16.tobytes())

    def fmt_vtt(sec: float) -> str:
        ms = int(round(sec * 1000))
        h = ms // 3_600_000
        m = (ms % 3_600_000) // 60_000
        s = (ms % 60_000) // 1000
        rem = ms % 1000
        return f"{h:02d}:{m:02d}:{s:02d}.{rem:03d}"

    vtt_lines = ["WEBVTT", ""]
    cue_num = 1
    for seg in timings:
        for cue in seg.cues:
            vtt_lines.append(str(cue_num))
            vtt_lines.append(f"{fmt_vtt(cue.start)} --> {fmt_vtt(cue.end + 0.15)}")
            vtt_lines.append(cue.text)
            vtt_lines.append("")
            cue_num += 1
    out_vtt.parent.mkdir(parents=True, exist_ok=True)
    out_vtt.write_text("\n".join(vtt_lines), encoding="utf-8")

    return timings, total_sec


def _make_backdrop() -> Image.Image:
    grad = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
    y_norm = np.linspace(0.0, 1.0, HEIGHT, dtype=np.float32)[:, None, None]
    c_top = np.array([8, 13, 28], dtype=np.float32)
    c_bot = np.array([15, 24, 46], dtype=np.float32)
    grad[:, :, :] = (c_top * (1.0 - y_norm) + c_bot * y_norm).astype(np.uint8)
    base = Image.fromarray(grad, mode="RGB")

    draw = ImageDraw.Draw(base, "RGBA")
    for gx in range(0, WIDTH, 48):
        draw.line([(gx, 0), (gx, HEIGHT)], fill=(148, 163, 184, 14), width=1)
    for gy in range(0, HEIGHT, 48):
        draw.line([(0, gy), (WIDTH, gy)], fill=(148, 163, 184, 14), width=1)
    draw.ellipse((-180, -180, 420, 420), fill=(56, 189, 248, 24))
    draw.ellipse((880, 360, 1480, 920), fill=(129, 140, 248, 24))
    return base


def _draw_case_study_scene(
    draw: ImageDraw.ImageDraw,
    *,
    case: RealWorldUseCase,
    scene: VideoSceneDraft,
    dy: int,
    accent: tuple[int, int, int],
    f_badge: ImageFont.FreeTypeFont,
    f_card_t: ImageFont.FreeTypeFont,
    f_body: ImageFont.FreeTypeFont,
    f_ko_code: ImageFont.FreeTypeFont,
    f_mono: ImageFont.FreeTypeFont,
) -> None:
    """실전 사례 씬(3·4씬)의 페르소나 워크플로우와 실제 입력 프롬프트 카드를 그린다."""
    _draw_glass(
        draw,
        (52, 224 + dy, 740, 608 + dy),
        radius=18,
        fill=(15, 25, 50, 232),
        outline=(*accent, 175),
        width=2,
    )
    _draw_pill(draw, (76, 246 + dy), f"실무 페르소나 · {case.persona}", f_badge, bg=(*accent, 42), fg=accent)
    draw.text((76, 290 + dy), "실제 활용 워크플로우", font=f_card_t, fill=WHITE)
    used_h = _draw_wrapped(draw, (76, 334 + dy), case.scenario, f_body, SLATE_200, 636, line_gap=7)

    # Secondary bullets below scenario if space remains
    by = max(448 + dy, 352 + used_h + dy)
    for kp in scene.key_points[:2]:
        if by > 565 + dy:
            break
        draw.ellipse((78, by + 8, 86, by + 16), fill=EMERALD)
        uh = _draw_wrapped(draw, (100, by), kp, f_body, SLATE_300, 610, line_gap=5)
        by += max(34, uh + 10)

    # Right: Real prompt card
    _draw_glass(
        draw,
        (764, 224 + dy, WIDTH - 52, 608 + dy),
        radius=18,
        fill=(9, 14, 28, 240),
        outline=(52, 211, 153, 150),
        width=2,
    )
    _draw_pill(draw, (788, 246 + dy), "실제 입력 프롬프트 예시", f_badge, bg=(52, 211, 153, 42), fg=EMERALD)
    draw.rounded_rectangle(
        (788, 296 + dy, WIDTH - 76, 580 + dy),
        radius=14,
        fill=(16, 24, 44, 240),
        outline=(56, 189, 248, 85),
        width=1,
    )
    p_font = f_mono if _is_pure_ascii(case.example_prompt) else f_ko_code
    _draw_wrapped(draw, (808, 320 + dy), f'"{case.example_prompt}"', p_font, WHITE, 376, line_gap=8)


def _find_active_cue(seg: SceneTiming, t: float) -> tuple[int, str | None]:
    if not (seg.speech_start - 0.1 <= t <= seg.speech_end + 0.2):
        return (0, None)
    for idx, cue in enumerate(seg.cues):
        if t <= cue.end or idx == len(seg.cues) - 1:
            return (idx, cue.text)
    return (0, None)


def _render_frame(
    backdrop: Image.Image,
    fonts: FontBundle,
    font_cache: dict[tuple[str, int], ImageFont.FreeTypeFont],
    topic: AntigravityTopic,
    draft: AntigravityLessonDraft,
    timings: list[SceneTiming],
    total_sec: float,
    t: float,
    sub_step: int,
    cue_text: str | None,
) -> Image.Image:
    seg = timings[-1]
    for candidate in timings:
        if t < candidate.end:
            seg = candidate
            break

    scene = seg.scene
    st = max(0.0, t - seg.start)
    total_scenes = len(timings)
    frame = backdrop.copy()
    draw = ImageDraw.Draw(frame, "RGBA")

    f_badge = _load_font(font_cache, fonts.bold, 15)
    f_hud = _load_font(font_cache, fonts.medium, 16)
    f_h1 = _load_font(font_cache, fonts.bold, 33)
    f_sub = _load_font(font_cache, fonts.regular, 18)
    f_card_t = _load_font(font_cache, fonts.bold, 21)
    f_body = _load_font(font_cache, fonts.regular, 18)
    f_mono = _load_font(font_cache, fonts.mono, 16)
    f_ko_code = _load_font(font_cache, fonts.medium, 16)

    # Top HUD bar
    _draw_glass(
        draw,
        (42, 16, WIDTH - 42, 62),
        radius=14,
        fill=(13, 21, 42, 215),
        outline=(56, 189, 248, 75),
        width=1,
    )
    _draw_pill(
        draw,
        (56, 25),
        f"ANTIGRAVITY {topic.lesson_number:02d}강",
        f_badge,
        bg=(37, 99, 235, 70),
        fg=CYAN,
        border=(56, 189, 248, 150),
        px=12,
        py=4,
    )
    draw.text(
        (264, 28),
        f"SCENE {scene.scene_number:02d} / {total_scenes:02d}  ·  {topic.stage}",
        font=f_hud,
        fill=SLATE_200,
    )

    # Segmented chapter progress indicator
    seg_x0 = 840
    seg_gap = 6
    seg_w = (382 - seg_gap * (total_scenes - 1)) // total_scenes
    for idx in range(total_scenes):
        sx0 = seg_x0 + idx * (seg_w + seg_gap)
        col = EMERALD if idx + 1 < scene.scene_number else (CYAN if idx + 1 == scene.scene_number else (51, 65, 85))
        draw.rounded_rectangle((sx0, 34, sx0 + seg_w, 44), radius=5, fill=col)

    prog_w = int((WIDTH - 104) * _clamp01(t / total_sec))
    draw.rounded_rectangle((52, 66, WIDTH - 52, 69), radius=2, fill=(30, 41, 59, 180))
    if prog_w > 4:
        draw.rounded_rectangle((52, 66, 52 + prog_w, 69), radius=2, fill=CYAN)

    # Main Title Area
    p = _ease_out(st / 0.45)
    dy = int((1.0 - p) * 16)
    accents = [CYAN, INDIGO, EMERALD, CYAN, EMERALD, AMBER, ROSE, EMERALD]
    accent = accents[(scene.scene_number - 1) % len(accents)]
    _draw_pill(
        draw,
        (52, 82 + dy),
        scene.badge,
        f_badge,
        bg=(*accent, 42),
        fg=accent,
        border=(*accent, 140),
        px=12,
        py=4,
    )
    draw.text((52, 122 + dy), scene.heading, font=f_h1, fill=WHITE)
    _draw_wrapped(draw, (52, 170 + dy), topic.title, f_sub, SLATE_300, WIDTH - 104, line_gap=4)

    # Scene Layouts
    if scene.scene_number == 3 and len(draft.real_world_cases) >= 1:
        _draw_case_study_scene(
            draw,
            case=draft.real_world_cases[0],
            scene=scene,
            dy=dy,
            accent=EMERALD,
            f_badge=f_badge,
            f_card_t=f_card_t,
            f_body=f_body,
            f_ko_code=f_ko_code,
            f_mono=f_mono,
        )

    elif scene.scene_number == 4 and len(draft.real_world_cases) >= 2:
        _draw_case_study_scene(
            draw,
            case=draft.real_world_cases[1],
            scene=scene,
            dy=dy,
            accent=CYAN,
            f_badge=f_badge,
            f_card_t=f_card_t,
            f_body=f_body,
            f_ko_code=f_ko_code,
            f_mono=f_mono,
        )

    elif scene.scene_number in (3, 5) and (scene.code_lines or draft.code_snippet):
        lines_to_show = scene.code_lines or draft.code_snippet.splitlines()[:9]
        _draw_glass(
            draw,
            (52, 224 + dy, 756, 608 + dy),
            radius=18,
            fill=(8, 13, 26, 240),
            outline=(*accent, 150),
            width=2,
        )
        for di, dc in enumerate((ROSE, AMBER, EMERALD)):
            draw.ellipse((74 + di * 18, 242 + dy, 84 + di * 18, 252 + dy), fill=dc)
        c_title = scene.code_title or draft.code_title
        title_font = f_mono if _is_pure_ascii(c_title) else f_ko_code
        draw.text((140, 238 + dy), c_title, font=title_font, fill=SLATE_300)
        draw.line([(54, 268 + dy), (754, 268 + dy)], fill=(51, 65, 85, 180), width=1)

        scan = sub_step % max(1, len(lines_to_show))
        for li, raw_line in enumerate(lines_to_show[:9]):
            ly = 282 + li * 34 + dy
            if li == scan:
                draw.rounded_rectangle((66, ly - 4, 742, ly + 24), radius=6, fill=(56, 189, 248, 36))
            ln_font = f_mono if _is_pure_ascii(raw_line) else f_ko_code
            draw.text((78, ly), raw_line, font=ln_font, fill=SLATE_200)

        _draw_glass(
            draw,
            (778, 224 + dy, WIDTH - 52, 608 + dy),
            radius=18,
            fill=(15, 24, 48, 224),
            outline=(56, 189, 248, 95),
            width=2,
        )
        draw.text((804, 248 + dy), "라인별 실무 포인트", font=f_card_t, fill=CYAN)
        py = 294 + dy
        for kp in scene.key_points[:3]:
            draw.ellipse((806, py + 8, 814, py + 16), fill=EMERALD)
            used = _draw_wrapped(draw, (826, py), kp, f_body, SLATE_200, 380, line_gap=5)
            py += max(42, used + 16)

    elif scene.scene_number == 6:
        # Prompt Before vs After Split Comparison
        _draw_glass(
            draw,
            (52, 224 + dy, 628, 494 + dy),
            radius=18,
            fill=(34, 20, 36, 232),
            outline=(248, 113, 113, 175),
            width=2,
        )
        _draw_pill(draw, (76, 244 + dy), "BEFORE · 어설픈 지시", f_badge, bg=(248, 113, 113, 45), fg=ROSE)
        _draw_wrapped(
            draw,
            (76, 294 + dy),
            f'"{draft.prompt_before}"',
            f_card_t,
            SLATE_200,
            524,
            line_gap=7,
        )

        _draw_glass(
            draw,
            (652, 224 + dy, WIDTH - 52, 494 + dy),
            radius=18,
            fill=(14, 34, 58, 236),
            outline=(52, 211, 153, 205),
            width=2,
        )
        _draw_pill(draw, (676, 244 + dy), "AFTER · 고수의 구조화 지시", f_badge, bg=(52, 211, 153, 45), fg=EMERALD)
        _draw_wrapped(
            draw,
            (676, 294 + dy),
            f'"{draft.prompt_after}"',
            f_body,
            WHITE,
            524,
            line_gap=7,
        )

        _draw_glass(
            draw,
            (52, 514 + dy, WIDTH - 52, 608 + dy),
            radius=16,
            fill=(15, 24, 48, 224),
            outline=(56, 189, 248, 120),
            width=1,
        )
        _draw_wrapped(
            draw,
            (76, 536 + dy),
            "핵심 차이: 대상 파일 · 합의 절차(/plan) · 완료 검증 기준(pytest/ruff)을 한 문장에 담아 재작업을 막습니다.",
            f_body,
            CYAN,
            WIDTH - 152,
            line_gap=5,
        )

    elif scene.scene_number in (4, 7):
        # Pro Tip vs Pitfall
        _draw_glass(
            draw,
            (52, 224 + dy, 628, 444 + dy),
            radius=18,
            fill=(14, 30, 56, 232),
            outline=(52, 211, 153, 180),
            width=2,
        )
        _draw_pill(draw, (76, 244 + dy), "PRO TIP · 고수의 습관", f_badge, bg=(52, 211, 153, 45), fg=EMERALD)
        _draw_wrapped(draw, (76, 290 + dy), draft.pro_tip, f_body, WHITE, 526, line_gap=6)

        _draw_glass(
            draw,
            (652, 224 + dy, WIDTH - 52, 444 + dy),
            radius=18,
            fill=(32, 20, 38, 232),
            outline=(248, 113, 113, 170),
            width=2,
        )
        _draw_pill(draw, (676, 244 + dy), "PITFALL · 흔한 실수", f_badge, bg=(248, 113, 113, 45), fg=ROSE)
        _draw_wrapped(draw, (676, 290 + dy), draft.pitfall, f_body, SLATE_200, 526, line_gap=6)

        _draw_glass(
            draw,
            (52, 464 + dy, WIDTH - 52, 608 + dy),
            radius=18,
            fill=(15, 24, 48, 224),
            outline=(251, 191, 36, 120),
            width=1,
        )
        py = 484 + dy
        for kp in scene.key_points[:2]:
            draw.ellipse((78, py + 8, 86, py + 16), fill=AMBER)
            used = _draw_wrapped(draw, (100, py), kp, f_body, SLATE_200, WIDTH - 178, line_gap=4)
            py += max(38, used + 12)

    elif scene.scene_number == 8 or (scene.scene_number == total_scenes):
        # Final Action Mission Checklist
        cols = [CYAN, INDIGO, EMERALD]
        cw = 374
        gap = 27
        for i, item in enumerate(draft.checklist[:3]):
            cx0 = 52 + i * (cw + gap)
            col = cols[i % 3]
            ready = sub_step >= i
            _draw_glass(
                draw,
                (cx0, 234 + dy, cx0 + cw, 594 + dy),
                radius=20,
                fill=(16, 28, 55, 236) if ready else (13, 21, 42, 195),
                outline=(*col, 225) if ready else (*col, 85),
                width=2,
            )
            _draw_pill(draw, (cx0 + 22, 258 + dy), f"STEP {i + 1}", f_badge, bg=(*col, 45), fg=col)
            _draw_wrapped(draw, (cx0 + 22, 314 + dy), item, f_card_t, WHITE, cw - 44, line_gap=7)

    else:
        # Scene 1 or 2: Key Point Cards Stack
        pts = scene.key_points[:3]
        n_cards = len(pts)
        card_h = 108 if n_cards == 3 else 160
        gap = 16
        for i, kp in enumerate(pts):
            cy0 = 230 + i * (card_h + gap) + dy
            active = (sub_step % n_cards) == i
            _draw_glass(
                draw,
                (52, cy0, WIDTH - 52, cy0 + card_h),
                radius=18,
                fill=(20, 34, 64, 235) if active else (15, 24, 46, 210),
                outline=(*accent, 225) if active else (*accent, 90),
                width=2,
            )
            _draw_pill(
                draw,
                (76, cy0 + 20),
                f"POINT 0{i + 1}",
                f_badge,
                bg=(*accent, 42),
                fg=accent,
            )
            _draw_wrapped(
                draw,
                (212, cy0 + 22),
                kp,
                f_card_t if n_cards == 2 else f_body,
                WHITE,
                WIDTH - 290,
                line_gap=6,
            )

    # Bottom Glass Subtitle Pill
    if cue_text:
        f_capt = _load_font(font_cache, fonts.medium, 19)
        lines = _wrap_text(f_capt, cue_text, 1020)
        ascent, descent = f_capt.getmetrics()
        lh = ascent + descent + 4
        bh = len(lines) * lh + 16
        longest = max(_text_width(f_capt, ln) for ln in lines)
        bw = min(1120, max(380, longest + 54))
        x0 = (WIDTH - bw) // 2
        y0 = HEIGHT - 18 - bh
        _draw_glass(
            draw,
            (x0, y0, x0 + bw, y0 + bh),
            radius=14,
            fill=(7, 11, 22, 230),
            outline=(56, 189, 248, 120),
            width=2,
        )
        for li, ln in enumerate(lines):
            lw = _text_width(f_capt, ln)
            draw.text(((WIDTH - lw) // 2, y0 + 8 + li * lh), ln, font=f_capt, fill=WHITE)

    # Gentle intro/outro fade
    if t < 0.35:
        alpha = int((1.0 - t / 0.35) * 255)
        draw.rectangle((0, 0, WIDTH, HEIGHT), fill=(6, 10, 20, alpha))
    elif t > total_sec - 0.5:
        alpha = int(((t - (total_sec - 0.5)) / 0.5) * 255)
        draw.rectangle((0, 0, WIDTH, HEIGHT), fill=(6, 10, 20, min(255, alpha)))
    return frame


def render_antigravity_lesson_video(
    topic: AntigravityTopic,
    draft: AntigravityLessonDraft,
    wav_paths: list[Path],
    *,
    out_mp4: Path,
    out_vtt: Path,
    out_poster: Path,
) -> tuple[float, list[AntigravityChapterMarker]]:
    """대본과 음성 파일을 결합해 720p MP4, 문장별 WebVTT 자막, 포스터 이미지를 렌더링한다."""
    ffmpeg_bin = resolve_ffmpeg_binary()
    fonts = resolve_font_bundle()
    font_cache: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}
    backdrop = _make_backdrop()

    with tempfile.TemporaryDirectory() as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        master_wav = tmp_dir / "master.wav"
        ffmpeg_log = tmp_dir / "ffmpeg.log"

        timings, total_sec = _build_timeline_and_mix(
            draft.scenes, wav_paths, master_wav, out_vtt
        )

        # Save poster from Scene 1 settled moment
        poster_t = (timings[0].speech_start + timings[0].speech_end) * 0.5
        _, poster_cue = _find_active_cue(timings[0], poster_t)
        poster_img = _render_frame(
            backdrop, fonts, font_cache, topic, draft, timings, total_sec, poster_t, 0, poster_cue
        )
        out_poster.parent.mkdir(parents=True, exist_ok=True)
        poster_img.save(out_poster, quality=88)

        n_frames = int(math.ceil(total_sec * FPS))
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            ffmpeg_bin,
            "-y",
            "-f",
            "rawvideo",
            "-vcodec",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{WIDTH}x{HEIGHT}",
            "-r",
            str(FPS),
            "-i",
            "pipe:0",
            "-i",
            str(master_wav),
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "24",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-movflags",
            "+faststart",
            "-shortest",
            str(out_mp4),
        ]

        last_key: tuple[int, int, int, int, int] | None = None
        cached_bytes = b""
        with ffmpeg_log.open("wb") as log_handle:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=log_handle,
            )
            assert proc.stdin is not None
            try:
                for frame_idx in range(n_frames):
                    t = frame_idx / float(FPS)
                    seg = timings[-1]
                    for candidate in timings:
                        if t < candidate.end:
                            seg = candidate
                            break
                    st = max(0.0, t - seg.start)
                    sub_step = int(st / 1.5)
                    cue_idx, cue_text = _find_active_cue(seg, t)
                    prog_bucket = int(_clamp01(t / total_sec) * 320)

                    # During entry ease-out or global fade, render every frame smoothly;
                    # otherwise reuse rendered RGB bytes when visual state hasn't changed.
                    anim_bucket = (
                        frame_idx
                        if (st < 0.48 or t < 0.35 or t > total_sec - 0.5)
                        else -1
                    )
                    state_key = (
                        seg.scene.scene_number,
                        anim_bucket,
                        sub_step,
                        cue_idx if cue_text else -1,
                        prog_bucket,
                    )
                    if state_key != last_key:
                        frame = _render_frame(
                            backdrop,
                            fonts,
                            font_cache,
                            topic,
                            draft,
                            timings,
                            total_sec,
                            t,
                            sub_step,
                            cue_text,
                        )
                        cached_bytes = frame.tobytes()
                        last_key = state_key
                    proc.stdin.write(cached_bytes)
            finally:
                proc.stdin.close()
            rc = proc.wait()

        if rc != 0:
            err_tail = ffmpeg_log.read_text(encoding="utf-8", errors="replace")[-1200:]
            raise VideoRenderError(f"ffmpeg 인코딩 실패 (code={rc}):\n{err_tail}")

    chapters = [
        AntigravityChapterMarker(
            scene=f"{seg.scene.scene_number:02d}",
            title=seg.scene.heading,
            start=round(seg.start, 2),
        )
        for seg in timings
    ]
    LOGGER.info(
        "Antigravity %02d강 MP4 렌더링 완료 (%.2fs -> %s)",
        topic.lesson_number,
        total_sec,
        out_mp4,
    )
    return total_sec, chapters
