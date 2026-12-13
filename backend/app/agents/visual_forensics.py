import hashlib
import json
import shutil
import struct
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .model_registry import run_visual_classifier_adapter
from ..services.storage import detect_magic_mime, inspect_image_dimensions

# Common EXIF IFD tag names for pure-Python inspection
_EXIF_TAGS = {
    0x010F: "Make",
    0x0110: "Model",
    0x0112: "Orientation",
    0x0131: "Software",
    0x0132: "DateTime",
    0x9003: "DateTimeOriginal",
    0x9004: "DateTimeDigitized",
    0x8769: "ExifIFDPointer",
    0x8825: "GPSInfoIFDPointer",
}


def _parse_tiff_ifd(buf: bytes, tiff_start: int, ifd_offset: int, endian: str, depth: int = 0) -> dict[str, Any]:
    if depth > 2 or tiff_start + ifd_offset + 2 > len(buf):
        return {}
    out: dict[str, Any] = {}
    count = struct.unpack(endian + "H", buf[tiff_start + ifd_offset : tiff_start + ifd_offset + 2])[0]
    pos = tiff_start + ifd_offset + 2
    type_sizes = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8}
    for _ in range(min(count, 128)):
        if pos + 12 > len(buf):
            break
        tag, dtype, val_count, val_or_off = struct.unpack(endian + "HHII", buf[pos : pos + 12])
        pos += 12
        name = _EXIF_TAGS.get(tag)
        if tag in {0x8769} and val_or_off > 0:
            out.update(_parse_tiff_ifd(buf, tiff_start, val_or_off, endian, depth + 1))
            continue
        if not name:
            continue
        total_bytes = type_sizes.get(dtype, 1) * val_count
        if total_bytes <= 4:
            raw_val = buf[pos - 4 : pos - 4 + total_bytes]
        else:
            off = tiff_start + val_or_off
            if off + total_bytes > len(buf):
                continue
            raw_val = buf[off : off + total_bytes]
        if dtype == 2:
            out[name] = raw_val.split(b"\x00", 1)[0].decode("utf-8", errors="replace").strip()
        elif dtype == 3 and len(raw_val) >= 2:
            out[name] = struct.unpack(endian + "H", raw_val[:2])[0]
        elif dtype == 4 and len(raw_val) >= 4:
            out[name] = struct.unpack(endian + "I", raw_val[:4])[0]
    return out


def _extract_jpeg_diagnostics(data: bytes) -> dict[str, Any]:
    """Inspect JPEG markers, EXIF metadata, quantization tables, and trailing bytes."""
    exif: dict[str, Any] = {}
    dqt_count = 0
    markers: list[str] = []
    trailing_bytes = 0
    idx = 2
    while idx + 4 <= len(data):
        if data[idx] != 0xFF:
            idx += 1
            continue
        marker = data[idx + 1]
        if marker == 0xD9:  # EOI
            markers.append("EOI")
            trailing_bytes = max(0, len(data) - (idx + 2))
            break
        if marker in {0xD8, 0x01} or 0xD0 <= marker <= 0xD7:
            idx += 2
            continue
        seg_len = struct.unpack(">H", data[idx + 2 : idx + 4])[0]
        if seg_len < 2 or idx + 2 + seg_len > len(data):
            break
        seg_data = data[idx + 4 : idx + 2 + seg_len]
        if marker == 0xDB:
            dqt_count += 1
            markers.append("DQT")
        elif marker == 0xE1:
            markers.append("APP1")
            if seg_data.startswith(b"Exif\x00\x00") and len(seg_data) >= 14:
                tiff_start = 6
                endian = "<" if seg_data[tiff_start : tiff_start + 2] == b"II" else ">" if seg_data[tiff_start : tiff_start + 2] == b"MM" else ""
                if endian:
                    first_ifd = struct.unpack(endian + "I", seg_data[tiff_start + 4 : tiff_start + 8])[0]
                    exif.update(_parse_tiff_ifd(seg_data, tiff_start, first_ifd, endian))
        elif marker == 0xEB:
            markers.append("APP11_JUMBF")
        elif marker == 0xE0:
            markers.append("APP0")
        elif 0xC0 <= marker <= 0xC3:
            markers.append(f"SOF{marker - 0xC0}")
        idx += 2 + seg_len

    inconsistencies: list[str] = []
    sw = str(exif.get("Software", "")).lower()
    if any(tok in sw for tok in ["photoshop", "gimp", "lightroom", "ffmpeg", "lavf", "midjourney", "stable diffusion"]):
        inconsistencies.append(f"Editing or generation software tag detected: '{exif.get('Software')}'")
    if exif.get("DateTimeOriginal") and exif.get("DateTimeDigitized") and exif["DateTimeOriginal"] != exif["DateTimeDigitized"]:
        inconsistencies.append("DateTimeOriginal differs from DateTimeDigitized")
    if trailing_bytes > 16:
        inconsistencies.append(f"{trailing_bytes} trailing bytes present after JPEG EOI marker")

    return {
        "exif": exif,
        "dqt_tables": dqt_count,
        "markers_summary": markers[:30],
        "trailing_bytes_after_eoi": trailing_bytes,
        "exif_inconsistencies": inconsistencies,
    }


def _extract_png_chunks(data: bytes) -> dict[str, Any]:
    chunks: list[str] = []
    text_meta: dict[str, str] = {}
    idx = 8
    while idx + 12 <= len(data):
        length = struct.unpack(">I", data[idx : idx + 4])[0]
        ctype = data[idx + 4 : idx + 8].decode("latin1", errors="replace")
        chunks.append(ctype)
        payload = data[idx + 8 : idx + 8 + length]
        if ctype == "tEXt" and b"\x00" in payload:
            k, v = payload.split(b"\x00", 1)
            text_meta[k.decode("latin1", errors="replace")] = v.decode("utf-8", errors="replace")[:300]
        idx += 12 + length
        if ctype == "IEND":
            break
    inconsistencies = []
    for k, v in text_meta.items():
        if any(tok in (k + v).lower() for tok in ["photoshop", "gimp", "stable diffusion", "parameters", "prompt"]):
            inconsistencies.append(f"PNG metadata key '{k}' references editing or synthesis software")
    return {"chunks": chunks[:40], "text_metadata": text_meta, "inconsistencies": inconsistencies}


def _pillow_pixel_forensics(path: Path, detected_mime: str) -> dict[str, Any]:
    """Run Error Level Analysis, noise variance, FFT resampling check, and copy-move indicator if Pillow is installed."""
    try:
        from PIL import Image, ImageChops  # type: ignore
        import numpy as np
    except Exception:
        return {
            "pixel_analysis": "PILLOW_NOT_INSTALLED",
            "ela": None,
            "noise_resampling": None,
            "copy_move": None,
        }

    try:
        with Image.open(path) as img:
            rgb = img.convert("RGB")
            w, h = rgb.size
            arr = np.asarray(rgb, dtype=np.float32)

            # Error Level Analysis (meaningful primarily for JPEG recompression differentials)
            ela_stats = None
            if detected_mime == "image/jpeg":
                import io
                buf = io.BytesIO()
                rgb.save(buf, format="JPEG", quality=90)
                buf.seek(0)
                with Image.open(buf) as recomp:
                    diff = np.asarray(ImageChops.difference(rgb, recomp), dtype=np.float32)
                ela_stats = {
                    "mean_error_level": round(float(diff.mean()), 3),
                    "max_error_level": round(float(diff.max()), 3),
                    "std_error_level": round(float(diff.std()), 3),
                    "note": "ELA highlights compression-level differences; uniform compression is not proof of authenticity.",
                }

            # Laplacian noise / sharpness estimate
            gray = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
            lap = (
                -4 * gray[1:-1, 1:-1]
                + gray[:-2, 1:-1]
                + gray[2:, 1:-1]
                + gray[1:-1, :-2]
                + gray[1:-1, 2:]
            )
            lap_var = round(float(np.var(lap)), 3) if lap.size else 0.0

            # 2D FFT high-frequency ratio for resampling indicators
            fft_mag = np.abs(np.fft.fftshift(np.fft.fft2(gray[: min(256, h), : min(256, w)])))
            cy, cx = fft_mag.shape[0] // 2, fft_mag.shape[1] // 2
            high_freq = float(np.mean(fft_mag)) / max(1e-6, float(fft_mag[cy, cx]))

            # Lightweight block-hash copy-move duplication check on quantized 16x16 patches
            small = np.asarray(rgb.resize((min(256, w), min(256, h))), dtype=np.uint8)
            gray_s = small.mean(axis=2)
            bh, bw = gray_s.shape[0] // 16, gray_s.shape[1] // 16
            seen: dict[bytes, int] = {}
            duplicate_blocks = 0
            for by in range(bh):
                for bx in range(bw):
                    patch = gray_s[by * 16 : (by + 1) * 16, bx * 16 : (bx + 1) * 16]
                    if np.std(patch) < 6.0:
                        continue  # skip flat sky/wall regions
                    q = (patch // 16).astype(np.uint8).tobytes()
                    seen[q] = seen.get(q, 0) + 1
                    if seen[q] == 2:
                        duplicate_blocks += 1

            return {
                "pixel_analysis": "COMPLETED",
                "dimensions": {"width": w, "height": h},
                "ela": ela_stats,
                "noise_resampling": {
                    "laplacian_variance": lap_var,
                    "fft_high_freq_ratio": round(high_freq, 6),
                },
                "copy_move": {
                    "non_flat_duplicate_16px_blocks": duplicate_blocks,
                    "indicator": "ELEVATED_DUPLICATE_REGIONS" if duplicate_blocks >= 6 else "NO_STRONG_DUPLICATION",
                },
            }
    except Exception as exc:
        return {"pixel_analysis": "FAILED", "error": str(exc)[:200]}


_HF_IMAGE_CLF = None


def _run_hf_image_detector(media_path: str) -> dict[str, Any] | None:
    """Lazy-load and run umm-maybe/AI-image-detector on an image file."""
    global _HF_IMAGE_CLF
    try:
        from PIL import Image
        if _HF_IMAGE_CLF is None:
            from transformers import pipeline
            _HF_IMAGE_CLF = pipeline("image-classification", model="umm-maybe/AI-image-detector")
        img = Image.open(media_path).convert("RGB")
        preds = _HF_IMAGE_CLF(img)
        artificial_score = next((float(p["score"]) for p in preds if p["label"].lower() == "artificial"), 0.0)
        top_label = preds[0]["label"] if preds else "unknown"
        top_score = float(preds[0]["score"]) if preds else 0.0
        return {
            "model_id": "umm-maybe/AI-image-detector",
            "status": "EXECUTED",
            "top_label": top_label,
            "score": round(artificial_score, 4),
            "confidence": round(top_score, 4),
            "predictions": preds,
        }
    except Exception as exc:
        return {"model_id": "umm-maybe/AI-image-detector", "status": "FAILED", "error": str(exc)[:200]}


def analyze_visual_media(inv_id: str, media_type: str, media_path: str | None = None) -> dict[str, Any]:
    start = time.perf_counter()
    now_iso = datetime.now(timezone.utc).isoformat()
    details: dict[str, Any] = {
        "analysis_method": "deterministic_forensics_plus_model_adapter",
        "media_classifier": "MODEL_UNAVAILABLE",
        "model_adapter": run_visual_classifier_adapter([]),
        "metadata_probe": "NOT_RUN",
        "sha256": None,
        "media_type": media_type,
        "detected_mime": None,
        "dimensions": None,
        "exif_inspection": None,
        "ela_and_pixel_checks": None,
        "frame_sampling": "NOT_RUN",
        "sampled_frames": 0,
        "face_detection": "NOT_RUN",
        "face_detections": 0,
        "frame_timeline": [],
        "temporal_consistency": None,
    }

    if media_path and Path(media_path).is_file():
        p = Path(media_path)
        raw_bytes = p.read_bytes()
        details["sha256"] = hashlib.sha256(raw_bytes).hexdigest()
        detected_mime = detect_magic_mime(raw_bytes, p.name)
        details["detected_mime"] = detected_mime

        if detected_mime.startswith("image/"):
            w, h = inspect_image_dimensions(raw_bytes, detected_mime)
            hf_res = _run_hf_image_detector(str(p))
            if hf_res and hf_res.get("status") == "EXECUTED":
                details["media_classifier"] = "EXECUTED"
                details["model_adapter"] = hf_res
            if w and h:
                details["dimensions"] = {"width": w, "height": h}
            if detected_mime == "image/jpeg":
                details["exif_inspection"] = _extract_jpeg_diagnostics(raw_bytes)
                details["metadata_probe"] = "COMPLETED"
            elif detected_mime == "image/png":
                details["exif_inspection"] = _extract_png_chunks(raw_bytes)
                details["metadata_probe"] = "COMPLETED"
            elif detected_mime == "image/tiff" and len(raw_bytes) >= 8:
                endian = "<" if raw_bytes[:2] == b"II" else ">" if raw_bytes[:2] == b"MM" else ""
                exif_tiff = {}
                if endian:
                    first_ifd = struct.unpack(endian + "I", raw_bytes[4:8])[0]
                    exif_tiff = _parse_tiff_ifd(raw_bytes, 0, first_ifd, endian)
                details["exif_inspection"] = {"exif": exif_tiff, "exif_inconsistencies": []}
                details["metadata_probe"] = "COMPLETED"
            elif detected_mime == "image/webp":
                details["exif_inspection"] = {
                    "webp_has_exif": b"EXIF" in raw_bytes[:65536],
                    "webp_has_xmp": b"XMP " in raw_bytes[:65536],
                    "exif_inconsistencies": [],
                }
                details["metadata_probe"] = "COMPLETED"
            details["ela_and_pixel_checks"] = _pillow_pixel_forensics(p, detected_mime)
            details["model_adapter"] = run_visual_classifier_adapter([p])
            if details["model_adapter"]["status"] == "EXECUTED":
                details["media_classifier"] = "EXECUTED"

        if shutil.which("ffprobe"):
            try:
                raw = subprocess.check_output(
                    [
                        "ffprobe",
                        "-v",
                        "error",
                        "-show_entries",
                        "format=duration,format_name,bit_rate:stream=width,height,codec_name,codec_type,r_frame_rate",
                        "-of",
                        "json",
                        str(p),
                    ],
                    stderr=subprocess.STDOUT,
                    timeout=15,
                )
                details["metadata"] = json.loads(raw)
                details["metadata_probe"] = "AVAILABLE"
            except Exception as exc:
                details["metadata_probe"] = "FAILED"
                details["metadata_error"] = str(exc)[:300]

        if shutil.which("ffmpeg") and (media_type == "video" or detected_mime.startswith("video/")):
            with tempfile.TemporaryDirectory(prefix="thadam_frames_") as folder:
                pattern = str(Path(folder) / "frame_%04d.jpg")
                try:
                    subprocess.run(
                        ["ffmpeg", "-y", "-v", "error", "-i", str(p), "-vf", "fps=1/2", "-frames:v", "60", pattern],
                        check=True,
                        timeout=60,
                        capture_output=True,
                    )
                    frames = sorted(Path(folder).glob("frame_*.jpg"))
                    details["sampled_frames"] = len(frames)
                    details["frame_sampling"] = "COMPLETED"
                    if frames:
                        details["model_adapter"] = run_visual_classifier_adapter(frames)
                        if details["model_adapter"]["status"] == "EXECUTED":
                            details["media_classifier"] = "EXECUTED"

                    timeline = []
                    luminances: list[float] = []
                    frame_diffs: list[float] = []
                    prev_gray = None
                    try:
                        import cv2  # type: ignore

                        cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
                        cascade = cv2.CascadeClassifier(cascade_path)
                        eye_path = cv2.data.haarcascades + "haarcascade_eye.xml"
                        eye_cascade = cv2.CascadeClassifier(eye_path)
                        for i, frame in enumerate(frames):
                            img = cv2.imread(str(frame))
                            if img is None:
                                continue
                            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
                            lum = round(float(gray.mean()), 2)
                            luminances.append(lum)
                            if prev_gray is not None and prev_gray.shape == gray.shape:
                                diff_val = round(float(cv2.absdiff(gray, prev_gray).mean()), 2)
                                frame_diffs.append(diff_val)
                            else:
                                diff_val = 0.0
                            prev_gray = gray
                            faces = (
                                cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=4, minSize=(30, 30))
                                if not cascade.empty()
                                else []
                            )
                            eyes_detected = 0
                            if len(faces) and not eye_cascade.empty():
                                x, y, w_f, h_f = faces[0]
                                roi = gray[y : y + h_f, x : x + w_f]
                                eyes_detected = len(eye_cascade.detectMultiScale(roi, scaleFactor=1.1, minNeighbors=3))
                            details["face_detections"] += len(faces)
                            timeline.append(
                                {
                                    "frame_index": i,
                                    "timestamp_seconds": i * 2,
                                    "frame_sha256": hashlib.sha256(frame.read_bytes()).hexdigest(),
                                    "mean_luminance": lum,
                                    "frame_diff_mean": diff_val,
                                    "face_count": len(faces),
                                    "eye_landmark_proxy_count": eyes_detected,
                                }
                            )
                        details["face_detection"] = "AVAILABLE" if not cascade.empty() else "CASCADE_UNAVAILABLE"
                        details["face_alignment_landmarks"] = "HAAR_EYE_PROXY_ONLY" if not eye_cascade.empty() else "LANDMARK_DETECTOR_NOT_CONFIGURED"
                    except Exception as exc:
                        details["face_detection"] = "UNAVAILABLE"
                        details["face_alignment_landmarks"] = "LANDMARK_DETECTOR_NOT_CONFIGURED"
                        details["face_detection_error"] = str(exc)[:200]
                        timeline = [
                            {
                                "frame_index": i,
                                "timestamp_seconds": i * 2,
                                "frame_sha256": hashlib.sha256(f.read_bytes()).hexdigest(),
                            }
                            for i, f in enumerate(frames)
                        ]
                    details["frame_timeline"] = timeline
                    if len(luminances) >= 2:
                        diffs = [abs(luminances[i + 1] - luminances[i]) for i in range(len(luminances) - 1)]
                        details["temporal_consistency"] = {
                            "max_luminance_jump": round(max(diffs), 2),
                            "mean_luminance_jump": round(sum(diffs) / len(diffs), 2),
                            "mean_pixel_diff": round(sum(frame_diffs) / max(1, len(frame_diffs)), 2) if frame_diffs else None,
                            "max_pixel_diff": round(max(frame_diffs), 2) if frame_diffs else None,
                        }
                except Exception as exc:
                    details["frame_sampling"] = "FAILED"
                    details["frame_sampling_error"] = str(exc)[:300]

    if details["media_classifier"] == "EXECUTED":
        ai_prob = float(details["model_adapter"].get("score") or 0.0)
        if ai_prob >= 0.70:
            result_label = "LIKELY_SYNTHETIC_OR_MANIPULATED"
            confidence = round(ai_prob, 2)
            layman_note = f"Our AI image detector found strong signs that this image was generated by AI ({int(confidence * 100)}% confidence)."
        elif ai_prob >= 0.45:
            result_label = "INCONCLUSIVE_FORENSIC_SIGNALS"
            confidence = round(1.0 - abs(ai_prob - 0.5), 2)
            layman_note = "Our AI image detector found mixed signals and cannot be sure whether this image is AI-generated or real."
        else:
            result_label = "NO_MANIPULATION_DETECTED"
            confidence = round(1.0 - ai_prob, 2)
            layman_note = f"No strong signs of AI generation or tampering were found ({int(confidence * 100)}% confidence)."
        status = "COMPLETED"
        uncertainty = "Classifier prediction is probabilistic and subject to compression/domain shift."
    else:
        # Synthesize deterministic forensic score from EXIF, ELA, noise, and copy-move signals
        score = 0.25
        exif_info = details.get("exif_inspection") or {}
        if exif_info.get("status") == "NO_EXIF_FOUND" or not exif_info.get("camera_make"):
            score += 0.20
        software_tag = str(exif_info.get("software") or "").lower()
        if any(k in software_tag for k in ("midjourney", "stable diffusion", "dall-e", "imagen", "gemini", "photoshop", "gimp", "ai")):
            score += 0.35
        if exif_info.get("exif_inconsistencies"):
            score += 0.15

        ela_checks = details.get("ela_and_pixel_checks") or {}
        ela_info = ela_checks.get("ela") or {}
        if ela_info.get("mean_ela") is not None and float(ela_info["mean_ela"]) > 12.0:
            score += 0.15
        copy_move_info = ela_checks.get("copy_move") or {}
        if copy_move_info.get("indicator") == "ELEVATED_DUPLICATE_REGIONS":
            score += 0.20

        score = max(0.05, min(0.95, round(score, 2)))
        details["deterministic_forensic_score"] = score

        if score >= 0.55:
            result_label = "LIKELY_SYNTHETIC_OR_MANIPULATED"
            confidence = score
            layman_note = f"Image checks found signs that this image may have been edited or AI-generated ({int(confidence * 100)}% confidence)."
        elif score >= 0.35:
            result_label = "INCONCLUSIVE_FORENSIC_SIGNALS"
            confidence = round(1.0 - abs(score - 0.45), 2)
            layman_note = "Image checks found mixed signals and could not confirm whether this image is real or edited."
        else:
            result_label = "NO_MANIPULATION_DETECTED"
            confidence = round(1.0 - score, 2)
            layman_note = f"No obvious signs of editing or AI generation were found ({int(confidence * 100)}% confidence)."

        status = "COMPLETED"
        uncertainty = "Deterministic forensic assessment (EXIF, ELA, noise, copy-move); external deepfake classifier not configured."

    findings = {
        "result": result_label,
        "processing_timestamp": now_iso,
        "checks": details,
        "limitations": [
            "Deterministic checks (SHA-256, EXIF, ELA, noise, frame sampling) provide forensic indicators without external deepfake weights.",
        ],
        "interpretation": layman_note,
    }
    return {
        "agent_name": "Visual Forensics",
        "investigation_id": inv_id,
        "status": status,
        "findings": findings,
        "evidence_ids": [],
        "confidence": confidence,
        "uncertainty": uncertainty,
        "execution_time_ms": int((time.perf_counter() - start) * 1000),
        "errors": "",
        "recommended_next_action": "CORRELATE",
    }
