# THADAM
**Autonomous Media Integrity & Misinformation Intelligence Platform**  
*Detect. Investigate. Correlate. Verify. Respond.*

THADAM is a local-first, evidence-led media investigation workbench. It treats media authenticity, claim truthfulness, provenance, and propagation as independent questions. It includes a SimuSocial environment with ten deterministic scenarios, 48 accounts, and 180 posts; a persistent SQLite case store; five concurrent specialist analyses plus a typed report agent; a bounded orchestrator; SQLite FTS5 evidence retrieval; NetworkX-based propagation metrics; SHA-256 evidence/media hashing; frame sampling and optional face detection; report versioning; selective re-investigation; SimuSocial start/pause/resume/speed controls, likes, reposts and injection; and a React dashboard.

## Important capability boundaries

This distribution is a working research/demo product, not a validated production deepfake detector. It does **not** bundle a pretrained visual manipulation classifier, synthetic-audio classifier, Whisper model weights, or C2PA trust store. The visual and synthetic-audio model adapters explicitly return `MODEL_UNAVAILABLE`. FFmpeg/ffprobe can probe media and sample video frames when installed; OpenCV can optionally count faces and compute frame-level descriptive signals. These are not manipulation predictions. SHA-256 hashes prove byte identity only. No real-world accuracy is claimed.

The local evidence corpus is explicitly marked as synthetic training/demo fixture material. Scenario-specific fixture evidence is isolated to its scenario and never represented as an independently verified real-world source. It is not a real source for adjudicating current events. Manual evidence must be independently verified by a human analyst. Synthetic scenario ground truth is isolated under `data/evaluation/` and is not passed to inference agents.

## Active AI Models & Layman-First UI

- **AI Image Detection (`Visual Forensics`)**: Configured with `Ateeqq/ai-vs-human-image-detector` by default (cached in-memory via `transformers` + `torch`), alongside deterministic EXIF/ELA/noise/copy-move checks.
- **NLI Claim Verification (`Claim Verification`)**: Uses `MoritzLaurer/DeBERTa-v3-base-mnli-fever-anli` to score entailment, contradiction, and neutral stance against retrieved evidence while preserving `CONFLICTING_EVIDENCE` and `INSUFFICIENT_EVIDENCE`.
- **Safe URL & Provenance Inspection**: `ssrf.py` provides `extract_webpage_metadata` for safe HTML title/author/date/media extraction, paired with C2PA/JUMBF/XMP inspection in `Media Provenance`.
- **Plain-Language Results + Technical Details Dropdown**: The main UI presents clear, everyday-language verdicts and summaries, while raw model scores, forensic metrics, and full agent traces are grouped inside the **Technical Details** dropdown.
- See [SETUP_GUIDE.md](SETUP_GUIDE.md) for step-by-step setup and [MODEL_PROMPTS.txt](MODEL_PROMPTS.txt) for modality upgrade prompts.

## Architecture

- `frontend/`: React + TypeScript + Vite dashboard.
- `backend/`: FastAPI, SQLAlchemy, SQLite, typed investigation and evidence records.
- `backend/app/agents/`: Visual Forensics, Audio Intelligence, Claim Verification, Social Propagation, Media Provenance, Response & Report.
- `backend/app/services/engine.py`: concurrent specialist execution, state transitions, evidence persistence, correlation, immutable report versions, audit events.
- `data/synthetic/`: seeded SimuSocial fixtures.
- `data/evaluation/ground_truth.json`: evaluation-only labels, excluded from runtime inference.
- `scripts/`: deterministic generator and validation.

## Quick start

### Requirements
- Python 3.11+
- Node.js 20+
- npm

### 1. Backend

```bash
cd backend
python -m venv .venv
# Windows PowerShell: .venv\\Scripts\\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
# Optional: install requirements-media.txt for OpenCV face/frame inspection
uvicorn app.main:app --reload --port 8000
```

The backend creates `thadam.db` automatically and seeds 48 accounts, 180 posts, ten scenarios, and clearly labeled synthetic evidence fixtures. API docs: http://localhost:8000/docs

### 2. Frontend (second terminal)

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. The default API endpoint is `http://localhost:8000/api`. Override with `VITE_API_URL` if needed.

### 3. Dataset tools

```bash
python scripts/generate_dataset.py
python scripts/validate_dataset.py
```

### 4. Tests

```bash
cd backend
pytest -q
```

## Main API routes

- `GET /api/health`, `/api/dashboard`, `/api/feed`, `/api/scenarios`
- `POST /api/investigations`, `GET /api/investigations`, `GET /api/investigations/{id}`
- `POST /api/investigations/{id}/evidence`, `POST /api/investigations/{id}/reinvestigate`
- `GET /api/evidence`, `/api/graph`, `/api/analytics`
- `POST /api/simulation/start`, `/pause`, `/resume`, `/tick`, `/reset`, `/inject`; `POST /api/posts/{id}/engage`; `POST /api/evaluate`; `POST /api/upload`, `GET /api/media/{id}`
- `POST /api/upload` (50 MB limit, allowlisted video/audio types)

## Investigation behavior

The orchestrator creates a case and executes independent specialist functions concurrently with a bounded worker pool and per-future timeout. Each execution persists status, findings, uncertainty, duration, errors, and linked evidence IDs. Correlation produces separate assessments; it does not average unrelated model scores. Every evidence observation is hashed with SHA-256. A new manual evidence record can trigger a selective rerun and creates a new immutable report version while preserving prior reports.

## Safety and interpretation

- Do not interpret synchronized posting as proof that an account is a bot or malicious.
- Do not treat missing C2PA credentials as proof of forgery.
- Do not treat a false caption as proof that its video is manipulated.
- Do not treat an authentic video as proof that its claim is true.
- No automated content deletion, account suspension, or public accusations.
- Uploaded content is stored as data; it is never executed.

## Known limitations / next integrations

1. Configure a compatible, licensed visual manipulation model adapter and weights to move beyond `MODEL_UNAVAILABLE`.
2. Add a synthetic-speech detector and optional Whisper installation for transcription.
3. Integrate C2PA verification with a maintained trust store and certificate validation policy.
4. Replace the starter local lexical retrieval with an FTS5-backed evidence index and optionally embeddings after corpus growth.
5. Add authentication, role-based access, retention controls, malware scanning, and deployment hardening before exposing the service beyond localhost.
6. The current graph UI visualizes a bounded scenario network; deeper community detection and temporal centrality can be added as a separate analysis module.

## License
Source code is provided for evaluation and further development. Synthetic fixtures are generated for demonstration and do not represent real people or real events.


## User Documentation

- [User Manual](docs/user-guide/USER_MANUAL.md)
- [Quick Start Guide](docs/user-guide/QUICK_START.md)
- [Understanding Results](docs/user-guide/UNDERSTANDING_RESULTS.md)
- [Supported Files & Limits](docs/user-guide/SUPPORTED_FILES.md)
- [FAQ](docs/user-guide/FAQ.md)
- [Administrator Guide](docs/user-guide/ADMIN_GUIDE.md)
