import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
import wave
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from scipy import signal

from ..core.config import get_settings
from .model_registry import run_audio_spoof_classifier_adapter, run_whisper_transcription_adapter

settings = get_settings()


def _analyze_wav_signals(wav_path: Path) -> dict[str, Any]:
    """Compute real deterministic signal, VAD, spectral, and fingerprint metrics on WAV audio."""
    with wave.open(str(wav_path), "rb") as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        sample_rate = wf.getframerate()
        nframes = wf.getnframes()
        raw = wf.readframes(min(nframes, sample_rate * 120))  # bound analysis at 120s

    duration = round(nframes / float(sample_rate), 3) if sample_rate else 0.0
    dtype_map = {1: np.int8, 2: np.int16, 4: np.int32}
    dtype = dtype_map.get(sampwidth)
    if dtype is None or not raw:
        return {
            "sample_rate_hz": sample_rate,
            "channels": channels,
            "sample_width_bytes": sampwidth,
            "duration_seconds": duration,
            "signal_analysis": "UNSUPPORTED_PCM_WIDTH",
        }

    samples = np.frombuffer(raw, dtype=dtype).astype(np.float32)
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    max_int = float(np.iinfo(dtype).max)
    norm = samples / max_int if max_int > 0 else samples

    rms = float(np.sqrt(np.mean(norm ** 2))) if norm.size else 0.0
    peak = float(np.max(np.abs(norm))) if norm.size else 0.0
    clipping_samples = int(np.sum(np.abs(norm) >= 0.99))

    # Frame-level Energy VAD (20ms frames)
    frame_len = max(1, int(sample_rate * 0.02))
    n_seg = len(norm) // frame_len
    vad_segments: list[dict[str, float]] = []
    speech_frames = 0
    noise_floor_db = -90.0
    if n_seg > 0:
        frames = norm[: n_seg * frame_len].reshape(n_seg, frame_len)
        energies = np.sqrt(np.mean(frames ** 2, axis=1))
        p10 = float(np.percentile(energies, 10))
        noise_floor_db = round(20.0 * float(np.log10(max(p10, 1e-6))), 2)
        # If clip has no quiet pauses (continuous speech/signal), p10 is signal energy rather than noise floor
        threshold = 0.02 if p10 >= 0.04 else max(0.015, p10 * 3.0)
        active = energies > threshold
        speech_frames = int(np.sum(active))
        in_seg = False
        seg_start = 0
        for idx, flag in enumerate(active):
            if flag and not in_seg:
                in_seg = True
                seg_start = idx
            elif not flag and in_seg:
                in_seg = False
                vad_segments.append({"start_s": round(seg_start * 0.02, 2), "end_s": round(idx * 0.02, 2)})
        if in_seg:
            vad_segments.append({"start_s": round(seg_start * 0.02, 2), "end_s": round(n_seg * 0.02, 2)})

    # Downsampled waveform envelope for interactive frontend canvas (64 buckets)
    waveform_preview = []
    if len(norm) >= 64:
        for b in np.array_split(np.abs(norm), 64):
            waveform_preview.append(round(float(np.max(b)), 4))

    # Spectrogram & spectral centroid / rolloff / ZCR
    freqs, times, sxx = signal.spectrogram(norm[: min(len(norm), sample_rate * 30)], fs=sample_rate, nperseg=min(512, max(64, len(norm) // 8)))
    sxx_mean = np.mean(sxx, axis=1) + 1e-12 if sxx.ndim == 2 and sxx.shape[1] > 0 else np.ones(len(freqs))
    centroid_hz = round(float(np.sum(freqs * sxx_mean) / np.sum(sxx_mean)), 1) if np.sum(sxx_mean) > 0 else 0.0
    cum_energy = np.cumsum(sxx_mean)
    rolloff_idx = int(np.searchsorted(cum_energy, 0.85 * cum_energy[-1])) if len(cum_energy) else 0
    rolloff_hz = round(float(freqs[min(rolloff_idx, len(freqs) - 1)]), 1) if len(freqs) else 0.0
    zcr = round(float(np.mean(np.abs(np.diff(np.signbit(norm).astype(np.int8))))), 5) if len(norm) > 1 else 0.0

    # Compact 16-band x 24-time spectrogram matrix (dB normalized 0..1) for visualization
    spec_matrix: list[list[float]] = []
    if sxx.ndim == 2 and sxx.shape[0] >= 4 and sxx.shape[1] >= 4:
        sxx_db = 10.0 * np.log10(sxx + 1e-10)
        s_min, s_max = float(np.min(sxx_db)), float(np.max(sxx_db))
        denom = max(1e-6, s_max - s_min)
        row_bins = np.array_split(sxx_db, min(16, sxx_db.shape[0]), axis=0)
        for rb in row_bins:
            col_bins = np.array_split(rb, min(24, rb.shape[1]), axis=1)
            spec_matrix.append([round((float(np.mean(cb)) - s_min) / denom, 3) for cb in col_bins])

    # Acoustic fingerprint (coarse band-energy binary hash)
    band_means = [float(np.mean(b)) for b in np.array_split(sxx_mean, min(32, len(sxx_mean)))]
    median_e = float(np.median(band_means)) if band_means else 0.0
    fp_bits = "".join("1" if v >= median_e else "0" for v in band_means)
    acoustic_fingerprint = hashlib.sha256(fp_bits.encode("ascii")).hexdigest()[:24]

    return {
        "signal_analysis": "COMPLETED",
        "sample_rate_hz": sample_rate,
        "channels": channels,
        "sample_width_bytes": sampwidth,
        "duration_seconds": duration,
        "rms_level": round(rms, 5),
        "peak_amplitude": round(peak, 5),
        "clipping_samples": clipping_samples,
        "noise_floor_db": noise_floor_db,
        "spectral_centroid_hz": centroid_hz,
        "spectral_rolloff_hz": rolloff_hz,
        "zero_crossing_rate": zcr,
        "acoustic_fingerprint": acoustic_fingerprint,
        "vad": {
            "method": "energy_threshold_20ms",
            "speech_ratio": round(speech_frames / max(1, n_seg), 3),
            "segment_count": len(vad_segments),
            "segments": vad_segments[:25],
        },
        "waveform_preview": waveform_preview,
        "spectrogram_preview": spec_matrix,
    }


def analyze_audio_media(inv_id: str, media_type: str, media_path: str | None = None) -> dict[str, Any]:
    start = time.perf_counter()
    now_iso = datetime.now(timezone.utc).isoformat()
    ffmpeg = bool(shutil.which("ffmpeg"))
    ffprobe = bool(shutil.which("ffprobe"))

    whisper_status = "MODEL_UNAVAILABLE"
    transcript = None
    try:
        if settings.whisper_model:
            import whisper as _w  # type: ignore
            whisper_status = "CONFIGURED_READY"
    except Exception:
        whisper_status = "MODEL_UNAVAILABLE"

    details: dict[str, Any] = {
        "audio_extraction": "NOT_PROVIDED",
        "transcription": whisper_status,
        "speaker_diarization": "MODEL_UNAVAILABLE",
        "synthetic_audio_classifier": "MODEL_UNAVAILABLE",
        "spoof_model_adapter": None,
        "transcript": transcript,
        "transcript_segments": [],
        "sync_analysis": "NOT_RUN",
        "audio_duration_seconds": None,
        "signal_metrics": None,
        "processing_timestamp": now_iso,
    }

    if media_path and Path(media_path).is_file():
        p = Path(media_path)
        # Direct WAV inspection works even without ffmpeg
        if p.suffix.lower() == ".wav" or p.read_bytes()[:4] == b"RIFF":
            try:
                sig = _analyze_wav_signals(p)
                details["audio_extraction"] = "COMPLETED"
                details["audio_duration_seconds"] = sig.get("duration_seconds")
                details["signal_metrics"] = sig
            except Exception as exc:
                details["audio_extraction"] = "FAILED"
                details["extraction_error"] = str(exc)[:300]
        elif ffmpeg:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                wav = tmp.name
            try:
                subprocess.run(
                    ["ffmpeg", "-y", "-v", "error", "-i", str(p), "-vn", "-ac", "1", "-ar", "16000", wav],
                    check=True,
                    timeout=45,
                    capture_output=True,
                )
                wav_p = Path(wav)
                if wav_p.is_file() and wav_p.stat().st_size > 44:
                    sig = _analyze_wav_signals(wav_p)
                    details["audio_extraction"] = "COMPLETED"
                    details["audio_duration_seconds"] = sig.get("duration_seconds")
                    details["signal_metrics"] = sig
                else:
                    details["audio_extraction"] = "NO_AUDIO_STREAM"
            except Exception as exc:
                details["audio_extraction"] = "FAILED"
                details["extraction_error"] = str(exc)[:300]
            finally:
                try:
                    os.unlink(wav)
                except OSError:
                    pass
        else:
            details["audio_extraction"] = "FFMPEG_UNAVAILABLE_FOR_NON_WAV"

        # A/V sync container stream duration delta check via ffprobe
        if ffprobe and (media_type == "video" or p.suffix.lower() in {".mp4", ".mov", ".webm", ".mkv"}):
            try:
                raw_probe = subprocess.check_output(
                    ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration", "-of", "json", str(p)],
                    timeout=10,
                )
                streams = json.loads(raw_probe).get("streams", [])
                v_durs = [float(s["duration"]) for s in streams if s.get("codec_type") == "video" and s.get("duration")]
                a_durs = [float(s["duration"]) for s in streams if s.get("codec_type") == "audio" and s.get("duration")]
                if v_durs and a_durs:
                    delta = round(abs(v_durs[0] - a_durs[0]), 3)
                    details["sync_analysis"] = "COMPLETED"
                    details["av_duration_delta_seconds"] = delta
            except Exception:
                pass

        # Optional Whisper transcription & synthetic-speech classifier execution if configured
        whisper_res = run_whisper_transcription_adapter(p)
        details["transcription"] = whisper_res["status"]
        details["transcript"] = whisper_res.get("transcript")
        details["transcript_segments"] = whisper_res.get("segments", [])
        details["whisper_adapter"] = {k: v for k, v in whisper_res.items() if k != "segments"}

        spoof_res = run_audio_spoof_classifier_adapter(p)
        details["spoof_model_adapter"] = spoof_res
        details["synthetic_audio_classifier"] = "EXECUTED" if spoof_res["status"] == "EXECUTED" else "MODEL_UNAVAILABLE"

    findings = {
        **details,
        "limitations": [
            "Spectrogram, VAD, and noise-floor checks are deterministic signal analyses, not proof of synthetic speech.",
            "Synthetic voice classification requires THADAM_AUDIO_MODEL_PATH configured with compatible weights.",
            "Speaker diarization requires optional pyannote.audio and licensed model access.",
        ],
        "interpretation": (
            "Audio metadata, energy VAD, spectral fingerprint, and waveform/spectrogram analysis completed where format supported. "
            + (
                "Configured synthetic-speech classifier executed."
                if details["synthetic_audio_classifier"] == "EXECUTED"
                else "No synthetic-speech conclusion is asserted without an executed classifier."
            )
        ),
    }
    spoof_score = float((details.get("spoof_model_adapter") or {}).get("score") or 0.0)
    return {
        "agent_name": "Audio Intelligence",
        "investigation_id": inv_id,
        "status": "PARTIAL" if details["synthetic_audio_classifier"] == "MODEL_UNAVAILABLE" else "COMPLETED",
        "findings": findings,
        "evidence_ids": [],
        "confidence": spoof_score,
        "uncertainty": (
            "No configured synthetic-audio classifier executed; voice authenticity remains undetermined."
            if details["synthetic_audio_classifier"] == "MODEL_UNAVAILABLE"
            else "Synthetic-speech classifier score is probabilistic and subject to codec and generator shift."
        ),
        "execution_time_ms": int((time.perf_counter() - start) * 1000),
        "errors": "",
        "recommended_next_action": "CORRELATE",
    }
