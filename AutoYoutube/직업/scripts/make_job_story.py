import argparse
import asyncio
import base64
import hashlib
import json
import math
import os
import platform
import subprocess
import sys
import time
import urllib.request
import wave
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1920, 1080
FPS = 30
SR = 44100
DEFAULT_MIN_DURATION_SEC = 601.0  # Strictly over 10 minutes (600s)


def resolve_korean_fonts():
    """Auto-detect Korean Bold/Regular font files (and TTC indices) + ASS font family across macOS/Windows/Linux."""
    sys_name = platform.system()
    if sys_name == "Windows":
        bold_p = r"C:\Windows\Fonts\malgunbd.ttf"
        reg_p = r"C:\Windows\Fonts\malgun.ttf"
        if os.path.exists(bold_p) and os.path.exists(reg_p):
            return (bold_p, 0), (reg_p, 0), "Malgun Gothic"
    elif sys_name == "Darwin":
        apple_sd = "/System/Library/Fonts/AppleSDGothicNeo.ttc"
        if os.path.exists(apple_sd):
            # Verified macOS TTC face indices: 6=Bold, 2=Medium (0=Regular)
            return (apple_sd, 6), (apple_sd, 2), "Apple SD Gothic Neo"
        apple_gothic = "/System/Library/Fonts/Supplemental/AppleGothic.ttf"
        if os.path.exists(apple_gothic):
            return (apple_gothic, 0), (apple_gothic, 0), "AppleGothic"

    # Generic fallback search (Linux / custom installs)
    candidates = [
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 0, "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 0, "Noto Sans CJK KR"),
        ("/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf", 0, "/usr/share/fonts/truetype/nanum/NanumGothic.ttf", 0, "NanumGothic"),
        ("/Library/Fonts/NanumGothicBold.ttf", 0, "/Library/Fonts/NanumGothic.ttf", 0, "NanumGothic"),
    ]
    for bp, bi, rp, ri, fam in candidates:
        if os.path.exists(bp) and os.path.exists(rp):
            return (bp, bi), (rp, ri), fam
    raise FileNotFoundError("Could not locate a Korean TrueType/OpenType font on this system.")


FONT_BOLD_SPEC, FONT_REG_SPEC, ASS_FONT_NAME = resolve_korean_fonts()
FONT_BOLD = FONT_BOLD_SPEC[0]
FONT_REG = FONT_REG_SPEC[0]


def load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    path, idx = FONT_BOLD_SPEC if bold else FONT_REG_SPEC
    try:
        return ImageFont.truetype(path, size, index=idx)
    except Exception:
        return ImageFont.truetype(path, size)


def tts_cache_hit(out_wav: str, signature: dict, force: bool = False) -> bool:
    """Return True if out_wav exists, is non-empty, and matches the cached signature hash."""
    if force or not os.path.exists(out_wav) or os.path.getsize(out_wav) < 1024:
        return False
    meta_p = f"{out_wav}.sig"
    if not os.path.exists(meta_p):
        return False
    sig_hash = hashlib.sha256(json.dumps(signature, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    try:
        with open(meta_p, "r", encoding="utf-8") as f:
            return f.read().strip() == sig_hash
    except Exception:
        return False


def write_tts_cache_sig(out_wav: str, signature: dict):
    meta_p = f"{out_wav}.sig"
    sig_hash = hashlib.sha256(json.dumps(signature, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    with open(meta_p, "w", encoding="utf-8") as f:
        f.write(sig_hash)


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


def save_wav(path: str, data: np.ndarray, sr: int = SR):
    data = np.asarray(data, dtype=np.float64).squeeze()
    data = np.clip(data, -1.0, 1.0)
    pcm = (data * 32767.0).astype(np.int16)
    with wave.open(path, "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def load_wav_mono(path: str) -> np.ndarray:
    with wave.open(path, "rb") as wf:
        frames = wf.readframes(wf.getnframes())
        data = np.frombuffer(frames, dtype=np.int16).astype(np.float64) / 32768.0
        if wf.getnchannels() == 2:
            data = data.reshape(-1, 2).mean(axis=1)
        return data


def fmt_srt_time(sec: float) -> str:
    sec = max(0.0, sec)
    ms = int(round((sec - int(sec)) * 1000))
    total_s = int(sec)
    if ms >= 1000:
        ms = 0
        total_s += 1
    h = total_s // 3600
    m = (total_s % 3600) // 60
    s = total_s % 60
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def fmt_ass_time(sec: float) -> str:
    sec = max(0.0, sec)
    cs = int(round((sec - int(sec)) * 100))
    total_s = int(sec)
    if cs >= 100:
        cs = 0
        total_s += 1
    h = total_s // 3600
    m = (total_s % 3600) // 60
    s = total_s % 60
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def fmt_yt_time(sec: float) -> str:
    total_s = max(0, int(round(sec)))
    h = total_s // 3600
    m = (total_s % 3600) // 60
    s = total_s % 60
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def escape_ass_text(text: str) -> str:
    return text.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}").replace("\n", r"\N")


def wrap_subtitle_korean(text: str, max_chars: int = 34) -> str:
    text = text.strip()
    if "\n" in text or len(text) <= max_chars:
        return text
    mid = len(text) // 2
    best_idx = -1
    best_dist = 999
    for i, ch in enumerate(text):
        if ch == " ":
            dist = abs(i - mid)
            if dist < best_dist and i >= 8 and len(text) - i >= 6:
                best_dist = dist
                best_idx = i
    if best_idx != -1:
        return text[:best_idx].strip() + "\n" + text[best_idx + 1:].strip()
    return text


def detect_video_encoder() -> list:
    """Use hardware encoding (NVENC on NVIDIA, VideoToolbox on macOS) when verified working, else libx264."""
    try:
        out = subprocess.check_output(["ffmpeg", "-hide_banner", "-encoders"], text=True, stderr=subprocess.DEVNULL)
        if "h264_nvenc" in out:
            return ["-c:v", "h264_nvenc", "-preset", "p5", "-cq", "20", "-rc", "vbr"]
        if platform.system() == "Darwin" and "h264_videotoolbox" in out:
            # Verify VideoToolbox actually works on this Mac
            test = subprocess.run(
                [
                    "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=black:s=320x180:d=0.1",
                    "-c:v", "h264_videotoolbox", "-b:v", "4000k", "-f", "null", "-",
                ],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            if test.returncode == 0:
                return ["-c:v", "h264_videotoolbox", "-b:v", "6500k", "-maxrate", "9000k", "-bufsize", "12000k"]
    except Exception:
        pass
    return ["-c:v", "libx264", "-preset", "fast", "-crf", "18"]


VIDEO_ENC_ARGS = detect_video_encoder()


def postprocess_voice_wav(in_path: str, out_wav: str, pitch_semitones: float = 0.0,
                          speed_mult: float = 1.0, warm_eq: bool = True):
    """Apply gentle pitch/formant shift, speed adjustment, warm documentary EQ, and clean silence trim."""
    filters = []
    total_tempo = float(speed_mult)
    if abs(pitch_semitones) > 0.01:
        ratio = 2.0 ** (pitch_semitones / 12.0)
        total_tempo *= (1.0 / ratio)
        filters.append(f"asetrate={int(round(SR * ratio))}")
        filters.append(f"aresample={SR}")
    if abs(total_tempo - 1.0) > 0.005:
        # Chain atempo safely if outside [0.5, 2.0]
        t_rem = total_tempo
        while t_rem > 2.0:
            filters.append("atempo=2.0")
            t_rem /= 2.0
        while t_rem < 0.5:
            filters.append("atempo=0.5")
            t_rem /= 0.5
        filters.append(f"atempo={t_rem:.5f}")
    if warm_eq:
        # Light, clean broadcast clarity (subtle warmth without muddy bass)
        filters.append("highpass=f=75")
        filters.append("equalizer=f=185:t=q:w=1.2:g=0.8")
        filters.append("equalizer=f=3400:t=q:w=1.4:g=-0.8")
        filters.append("acompressor=threshold=-18dB:ratio=2.0:attack=12:release=140:makeup=1.2")
    filters.append(
        "silenceremove=start_periods=1:start_threshold=-45dB:stop_periods=-1:stop_duration=0.16:stop_threshold=-45dB"
    )
    af = ",".join(filters)
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", in_path,
            "-af", af,
            "-ar", str(SR), "-ac", "1", out_wav,
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def synthesize_all_tts_supertonic(cfg: dict, audio_dir: str, force_tts: bool = False):
    """Synthesize natural Korean speech locally using Supertone Supertonic (ONNX CPU), with per-line caching."""
    from supertonic import TTS

    print("Initializing Supertone Supertonic TTS engine...")
    tts = TTS(auto_download=True)
    style_cache = {}

    # Default presets: calm voice-actor narrator + expressive 50s-60s man/woman dialogue
    default_presets = {
        "narrator": {"voice": "M5", "speed": 1.05, "pitch_semitones": -0.4, "total_steps": 10},
        "man": {"voice": "M2", "speed": 1.08, "pitch_semitones": -0.3, "total_steps": 10},
        "woman": {"voice": "F1", "speed": 1.08, "pitch_semitones": -0.2, "total_steps": 10},
    }
    user_presets = cfg.get("speaker_voices", {})
    default_voice = cfg.get("voice", "M5")
    default_speed = float(cfg.get("speed", 1.05))
    default_steps = int(cfg.get("total_steps", 10))
    default_pitch = float(cfg.get("pitch_semitones", -0.4))

    tts_results = {}
    for ch_idx, ch in enumerate(cfg["chapters"]):
        for sc_idx, sc in enumerate(ch["scenes"]):
            sc_id = sc.get("id", f"c{ch_idx}_s{sc_idx}")
            for ln_idx, ln in enumerate(sc["lines"]):
                key = f"{ch_idx:02d}_{sc_id}_{ln_idx:02d}"
                raw_wav = os.path.join(audio_dir, f"{key}_raw.wav")
                out_wav = os.path.join(audio_dir, f"{key}.wav")

                speaker = ln.get("speaker", "narrator")
                base_p = default_presets.get(speaker, {})
                usr_p = user_presets.get(speaker, {})

                voice_name = ln.get("voice", usr_p.get("voice", base_p.get("voice", default_voice)))
                speed = float(ln.get("speed", usr_p.get("speed", base_p.get("speed", default_speed))))
                steps = int(ln.get("total_steps", usr_p.get("total_steps", base_p.get("total_steps", default_steps))))
                pitch_st = float(ln.get("pitch_semitones", usr_p.get("pitch_semitones", base_p.get("pitch_semitones", default_pitch))))
                text = ln.get("text", ln.get("tts", "")).strip()

                sig = {
                    "engine": "supertonic",
                    "voice": voice_name,
                    "speed": speed,
                    "steps": steps,
                    "pitch_st": pitch_st,
                    "text": text,
                }
                if tts_cache_hit(out_wav, sig, force=force_tts):
                    dur = get_duration(out_wav)
                    tts_results[key] = {"wav": out_wav, "duration": dur}
                    print(f"Supertonic [cache] {key} ({speaker}/{voice_name}, spd={speed:.2f}, st={pitch_st:+.1f}): {dur:.2f}s | {text[:40]}")
                    continue

                if voice_name not in style_cache:
                    style_cache[voice_name] = tts.get_voice_style(voice_name=voice_name)

                wav, _ = tts.synthesize(
                    text=text,
                    voice_style=style_cache[voice_name],
                    lang="ko",
                    total_steps=steps,
                    speed=speed,
                )
                save_wav(raw_wav, wav, getattr(tts, "sample_rate", SR))
                postprocess_voice_wav(raw_wav, out_wav, pitch_semitones=pitch_st, warm_eq=True)
                write_tts_cache_sig(out_wav, sig)

                dur = get_duration(out_wav)
                tts_results[key] = {"wav": out_wav, "duration": dur}
                print(f"Supertonic {key} ({speaker}/{voice_name}, spd={speed:.2f}, st={pitch_st:+.1f}): {dur:.2f}s | {text[:40]}")
    return tts_results


async def synthesize_all_tts_edge(cfg: dict, audio_dir: str, force_tts: bool = False):
    import edge_tts

    default_presets = {
        "narrator": {"voice": "ko-KR-HyunsuMultilingualNeural", "rate": "-2%", "pitch": "-2Hz", "pitch_semitones": 0.0},
        "man": {"voice": "ko-KR-InJoonNeural", "rate": "-1%", "pitch": "-3Hz", "pitch_semitones": 0.0},
        "woman": {"voice": "ko-KR-SunHiNeural", "rate": "-1%", "pitch": "-2Hz", "pitch_semitones": 0.0},
    }
    default_voice = cfg.get("voice", "ko-KR-HyunsuMultilingualNeural")
    default_rate = cfg.get("rate", "-2%")
    default_pitch = cfg.get("pitch", "-2Hz")
    speaker_voices = cfg.get("speaker_voices", {})

    jobs = []
    for ch_idx, ch in enumerate(cfg["chapters"]):
        for sc_idx, sc in enumerate(ch["scenes"]):
            sc_id = sc.get("id", f"c{ch_idx}_s{sc_idx}")
            for ln_idx, ln in enumerate(sc["lines"]):
                key = f"{ch_idx:02d}_{sc_id}_{ln_idx:02d}"
                speaker = ln.get("speaker", "narrator")
                base_p = default_presets.get(speaker, {})
                sp_cfg = speaker_voices.get(speaker, {})
                voice = ln.get("voice", sp_cfg.get("voice", base_p.get("voice", default_voice)))
                rate = ln.get("rate", sp_cfg.get("rate", base_p.get("rate", default_rate)))
                pitch = ln.get("pitch", sp_cfg.get("pitch", base_p.get("pitch", default_pitch)))
                pitch_st = float(ln.get("pitch_semitones", sp_cfg.get("pitch_semitones", base_p.get("pitch_semitones", 0.0))))
                text = ln.get("text", ln.get("tts", "")).strip()
                jobs.append((key, speaker, voice, rate, pitch, pitch_st, text))

    sem = asyncio.Semaphore(3)
    tts_results = {}

    async def run_one(job):
        key, speaker, voice, rate, pitch, pitch_st, text = job
        wav_path = os.path.join(audio_dir, f"{key}.wav")
        raw_mp3 = os.path.join(audio_dir, f"{key}_raw.mp3")
        sig = {"engine": "edge_tts", "voice": voice, "rate": rate, "pitch": pitch, "pitch_st": pitch_st, "text": text}
        if tts_cache_hit(wav_path, sig, force=force_tts):
            dur = get_duration(wav_path)
            tts_results[key] = {"wav": wav_path, "duration": dur}
            print(f"EdgeTTS [cache] {key} ({speaker}/{voice}): {dur:.2f}s | {text[:42]}")
            return

        async with sem:
            last_err = None
            for attempt in range(1, 5):
                try:
                    communicate = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
                    await communicate.save(raw_mp3)
                    postprocess_voice_wav(raw_mp3, wav_path, pitch_semitones=pitch_st, warm_eq=True)
                    write_tts_cache_sig(wav_path, sig)
                    dur = get_duration(wav_path)
                    tts_results[key] = {"wav": wav_path, "duration": dur}
                    print(f"EdgeTTS {key} ({speaker}/{voice}): {dur:.2f}s | {text[:42]}")
                    return
                except Exception as e:
                    last_err = e
                    await asyncio.sleep(1.5 * attempt)
            raise RuntimeError(f"EdgeTTS failed for {key} after retries: {last_err}")

    await asyncio.gather(*(run_one(j) for j in jobs))
    return tts_results


def synthesize_all_tts_gemini(cfg: dict, audio_dir: str):
    """Synthesize human-like voice-actor Korean speech using Gemini 2.5 Flash TTS API."""
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY environment variable is required for tts_engine='gemini'.")

    model = cfg.get("gemini_tts_model", "gemini-2.5-flash-preview-tts")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"

    default_prompts = {
        "narrator": cfg.get("narrator_style_prompt", "한국어 다큐멘터리 전문 성우처럼 나즈막하고 차분하며 따뜻한 호흡으로 자연스럽게 읽어주세요:"),
        "man": "50대 중반 한국인 남성이 아내에게 진솔하고 담담하게 말하듯 자연스럽게 읽어주세요:",
        "woman": "50대 초반 한국인 여성이 남편에게 다정하고 현실적으로 말하듯 자연스럽게 읽어주세요:",
    }
    default_voices = {
        "narrator": "Charon",   # Calm, deep, informative voice-actor tone
        "man": "Orus",          # Mature, grounded male tone
        "woman": "Kore",        # Warm, steady mature female tone
    }
    user_presets = cfg.get("speaker_voices", {})

    tts_results = {}
    for ch_idx, ch in enumerate(cfg["chapters"]):
        for sc_idx, sc in enumerate(ch["scenes"]):
            sc_id = sc.get("id", f"c{ch_idx}_s{sc_idx}")
            for ln_idx, ln in enumerate(sc["lines"]):
                key = f"{ch_idx:02d}_{sc_id}_{ln_idx:02d}"
                raw_wav = os.path.join(audio_dir, f"{key}_raw.wav")
                out_wav = os.path.join(audio_dir, f"{key}.wav")

                speaker = ln.get("speaker", "narrator")
                usr_p = user_presets.get(speaker, {})
                voice_name = ln.get("gemini_voice", usr_p.get("gemini_voice", default_voices.get(speaker, "Charon")))
                style_prompt = ln.get("style_prompt", usr_p.get("style_prompt", default_prompts.get(speaker, default_prompts["narrator"])))
                text = ln.get("text", ln.get("tts", "")).strip()

                payload = {
                    "contents": [{"parts": [{"text": f"{style_prompt}\n{text}"}]}],
                    "generationConfig": {
                        "responseModalities": ["AUDIO"],
                        "speechConfig": {
                            "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_name}}
                        },
                    },
                }
                req = urllib.request.Request(
                    url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=60) as resp:
                    res = json.loads(resp.read().decode("utf-8"))

                b64_audio = res["candidates"][0]["content"]["parts"][0]["inlineData"]["data"]
                pcm_bytes = base64.b64decode(b64_audio)
                # Gemini TTS returns 24kHz 16-bit mono PCM
                with wave.open(raw_wav, "w") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(24000)
                    wf.writeframes(pcm_bytes)

                postprocess_voice_wav(raw_wav, out_wav, pitch_semitones=0.0, warm_eq=True)
                dur = get_duration(out_wav)
                tts_results[key] = {"wav": out_wav, "duration": dur}
                print(f"GeminiTTS {key} ({speaker}/{voice_name}): {dur:.2f}s | {text[:42]}")
    return tts_results


def synthesize_all_tts_elevenlabs(cfg: dict, audio_dir: str):
    """Synthesize broadcast-grade human speech using ElevenLabs API (eleven_multilingual_v2)."""
    api_key = os.environ.get("ELEVENLABS_API_KEY")
    if not api_key:
        raise RuntimeError("ELEVENLABS_API_KEY environment variable is required for tts_engine='elevenlabs'.")

    model_id = cfg.get("elevenlabs_model", "eleven_multilingual_v2")
    default_voices = {
        "narrator": "pNInz6obpgDQGcFmaJgB",  # Adam (deep calm narrator) - override in config with Korean voice_id
        "man": "ErXwobaYiN019PkySvjV",
        "woman": "EXAVITQu4vr4xnSDxMaL",
    }
    user_presets = cfg.get("speaker_voices", {})

    tts_results = {}
    for ch_idx, ch in enumerate(cfg["chapters"]):
        for sc_idx, sc in enumerate(ch["scenes"]):
            sc_id = sc.get("id", f"c{ch_idx}_s{sc_idx}")
            for ln_idx, ln in enumerate(sc["lines"]):
                key = f"{ch_idx:02d}_{sc_id}_{ln_idx:02d}"
                raw_mp3 = os.path.join(audio_dir, f"{key}_raw.mp3")
                out_wav = os.path.join(audio_dir, f"{key}.wav")

                speaker = ln.get("speaker", "narrator")
                usr_p = user_presets.get(speaker, {})
                voice_id = ln.get("voice_id", usr_p.get("voice_id", default_voices.get(speaker, default_voices["narrator"])))
                text = ln.get("text", ln.get("tts", "")).strip()

                url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
                payload = {
                    "text": text,
                    "model_id": model_id,
                    "voice_settings": {
                        "stability": 0.55 if speaker == "narrator" else 0.45,
                        "similarity_boost": 0.78,
                        "style": 0.25 if speaker == "narrator" else 0.35,
                        "use_speaker_boost": True,
                    },
                }
                req = urllib.request.Request(
                    url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json", "xi-api-key": api_key, "Accept": "audio/mpeg"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=60) as resp:
                    with open(raw_mp3, "wb") as f:
                        f.write(resp.read())

                postprocess_voice_wav(raw_mp3, out_wav, pitch_semitones=0.0, warm_eq=True)
                dur = get_duration(out_wav)
                tts_results[key] = {"wav": out_wav, "duration": dur}
                print(f"ElevenLabs {key} ({speaker}/{voice_id[:8]}): {dur:.2f}s | {text[:42]}")
    return tts_results


def synthesize_all_tts_qwen3(cfg: dict, audio_dir: str):
    """Synthesize human-like Korean voice-actor narration locally on CUDA GPU using Qwen3-TTS 1.7B,
    with optional per-speaker fallback to Supertonic (e.g., native Korean male/female dialogue).
    """
    import torch
    import soundfile as sf
    from qwen_tts import Qwen3TTSModel

    model_id = cfg.get("qwen3_model", "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice")
    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    dtype = torch.float16 if device.startswith("cuda") else torch.float32
    batch_size = int(cfg.get("qwen3_batch_size", 3))

    default_presets = {
        "narrator": {
            "engine": "qwen3_tts",
            "speaker": "ryan",
            "instruct": cfg.get(
                "narrator_style_prompt",
                "한국어 다큐멘터리 전문 남자 성우처럼 차분하고 신뢰감 있게 보통 속도로 자연스럽게 읽어주세요.",
            ),
            "speed": 1.0,
            "pitch_semitones": 0.0,
        },
        "man": {
            "engine": "qwen3_tts",
            "speaker": "uncle_fu",
            "instruct": "50대 한국인 남성이 감정을 담아 진솔하게 말하듯 보통 속도로 자연스럽게 읽어주세요.",
            "speed": 1.0,
            "pitch_semitones": 0.0,
        },
        "woman": {
            "engine": "qwen3_tts",
            "speaker": "sohee",
            "instruct": "50대 한국인 여성이 감정을 담아 진솔하게 대화하듯 보통 속도로 자연스럽게 읽어주세요.",
            "speed": 1.0,
            "pitch_semitones": 0.0,
        },
    }
    user_presets = cfg.get("speaker_voices", {})

    qwen_jobs = []
    supertonic_jobs = []
    for ch_idx, ch in enumerate(cfg["chapters"]):
        for sc_idx, sc in enumerate(ch["scenes"]):
            sc_id = sc.get("id", f"c{ch_idx}_s{sc_idx}")
            for ln_idx, ln in enumerate(sc["lines"]):
                key = f"{ch_idx:02d}_{sc_id}_{ln_idx:02d}"
                speaker_role = ln.get("speaker", "narrator")
                base_p = default_presets.get(speaker_role, default_presets["narrator"])
                usr_p = user_presets.get(speaker_role, {})
                line_engine = ln.get("engine", usr_p.get("engine", base_p.get("engine", "qwen3_tts"))).lower()
                text = ln.get("text", ln.get("tts", "")).strip()

                job = {
                    "key": key,
                    "speaker_role": speaker_role,
                    "text": text,
                    "base_p": base_p,
                    "usr_p": usr_p,
                    "ln": ln,
                }
                if line_engine == "supertonic":
                    supertonic_jobs.append(job)
                else:
                    qwen_jobs.append(job)

    tts_results = {}

    # 1. Run Qwen3-TTS jobs in GPU batches
    if qwen_jobs:
        print(f"Loading Qwen3-TTS ({model_id}) on {device} ({dtype}) for {len(qwen_jobs)} lines...")
        model = Qwen3TTSModel.from_pretrained(model_id, device_map=device, dtype=dtype)
        for b_start in range(0, len(qwen_jobs), batch_size):
            batch = qwen_jobs[b_start : b_start + batch_size]
            texts = [j["text"] for j in batch]
            speakers = [
                j["ln"].get("qwen_speaker", j["usr_p"].get("speaker", j["base_p"].get("speaker", "sohee")))
                for j in batch
            ]
            instructs = [
                j["ln"].get("instruct", j["usr_p"].get("instruct", j["base_p"].get("instruct", "")))
                for j in batch
            ]
            langs = ["Korean"] * len(batch)

            wavs, sr = model.generate_custom_voice(
                text=texts,
                language=langs,
                speaker=speakers,
                instruct=instructs,
            )
            for j, wav in zip(batch, wavs):
                key = j["key"]
                raw_wav = os.path.join(audio_dir, f"{key}_raw.wav")
                out_wav = os.path.join(audio_dir, f"{key}.wav")
                sf.write(raw_wav, wav, sr)
                speed_m = float(j["ln"].get("speed", j["usr_p"].get("speed", j["base_p"].get("speed", 1.0))))
                pitch_st = float(j["ln"].get("pitch_semitones", j["usr_p"].get("pitch_semitones", j["base_p"].get("pitch_semitones", 0.0))))
                # Preserve pure natural Qwen3-TTS timbre without artificial pitch/EQ warping
                postprocess_voice_wav(raw_wav, out_wav, pitch_semitones=pitch_st, speed_mult=speed_m, warm_eq=False)
                dur = get_duration(out_wav)
                tts_results[key] = {"wav": out_wav, "duration": dur}
                spk_used = speakers[batch.index(j)]
                print(f"Qwen3TTS {key} ({j['speaker_role']}/{spk_used}, spd={speed_m:.2f}): {dur:.2f}s | {j['text'][:40]}")
            if device.startswith("cuda"):
                torch.cuda.empty_cache()
        del model
        if device.startswith("cuda"):
            torch.cuda.empty_cache()

    # 2. Run Supertonic jobs (e.g., native Korean 50s-60s man/woman dialogue)
    if supertonic_jobs:
        from supertonic import TTS

        print(f"Running Supertonic for {len(supertonic_jobs)} dialogue lines...")
        st_tts = TTS(auto_download=True)
        style_cache = {}
        for j in supertonic_jobs:
            key = j["key"]
            raw_wav = os.path.join(audio_dir, f"{key}_raw.wav")
            out_wav = os.path.join(audio_dir, f"{key}.wav")
            voice_name = j["ln"].get("voice", j["usr_p"].get("voice", j["base_p"].get("voice", "M2")))
            speed = float(j["ln"].get("speed", j["usr_p"].get("speed", j["base_p"].get("speed", 1.16))))
            steps = int(j["ln"].get("total_steps", j["usr_p"].get("total_steps", j["base_p"].get("total_steps", 10))))
            pitch_st = float(j["ln"].get("pitch_semitones", j["usr_p"].get("pitch_semitones", j["base_p"].get("pitch_semitones", -0.3))))

            if voice_name not in style_cache:
                style_cache[voice_name] = st_tts.get_voice_style(voice_name=voice_name)
            wav, _ = st_tts.synthesize(
                text=j["text"], voice_style=style_cache[voice_name], lang="ko", total_steps=steps, speed=speed
            )
            save_wav(raw_wav, wav, getattr(st_tts, "sample_rate", SR))
            postprocess_voice_wav(raw_wav, out_wav, pitch_semitones=pitch_st, speed_mult=1.0, warm_eq=True)
            dur = get_duration(out_wav)
            tts_results[key] = {"wav": out_wav, "duration": dur}
            print(f"Supertonic {key} ({j['speaker_role']}/{voice_name}, st={pitch_st:+.1f}): {dur:.2f}s | {j['text'][:40]}")

    return tts_results


def synthesize_all_tts(cfg: dict, audio_dir: str, force_tts: bool = False):
    engine = cfg.get("tts_engine", "supertonic").lower()
    if engine in ("qwen3_tts", "qwen3", "qwen"):
        return synthesize_all_tts_qwen3(cfg, audio_dir)
    elif engine == "supertonic":
        return synthesize_all_tts_supertonic(cfg, audio_dir, force_tts=force_tts)
    elif engine == "gemini":
        return synthesize_all_tts_gemini(cfg, audio_dir)
    elif engine == "elevenlabs":
        return synthesize_all_tts_elevenlabs(cfg, audio_dir)
    elif engine in ("edge", "edge_tts", "edge-tts"):
        return asyncio.run(synthesize_all_tts_edge(cfg, audio_dir, force_tts=force_tts))
    else:
        raise ValueError(f"Unsupported tts_engine: {engine}")


def generate_calm_piano_bgm(out_wav: str, total_sec: float):
    """Synthesize a warm, calm, copyright-free documentary piano + soft pad BGM."""
    n = int(SR * total_sec)
    t = np.linspace(0, total_sec, n, endpoint=False)
    bgm = np.zeros(n, dtype=np.float64)

    bpm = 72.0
    beat_dur = 60.0 / bpm
    bar_dur = beat_dur * 4.0

    chords = [
        [261.63, 329.63, 392.00, 493.88],  # Cmaj7
        [246.94, 293.66, 392.00, 493.88],  # G/B
        [220.00, 261.63, 329.63, 392.00],  # Am7
        [174.61, 220.00, 261.63, 329.63],  # Fmaj7
        [293.66, 349.23, 440.00, 523.25],  # Dm7
        [196.00, 261.63, 293.66, 392.00],  # Gsus4
        [261.63, 329.63, 392.00, 523.25],  # C
        [196.00, 246.94, 293.66, 392.00],  # G
    ]
    bass_notes = [130.81, 123.47, 110.00, 87.31, 146.83, 98.00, 130.81, 98.00]
    arp_indices = [0, 2, 1, 3, 2, 1, 3, 2]

    num_bars = int(math.ceil(total_sec / bar_dur))
    for bar in range(num_bars):
        ci = bar % len(chords)
        bar_start = bar * bar_dur
        bar_end = min(total_sec, (bar + 1) * bar_dur)
        mask = (t >= bar_start) & (t < bar_end)
        lt = t[mask] - bar_start

        pad_env = np.minimum(1.0, lt / 0.45) * np.exp(-lt * 0.22)
        pad = sum(np.sin(2 * np.pi * f * lt) for f in chords[ci]) / len(chords[ci])
        bgm[mask] += pad * pad_env * 0.24

        bf = bass_notes[ci]
        bass_env = np.minimum(1.0, lt / 0.12) * np.exp(-lt * 0.55)
        bgm[mask] += (0.85 * np.sin(2 * np.pi * bf * lt) + 0.15 * np.sin(2 * np.pi * bf * 2 * lt)) * bass_env * 0.26

        eighth = beat_dur / 2.0
        for step, idx in enumerate(arp_indices):
            ns = bar_start + step * eighth
            if ns >= total_sec:
                break
            ne = min(total_sec, ns + beat_dur * 1.45)
            nm = (t >= ns) & (t < ne)
            nlt = t[nm] - ns
            freq = chords[ci][idx]
            env = np.minimum(1.0, nlt / 0.015) * np.exp(-nlt * 2.4)
            note = (
                0.70 * np.sin(2 * np.pi * freq * nlt)
                + 0.22 * np.sin(2 * np.pi * freq * 2.0 * nlt) * np.exp(-nlt * 3.0)
                + 0.08 * np.sin(2 * np.pi * freq * 3.0 * nlt) * np.exp(-nlt * 5.0)
            )
            vel = 0.16 if step % 2 == 0 else 0.11
            bgm[nm] += note * env * vel

    peak = np.max(np.abs(bgm)) + 1e-9
    bgm = (bgm / peak) * 0.65

    fade_in = min(int(SR * 1.5), n // 4)
    fade_out = min(int(SR * 2.5), n // 4)
    if fade_in > 0:
        bgm[:fade_in] *= np.linspace(0.0, 1.0, fade_in)
    if fade_out > 0:
        bgm[-fade_out:] *= np.linspace(1.0, 0.0, fade_out)

    save_wav(out_wav, bgm, SR)


def generate_chapter_chime(out_wav: str, dur: float = 1.6):
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    chord = [261.63, 392.00, 523.25, 659.25]
    env = np.minimum(1.0, t / 0.04) * np.exp(-t * 2.3)
    sig = sum(np.sin(2 * np.pi * f * t) for f in chord) / len(chord) * env * 0.28
    save_wav(out_wav, sig, SR)


def draw_centered_text(draw: ImageDraw.ImageDraw, text: str, y: int, font: ImageFont.FreeTypeFont,
                       fill, stroke_w: int = 0, stroke_fill=(0, 0, 0), canvas_w: int = W):
    bbox = draw.textbbox((0, 0), text, font=font, stroke_width=stroke_w)
    tw = bbox[2] - bbox[0]
    draw.text(((canvas_w - tw) // 2, y), text, font=font, fill=fill,
              stroke_width=stroke_w, stroke_fill=stroke_fill)


def render_chapter_card_image(chapter_label: str, chapter_title: str, bg_img_path: str, out_path: str):
    if bg_img_path and os.path.exists(bg_img_path):
        bg = Image.open(bg_img_path).convert("RGB")
        iw, ih = bg.size
        ratio = max(W / iw, H / ih)
        bg = bg.resize((int(iw * ratio), int(ih * ratio)), Image.Resampling.LANCZOS)
        left, top = (bg.width - W) // 2, (bg.height - H) // 2
        bg = bg.crop((left, top, left + W, top + H))
        bg = bg.filter(ImageFilter.GaussianBlur(radius=18))
    else:
        bg = Image.new("RGB", (W, H), (16, 18, 26))

    canvas = bg.convert("RGBA")
    overlay = Image.new("RGBA", (W, H), (10, 12, 18, 195))
    canvas = Image.alpha_composite(canvas, overlay)
    draw = ImageDraw.Draw(canvas)

    f_label = load_font(44, bold=True)
    title_size = 76 if len(chapter_title) <= 18 else (64 if len(chapter_title) <= 24 else 54)
    f_title = load_font(title_size, bold=True)

    if chapter_label:
        draw_centered_text(draw, chapter_label, 385, f_label, fill=(255, 214, 112, 255))
        draw.line([(W // 2 - 90, 458), (W // 2 + 90, 458)], fill=(255, 214, 112, 180), width=3)
        title_y = 492
    else:
        title_y = 460

    draw_centered_text(draw, chapter_title, title_y, f_title, fill=(255, 255, 255, 255),
                       stroke_w=3, stroke_fill=(0, 0, 0, 200))

    canvas.convert("RGB").save(out_path, quality=95)


def render_thumbnail(cfg: dict, out_path: str):
    thumb_cfg = cfg.get("thumbnail", {})
    img_path = thumb_cfg.get("image")
    if not img_path:
        img_path = cfg["chapters"][0]["scenes"][0]["image"]

    bg = Image.open(img_path).convert("RGB")
    iw, ih = bg.size
    ratio = max(W / iw, H / ih)
    bg = bg.resize((int(iw * ratio), int(ih * ratio)), Image.Resampling.LANCZOS)
    left, top = (bg.width - W) // 2, (bg.height - H) // 2
    bg = bg.crop((left, top, left + W, top + H)).convert("RGBA")

    xs = np.linspace(0.0, 1.0, W)[None, :]
    ys = np.linspace(0.0, 1.0, H)[:, None]
    ax = np.clip((0.68 - xs) / 0.68, 0.0, 1.0) ** 1.4 * 215.0
    ay = np.clip((ys - 0.48) / 0.52, 0.0, 1.0) ** 1.4 * 195.0
    alpha_arr = np.clip(np.maximum(ax, ay), 0, 235).astype(np.uint8)
    grad_rgba = np.zeros((H, W, 4), dtype=np.uint8)
    grad_rgba[:, :, 0] = 8
    grad_rgba[:, :, 1] = 10
    grad_rgba[:, :, 2] = 16
    grad_rgba[:, :, 3] = alpha_arr
    grad = Image.fromarray(grad_rgba, mode="RGBA")

    canvas = Image.alpha_composite(bg, grad)
    draw = ImageDraw.Draw(canvas)

    badge = thumb_cfg.get("badge", "")
    headline_top = thumb_cfg.get("headline_top", cfg.get("title", "")[:16])
    headline_bottom = thumb_cfg.get("headline_bottom", "")
    sub_text = thumb_cfg.get("sub_text", "")

    pad_x = 84
    cur_y = 140

    if badge:
        f_badge = load_font(44, bold=True)
        bb = draw.textbbox((0, 0), badge, font=f_badge)
        bw, bh = bb[2] - bb[0], bb[3] - bb[1]
        draw.rounded_rectangle(
            [pad_x, cur_y, pad_x + bw + 56, cur_y + bh + 34],
            radius=16, fill=(230, 57, 70, 245),
        )
        draw.text((pad_x + 28, cur_y + 12), badge, font=f_badge, fill=(255, 255, 255, 255))
        cur_y += bh + 72

    if headline_top:
        s1 = 112 if len(headline_top) <= 11 else (96 if len(headline_top) <= 15 else 80)
        f_h1 = load_font(s1, bold=True)
        draw.text(
            (pad_x, cur_y), headline_top, font=f_h1,
            fill=(255, 232, 85, 255), stroke_width=8, stroke_fill=(10, 12, 18, 255),
        )
        bb1 = draw.textbbox((0, 0), headline_top, font=f_h1, stroke_width=8)
        cur_y += (bb1[3] - bb1[1]) + 28

    if headline_bottom:
        s2 = 104 if len(headline_bottom) <= 12 else (88 if len(headline_bottom) <= 16 else 74)
        f_h2 = load_font(s2, bold=True)
        draw.text(
            (pad_x, cur_y), headline_bottom, font=f_h2,
            fill=(255, 255, 255, 255), stroke_width=8, stroke_fill=(10, 12, 18, 255),
        )
        bb2 = draw.textbbox((0, 0), headline_bottom, font=f_h2, stroke_width=8)
        cur_y += (bb2[3] - bb2[1]) + 42

    if sub_text:
        f_sub = load_font(48, bold=True)
        bb3 = draw.textbbox((0, 0), sub_text, font=f_sub)
        sw, sh = bb3[2] - bb3[0], bb3[3] - bb3[1]
        draw.rounded_rectangle(
            [pad_x, cur_y, pad_x + sw + 48, cur_y + sh + 30],
            radius=14, fill=(14, 18, 28, 220), outline=(255, 215, 80, 200), width=3,
        )
        draw.text((pad_x + 24, cur_y + 10), sub_text, font=f_sub, fill=(242, 244, 248, 255))

    canvas.convert("RGB").save(out_path, quality=95)
    print(f"Saved thumbnail: {out_path}")


def load_cover_cv2(img_path: str, tw: int = 2304, th: int = 1296) -> np.ndarray:
    """Load an image (Unicode-safe on Windows) and center-crop/resize to cover (tw, th)."""
    data = np.fromfile(img_path, dtype=np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is None:
        raise FileNotFoundError(f"Failed to load image: {img_path}")
    ih, iw = img.shape[:2]
    ratio = max(tw / iw, th / ih)
    nw, nh = int(round(iw * ratio)), int(round(ih * ratio))
    interp = cv2.INTER_AREA if ratio < 1.0 else cv2.INTER_LANCZOS4
    resized = cv2.resize(img, (nw, nh), interpolation=interp)
    left = (nw - tw) // 2
    top = (nh - th) // 2
    return resized[top : top + th, left : left + tw]


def render_calc_overlay_layers(calc_cfg: dict):
    """Pre-render base panel + individual row RGBA layers for smooth progressive reveal on 1920x1080.
    Stays strictly above y=850 so bottom subtitles never overlap.
    """
    title = calc_cfg.get("title", "손익 계산서")
    subtitle = calc_cfg.get("subtitle", "")
    position = calc_cfg.get("position", "right")
    rows = calc_cfg.get("rows", [])
    if not rows:
        return None, [], (0, 0)

    pw = 820 if position in ("right", "left") else 1040
    header_h = 124 if subtitle else 94
    row_h = 72 if len(rows) >= 6 else 84
    total_extra = 28 if any(r.get("type") == "total" for r in rows) else 0
    note_extra = 32 if any(r.get("note") for r in rows) else 0
    ph = min(785, header_h + len(rows) * row_h + total_extra + note_extra + 42)

    if position == "left":
        px = 64
    elif position == "center":
        px = (W - pw) // 2
    else:  # right
        px = W - pw - 64
    py = max(56, (855 - ph) // 2)

    # Base card background + header
    base = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    draw = ImageDraw.Draw(base)
    draw.rounded_rectangle(
        [0, 0, pw - 1, ph - 1],
        radius=26, fill=(14, 18, 28, 224), outline=(245, 202, 92, 220), width=3,
    )
    # Top accent bar
    draw.rounded_rectangle([28, 24, 38, 86], radius=4, fill=(245, 202, 92, 255))

    f_title = load_font(40 if len(title) <= 18 else 34, bold=True)
    draw.text((54, 22), title, font=f_title, fill=(255, 255, 255, 255))
    if subtitle:
        f_sub = load_font(24, bold=False)
        draw.text((54, 72), subtitle, font=f_sub, fill=(186, 198, 218, 240))
    draw.line([(28, header_h - 8), (pw - 28, header_h - 8)], fill=(255, 255, 255, 45), width=2)

    # Pre-render each row as its own RGBA overlay image of size (pw, ph)
    row_layers = []
    f_label = load_font(30, bold=False)
    f_label_bold = load_font(34, bold=True)
    f_val = load_font(34, bold=True)
    f_val_total = load_font(42, bold=True)
    f_note = load_font(22, bold=False)

    cur_y = header_h + 10
    for idx, r in enumerate(rows):
        layer = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        rtype = r.get("type", "normal")
        label = str(r.get("label", ""))
        val = str(r.get("value", ""))
        note = str(r.get("note", ""))

        if rtype == "total":
            ld.line([(28, cur_y - 4), (pw - 28, cur_y - 4)], fill=(245, 202, 92, 200), width=3)
            cur_y += 14
            box_h = 84 + (28 if note else 0)
            ld.rounded_rectangle(
                [24, cur_y, pw - 24, cur_y + box_h],
                radius=16, fill=(245, 202, 92, 38), outline=(245, 202, 92, 160), width=2,
            )
            ld.text((44, cur_y + 18), label, font=f_label_bold, fill=(255, 232, 130, 255))
            bb = ld.textbbox((0, 0), val, font=f_val_total)
            vw = bb[2] - bb[0]
            ld.text((pw - 44 - vw, cur_y + 12), val, font=f_val_total, fill=(255, 222, 89, 255))
            if note:
                ld.text((44, cur_y + 68), f"※ {note}", font=f_note, fill=(210, 220, 235, 220))
            cur_y += box_h + 10
        else:
            if idx % 2 == 1:
                ld.rounded_rectangle([24, cur_y, pw - 24, cur_y + row_h - 10], radius=12, fill=(255, 255, 255, 14))
            val_color = (255, 126, 126, 255) if rtype == "minus" else (
                (122, 235, 178, 255) if rtype == "plus" else (240, 246, 255, 255)
            )
            ld.text((44, cur_y + 18), label, font=f_label, fill=(228, 234, 244, 255))
            bb = ld.textbbox((0, 0), val, font=f_val)
            vw = bb[2] - bb[0]
            ld.text((pw - 44 - vw, cur_y + 15), val, font=f_val, fill=val_color)
            cur_y += row_h

        row_layers.append(np.array(layer))

    return np.array(base), row_layers, (px, py)


def alpha_blend_roi(frame_bgr: np.ndarray, overlay_rgba: np.ndarray, x: int, y: int, opacity: float = 1.0):
    """Fast in-place alpha blend of an RGBA PIL array onto a BGR OpenCV frame."""
    if opacity <= 0.005:
        return
    oh, ow = overlay_rgba.shape[:2]
    roi = frame_bgr[y : y + oh, x : x + ow]
    alpha = (overlay_rgba[:, :, 3:4].astype(np.float32) / 255.0) * float(opacity)
    ov_bgr = overlay_rgba[:, :, 2::-1].astype(np.float32)
    blended = roi.astype(np.float32) * (1.0 - alpha) + ov_bgr * alpha
    frame_bgr[y : y + oh, x : x + ow] = np.clip(blended, 0, 255).astype(np.uint8)


def render_image_clip(img_path: str, out_mp4: str, duration: float, motion: str,
                      fade_in: float = 0.0, fade_out: float = 0.0, calc_overlay: dict = None):
    """Render a cinema-smooth sub-pixel Ken Burns clip using OpenCV warpAffine piped to FFmpeg.
    Optionally composites a progressively revealed calculation/infographic overlay card.
    """
    frames = max(1, int(round(duration * FPS)))

    if motion == "static" and not calc_overlay:
        vf = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS},format=yuv420p"
        if fade_in > 0:
            vf += f",fade=t=in:st=0:d={fade_in:.3f}"
        if fade_out > 0 and duration > fade_out:
            vf += f",fade=t=out:st={max(0.0, duration - fade_out):.3f}:d={fade_out:.3f}"
        subprocess.run(
            [
                "ffmpeg", "-y", "-loop", "1", "-i", img_path,
                "-t", f"{duration:.3f}",
                "-vf", vf,
                *VIDEO_ENC_ARGS,
                "-r", str(FPS), "-pix_fmt", "yuv420p", "-an",
                out_mp4,
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        return

    src = load_cover_cv2(img_path, tw=2304, th=1296)
    sh, sw = src.shape[:2]
    base_scale = W / sw

    calc_base, calc_rows, (calc_x, calc_y) = (None, [], (0, 0))
    if calc_overlay:
        calc_base, calc_rows, (calc_x, calc_y) = render_calc_overlay_layers(calc_overlay)

    vf_parts = ["format=yuv420p"]
    if fade_in > 0:
        vf_parts.append(f"fade=t=in:st=0:d={fade_in:.3f}")
    if fade_out > 0 and duration > fade_out:
        vf_parts.append(f"fade=t=out:st={max(0.0, duration - fade_out):.3f}:d={fade_out:.3f}")

    cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-pix_fmt", "bgr24",
        "-s", f"{W}x{H}", "-r", str(FPS),
        "-i", "pipe:0",
        "-vf", ",".join(vf_parts),
        *VIDEO_ENC_ARGS,
        "-pix_fmt", "yuv420p", "-an",
        out_mp4,
    ]

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    max_zoom = 1.055
    pan_zoom = 1.055

    try:
        for i in range(frames):
            t_now = i / FPS
            u = i / max(1, frames - 1)
            p = 0.40 * (0.5 - 0.5 * math.cos(math.pi * u)) + 0.60 * u

            if motion == "static":
                z = 1.0
                cx, cy = sw * 0.5, sh * 0.5
            elif motion == "zoom_out":
                z = max_zoom - (max_zoom - 1.0) * p
                cx, cy = sw * 0.5, sh * 0.5
            elif motion == "pan_right":
                z = pan_zoom
                half_vis_w = (sw / z) * 0.5
                cx = half_vis_w + (sw - 2.0 * half_vis_w) * p
                cy = sh * 0.5
            elif motion == "pan_left":
                z = pan_zoom
                half_vis_w = (sw / z) * 0.5
                cx = (sw - half_vis_w) - (sw - 2.0 * half_vis_w) * p
                cy = sh * 0.5
            else:  # zoom_in
                z = 1.0 + (max_zoom - 1.0) * p
                cx, cy = sw * 0.5, sh * 0.5

            s = base_scale * z
            tx = (W * 0.5) - s * cx
            ty = (H * 0.5) - s * cy
            M = np.array([[s, 0.0, tx], [0.0, s, ty]], dtype=np.float32)
            frame = cv2.warpAffine(src, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

            if calc_base is not None:
                # Base card fades in smoothly over first 0.5s
                base_op = min(1.0, max(0.0, (t_now - 0.15) / 0.45))
                alpha_blend_roi(frame, calc_base, calc_x, calc_y, base_op)
                # Progressively reveal each calculation row across the first 75% of the scene
                n_rows = len(calc_rows)
                span = max(1.0, duration * 0.72)
                for r_idx, r_layer in enumerate(calc_rows):
                    r_start = 0.45 + (span * r_idx / max(1, n_rows))
                    r_op = min(1.0, max(0.0, (t_now - r_start) / 0.40))
                    if r_op > 0.005:
                        alpha_blend_roi(frame, r_layer, calc_x, calc_y, r_op)

            proc.stdin.write(frame.tobytes())
    finally:
        if proc.stdin:
            proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise subprocess.CalledProcessError(ret, cmd)


def xfade_chapter_clips(clip_entries: list, out_mp4: str, xfade_dur: float):
    if len(clip_entries) == 1:
        subprocess.run(
            ["ffmpeg", "-y", "-i", clip_entries[0][0], "-c", "copy", out_mp4],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        return

    cmd = ["ffmpeg", "-y"]
    for path, _ in clip_entries:
        cmd.extend(["-i", path])

    filter_parts = []
    cum_offset = 0.0
    prev_label = "[0:v]"
    for i in range(1, len(clip_entries)):
        cum_offset += clip_entries[i - 1][1]
        out_label = f"[v{i}]" if i < len(clip_entries) - 1 else "[vout]"
        filter_parts.append(
            f"{prev_label}[{i}:v]xfade=transition=fade:duration={xfade_dur:.3f}:offset={cum_offset:.3f}{out_label}"
        )
        prev_label = out_label

    cmd.extend([
        "-filter_complex", ";".join(filter_parts),
        "-map", "[vout]",
        *VIDEO_ENC_ARGS,
        "-r", str(FPS), "-pix_fmt", "yuv420p", "-an",
        out_mp4,
    ])
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def write_ass_and_srt(subtitles: list, ass_path: str, srt_path: str, watermark: str = ""):
    ass_header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Narrator,{ASS_FONT_NAME},54,&H00FFFFFF,&H000000FF,&H00121212,&H96000000,-1,0,0,0,100,100,0,0,1,3.5,1.8,2,110,110,56,1
Style: Dialogue,{ASS_FONT_NAME},54,&H00C8F4FF,&H000000FF,&H00121212,&H96000000,-1,0,0,0,100,100,0,0,1,3.5,1.8,2,110,110,56,1
Style: Watermark,{ASS_FONT_NAME},30,&H66FFFFFF,&H000000FF,&H66000000,&H00000000,-1,0,0,0,100,100,0,0,1,1.5,0,9,40,48,36,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ass_lines = [ass_header]
    srt_lines = []

    if watermark and subtitles:
        total_end = subtitles[-1]["end"] + 1.0
        ass_lines.append(
            f"Dialogue: 1,0:00:00.00,{fmt_ass_time(total_end)},Watermark,,0,0,0,,{escape_ass_text(watermark)}\n"
        )

    for idx, sub in enumerate(subtitles, start=1):
        wrapped = wrap_subtitle_korean(sub["text"], max_chars=34)
        style = "Dialogue" if sub.get("is_dialogue") else "Narrator"
        ass_lines.append(
            f"Dialogue: 0,{fmt_ass_time(sub['start'])},{fmt_ass_time(sub['end'])},{style},,0,0,0,,{escape_ass_text(wrapped)}\n"
        )
        srt_lines.append(f"{idx}\n{fmt_srt_time(sub['start'])} --> {fmt_srt_time(sub['end'])}\n{wrapped}\n\n")

    with open(ass_path, "w", encoding="utf-8-sig") as f:
        f.writelines(ass_lines)
    with open(srt_path, "w", encoding="utf-8-sig") as f:
        f.writelines(srt_lines)


def build_preview_strip(video_path: str, timestamps: list, out_path: str):
    if not timestamps:
        return
    chosen = timestamps[:6]
    tw, th = 640, 360
    cols = min(3, len(chosen))
    rows = math.ceil(len(chosen) / cols)
    grid = Image.new("RGB", (cols * tw, rows * th), (16, 18, 24))

    tmp_dir = os.path.dirname(out_path)
    for idx, ts in enumerate(chosen):
        frame_p = os.path.join(tmp_dir, f"_preview_frame_{idx}.jpg")
        subprocess.run(
            [
                "ffmpeg", "-y", "-ss", f"{max(0.1, ts):.2f}", "-i", video_path,
                "-frames:v", "1", "-q:v", "2", frame_p,
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        if os.path.exists(frame_p):
            im = Image.open(frame_p).convert("RGB").resize((tw, th), Image.Resampling.LANCZOS)
            r, c = divmod(idx, cols)
            grid.paste(im, (c * tw, r * th))
            os.remove(frame_p)

    grid.save(out_path, quality=90)
    print(f"Saved preview strip: {out_path}")


def write_youtube_metadata(cfg: dict, chapter_times: list, out_path: str):
    desc_lines = []
    intro = cfg.get("description_intro", "").strip()
    if intro:
        desc_lines.append(intro)
        desc_lines.append("")

    desc_lines.append("📌 타임라인")
    for ts, label, title in chapter_times:
        head = f"{label} {title}".strip() if label else title
        desc_lines.append(f"{fmt_yt_time(ts)} {head}")
    desc_lines.append("")

    sources = cfg.get("sources", [])
    if sources:
        desc_lines.append("📚 참고 자료")
        for src in sources:
            desc_lines.append(f"- {src}")
        desc_lines.append("")

    disclaimer = cfg.get(
        "disclaimer",
        "※ 본 영상은 공개 통계·법령·사례를 바탕으로 가상의 인물을 설정해 재구성한 스토리텔링 다큐멘터리입니다. 특정 실존 브랜드·매장과는 무관하며, 실제 수익은 상권·임대 조건·운영 방식에 따라 크게 달라질 수 있습니다.",
    )
    desc_lines.append(disclaimer)
    desc_text = "\n".join(desc_lines).strip() + "\n"

    # Full metadata file (with title header)
    full_lines = [f"제목: {cfg.get('title', '')}", "", desc_text]
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(full_lines))
    print(f"Saved YouTube metadata: {out_path}")

    # Pure description file (ready for YoutubeUpload --description-file)
    desc_path = out_path.replace("_youtube_meta.txt", "_youtube_description.txt")
    if desc_path != out_path:
        with open(desc_path, "w", encoding="utf-8") as f:
            f.write(desc_text)
        print(f"Saved YouTube description: {desc_path}")


def main():
    parser = argparse.ArgumentParser(description="16:9 Documentary Storytelling Video Generator (/직업)")
    parser.add_argument("--config", required=True, help="Path to JSON config file")
    parser.add_argument("--thumbnail-only", action="store_true", help="Only generate the 16:9 thumbnail")
    parser.add_argument("--min-duration", type=float, default=None, help="Minimum required video duration in seconds (default: config min_duration_sec or 601.0)")
    parser.add_argument("--force-tts", action="store_true", help="Regenerate all TTS files even if cached")
    parser.add_argument("--tts-only", action="store_true", help="Only synthesize TTS and verify planned total duration")
    args = parser.parse_args()

    with open(args.config, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    min_duration_sec = (
        float(args.min_duration)
        if args.min_duration is not None
        else float(cfg.get("min_duration_sec", DEFAULT_MIN_DURATION_SEC))
    )

    output_video = cfg["output_video"]
    base_no_ext = os.path.splitext(output_video)[0]
    output_thumb = cfg.get("output_thumbnail", f"{base_no_ext}_thumbnail.jpg")
    output_srt = cfg.get("output_srt", f"{base_no_ext}.srt")
    output_meta = cfg.get("output_meta", f"{base_no_ext}_youtube_meta.txt")

    work_dir = cfg["work_dir"]
    audio_dir = os.path.join(work_dir, "audio")
    clips_dir = os.path.join(work_dir, "clips")
    os.makedirs(audio_dir, exist_ok=True)
    os.makedirs(clips_dir, exist_ok=True)
    os.makedirs(os.path.dirname(os.path.abspath(output_video)), exist_ok=True)

    render_thumbnail(cfg, output_thumb)
    if args.thumbnail_only:
        return

    # 1. Generate all TTS audio clips (with per-line hash caching)
    tts_results = synthesize_all_tts(cfg, audio_dir, force_tts=args.force_tts)

    # 2. Compute exact timeline
    xfade_dur = float(cfg.get("xfade_duration", 0.6))
    motion_cycle = ["zoom_in", "pan_right", "zoom_out", "pan_left"]
    motion_idx = 0

    cur_time = 0.0
    subtitles = []
    audio_events = []
    chapter_times = []
    preview_timestamps = []
    chapter_plans = []

    chime_wav = os.path.join(audio_dir, "_chapter_chime.wav")
    generate_chapter_chime(chime_wav, dur=1.6)

    for ch_idx, ch in enumerate(cfg["chapters"]):
        ch_label = ch.get("chapter_label", "")
        ch_title = ch.get("chapter_title", f"Chapter {ch_idx + 1}")
        chapter_times.append((cur_time, ch_label, ch_title))

        ch_clips = []
        if ch.get("show_card", False):
            card_dur = float(ch.get("card_duration", 2.6))
            first_bg = ch["scenes"][0]["image"] if ch.get("scenes") else ""
            card_img = os.path.join(clips_dir, f"ch{ch_idx:02d}_card.jpg")
            render_chapter_card_image(ch_label, ch_title, first_bg, card_img)
            ch_clips.append({
                "type": "card",
                "id": f"ch{ch_idx:02d}_card",
                "image": card_img,
                "audio_dur": card_dur,
                "motion": "static",
            })
            audio_events.append((cur_time + 0.15, chime_wav, 0.75))
            preview_timestamps.append(cur_time + card_dur * 0.5)
            cur_time += card_dur

        for sc_idx, sc in enumerate(ch["scenes"]):
            sc_id = sc.get("id", f"c{ch_idx}_s{sc_idx}")
            sc_start = cur_time
            lead_in = float(sc.get("lead_in", 0.35))
            cur_time += lead_in

            for ln_idx, ln in enumerate(sc["lines"]):
                key = f"{ch_idx:02d}_{sc_id}_{ln_idx:02d}"
                wav_path = tts_results[key]["wav"]
                dur = tts_results[key]["duration"]
                pause = float(ln.get("pause", 0.45))

                audio_events.append((cur_time, wav_path, 1.0))
                # Subtitle and spoken script are strictly 100% identical by default
                spoken_text = ln.get("text", ln.get("tts", "")).strip()
                sub_text = spoken_text if cfg.get("exact_subtitle_sync", True) else ln.get("subtitle", spoken_text).strip()
                speaker = ln.get("speaker", "narrator")
                is_dialogue = (speaker != "narrator") or sub_text.startswith("“") or sub_text.startswith('"')
                subtitles.append({
                    "start": cur_time,
                    "end": cur_time + dur + min(0.18, pause * 0.5),
                    "text": sub_text,
                    "is_dialogue": is_dialogue,
                })
                cur_time += dur + pause

            sc_dur = cur_time - sc_start
            if len(preview_timestamps) < 6:
                preview_timestamps.append(sc_start + sc_dur * 0.45)

            motion = sc.get("motion", motion_cycle[motion_idx % len(motion_cycle)])
            motion_idx += 1

            ch_clips.append({
                "type": "scene",
                "id": f"ch{ch_idx:02d}_{sc_id}",
                "image": sc["image"],
                "audio_dur": sc_dur,
                "motion": motion,
                "calc_overlay": sc.get("calc_overlay"),
            })

        chapter_plans.append({"ch_idx": ch_idx, "clips": ch_clips})

    tail_pad = float(cfg.get("ending_pad", 1.2))
    if chapter_plans and chapter_plans[-1]["clips"]:
        chapter_plans[-1]["clips"][-1]["audio_dur"] += tail_pad
        cur_time += tail_pad

    total_duration = cur_time
    print(f"Total planned duration: {total_duration:.2f}s ({fmt_yt_time(total_duration)})")
    if min_duration_sec > 0 and total_duration < min_duration_sec:
        shortfall = min_duration_sec - total_duration
        print(
            f"ERROR: Planned duration {total_duration:.2f}s ({fmt_yt_time(total_duration)}) is below "
            f"required minimum {min_duration_sec:.2f}s ({fmt_yt_time(min_duration_sec)}). "
            f"Add at least +{shortfall:.1f}s of narration/scenes.",
            file=sys.stderr,
        )
        sys.exit(2)
    if args.tts_only:
        print("TTS-only duration check passed!")
        return

    # 3. Mix master audio
    total_samples = int(math.ceil(total_duration * SR))
    master = np.zeros(total_samples, dtype=np.float64)

    bgm_path = cfg.get("bgm_path")
    if not bgm_path:
        bgm_path = os.path.join(audio_dir, "bgm_calm_piano.wav")
        generate_calm_piano_bgm(bgm_path, total_duration + 1.0)
    else:
        bgm_conv = os.path.join(audio_dir, "bgm_custom_conv.wav")
        subprocess.run(
            ["ffmpeg", "-y", "-stream_loop", "-1", "-i", bgm_path, "-t", f"{total_duration + 0.5:.3f}",
             "-ar", str(SR), "-ac", "1", bgm_conv],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        bgm_path = bgm_conv

    bgm_vol = float(cfg.get("bgm_volume", 0.13))
    bgm_arr = load_wav_mono(bgm_path)
    n_bgm = min(total_samples, len(bgm_arr))
    master[:n_bgm] += bgm_arr[:n_bgm] * bgm_vol

    for start_t, wav_p, gain in audio_events:
        arr = load_wav_mono(wav_p) * gain
        s_idx = int(round(start_t * SR))
        e_idx = min(total_samples, s_idx + len(arr))
        if e_idx > s_idx:
            master[s_idx:e_idx] += arr[: e_idx - s_idx]

    peak = np.max(np.abs(master))
    if peak > 0.94:
        master = master / peak * 0.94

    master_wav = os.path.join(audio_dir, "master_audio.wav")
    save_wav(master_wav, master, SR)

    # 4. Render each chapter with sub-pixel smooth motion + exact xfade
    chapter_mp4s = []
    for plan in chapter_plans:
        ch_idx = plan["ch_idx"]
        clips = plan["clips"]
        rendered_entries = []

        for idx, clip in enumerate(clips):
            is_first_of_chapter = (idx == 0)
            is_last_of_chapter = (idx == len(clips) - 1)
            eff_xfade = xfade_dur if len(clips) > 1 else 0.0
            clip_vid_dur = clip["audio_dur"] + (eff_xfade if not is_last_of_chapter else 0.0)

            fade_in = 0.5 if is_first_of_chapter else 0.0
            fade_out = 0.6 if is_last_of_chapter else 0.0

            clip_mp4 = os.path.join(clips_dir, f"{clip['id']}.mp4")
            render_image_clip(
                clip["image"], clip_mp4, clip_vid_dur, clip["motion"],
                fade_in=fade_in, fade_out=fade_out,
                calc_overlay=clip.get("calc_overlay"),
            )
            rendered_entries.append((clip_mp4, clip["audio_dur"]))

        ch_out = os.path.join(clips_dir, f"chapter_{ch_idx:02d}.mp4")
        xfade_chapter_clips(rendered_entries, ch_out, xfade_dur)
        chapter_mp4s.append(ch_out)
        print(f"Rendered chapter {ch_idx:02d}: {get_duration(ch_out):.2f}s")

    # 5. Concat chapters
    concat_list = os.path.join(clips_dir, "concat_chapters.txt")
    with open(concat_list, "w", encoding="utf-8") as f:
        for p in chapter_mp4s:
            safe_p = p.replace("\\", "/")
            f.write(f"file '{safe_p}'\n")

    concat_video = os.path.join(clips_dir, "video_concat.mp4")
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_list, "-c", "copy", concat_video],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    # 6. Subtitles + final mux
    ass_path = os.path.join(work_dir, "subtitles.ass")
    write_ass_and_srt(subtitles, ass_path, output_srt, watermark=cfg.get("channel_watermark", ""))

    # Final output always uses standard libx264 High@L4.1 yuv420p BT.709 for 100% Windows/YouTube/mobile playback compatibility
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-i", concat_video,
            "-i", master_wav,
            "-vf", "ass=subtitles.ass",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
            "-profile:v", "high", "-level", "4.1",
            "-pix_fmt", "yuv420p",
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart",
            "-shortest",
            os.path.abspath(output_video),
        ],
        cwd=work_dir,
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    preview_path = os.path.join(work_dir, "preview_strip.jpg")
    build_preview_strip(output_video, preview_timestamps, preview_path)
    write_youtube_metadata(cfg, chapter_times, output_meta)

    final_dur = get_duration(output_video)
    print(f"DONE! Video: {output_video} ({final_dur:.2f}s / {fmt_yt_time(final_dur)})")
    if min_duration_sec > 0 and final_dur < min_duration_sec:
        print(
            f"ERROR: Final rendered video {final_dur:.2f}s is shorter than required {min_duration_sec:.2f}s!",
            file=sys.stderr,
        )
        sys.exit(2)


if __name__ == "__main__":
    main()
