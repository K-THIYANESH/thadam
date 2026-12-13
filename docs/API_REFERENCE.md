# THADAM API Reference

Base URL: `/api/v1` (with `/api` compatibility aliases for core endpoints).  
Interactive OpenAPI / Swagger UI is served at `/docs` and ReDoc at `/redoc`.

## Health & System
- `GET /api/health` / `GET /api/v1/health` — Database connectivity, configured storage/queue mode, runtime tool (`ffmpeg`, `ffprobe`, `tesseract`, `c2pa`) and model adapter status.
- `GET /api/v1/system/models` — Detailed model adapter registry, device info (CPU/CUDA), weights availability, and licensing notes.
- `GET /api/v1/system/audit-logs` — Security and system audit logs (Admin only).

## Authentication & Users (`/api/v1/auth`, `/api/v1/users`)
- `POST /api/v1/auth/register` — Register user account; generates email verification token.
- `POST /api/v1/auth/login` — Authenticate with email/username & password; returns access + refresh JWTs.
- `POST /api/v1/auth/refresh` — Rotate refresh token and issue new access token.
- `POST /api/v1/auth/logout` — Revoke active session / refresh token.
- `POST /api/v1/auth/verify-email` — Verify email with verification token.
- `POST /api/v1/auth/forgot-password` — Request password reset token.
- `POST /api/v1/auth/reset-password` — Reset password using token.
- `GET /api/v1/auth/me` — Current user profile & active permissions.
- `PATCH /api/v1/auth/me` — Update current user profile or password.
- `GET /api/v1/users` — List users (Admin / Org Admin).
- `PATCH /api/v1/users/{user_id}` — Update role or active status (Admin).

## Organizations & Teams (`/api/v1/teams`)
- `GET /api/v1/teams` — List organizations and teams visible to user.
- `POST /api/v1/teams` — Create team (Org Admin / Platform Admin).
- `POST /api/v1/teams/{team_id}/members` — Add or update team member.
- `DELETE /api/v1/teams/{team_id}/members/{user_id}` — Remove team member.

## Investigations (`/api/v1/investigations`)
- `POST /api/v1/investigations` — Create investigation (Draft or Submitted/Queued) from post, uploaded media, URL, and/or textual claims.
- `GET /api/v1/investigations` — Paginated, filterable, sortable list of investigations accessible to the user.
- `GET /api/v1/investigations/{inv_id}` — Full investigation detail, agents, evidence, claims, notes, finding reviews, reports, timeline.
- `PATCH /api/v1/investigations/{inv_id}` — Update title, description, category, priority, assignee, team sharing.
- `POST /api/v1/investigations/{inv_id}/transition` — Lifecycle state transitions (`submit`, `start`, `pause`, `resume`, `cancel`, `retry`, `archive`, `reopen`, `complete`, `needs_evidence`), with optional `resume_from_checkpoint`.
- `GET /api/v1/investigations/{inv_id}/stream` — Server-Sent Events (SSE) progress stream with per-agent execution states.
- `WS /api/v1/investigations/{inv_id}/ws` — WebSocket progress stream for asynchronous investigation & agent states.
- `POST /api/v1/investigations/{inv_id}/media` — Attach uploaded media asset to an existing investigation.
- `POST /api/v1/investigations/{inv_id}/evidence` — Attach manual evidence or URL evidence.
- `POST /api/v1/investigations/{inv_id}/reinvestigate` — Selective or full agent re-execution.
- `POST /api/v1/investigations/{inv_id}/notes` — Add analyst note.
- `POST /api/v1/investigations/{inv_id}/reviews` — Mark finding as `CONFIRMED`, `REJECTED`, or `INCONCLUSIVE`.
- `POST /api/v1/investigations/{inv_id}/claims/{claim_id}/override` — Analyst claim verdict override with audit reason.

## Media Ingestion (`/api/v1/media`, `/api/upload`)
- `POST /api/upload` / `POST /api/v1/media/upload` — Streaming upload with magic-byte MIME validation, size limits, SHA-256 deduplication, and thumbnail extraction.
- `POST /api/v1/media/fetch-url` — Controlled URL ingestion with SSRF validation.
- `GET /api/media/{media_id}` — Authorized media download/stream.
- `GET /api/v1/media/{media_id}/thumbnail` — Thumbnail preview for images/videos.
- `GET /api/v1/media` — List stored media assets with retention metadata.

## Forensics, Claims, Propagation, Provenance
- `POST /api/v1/forensics/visual/{media_id}` — Standalone visual forensics inspection.
- `POST /api/v1/forensics/audio/{media_id}` — Standalone audio intelligence inspection.
- `POST /api/v1/claims/verify` — Standalone claim decomposition and verification.
- `GET /api/v1/graph` / `POST /api/v1/propagation/analyze` — NetworkX community, centrality, and diffusion analysis (SimuSocial or user-supplied authorized dataset).
- `POST /api/v1/provenance/inspect/{media_id}` — C2PA/JUMBF/XMP/X.509 provenance inspection.

## Evidence & Reports
- `GET /api/v1/evidence` — Searchable, paginated Evidence Vault (SQLite FTS5 / SQL LIKE).
- `GET /api/v1/evidence/{ev_id}/export` — Export evidence record and custody timeline.
- `GET /api/v1/reports` — List accessible investigation report versions and HMAC verification status.
- `POST /api/v1/investigations/{inv_id}/reports` — Generate a new versioned, HMAC-signed report snapshot from persisted DB records.
- `GET /api/v1/investigations/{inv_id}/reports/{version}` — Structured JSON report preview.
- `GET /api/v1/investigations/{inv_id}/reports/{version}/export` — Export report in `pdf`, `docx`, `json`, or `csv` format with SHA-256 + HMAC integrity metadata.

## SimuSocial, Analytics & Evaluation
- `GET /api/feed`, `GET /api/scenarios`, `POST /api/posts/{id}/engage`
- `GET /api/simulation/status`, `POST /api/simulation/start`, `pause`, `resume`, `tick`, `reset`, `inject`
- `GET /api/analytics`, `GET /api/v1/notifications`, `POST /api/v1/notifications/{id}/read`
- `POST /api/evaluate`, `GET /api/v1/evaluation/datasets`, `POST /api/v1/evaluation/datasets`, `POST /api/v1/evaluation/run`
