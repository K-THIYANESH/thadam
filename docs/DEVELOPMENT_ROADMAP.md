# THADAM Development Roadmap

Derived from the repository audit in [IMPLEMENTATION_STATUS.md](file:///C:/Users/kavij/OneDrive/Documents/thadam/docs/IMPLEMENTATION_STATUS.md).

## Phase 1 — Audit and Stabilization
- Inspect entire codebase, runtime tools, and test suite.
- Produce baseline architectural, status, roadmap, API, security, model catalog, and deployment docs.
- Verify baseline `pytest` and frontend `vite build`.

## Phase 2 — Backend, Auth & Database Foundations
- Introduce `pydantic-settings` configuration supporting SQLite (dev) and PostgreSQL (prod).
- Configure Alembic migrations and expand SQLAlchemy models: `User`, `Organization`, `Team`, `TeamMember`, `RefreshToken`, `PasswordResetToken`, `EmailVerificationToken`, `Investigation` (full lifecycle, title, description, category, priority, assignee, URL, claims), `InvestigationNote`, `FindingReview`, `Notification`, `ModelRegistryEntry`, `EvaluationDataset`, `EvaluationRun`, `ReportVersion` (with signature/hash).
- Implement Argon2/bcrypt password hashing, JWT access + refresh tokens, email verification & password reset flows (with dev token/SMTP adapter), RBAC (`platform_admin`, `org_admin`, `investigator`, `analyst`, `researcher`, `viewer`), team investigation sharing, and security audit logs.
- Version API under `/api/v1/*` while maintaining `/api/*` compatibility where practical.

## Phase 3 — Media Ingestion, Storage & Evidence Vault
- Implement object storage abstraction (`LocalStorageBackend`, `S3CompatibleStorageBackend` interface).
- Expand `/upload` to support Images (JPEG, PNG, WebP, TIFF), Video (MP4, MOV, WebM, MKV), Audio (WAV, MP3, M4A, AAC, FLAC).
- Enforce streaming size limits, magic-byte MIME verification, decompression bomb pixel guards, SHA-256 deduplication, thumbnail generation, and safe URL ingestion with SSRF protection (private/loopback/link-local IP blocking, redirect limits, timeouts).
- Implement Evidence Vault parent/derived lineage, chain-of-custody audit hash chaining, search/pagination/filtering, and authorized media download.

## Phase 4 — Forensic Intelligence Engines
- **Visual Forensics**: EXIF/metadata inconsistency checks, Error Level Analysis (ELA), Laplacian/FFT noise & resampling analysis, ORB block/keypoint copy-move indicator detection, face detection (OpenCV/fallback), video frame sampling & temporal diff analysis, PyTorch/ONNX deepfake classifier adapter interface (`MODEL_UNAVAILABLE` when unconfigured).
- **Audio Intelligence**: WAV/RIFF & FFmpeg audio parsing, energy-based VAD segmentation, spectral centroid/rolloff/spectrogram generation, chromaprint-style spectral fingerprinting, noise floor/clipping/compression indicators, A/V sync offset inspection, Whisper / Silero VAD / synthetic speech adapter interfaces (`MODEL_UNAVAILABLE` when unconfigured).
- **Claim Verification**: Claim decomposition into atomic verifiable statements, entity/date/location/quantity extraction, pluggable external search adapters (Wikipedia, FactCheck API, GDELT/RSS/Web with SSRF guard), source credibility & publication date tracking, structured verdicts (`SUPPORTED`, `CONTRADICTED`, `PARTIALLY_SUPPORTED`, `MISLEADING`, `UNVERIFIED`, `INSUFFICIENT_EVIDENCE`), analyst override with audit trail.
- **Social Propagation**: NetworkX community detection (`greedy_modularity_communities`), centrality (`pagerank`, `betweenness`, `degree`), diffusion depth & paths, temporal velocity, coordination indicator scoring with explicit alternative explanations, JSON/CSV dataset import.
- **Media Provenance**: JUMBF/C2PA box scanner, XMP/IPTC/EXIF provenance extraction, `cryptography` X.509 trust store verification, full provenance status taxonomy, duplicate asset cross-referencing.

## Phase 5 — Multi-Agent Investigation Orchestrator
- Async background job queue (in-process `asyncio`/thread worker + optional Redis worker mode) with SSE progress streaming.
- Lifecycle state machine (`DRAFT -> SUBMITTED -> QUEUED -> PROCESSING -> UNDER_REVIEW -> COMPLETED` + `FAILED`, `CANCELLED`, `ARCHIVED`, `NEEDS_MORE_EVIDENCE`).
- Per-agent timeouts, retries, cancellation, selective agent rerun, human review & finding disposition (`CONFIRMED`, `REJECTED`, `INCONCLUSIVE`).

## Phase 6 — Dark Forensic Frontend Command Center
- Complete visual redesign into a dark forensic intelligence interface (`#070b14` / `#0c1322` palette, accessible contrast, responsive layout).
- Implement all 14 main navigation views + auth workflows (Login, Register, Password Reset, Email Verification):
  1. Overview, 2. Investigations, 3. Media Analysis, 4. Visual Forensics, 5. Audio Intelligence, 6. Claim Verification, 7. Social Intelligence, 8. Provenance, 9. Evidence Vault, 10. Reports, 11. SimuSocial, 12. Analytics, 13. Team Management, 14. Settings.
- Interactive media viewer, frame scrubber, audio waveform/spectrogram canvas, interactive force/radial propagation graph, live SSE progress, zero dead buttons.

## Phase 7 — Reports, Model Evaluation & SimuSocial
- Real PDF, DOCX, JSON, and CSV report generators built from persisted DB records with SHA-256 + HMAC integrity signatures.
- Real `scikit-learn` evaluation runner (Precision, Recall, F1, ROC-AUC, PR-AUC, confusion matrix, FP/FN analysis, dataset split/leakage checks) keeping unconfigured model metrics `null`.
- Enhanced SimuSocial scenario runner, multi-event injection, comparison, and synthetic labeling.

## Phase 8 — Security Hardening & Deployment
- Rate limiting, security headers middleware, strict CORS, secret management, backup/restore scripts, production `docker-compose.prod.yml` (PostgreSQL, Redis, MinIO, Nginx), GitHub Actions CI.

## Phase 9 — Final Validation & Delivery
- Comprehensive backend unit/integration/auth/security/API tests, frontend component/workflow tests, production Vite build, Docker verification, documentation sync, and validated ZIP archive delivery.
