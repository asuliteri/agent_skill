import argparse
import asyncio
import json
import math
import os
import subprocess
import wave
import edge_tts
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONT_BOLD = r"C:\Windows\Fonts\malgunbd.ttf"
FONT_REG = r"C:\Windows\Fonts\malgun.ttf"

W, H = 1080, 1920
FPS = 30
SR = 44100

ACCENT_BY_RANK = {
    5: (72, 187, 255),
    4: (102, 217, 168),
    3: (255, 196, 77),
    2: (255, 138, 92),
    1: (255, 215, 64),
}


def get_duration(path: str) -> float:
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            path,
        ],
        text=True,
    ).strip()
    return float(out)


def save_wav(path, data, sr=SR):
    data = np.clip(data, -1.0, 1.0)
    pcm = (data * 32767.0).astype(np.int16)
    with wave.open(path, "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def load_wav_mono(path):
    with wave.open(path, "rb") as wf:
        frames = wf.readframes(wf.getnframes())
        data = np.frombuffer(frames, dtype=np.int16).astype(np.float64) / 32768.0
        if wf.getnchannels() == 2:
            data = data.reshape(-1, 2).mean(axis=1)
        return data


async def generate_tts_segments(segments, audio_dir, voice, rate):
    durations = {}
    for seg_id, text, target_max in segments:
        raw_mp3 = os.path.join(audio_dir, f"{seg_id}_raw.mp3")
        trim_wav = os.path.join(audio_dir, f"{seg_id}_trim.wav")
        out_wav = os.path.join(audio_dir, f"{seg_id}.wav")

        communicate = edge_tts.Communicate(text, voice, rate=rate)
        await communicate.save(raw_mp3)

        subprocess.run(
            [
                "ffmpeg", "-y", "-i", raw_mp3,
                "-af", "silenceremove=start_periods=1:start_threshold=-40dB:stop_periods=-1:stop_duration=0.12:stop_threshold=-40dB",
                "-ar", str(SR), "-ac", "1", trim_wav,
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        dur = get_duration(trim_wav)
        if dur > target_max:
            tempo = min(1.30, dur / target_max)
            subprocess.run(
                [
                    "ffmpeg", "-y", "-i", trim_wav,
                    "-af", f"atempo={tempo:.4f}",
                    "-ar", str(SR), "-ac", "1", out_wav,
                ],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        else:
            os.replace(trim_wav, out_wav)

        final_dur = get_duration(out_wav)
        durations[seg_id] = final_dur
        print(f"TTS {seg_id}: {final_dur:.2f}s | {text}")
    return durations


def generate_sfx_and_bgm(audio_dir, total_sec=46.0):
    # Countdown "뚜뚜뚜" SFX (3.0s, exact 1-second intervals: 0.05s, 1.05s, 2.05s)
    dur = 3.0
    t_arr = np.linspace(0, dur, int(SR * dur), endpoint=False)
    samples = np.zeros_like(t_arr)
    for start_t, freq, length in [(0.05, 880.0, 0.28), (1.05, 880.0, 0.28), (2.05, 1174.66, 0.45)]:
        mask = (t_arr >= start_t) & (t_arr < start_t + length)
        lt = t_arr[mask] - start_t
        env = np.minimum(1.0, lt / 0.012) * np.exp(-lt * 6.0)
        tone = 0.72 * np.sin(2 * np.pi * freq * lt) + 0.28 * np.sin(2 * np.pi * freq * 2 * lt)
        samples[mask] += tone * env * 0.75
    save_wav(os.path.join(audio_dir, "sfx_countdown.wav"), samples)

    # Reveal chime SFX (1.2s)
    tr = np.linspace(0, 1.2, int(SR * 1.2), endpoint=False)
    chord = [523.25, 659.25, 783.99, 1046.50, 1318.51]
    env_r = np.minimum(1.0, tr / 0.018) * np.exp(-tr * 3.5)
    r_samples = sum(np.sin(2 * np.pi * f * tr) for f in chord) / len(chord) * env_r * 0.65
    save_wav(os.path.join(audio_dir, "sfx_reveal.wav"), r_samples)

    # Original copyright-free modern BGM
    n = int(SR * total_sec)
    t = np.linspace(0, total_sec, n, endpoint=False)
    bgm = np.zeros(n, dtype=np.float64)
    bpm = 118.0
    beat_dur = 60.0 / bpm
    bar_dur = beat_dur * 4
    chords = [
        [220.00, 261.63, 329.63, 392.00],
        [174.61, 220.00, 261.63, 329.63],
        [261.63, 329.63, 392.00, 493.88],
        [196.00, 246.94, 293.66, 392.00],
    ]
    bass_notes = [110.00, 87.31, 130.81, 98.00]
    arp_patterns = [
        [440.00, 523.25, 659.25, 523.25, 440.00, 523.25, 659.25, 783.99],
        [349.23, 440.00, 523.25, 440.00, 349.23, 440.00, 523.25, 659.25],
        [523.25, 659.25, 783.99, 659.25, 523.25, 659.25, 783.99, 987.77],
        [392.00, 493.88, 587.33, 493.88, 392.00, 493.88, 587.33, 783.99],
    ]
    rng = np.random.default_rng(77)
    for bar in range(int(math.ceil(total_sec / bar_dur))):
        ci = bar % len(chords)
        bar_start = bar * bar_dur
        bar_end = min(total_sec, (bar + 1) * bar_dur)
        mask = (t >= bar_start) & (t < bar_end)
        lt = t[mask] - bar_start
        pad_env = np.minimum(1.0, lt / 0.08) * np.exp(-lt * 0.45)
        pad = sum(np.sin(2 * np.pi * f * lt) + 0.2 * np.sin(2 * np.pi * f * 2 * lt) for f in chords[ci]) / len(chords[ci])
        bgm[mask] += pad * pad_env * 0.22

        bf = bass_notes[ci]
        for b_off in [0.0, 2.0 * beat_dur]:
            bs = bar_start + b_off
            bm = (t >= bs) & (t < min(total_sec, bs + beat_dur * 1.8))
            blt = t[bm] - bs
            benv = np.minimum(1.0, blt / 0.02) * np.exp(-blt * 2.2)
            bgm[bm] += (0.8 * np.sin(2 * np.pi * bf * blt) + 0.2 * np.sin(2 * np.pi * bf * 2 * blt)) * benv * 0.28

        eighth = beat_dur / 2.0
        for step, af in enumerate(arp_patterns[ci]):
            a_s = bar_start + step * eighth
            if a_s >= total_sec:
                break
            am = (t >= a_s) & (t < min(total_sec, a_s + eighth * 0.85))
            alt = t[am] - a_s
            bgm[am] += np.sin(2 * np.pi * af * alt) * np.minimum(1.0, alt / 0.008) * np.exp(-alt * 9.0) * 0.11

        for b in range(4):
            ks = bar_start + b * beat_dur
            if ks >= total_sec:
                break
            km = (t >= ks) & (t < min(total_sec, ks + 0.14))
            klt = t[km] - ks
            freq_k = 48.0 + 87.0 * np.exp(-klt * 35.0)
            bgm[km] += np.sin(2 * np.pi * np.cumsum(freq_k) / SR) * np.exp(-klt * 22.0) * 0.30

            hs = bar_start + (b + 0.5) * beat_dur
            if hs >= total_sec:
                break
            hm = (t >= hs) & (t < min(total_sec, hs + 0.045))
            hlt = t[hm] - hs
            noise = rng.normal(0, 1, len(hlt))
            if len(noise) > 1:
                noise[1:] -= 0.85 * noise[:-1]
            bgm[hm] += noise * np.exp(-hlt * 65.0) * 0.07

    bgm = bgm / (np.max(np.abs(bgm)) + 1e-9) * 0.72
    bgm[: int(SR * 0.4)] *= np.linspace(0, 1, int(SR * 0.4))
    bgm[-int(SR * 1.2) :] *= np.linspace(1, 0, int(SR * 1.2))
    save_wav(os.path.join(audio_dir, "bgm_original.wav"), bgm)


def load_cover_image(path, scale=1.12):
    img = Image.open(path).convert("RGB")
    tw, th = int(W * scale), int(H * scale)
    iw, ih = img.size
    ratio = max(tw / iw, th / ih)
    nw, nh = int(iw * ratio), int(ih * ratio)
    img = img.resize((nw, nh), Image.Resampling.LANCZOS)
    left, top = (nw - tw) // 2, (nh - th) // 2
    return img.crop((left, top, left + tw, top + th))


def load_portrait_card(path, box_w=520, box_h=575, radius=34):
    img = Image.open(path).convert("RGB")
    iw, ih = img.size
    ratio = max(box_w / iw, box_h / ih)
    nw, nh = int(iw * ratio), int(ih * ratio)
    img = img.resize((nw, nh), Image.Resampling.LANCZOS)
    left = (nw - box_w) // 2
    top = int((nh - box_h) * 0.16)
    cropped = img.crop((left, top, left + box_w, top + box_h)).convert("RGBA")
    mask = Image.new("L", (box_w, box_h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, box_w, box_h], radius=radius, fill=255)
    cropped.putalpha(mask)
    return cropped


def draw_centered_text(draw, text, y, font, fill, stroke_w=0, stroke_fill=(0, 0, 0)):
    bbox = draw.textbbox((0, 0), text, font=font, stroke_width=stroke_w)
    tw = bbox[2] - bbox[0]
    draw.text(((W - tw) // 2, y), text, font=font, fill=fill, stroke_width=stroke_w, stroke_fill=stroke_fill)


def draw_subtitle_bar(draw, text, y=1470):
    font_size = 42 if len(text) <= 24 else (36 if len(text) <= 32 else 31)
    font = ImageFont.truetype(FONT_BOLD, font_size)
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    rx0 = max(36, (W - tw) // 2 - 34)
    rx1 = min(W - 36, (W + tw) // 2 + 34)
    draw.rounded_rectangle([rx0, y - 20, rx1, y + th + 26], radius=22, fill=(10, 12, 18, 228), outline=(255, 215, 64, 95), width=2)
    draw.text(((W - tw) // 2, y - 4), text, font=font, fill=(255, 255, 255, 255))


def draw_top_header(draw, title):
    for gy in range(0, 380, 4):
        draw.rectangle([0, gy, W, gy + 4], fill=(8, 10, 16, int(205 * (1 - gy / 380) ** 1.3)))
    f_hdr = ImageFont.truetype(FONT_BOLD, 38 if len(title) <= 20 else 33)
    bb = draw.textbbox((0, 0), title, font=f_hdr)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    y0 = 150
    draw.rounded_rectangle(
        [(W - tw) // 2 - 36, y0 - 16, (W + tw) // 2 + 36, y0 + th + 20],
        radius=30, fill=(15, 20, 32, 220), outline=(255, 210, 64, 230), width=3,
    )
    draw.text(((W - tw) // 2, y0 - 4), title, font=f_hdr, fill=(255, 255, 255, 255))


def draw_bottom_gradient_and_source(draw, source_text):
    for gy in range(1250, H, 4):
        draw.rectangle([0, gy, W, gy + 4], fill=(6, 8, 14, int(238 * ((gy - 1250) / (H - 1250)) ** 1.15)))
    if source_text:
        f_src = ImageFont.truetype(FONT_REG, 24)
        draw_centered_text(draw, source_text, 1605, f_src, (205, 210, 220, 195))


def build_overlays(cfg, items_by_rank):
    header_title = cfg["header_title"]
    source_text = cfg.get("source_text", "")
    intro_tag = cfg.get("intro_tag", "화제의 랭킹 TOP 5")
    intro_lines = cfg.get("intro_lines", [header_title.replace(" TOP 5", ""), ""])
    intro_subtitle = cfg.get("intro_subtitle", f"{header_title}!")
    metric_label = cfg.get("metric_label", "")
    overlays = {}

    # Intro
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.rectangle([0, 0, W, H], fill=(8, 12, 22, 125))
    draw_bottom_gradient_and_source(d, source_text)
    f_tag = ImageFont.truetype(FONT_BOLD, 36)
    bb = d.textbbox((0, 0), intro_tag, font=f_tag)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    d.rounded_rectangle([(W - tw) // 2 - 32, 466, (W + tw) // 2 + 32, 498 + th], radius=28, fill=(235, 168, 28, 245))
    d.text(((W - tw) // 2, 478), intro_tag, font=f_tag, fill=(15, 18, 28, 255))
    line1 = intro_lines[0] if len(intro_lines) > 0 else ""
    line2 = intro_lines[1] if len(intro_lines) > 1 else ""
    f_big1 = ImageFont.truetype(FONT_BOLD, 92 if len(line1) <= 9 else 76)
    f_big2 = ImageFont.truetype(FONT_BOLD, 92 if len(line2) <= 9 else 76)
    f_huge = ImageFont.truetype(FONT_BOLD, 124)
    if line1:
        draw_centered_text(d, line1, 590, f_big1, (255, 255, 255, 255), 5, (0, 0, 0, 230))
    if line2:
        draw_centered_text(d, line2, 715, f_big2, (255, 218, 77, 255), 5, (0, 0, 0, 230))
    draw_centered_text(d, "TOP 5", 850, f_huge, (255, 92, 92, 255), 7, (0, 0, 0, 240))
    draw_subtitle_bar(d, intro_subtitle)
    overlays["intro"] = ov

    # Rank 5..2 & Reveal (1)
    for r in [5, 4, 3, 2, 1]:
        it = items_by_rank[r]
        key = "reveal" if r == 1 else f"rank{r}"
        accent = ACCENT_BY_RANK[r]
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        draw_top_header(d, header_title)
        draw_bottom_gradient_and_source(d, source_text)

        if it.get("portrait_mode", False):
            pw, ph = 520, 575
            px0, py0 = (W - pw) // 2, 248
            d.rounded_rectangle([px0 - 8, py0 - 8, px0 + pw + 8, py0 + ph + 8], radius=40, fill=(0, 0, 0, 150))
            portrait = load_portrait_card(it["image"], box_w=pw, box_h=ph, radius=34)
            ov.alpha_composite(portrait, (px0, py0))
            d.rounded_rectangle(
                [px0, py0, px0 + pw, py0 + ph],
                radius=34, outline=(*accent, 245) if r == 1 else (255, 255, 255, 190), width=5 if r == 1 else 4,
            )
            if it.get("credit"):
                f_cred = ImageFont.truetype(FONT_REG, 20)
                cb = d.textbbox((0, 0), it["credit"], font=f_cred)
                cw_c, ch_c = cb[2] - cb[0], cb[3] - cb[1]
                d.rounded_rectangle([(W - cw_c) // 2 - 14, py0 + ph + 6, (W + cw_c) // 2 + 14, py0 + ph + 14 + ch_c], radius=10, fill=(10, 12, 18, 175))
                draw_centered_text(d, it["credit"], py0 + ph + 9, f_cred, (230, 235, 245, 235))

        cx0, cy0, cx1, cy1 = 75, 910, W - 75, 1405
        d.rounded_rectangle(
            [cx0, cy0, cx1, cy1], radius=38, fill=(12, 16, 28, 224),
            outline=(*accent, 245) if r == 1 else (255, 255, 255, 85), width=5 if r == 1 else 3,
        )
        badge = "1위 정답 공개" if r == 1 else f"{r}위"
        f_badge = ImageFont.truetype(FONT_BOLD, 48)
        bb = d.textbbox((0, 0), badge, font=f_badge)
        bw, bh = bb[2] - bb[0], bb[3] - bb[1]
        d.rounded_rectangle([(W - bw) // 2 - 44, cy0 - 38, (W + bw) // 2 + 44, cy0 - 12 + bh], radius=36, fill=(*accent, 255))
        d.text(((W - bw) // 2, cy0 - 30), badge, font=f_badge, fill=(15, 18, 28, 255))

        f_name = ImageFont.truetype(FONT_BOLD, 82 if len(it["name"]) <= 7 else 64)
        f_role = ImageFont.truetype(FONT_REG, 33)
        draw_centered_text(d, it["name"], cy0 + 62, f_name, (255, 255, 255, 255))
        if it.get("role"):
            draw_centered_text(d, it["role"], cy0 + 166, f_role, (195, 208, 228, 238))
        d.line([cx0 + 55, cy0 + 224, cx1 - 55, cy0 + 224], fill=(255, 255, 255, 48), width=2)

        val_text = it.get("value", it.get("wealth", ""))
        f_label = ImageFont.truetype(FONT_BOLD, 34)
        f_val = ImageFont.truetype(FONT_BOLD, 84 if len(val_text) <= 9 else 68)
        f_sum = ImageFont.truetype(FONT_BOLD, 34)
        lbl = it.get("metric_label", metric_label)
        if lbl:
            draw_centered_text(d, lbl, cy0 + 244, f_label, (215, 222, 235, 220))
            draw_centered_text(d, val_text, cy0 + 296, f_val, (255, 218, 77, 255), 3, (0, 0, 0, 180))
        else:
            draw_centered_text(d, val_text, cy0 + 272, f_val, (255, 218, 77, 255), 3, (0, 0, 0, 180))
        summary = it.get("summary", it.get("asset_summary", ""))
        if summary:
            draw_centered_text(d, summary, cy0 + 418, f_sum, (230, 236, 248, 245))

        draw_subtitle_bar(d, it["subtitle"])
        overlays[key] = ov

    # Teaser (1st place mystery)
    top1 = items_by_rank[1]
    t_badge = cfg.get("teaser_badge", "대망의 1위")
    t_head = cfg.get("teaser_headline", top1.get("value", top1.get("wealth", "")))
    t_subhead = cfg.get("teaser_subheadline", "압도적 1위의 주인공은?")
    t_sub1 = cfg.get("teaser_sub1", f"1위는 {t_head}! 주인공은 누구일까요?")
    t_sub2 = cfg.get("teaser_sub2", "화면을 두 번 누르면 정답을 공개합니다!")
    for part in (1, 2):
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        d.rectangle([0, 0, W, H], fill=(6, 10, 20, 138))
        draw_top_header(d, header_title)
        draw_bottom_gradient_and_source(d, source_text)
        cx0, cy0, cx1, cy1 = 80, 470, W - 80, 1280
        d.rounded_rectangle([cx0, cy0, cx1, cy1], radius=42, fill=(14, 18, 32, 230), outline=(255, 210, 64, 245), width=5)
        f_b = ImageFont.truetype(FONT_BOLD, 52)
        bb = d.textbbox((0, 0), t_badge, font=f_b)
        bw, bh = bb[2] - bb[0], bb[3] - bb[1]
        d.rounded_rectangle([(W - bw) // 2 - 46, cy0 - 38, (W + bw) // 2 + 46, cy0 - 10 + bh], radius=36, fill=(255, 210, 64, 255))
        d.text(((W - bw) // 2, cy0 - 30), t_badge, font=f_b, fill=(15, 18, 28, 255))
        mx, my, rad = W // 2, cy0 + 185, 110
        d.ellipse([mx - rad, my - rad, mx + rad, my + rad], fill=(255, 210, 64, 35), outline=(255, 210, 64, 230), width=5)
        draw_centered_text(d, "?", my - 98, ImageFont.truetype(FONT_BOLD, 145), (255, 224, 92, 255))
        draw_centered_text(d, t_head, cy0 + 335, ImageFont.truetype(FONT_BOLD, 86 if len(t_head) <= 10 else 68), (255, 218, 77, 255), 3, (0, 0, 0, 180))
        draw_centered_text(d, t_subhead, cy0 + 458, ImageFont.truetype(FONT_BOLD, 52 if len(t_subhead) <= 14 else 42), (255, 255, 255, 255))
        cta_y0 = cy0 + 575
        d.rounded_rectangle([cx0 + 55, cta_y0, cx1 - 55, cta_y0 + 175], radius=28, fill=(235, 58, 76, 238))
        draw_centered_text(d, "화면을 두 번 누르면", cta_y0 + 28, ImageFont.truetype(FONT_BOLD, 46), (255, 255, 255, 255))
        draw_centered_text(d, "정답을 공개합니다!", cta_y0 + 96, ImageFont.truetype(FONT_BOLD, 38), (255, 236, 140, 255))
        draw_subtitle_bar(d, t_sub1 if part == 1 else t_sub2)
        overlays[f"teaser{part}"] = ov

    # Countdown 3, 2, 1
    for num, pulse in [("3", True), ("2", False), ("1", True)]:
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        d.rectangle([0, 0, W, H], fill=(6, 8, 16, 155))
        draw_top_header(d, header_title)
        draw_bottom_gradient_and_source(d, source_text)
        rad = 195 if pulse else 175
        cx, cy = W // 2, 860
        d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=(235, 168, 28, 65), outline=(255, 210, 64, 245), width=8)
        draw_centered_text(d, num, cy - 145, ImageFont.truetype(FONT_BOLD, 220), (255, 224, 92, 255), 6, (0, 0, 0, 230))
        draw_centered_text(d, "화면을 두 번 탭!", cy + 230, ImageFont.truetype(FONT_BOLD, 50), (255, 255, 255, 255))
        draw_subtitle_bar(d, "뚜- 뚜- 뚜-  정답 공개 임박!")
        overlays[f"cd{num}"] = ov

    return overlays


def generate_thumbnail(cfg, items_by_rank, out_path):
    """Generate a 1080x1920 YouTube Shorts thumbnail from the video's opening title (intro) scene without ranking spoilers."""
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    bg = load_cover_image(cfg["intro_image"], scale=1.0).convert("RGBA")
    overlays = build_overlays(cfg, items_by_rank)
    final_thumb = Image.alpha_composite(bg, overlays["intro"]).convert("RGB")
    final_thumb.save(out_path, quality=95)
    print(f"THUMBNAIL: {out_path} ({W}x{H})")
    return out_path


def main():
    parser = argparse.ArgumentParser(description="Build 30~45s General TOP 5 YouTube Shorts")
    parser.add_argument("--config", required=True, help="Path to JSON configuration file")
    parser.add_argument("--thumbnail-only", action="store_true", help="Generate only the 1080x1920 Shorts thumbnail")
    args = parser.parse_args()

    with open(args.config, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    work_dir = cfg["work_dir"]
    audio_dir = os.path.join(work_dir, "audio")
    os.makedirs(audio_dir, exist_ok=True)
    output_video = cfg["output_video"]
    os.makedirs(os.path.dirname(os.path.abspath(output_video)), exist_ok=True)
    output_thumbnail = cfg.get("output_thumbnail") or (os.path.splitext(output_video)[0] + "_thumbnail.jpg")

    items_by_rank = {int(it["rank"]): it for it in cfg["items"]}

    if args.thumbnail_only:
        generate_thumbnail(cfg, items_by_rank, output_thumbnail)
        return
    voice = cfg.get("voice", "ko-KR-SunHiNeural")
    rate = cfg.get("rate", "+15%")

    top1 = items_by_rank[1]
    segments = [
        ("00_intro", cfg["intro_tts"], 3.5),
        ("01_rank5", items_by_rank[5]["tts"], 5.5),
        ("02_rank4", items_by_rank[4]["tts"], 5.5),
        ("03_rank3", items_by_rank[3]["tts"], 5.5),
        ("04_rank2", items_by_rank[2]["tts"], 5.5),
        ("05_teaser", cfg["teaser_tts"], 7.5),
        ("06_reveal", top1["tts"], 5.5),
    ]

    durs = asyncio.run(generate_tts_segments(segments, audio_dir, voice, rate))

    # Build dynamic timeline targeting 30~45s (natural pace, max 45s)
    pad = 0.25
    t = 0.0
    scenes = []
    audio_events = []

    def add_scene(sid, img_key, wav_name, dur_sec, extra_pad=pad):
        nonlocal t
        start = t
        audio_events.append((wav_name, start + 0.08, 1.05))
        t += dur_sec + extra_pad
        scenes.append({"id": sid, "start": start, "end": t, "img": img_key})

    add_scene("intro", "intro", "00_intro.wav", durs["00_intro"], 0.22)
    add_scene("rank5", "rank5", "01_rank5.wav", durs["01_rank5"])
    add_scene("rank4", "rank4", "02_rank4.wav", durs["02_rank4"])
    add_scene("rank3", "rank3", "03_rank3.wav", durs["03_rank3"])
    add_scene("rank2", "rank2", "04_rank2.wav", durs["04_rank2"])
    add_scene("teaser", "rank1", "05_teaser.wav", durs["05_teaser"], 0.16)

    cd_start = t
    audio_events.append(("sfx_countdown.wav", cd_start, 0.90))
    t += 3.00
    scenes.append({"id": "countdown", "start": cd_start, "end": t, "img": "rank1"})

    rev_start = t
    audio_events.append(("sfx_reveal.wav", rev_start, 0.65))
    audio_events.append(("06_reveal.wav", rev_start + 0.12, 1.05))
    total_dur = min(45.0, max(30.0, rev_start + durs["06_reveal"] + 0.45))
    scenes.append({"id": "reveal", "start": rev_start, "end": total_dur, "img": "rank1"})

    generate_sfx_and_bgm(audio_dir, total_sec=total_dur + 3.0)

    # Mix master stereo audio
    total_samples = int(total_dur * SR)
    master = np.zeros(total_samples, dtype=np.float64)
    bgm = load_wav_mono(os.path.join(audio_dir, "bgm_original.wav"))[:total_samples]
    if len(bgm) < total_samples:
        bgm = np.pad(bgm, (0, total_samples - len(bgm)))
    bgm_env = np.full(total_samples, 0.20, dtype=np.float64)
    bgm_env[int(cd_start * SR) : int((cd_start + 3.0) * SR)] = 0.14
    fade_out = int(1.0 * SR)
    bgm_env[-fade_out:] *= np.linspace(1.0, 0.0, fade_out)
    master += bgm * bgm_env

    for fname, start_s, gain in audio_events:
        clip = load_wav_mono(os.path.join(audio_dir, fname)) * gain
        idx = int(start_s * SR)
        end_idx = min(total_samples, idx + len(clip))
        if end_idx > idx:
            master[idx:end_idx] += clip[: end_idx - idx]

    peak = np.max(np.abs(master))
    if peak > 0.95:
        master = master / peak * 0.95
    pcm = (np.clip(master, -1.0, 1.0) * 32767.0).astype(np.int16)
    stereo = np.repeat(pcm[:, None], 2, axis=1).reshape(-1)
    master_wav = os.path.join(audio_dir, "master_audio.wav")
    with wave.open(master_wav, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(stereo.tobytes())

    # Render frames
    bg_imgs = {
        "intro": load_cover_image(cfg["intro_image"]),
        **{
            f"rank{r}": (
                load_cover_image(items_by_rank[r]["image"]).filter(ImageFilter.GaussianBlur(radius=22))
                if items_by_rank[r].get("portrait_mode", False)
                else load_cover_image(items_by_rank[r]["image"])
            )
            for r in [5, 4, 3, 2, 1]
        },
    }
    bg_r1_blur = load_cover_image(items_by_rank[1]["image"]).filter(ImageFilter.GaussianBlur(radius=34))
    bg_r1_mid = load_cover_image(items_by_rank[1]["image"]).filter(ImageFilter.GaussianBlur(radius=24))
    overlays = build_overlays(cfg, items_by_rank)

    total_frames = int(round(total_dur * FPS))
    cmd = [
        "ffmpeg", "-y", "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", master_wav,
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", output_video,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    print(f"Rendering {total_frames} frames ({total_dur:.2f}s) -> {output_video}")

    for f_idx in range(total_frames):
        ft = f_idx / FPS
        scene = scenes[-1]
        for sc in scenes:
            if sc["start"] <= ft < sc["end"]:
                scene = sc
                break
        sid = scene["id"]
        p = max(0.0, min(1.0, (ft - scene["start"]) / max(0.01, scene["end"] - scene["start"])))

        if sid == "teaser":
            src = bg_r1_blur
        elif sid == "countdown":
            src = bg_r1_mid if p > 0.55 else bg_r1_blur
        else:
            src = bg_imgs[scene["img"]]

        sw, sh = src.size
        zoom = 1.0 + 0.07 * p
        cw, ch = int(W * 1.12 / zoom), int(H * 1.12 / zoom)
        frame = src.crop(((sw - cw) // 2, (sh - ch) // 2, (sw + cw) // 2, (sh + ch) // 2)).resize((W, H), Image.Resampling.BILINEAR).convert("RGBA")

        if sid == "teaser":
            ov = overlays["teaser1"] if p < 0.56 else overlays["teaser2"]
        elif sid == "countdown":
            lt = ft - scene["start"]
            ov = overlays["cd3"] if lt < 1.00 else (overlays["cd2"] if lt < 2.00 else overlays["cd1"])
        else:
            ov = overlays[sid]

        frame = Image.alpha_composite(frame, ov)
        if sid == "reveal" and (ft - scene["start"]) < 0.28:
            flash = Image.new("RGBA", (W, H), (255, 255, 255, int(210 * (1.0 - (ft - scene["start"]) / 0.28))))
            frame = Image.alpha_composite(frame, flash)

        pd = ImageDraw.Draw(frame)
        pd.rectangle([0, 0, W, 12], fill=(255, 255, 255, 55))
        pd.rectangle([0, 0, int(W * (ft / total_dur)), 12], fill=(255, 210, 64, 245))
        proc.stdin.write(frame.convert("RGB").tobytes())

    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg encoding failed")

    # Generate 6-frame preview strip
    preview_path = os.path.join(work_dir, "preview_strip.jpg")
    picks = [
        int((scenes[0]["start"] + 1.0) * FPS),
        int((scenes[1]["start"] + 1.2) * FPS),
        int((scenes[4]["start"] + 1.2) * FPS),
        int((scenes[5]["start"] + 1.5) * FPS),
        int((scenes[6]["start"] + 0.2) * FPS),
        int((scenes[7]["start"] + 1.2) * FPS),
    ]
    sel = "+".join(f"eq(n,{n})" for n in picks)
    subprocess.run(
        ["ffmpeg", "-y", "-i", output_video, "-vf", f"select='{sel}',scale=360:640,tile=6x1", "-frames:v", "1", preview_path],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    generate_thumbnail(cfg, items_by_rank, output_thumbnail)
    print(f"DONE: {output_video} ({total_dur:.2f}s) | Preview: {preview_path} | Thumbnail: {output_thumbnail}")


if __name__ == "__main__":
    main()
