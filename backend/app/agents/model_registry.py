import json
import shutil
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel, Field

from ..core.config import get_settings

settings = get_settings()


class StructuredClaimSynthesis(BaseModel):
    verdict: str
    rationale: str
    cited_evidence_ids: list[str] = Field(default_factory=list)
    conflicts_noted: list[str] = Field(default_factory=list)


def _pkg_available(name: str) -> bool:
    try:
        __import__(name)
        return True
    except Exception:
        return False


def get_device_info() -> dict[str, Any]:
    try:
        import torch  # type: ignore

        cuda = torch.cuda.is_available()
        return {
            "torch_installed": True,
            "torch_version": torch.__version__,
            "device": "cuda" if cuda else "cpu",
            "cuda_device_count": torch.cuda.device_count() if cuda else 0,
        }
    except Exception:
        return {
            "torch_installed": False,
            "torch_version": None,
            "device": "cpu",
            "cuda_device_count": 0,
        }


def get_model_catalog_status() -> list[dict[str, Any]]:
    """Return honest runtime availability for every forensic tool and model adapter."""
    visual_configured = bool(
        (settings.visual_model_path and Path(settings.visual_model_path).exists())
        or settings.visual_hf_model
    )
    audio_configured = bool(settings.audio_model_path and Path(settings.audio_model_path).exists())
    whisper_configured = bool(settings.whisper_model) and (_pkg_available("whisper") or _pkg_available("faster_whisper"))
    trust_store_ok = bool(settings.c2pa_trust_store and Path(settings.c2pa_trust_store).is_file())
    llm_configured = bool(settings.llm_api_url and settings.llm_model)

    return [
        {
            "id": "visual-deterministic-v2",
            "domain": "visual",
            "kind": "deterministic_signal_analysis",
            "status": "AVAILABLE",
            "model_version": "thadam-visual-signals-v2",
            "capabilities": [
                "magic-byte verification",
                "JPEG DQT & trailing-byte inspection",
                "EXIF IFD & PNG/TIFF metadata inconsistency check",
                "ELA / noise / FFT resampling / copy-move (when Pillow installed)",
                "FFmpeg frame sampling & OpenCV Haar face count (when installed)",
            ],
            "limitations": "Deterministic signal checks are not manipulation classifiers and do not prove authenticity.",
        },
        {
            "id": "visual-deepfake-classifier",
            "domain": "visual",
            "kind": "pretrained_ml_model",
            "status": "AVAILABLE" if visual_configured else "MODEL_UNAVAILABLE",
            "model_version": settings.visual_hf_model or settings.visual_model_path or "unconfigured",
            "capabilities": ["Face/frame manipulation classification (FaceForensics++/ViT compatible adapter)"],
            "limitations": "Requires user-configured licensed weights (THADAM_VISUAL_MODEL_PATH or THADAM_VISUAL_HF_MODEL). Accuracy varies across compression and unseen generators.",
        },
        {
            "id": "audio-signal-v2",
            "domain": "audio",
            "kind": "deterministic_signal_analysis",
            "status": "AVAILABLE",
            "model_version": "thadam-audio-signals-v2",
            "capabilities": [
                "WAV RIFF / FFprobe / container header inspection",
                "energy-based VAD segmentation",
                "spectral centroid / rolloff / ZCR / spectrogram matrix",
                "spectral hash audio fingerprinting",
                "clipping & noise-floor analysis",
            ],
            "limitations": "Signal metrics and spectrograms do not prove synthetic speech.",
        },
        {
            "id": "audio-whisper-asr",
            "domain": "audio",
            "kind": "pretrained_ml_model",
            "status": "AVAILABLE" if whisper_configured else "MODEL_UNAVAILABLE",
            "model_version": settings.whisper_model or "unconfigured",
            "capabilities": ["Speech-to-text transcription & segment timestamps"],
            "limitations": "Requires THADAM_WHISPER_MODEL and openai-whisper or faster-whisper package.",
        },
        {
            "id": "audio-spoof-classifier",
            "domain": "audio",
            "kind": "pretrained_ml_model",
            "status": "AVAILABLE" if audio_configured else "MODEL_UNAVAILABLE",
            "model_version": settings.audio_model_path or "unconfigured",
            "capabilities": ["Synthetic speech detection (ASVspoof/Wav2Vec2 compatible adapter)"],
            "limitations": "Requires THADAM_AUDIO_MODEL_PATH pointing to licensed ASVspoof-compatible weights.",
        },
        {
            "id": "claim-verification-engine",
            "domain": "claims",
            "kind": "hybrid_retrieval_nlp",
            "status": "AVAILABLE",
            "model_version": "thadam-claim-v2",
            "capabilities": [
                "atomic claim decomposition",
                "entity/date/location/quantity extraction",
                "SQLite FTS5 / SQL evidence retrieval",
                "optional Wikipedia & Google Fact Check adapters",
                "optional structured LLM evidence synthesis" if llm_configured else "deterministic evidence synthesis",
            ],
            "limitations": "External search requires THADAM_ENABLE_EXTERNAL_SEARCH=true (and optional API key).",
        },
        {
            "id": "social-propagation-networkx",
            "domain": "propagation",
            "kind": "graph_analytics",
            "status": "AVAILABLE",
            "model_version": "thadam-propagation-v2",
            "capabilities": [
                "NetworkX greedy modularity community detection",
                "PageRank / betweenness / degree centrality",
                "diffusion depth, cascade paths & burst anomaly scoring",
            ],
            "limitations": "Elevated coordination indicators are not proof of bots or malicious intent.",
        },
        {
            "id": "media-provenance-c2pa",
            "domain": "provenance",
            "kind": "cryptographic_and_metadata_inspection",
            "status": "AVAILABLE" if (_pkg_available("c2pa") or trust_store_ok) else "PARTIAL_METADATA_ONLY",
            "model_version": "thadam-provenance-v2",
            "capabilities": [
                "JUMBF / C2PA box scanning",
                "XMP / EXIF edit history parsing",
                "X.509 certificate chain inspection",
            ],
            "limitations": "Missing C2PA credentials do not prove manipulation; full signature trust requires THADAM_C2PA_TRUST_STORE or c2pa-python.",
        },
    ]


def get_runtime_dependencies() -> dict[str, Any]:
    return {
        "ffmpeg": bool(shutil.which("ffmpeg")),
        "ffprobe": bool(shutil.which("ffprobe")),
        "pillow": _pkg_available("PIL"),
        "opencv": _pkg_available("cv2"),
        "c2pa_python": _pkg_available("c2pa"),
        "whisper": _pkg_available("whisper") or _pkg_available("faster_whisper"),
        "pyannote": _pkg_available("pyannote.audio"),
        "external_search_enabled": settings.enable_external_search,
        "google_factcheck_configured": bool(settings.google_factcheck_api_key),
        "llm_configured": bool(settings.llm_api_url and settings.llm_model),
        "device": get_device_info(),
    }


_VISUAL_PIPELINE_CACHE: dict[str, Any] = {}
_AI_LABEL_TOKENS = ("artificial", "ai", "fake", "synthetic", "deepfake", "generated", "manipulated")


def _extract_ai_probability(predictions: list[dict[str, Any]]) -> float | None:
    if not predictions:
        return None
    ai_scores = [
        float(p.get("score", 0.0))
        for p in predictions
        if any(tok in str(p.get("label", "")).lower() for tok in _AI_LABEL_TOKENS)
    ]
    if ai_scores:
        return round(min(1.0, max(ai_scores)), 4)
    # If only real/human labels are present, invert the top real score
    top_label = str(predictions[0].get("label", "")).lower()
    top_score = float(predictions[0].get("score", 0.0))
    if any(tok in top_label for tok in ("real", "human", "authentic", "natural", "original")):
        return round(max(0.0, 1.0 - top_score), 4)
    return round(top_score, 4)


def run_visual_classifier_adapter(image_paths: list[Path]) -> dict[str, Any]:
    """Execute configured pretrained visual deepfake classifier or return MODEL_UNAVAILABLE."""
    model_id = settings.visual_model_path or settings.visual_hf_model
    device_info = get_device_info()
    preprocessing = {"resize_rgb": True, "max_frames_sampled": 8, "device": device_info["device"]}
    if not model_id:
        return {
            "status": "MODEL_UNAVAILABLE",
            "model_name": None,
            "model_version": None,
            "score": None,
            "preprocessing": preprocessing,
            "confidence_interpretation": "No pretrained visual manipulation classifier is configured.",
            "limitations": "Set THADAM_VISUAL_MODEL_PATH or THADAM_VISUAL_HF_MODEL with licensed weights to enable.",
        }
    if settings.visual_model_path and not Path(settings.visual_model_path).exists():
        return {
            "status": "MODEL_UNAVAILABLE",
            "model_name": settings.visual_model_path,
            "model_version": "missing",
            "score": None,
            "preprocessing": preprocessing,
            "confidence_interpretation": "Configured local model path does not exist on disk.",
            "limitations": "Verify THADAM_VISUAL_MODEL_PATH.",
        }
    try:
        from PIL import Image  # type: ignore
        from transformers import pipeline  # type: ignore

        device_arg = 0 if device_info["device"] == "cuda" else -1
        cache_key = f"{model_id}:{device_arg}"
        clf = _VISUAL_PIPELINE_CACHE.get(cache_key)
        if clf is None:
            clf = pipeline(
                "image-classification",
                model=model_id,
                device=device_arg,
            )
            _VISUAL_PIPELINE_CACHE[cache_key] = clf

        preds = []
        ai_probs: list[float] = []
        for img_path in image_paths[:8]:
            with Image.open(img_path) as im:
                res = clf(im.convert("RGB"))
            top_preds = res[:3] if isinstance(res, list) else []
            ai_prob = _extract_ai_probability(top_preds)
            if ai_prob is not None:
                ai_probs.append(ai_prob)
            preds.append({"file": img_path.name, "predictions": top_preds, "ai_probability": ai_prob})

        avg_ai_prob = round(sum(ai_probs) / len(ai_probs), 4) if ai_probs else None
        top_pred_label = preds[0]["predictions"][0]["label"] if preds and preds[0]["predictions"] else None
        return {
            "status": "EXECUTED",
            "model_name": model_id,
            "model_version": "transformers-pipeline",
            "score": avg_ai_prob,
            "predicted_label": top_pred_label,
            "is_ai_generated": bool(avg_ai_prob is not None and avg_ai_prob >= 0.5),
            "frame_predictions": preds,
            "preprocessing": preprocessing,
            "confidence_interpretation": "Model score reflects probability of AI-generated or manipulated imagery.",
            "limitations": "Deepfake classifiers degrade under heavy recompression and unseen generators.",
        }
    except Exception as exc:
        return {
            "status": "MODEL_UNAVAILABLE",
            "model_name": model_id,
            "model_version": "load_error",
            "score": None,
            "preprocessing": preprocessing,
            "confidence_interpretation": f"Configured model could not run: {str(exc)[:200]}",
            "limitations": "Ensure Pillow, torch, transformers, and valid local weights are available.",
        }


def run_audio_spoof_classifier_adapter(audio_path: Path) -> dict[str, Any]:
    """Execute configured pretrained synthetic-speech classifier or return MODEL_UNAVAILABLE."""
    model_id = settings.audio_model_path
    device_info = get_device_info()
    preprocessing = {"target_sample_rate_hz": 16000, "device": device_info["device"]}
    if not model_id:
        return {
            "status": "MODEL_UNAVAILABLE",
            "model_name": None,
            "model_version": None,
            "score": None,
            "preprocessing": preprocessing,
            "confidence_interpretation": "No pretrained synthetic-speech classifier is configured.",
            "limitations": "Set THADAM_AUDIO_MODEL_PATH with licensed ASVspoof-compatible weights to enable.",
        }
    if not Path(model_id).exists():
        return {
            "status": "MODEL_UNAVAILABLE",
            "model_name": model_id,
            "model_version": "missing",
            "score": None,
            "preprocessing": preprocessing,
            "confidence_interpretation": "Configured audio model path does not exist on disk.",
            "limitations": "Verify THADAM_AUDIO_MODEL_PATH.",
        }
    try:
        from transformers import pipeline  # type: ignore

        device_arg = 0 if device_info["device"] == "cuda" else -1
        clf = pipeline("audio-classification", model=model_id, local_files_only=True, device=device_arg)
        res = clf(str(audio_path))
        top = res[0] if isinstance(res, list) and res else {}
        return {
            "status": "EXECUTED",
            "model_name": model_id,
            "model_version": "transformers-audio-classification",
            "score": float(top.get("score")) if top.get("score") is not None else None,
            "predictions": res[:3] if isinstance(res, list) else [],
            "preprocessing": preprocessing,
            "confidence_interpretation": "Synthetic-speech probability reflects training corpus only; vulnerable to codec shift.",
            "limitations": "Verify against independent acoustic/provenance evidence.",
        }
    except Exception as exc:
        return {
            "status": "MODEL_UNAVAILABLE",
            "model_name": model_id,
            "model_version": "load_error",
            "score": None,
            "preprocessing": preprocessing,
            "confidence_interpretation": f"Configured audio model could not run: {str(exc)[:200]}",
            "limitations": "Ensure transformers, torch, and audio decoding libraries are installed.",
        }


def run_whisper_transcription_adapter(audio_path: Path) -> dict[str, Any]:
    """Run Whisper / faster-whisper ASR if configured, otherwise report MODEL_UNAVAILABLE."""
    if not settings.whisper_model:
        return {
            "status": "MODEL_UNAVAILABLE",
            "model_name": None,
            "transcript": None,
            "segments": [],
            "limitations": "Set THADAM_WHISPER_MODEL (e.g. 'base') and install openai-whisper or faster-whisper.",
        }
    try:
        import whisper as _w  # type: ignore

        model = _w.load_model(settings.whisper_model)
        res = model.transcribe(str(audio_path))
        segs = [
            {"start": round(float(s["start"]), 2), "end": round(float(s["end"]), 2), "text": s["text"].strip()}
            for s in (res.get("segments") or [])[:100]
        ]
        return {
            "status": "EXECUTED",
            "model_name": f"whisper:{settings.whisper_model}",
            "transcript": res.get("text", "").strip(),
            "language": res.get("language"),
            "segments": segs,
            "limitations": "ASR accuracy degrades with background noise, accents, or overlapping speech.",
        }
    except Exception:
        try:
            from faster_whisper import WhisperModel  # type: ignore

            fw = WhisperModel(settings.whisper_model, device=get_device_info()["device"])
            seg_iter, info = fw.transcribe(str(audio_path))
            segs = []
            texts = []
            for s in seg_iter:
                txt = s.text.strip()
                texts.append(txt)
                segs.append({"start": round(float(s.start), 2), "end": round(float(s.end), 2), "text": txt})
            return {
                "status": "EXECUTED",
                "model_name": f"faster-whisper:{settings.whisper_model}",
                "transcript": " ".join(texts).strip(),
                "language": getattr(info, "language", None),
                "segments": segs[:100],
                "limitations": "ASR accuracy degrades with background noise, accents, or overlapping speech.",
            }
        except Exception as exc:
            return {
                "status": "MODEL_UNAVAILABLE",
                "model_name": settings.whisper_model,
                "transcript": None,
                "segments": [],
                "limitations": f"Whisper runtime unavailable: {str(exc)[:180]}",
            }


def run_llm_claim_synthesis(claim_text: str, evidence_items: list[dict[str, Any]]) -> dict[str, Any]:
    """Optional structured LLM synthesis when THADAM_LLM_API_URL and THADAM_LLM_MODEL are configured."""
    if not settings.llm_api_url or not settings.llm_model:
        return {"status": "UNCONFIGURED"}
    valid_ids = {str(item.get("evidence_id")) for item in evidence_items if item.get("evidence_id")}
    prompt = {
        "claim": claim_text,
        "evidence": evidence_items[:8],
        "instructions": (
            "Return strict JSON with keys: verdict (one of SUPPORTED, CONTRADICTED, PARTIALLY_SUPPORTED, "
            "MISLEADING, UNVERIFIED, INSUFFICIENT_EVIDENCE), rationale, cited_evidence_ids (must be a subset of provided evidence_ids), "
            "conflicts_noted (list of strings). Never invent evidence IDs."
        ),
    }
    headers = {"Content-Type": "application/json"}
    if settings.llm_api_key:
        headers["Authorization"] = f"Bearer {settings.llm_api_key}"
    try:
        endpoint = settings.llm_api_url.rstrip("/")
        if not endpoint.endswith("/chat/completions"):
            endpoint += "/chat/completions"
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(
                endpoint,
                headers=headers,
                json={
                    "model": settings.llm_model,
                    "temperature": 0.0,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": "You are a forensic claim verification synthesizer. Output valid JSON only."},
                        {"role": "user", "content": json.dumps(prompt)},
                    ],
                },
            )
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            parsed = StructuredClaimSynthesis.model_validate_json(content)
            # Enforce citation grounding: strip any hallucinated IDs
            parsed.cited_evidence_ids = [eid for eid in parsed.cited_evidence_ids if eid in valid_ids]
            return {"status": "EXECUTED", "model": settings.llm_model, "synthesis": parsed.model_dump()}
    except Exception as exc:
        return {"status": "ERROR", "model": settings.llm_model, "error": str(exc)[:200]}


_NLI_PIPELINE_CACHE: dict[str, Any] = {}
_DEFAULT_NLI_MODEL = "MoritzLaurer/DeBERTa-v3-base-mnli-fever-anli"


def run_nli_stance_adapter(premise: str, hypothesis: str, model_id: str = _DEFAULT_NLI_MODEL) -> dict[str, Any]:
    """Score entailment/contradiction/neutral between an evidence premise and a claim hypothesis."""
    if not premise.strip() or not hypothesis.strip():
        return {"status": "SKIPPED", "stance": "neutral", "score": 0.0, "model_name": model_id}
    try:
        from transformers import pipeline  # type: ignore

        device_info = get_device_info()
        device_arg = 0 if device_info["device"] == "cuda" else -1
        cache_key = f"{model_id}:{device_arg}"
        nli = _NLI_PIPELINE_CACHE.get(cache_key)
        if nli is None:
            nli = pipeline("text-classification", model=model_id, device=device_arg, top_k=None)
            _NLI_PIPELINE_CACHE[cache_key] = nli

        res = nli({"text": premise[:1000], "text_pair": hypothesis[:500]})
        scores_list = res[0] if isinstance(res, list) and res and isinstance(res[0], list) else res
        label_scores = {str(item["label"]).lower(): round(float(item["score"]), 4) for item in scores_list}
        entail = label_scores.get("entailment", 0.0)
        contra = label_scores.get("contradiction", 0.0)
        neut = label_scores.get("neutral", 0.0)

        if entail >= 0.55 and entail > contra:
            stance = "supports"
            top_score = entail
        elif contra >= 0.55 and contra > entail:
            stance = "contradicts"
            top_score = contra
        else:
            stance = "neutral"
            top_score = max(neut, entail, contra)

        return {
            "status": "EXECUTED",
            "model_name": model_id,
            "stance": stance,
            "score": top_score,
            "scores": {"entailment": entail, "contradiction": contra, "neutral": neut},
        }
    except Exception as exc:
        return {
            "status": "MODEL_UNAVAILABLE",
            "model_name": model_id,
            "stance": "neutral",
            "score": 0.0,
            "error": str(exc)[:200],
        }


_AI_TEXT_PIPELINE_CACHE: dict[str, Any] = {}
_DEFAULT_AI_TEXT_MODEL = "openai-community/roberta-base-openai-detector"


def run_ai_text_detector_adapter(text: str, model_id: str = _DEFAULT_AI_TEXT_MODEL) -> dict[str, Any]:
    """Detect whether a text passage is AI-generated (ChatGPT/LLM) or human-written."""
    cleaned = (text or "").strip()
    if len(cleaned) < 20:
        return {"status": "SKIPPED", "is_ai_generated": None, "ai_probability": None, "model_name": model_id}
    try:
        from transformers import pipeline  # type: ignore

        device_info = get_device_info()
        device_arg = 0 if device_info["device"] == "cuda" else -1
        cache_key = f"{model_id}:{device_arg}"
        clf = _AI_TEXT_PIPELINE_CACHE.get(cache_key)
        if clf is None:
            clf = pipeline("text-classification", model=model_id, device=device_arg, top_k=None)
            _AI_TEXT_PIPELINE_CACHE[cache_key] = clf

        res = clf(cleaned[:1500])
        scores_list = res[0] if isinstance(res, list) and res and isinstance(res[0], list) else res
        label_scores = {str(item["label"]).lower(): float(item["score"]) for item in scores_list}
        ai_prob = label_scores.get("chatgpt", label_scores.get("fake", label_scores.get("ai", 0.0)))
        ai_prob = round(ai_prob, 4)
        return {
            "status": "EXECUTED",
            "model_name": model_id,
            "ai_probability": ai_prob,
            "is_ai_generated": ai_prob >= 0.5,
            "scores": label_scores,
        }
    except Exception as exc:
        return {
            "status": "MODEL_UNAVAILABLE",
            "model_name": model_id,
            "is_ai_generated": None,
            "ai_probability": None,
            "error": str(exc)[:200],
        }
