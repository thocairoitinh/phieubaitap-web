"""
NGĂN 2 — DỊCH VỤ HYBRID TTS NỘI BỘ (KOKORO v1.0 + VIENEU-TTS + FFMPEG LOUDNORM)
===============================================================================
- Engine 1 (Kokoro v1.0 ONNX + Misaki G2P): Tiếng Anh (en), Nhật (ja), Hàn (ko), Trung (zh).
- Engine 2 (VieNeu-TTS ONNX): Tiếng Việt (vi) giọng Cô giáo Miền Bắc / Miền Nam / Thầy giáo.
- Tự động tách đoạn song ngữ Việt – Ngoại (ngắt nghỉ 350ms) & hội thoại đối đáp (500ms).
- Hậu kỳ FFmpeg chuẩn hóa âm lượng (loudnorm=I=-16:TP=-1.5:LRA=11) xuất MP3 96kbps.
- Lưu đệm bất biến theo SHA-256 tại static/audio/cache/{sha256}.mp3 (<10ms khi trùng).
"""
from __future__ import annotations

import hashlib
import logging
import os
import shutil
import subprocess
import tempfile
import threading
import time
import gc
from pathlib import Path
from typing import Dict, List, Optional

try:
    import numpy as np
except ImportError:  # Lightweight web deployment without local TTS deps
    np = None  # type: ignore[assignment]

try:
    import soundfile as sf
except ImportError:
    sf = None  # type: ignore[assignment]

from ai_engine.tts_parser import parse_tts_segments
from ai_engine.tts_static import encode_wav_to_mp3, resolve_prebuilt_audio_url
from ai_engine.tts_voices import (
    DEFAULT_VOICE_BY_LANG, SUPPORTED_LANGUAGES, VOICE_INDEX, VOICE_PROFILES,
    normalize_lang_code, resolve_calibrated_speed, resolve_voice_profile,
)
from core.config import BASE_DIR, settings

logger = logging.getLogger("HybridTTS")
MODELS_DIR = Path(os.getenv("PBT_TTS_MODELS_DIR", BASE_DIR / "models" / "tts"))
KOKORO_ONNX_PATH = MODELS_DIR / "kokoro-v1.0.onnx"
KOKORO_VOICES_PATH = MODELS_DIR / "voices-v1.0.bin"
VIENEU_NANO_DIR = MODELS_DIR / "vieneu_nano"
AUDIO_CACHE_DIR = Path(os.getenv("PBT_AUDIO_CACHE_DIR", BASE_DIR / "static" / "audio" / "cache"))
TARGET_SAMPLE_RATE = 24_000
TTS_CACHE_VERSION = "apostrophe-v2"
_VIENEU_NANO_FILES = (
    "text_encoder.onnx", "duration_predictor.onnx", "vector_estimator.onnx",
    "codec_decoder.onnx", "config.json", "constants.npz",
)


class HybridTTSService:
    """Singleton quản lý đồng thời Kokoro v1.0 (EN/JA/KO/ZH) và VieNeu-TTS (VI)."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._kokoro = None
        self._ja_g2p = None
        self._ko_g2p = None
        self._zh_g2p = None
        self._vieneu = None
        if not settings.TTS_STATIC_ONLY:
            try:
                AUDIO_CACHE_DIR.mkdir(parents=True, exist_ok=True)
                MODELS_DIR.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass

    def release_models(self) -> Dict[str, object]:
        """Giải phóng engine khỏi RAM sau một lượt tạo audio cục bộ."""
        with self._lock:
            released = bool(self._kokoro is not None or self._vieneu is not None)
            self._kokoro = None
            self._ja_g2p = None
            self._ko_g2p = None
            self._zh_g2p = None
            self._vieneu = None
            gc.collect()
            return {"ok": True, "released": released, "message": "Đã giải phóng engine giọng đọc khỏi bộ nhớ sau khi tạo âm thanh."}

    def _ensure_kokoro(self):
        if self._kokoro is not None:
            return self._kokoro
        with self._lock:
            if self._kokoro is not None:
                return self._kokoro
            from kokoro_onnx import Kokoro
            if not KOKORO_ONNX_PATH.exists() or not KOKORO_VOICES_PATH.exists():
                raise FileNotFoundError(f"Thiếu model Kokoro v1.0 tại {MODELS_DIR}.")
            kokoro = Kokoro(str(KOKORO_ONNX_PATH), str(KOKORO_VOICES_PATH))
            if hasattr(kokoro.voices, "files"):
                kokoro.voices = {k: np.asarray(kokoro.voices[k], dtype=np.float32) for k in kokoro.voices.files}
            for vid, prof in VOICE_INDEX.items():
                if prof.get("engine") == "kokoro":
                    blend = prof.get("blend")
                    if isinstance(blend, dict):
                        vec = None
                        for b_name, weight in blend.items():
                            base_style = np.asarray(kokoro.get_voice_style(str(b_name)), dtype=np.float32)
                            vec = base_style * float(weight) if vec is None else (vec + base_style * float(weight))
                        if vec is not None:
                            kokoro.voices[vid] = vec.astype(np.float32)
                    elif prof.get("kokoro_voice") and str(prof["kokoro_voice"]) in kokoro.voices:
                        kokoro.voices[vid] = np.asarray(kokoro.get_voice_style(str(prof["kokoro_voice"])), dtype=np.float32)
            self._kokoro = kokoro
            return self._kokoro

    def _ensure_ja_g2p(self):
        if self._ja_g2p is None:
            with self._lock:
                if self._ja_g2p is None:
                    from misaki import ja
                    self._ja_g2p = ja.JAG2P()
        return self._ja_g2p

    def _ensure_ko_g2p(self):
        if self._ko_g2p is None:
            with self._lock:
                if self._ko_g2p is None:
                    from misaki.g2pkc.g2pk import G2p

                    def _safe_mecab(_inst):
                        try:
                            import MeCab
                            return MeCab.Tagger()
                        except Exception:
                            return None

                    G2p.get_mecab = _safe_mecab
                    self._ko_g2p = G2p()
        return self._ko_g2p

    def _ensure_zh_g2p(self):
        if self._zh_g2p is None:
            with self._lock:
                if self._zh_g2p is None:
                    from misaki import zh
                    self._zh_g2p = zh.ZHG2P()
        return self._zh_g2p

    def _ensure_vieneu(self):
        if self._vieneu is not None:
            return self._vieneu
        with self._lock:
            if self._vieneu is not None:
                return self._vieneu
            os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
            VIENEU_NANO_DIR.mkdir(parents=True, exist_ok=True)
            for fn in _VIENEU_NANO_FILES:
                if not (VIENEU_NANO_DIR / fn).exists():
                    from huggingface_hub import hf_hub_download
                    hf_hub_download("pnnbao-ump/VieNeu-TTS-v3-Nano", filename=fn, local_dir=str(VIENEU_NANO_DIR))
            from vieneu import Vieneu
            vn_tts = Vieneu(mode="v3nano", onnx_dir=str(VIENEU_NANO_DIR))
            presets = getattr(vn_tts, "_preset_voices", {})
            for alias, target in (("Ngọc Huyền", "Mai Anh"), ("Thùy Dung", "Ái Hân"), ("Hải Đăng", "Minh Quân")):
                if alias not in presets and target in presets:
                    presets[alias] = presets[target]
            self._vieneu = vn_tts
            return self._vieneu

    def _synthesize_kokoro_segment(self, text: str, lang: str, voice_id: str, speed: float) -> np.ndarray:
        kokoro = self._ensure_kokoro()
        prof = resolve_voice_profile(lang, voice_id)
        vid = str(prof["id"])
        voice_style = kokoro.voices.get(vid)
        if voice_style is None:
            voice_style = kokoro.get_voice_style(str(prof.get("kokoro_voice") or "af_heart"))

        if lang == "ja":
            phonemes = (self._ensure_ja_g2p()(text)[0] or "").strip()
            if not phonemes:
                return np.zeros(int(TARGET_SAMPLE_RATE * 0.2), dtype=np.float32)
            samples, sr = kokoro.create(phonemes, voice=voice_style, speed=speed, is_phonemes=True)
        elif lang == "ko":
            g2p_ko = self._ensure_ko_g2p()
            liaison_hangul = g2p_ko(text, to_syl=True, use_dict=getattr(g2p_ko, "mecab", None) is not None)
            phonemes = kokoro.tokenizer.phonemize(liaison_hangul or text, lang="ko").strip()
            if not phonemes:
                return np.zeros(int(TARGET_SAMPLE_RATE * 0.2), dtype=np.float32)
            samples, sr = kokoro.create(phonemes, voice=voice_style, speed=speed, is_phonemes=True)
        elif lang == "zh":
            phonemes = (self._ensure_zh_g2p()(text)[0] or "").strip()
            if not phonemes:
                return np.zeros(int(TARGET_SAMPLE_RATE * 0.2), dtype=np.float32)
            samples, sr = kokoro.create(phonemes, voice=voice_style, speed=speed, is_phonemes=True)
        else:
            samples, sr = kokoro.create(text, voice=voice_style, speed=speed, lang=str(prof.get("kokoro_lang") or "en-us"))

        wav = np.asarray(samples, dtype=np.float32).reshape(-1)
        if int(sr) != TARGET_SAMPLE_RATE and wav.size > 0:
            import soxr
            wav = np.asarray(soxr.resample(wav, int(sr), TARGET_SAMPLE_RATE), dtype=np.float32)
        return wav

    def _synthesize_vieneu_segment(self, text: str, voice_id: str, speed: float) -> np.ndarray:
        vn_tts = self._ensure_vieneu()
        prof = resolve_voice_profile("vi", voice_id)
        candidates: List[str] = list(prof.get("vieneu_candidates") or ["Mai Anh", "Minh Quân"])
        presets = getattr(vn_tts, "_preset_voices", {})
        chosen_voice = next((c for c in candidates if c in presets), None)
        wav = vn_tts.infer(text=text, voice=chosen_voice, speed=float(speed), apply_watermark=False)
        arr = np.asarray(wav, dtype=np.float32).reshape(-1)
        sr = int(getattr(vn_tts, "sample_rate", TARGET_SAMPLE_RATE))
        if sr != TARGET_SAMPLE_RATE and arr.size > 0:
            import soxr
            arr = np.asarray(soxr.resample(arr, sr, TARGET_SAMPLE_RATE), dtype=np.float32)
        return arr

    @staticmethod
    def _encode_wav_to_mp3(wav: np.ndarray, out_mp3_path: Path) -> float:
        return encode_wav_to_mp3(wav, out_mp3_path, TARGET_SAMPLE_RATE)

    @staticmethod
    def build_cache_key(text: str, language: str, voice_id: str, speed: float, grade: int) -> str:
        norm_text = " ".join(str(text or "").strip().split())
        return hashlib.sha256(
            f"{TTS_CACHE_VERSION}|{norm_text}|{language}|{voice_id}|{speed:.2f}|{grade}".encode("utf-8")
        ).hexdigest()

    def synthesize(
        self, text: str, language: str = "en", voice_id: Optional[str] = None,
        grade: Optional[int] = None, speed: Optional[float] = None,
    ) -> Dict[str, object]:
        t0 = time.perf_counter()
        norm_lang = normalize_lang_code(language)
        eff_grade = int(grade) if (grade is not None and str(grade).isdigit()) else 3
        cal_speed = resolve_calibrated_speed(eff_grade, speed)
        resolved_vid = str(resolve_voice_profile(norm_lang, voice_id)["id"])
        clean_input = str(text or "").strip()
        if not clean_input:
            raise ValueError("Nội dung văn bản cần đọc không được để trống.")

        cache_hash = self.build_cache_key(clean_input, norm_lang, resolved_vid, cal_speed, eff_grade)
        out_path = AUDIO_CACHE_DIR / f"{cache_hash}.mp3"
        prebuilt_url = resolve_prebuilt_audio_url(cache_hash, out_path)
        if prebuilt_url:
            dur = max(0.5, round(out_path.stat().st_size / 12000, 2)) if out_path.exists() else 2.0
            return {
                "audio_url": prebuilt_url, "cached": True, "duration": dur,
                "language": norm_lang, "voice_id": resolved_vid, "speed": cal_speed,
                "elapsed_ms": round((time.perf_counter() - t0) * 1000, 2),
            }
        if settings.TTS_STATIC_ONLY or np is None or sf is None:
            raise FileNotFoundError("Chế độ Web nhẹ chỉ phát audio đã tạo sẵn; trình duyệt sẽ tự dùng giọng đọc mặc định.")
        audio_url = f"/static/audio/cache/{cache_hash}.mp3"

        segments = parse_tts_segments(clean_input, norm_lang, resolved_vid)
        if not segments:
            raise ValueError("Không tìm thấy cụm từ hợp lệ để tổng hợp giọng nói.")

        chunks: List[np.ndarray] = []
        with self._lock:
            for idx, seg in enumerate(segments):
                seg_wav = (
                    self._synthesize_vieneu_segment(seg.text, seg.voice_id, cal_speed)
                    if seg.lang == "vi"
                    else self._synthesize_kokoro_segment(seg.text, seg.lang, seg.voice_id, cal_speed)
                )
                if seg_wav.size > 0:
                    chunks.append(seg_wav)
                    if idx < len(segments) - 1:
                        chunks.append(np.zeros(int(TARGET_SAMPLE_RATE * (seg.pause_after_ms / 1000.0)), dtype=np.float32))
        if not chunks:
            raise RuntimeError("Không tạo được dữ liệu âm thanh từ văn bản đầu vào.")
        duration_sec = self._encode_wav_to_mp3(np.concatenate(chunks) if len(chunks) > 1 else chunks[0], out_path)
        return {
            "audio_url": audio_url, "cached": False, "duration": duration_sec,
            "language": norm_lang, "voice_id": resolved_vid, "speed": cal_speed,
            "segments_count": len(segments), "elapsed_ms": round((time.perf_counter() - t0) * 1000, 2),
        }

    @staticmethod
    def list_voices() -> Dict[str, object]:
        grouped = {
            lang: [
                {"id": v["id"], "label": v["label"], "gender": v["gender"], "engine": v["engine"], "sample": v["sample"], "is_default": v["id"] == DEFAULT_VOICE_BY_LANG.get(lang)}
                for v in VOICE_PROFILES.get(lang, [])
            ]
            for lang in SUPPORTED_LANGUAGES
        }
        return {"supported_languages": list(SUPPORTED_LANGUAGES), "defaults": DEFAULT_VOICE_BY_LANG, "voices": grouped}


_tts_singleton: Optional[HybridTTSService] = None
_singleton_lock = threading.Lock()


def get_tts_service() -> HybridTTSService:
    global _tts_singleton
    if _tts_singleton is None:
        with _singleton_lock:
            if _tts_singleton is None:
                _tts_singleton = HybridTTSService()
    return _tts_singleton
