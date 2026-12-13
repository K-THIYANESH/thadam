# THADAM AI Model & Forensic Adapter Catalog

THADAM enforces strict separation between **deterministic forensic signal processing**, **heuristic indicators**, and **trained AI/ML model inference**. No heuristic is ever presented as a trained neural network, and unconfigured model adapters explicitly return `MODEL_UNAVAILABLE`.

## 1. Visual Forensics Adapters

| Adapter ID | Purpose | Supported Backends | License / Weights Status | Limitations |
|---|---|---|---|---|
| `visual-deterministic-v1` | Magic bytes, EXIF inspection, ELA (JPEG), Laplacian noise/blur, FFT resampling, ORB copy-move indicator, OpenCV Haar face count (if installed) | Built-in (`Pillow` / `numpy` / `scipy` / optional `cv2`) | Apache-2.0 / BSD (always available for signal checks) | Deterministic signals only; **cannot** prove authenticity or deepfake manipulation. |
| `visual-deepfake-vit-onnx` / `visual-deepfake-hf` | Spatial deepfake / AI-generated face/frame classification | Configurable local PyTorch / HuggingFace / ONNX model path (`THADAM_VISUAL_MODEL_PATH` or `THADAM_VISUAL_HF_MODEL`) | **Requires user-configured licensed weights** (e.g., FaceForensics++ / DFDC-trained checkpoints). Returns `MODEL_UNAVAILABLE` if unset. | Benchmark performance (e.g., FF++) degrades under heavy social media recompression, unseen generators, and occlusion. |

## 2. Audio Intelligence Adapters

| Adapter ID | Purpose | Supported Backends | License / Weights Status | Limitations |
|---|---|---|---|---|
| `audio-signal-v1` | WAV/FFprobe metadata, energy-based VAD segmentation, RMS/clipping/noise-floor, spectral centroid & spectrogram generation, spectral hash fingerprint | Built-in (`wave` / `numpy` / `scipy`, optional `ffmpeg`/`ffprobe`) | Built-in | Signal properties only; spectrogram/noise patterns do **not** prove synthetic speech. |
| `audio-whisper-asr` | Speech-to-text transcription & timestamp alignment | Configurable `openai-whisper` / `faster-whisper` / HF Whisper (`THADAM_WHISPER_MODEL`) | Optional dependency & model weights; returns `MODEL_UNAVAILABLE` if unconfigured. | Accuracy degrades on noisy, overlapping, or non-native speech. |
| `audio-spoof-classifier` | Synthetic / cloned voice classification | Configurable PyTorch / HF audio classification checkpoint (`THADAM_AUDIO_MODEL_PATH`) | **Requires user-configured licensed weights** (e.g., ASVspoof-compatible checkpoint). Returns `MODEL_UNAVAILABLE` if unset. | Vulnerable to codec mismatch and unseen TTS/VC architectures. |

## 3. Claim Verification & NLP Adapters

| Adapter ID | Purpose | Supported Backends | License / Weights Status | Limitations |
|---|---|---|---|---|
| `claim-lexical-fts5-v1` | Claim decomposition, entity/date/quantity extraction, SQLite FTS5 / SQL evidence retrieval | Built-in | Built-in | Local retrieval is bounded by stored evidence corpus; lexical matching can miss paraphrases. |
| `search-wikipedia-v1` | Public encyclopedia context retrieval | Wikipedia REST/MediaWiki API (enabled via `THADAM_ENABLE_EXTERNAL_SEARCH=true`) | CC BY-SA 4.0 (optional network) | Secondary/encyclopedic reference; requires primary source verification for breaking news. |
| `search-factcheck-api` | Google Fact Check Tools API | `THADAM_GOOGLE_FACTCHECK_API_KEY` | Requires API key (`UNCONFIGURED` if unset) | Coverage skewed toward widely circulated English/major-language claims. |
| `llm-structured-verifier` | Optional structured claim/evidence synthesis | OpenAI-compatible / local Ollama endpoint (`THADAM_LLM_API_URL`, `THADAM_LLM_MODEL`) | Optional (`UNCONFIGURED` if unset); validated via Pydantic schemas | Must cite retrieved evidence IDs only; cannot invent citations. |

## 4. Provenance & Propagation

| Component | Implementation | Limitations |
|---|---|---|
| `provenance-c2pa-v1` | JUMBF/C2PA box detection, XMP/EXIF parsing, `cryptography` X.509 certificate verification, optional `c2pa-python` library, trust store PEM bundle (`THADAM_C2PA_TRUST_STORE`) | Absence of C2PA manifest is common due to platform metadata stripping and does **not** imply forgery. |
| `propagation-networkx-v1` | NetworkX community detection (greedy modularity), PageRank, betweenness & degree centrality, diffusion tree depth, temporal burst & coordination scoring | Coordination indicators have legitimate alternative explanations (breaking news, scheduled syndication) and never prove bot/malicious status. |

## Model Setup Instructions

To enable pretrained visual or audio deepfake inference:
1. Obtain properly licensed weights (e.g., a HuggingFace Vision Transformer deepfake detector or local `.pt`/`.safetensors` checkpoint).
2. Set `THADAM_VISUAL_MODEL_PATH=/models/visual_detector` (or `THADAM_VISUAL_HF_MODEL=...`) and `THADAM_AUDIO_MODEL_PATH=/models/audio_spoof` in `.env`.
3. Restart the backend and verify status under `GET /api/v1/system/models` or the Settings -> Model Health UI.
