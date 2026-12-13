# THADAM Administrator Guide

This guide is for system administrators managing THADAM deployments.

## User Management & Roles
THADAM uses role-based access control (RBAC). Users authenticate with JWT access and refresh tokens (`/api/v1/auth/login`, `/api/v1/auth/refresh`). Administrators can manage users and permissions via `/api/v1/users` and `/api/v1/teams`.

## System & Model Configuration
Configuration is loaded from environment variables prefixed with `THADAM_` (or `.env`) in `backend/app/core/config.py`:
- **Storage**: `THADAM_STORAGE_BACKEND` (`local` or `s3`), `THADAM_MAX_UPLOAD_BYTES` (default 50 MB), `THADAM_MAX_URL_FETCH_BYTES` (default 25 MB).
- **Models**: `THADAM_VISUAL_MODEL_PATH`, `THADAM_VISUAL_HF_MODEL`, `THADAM_AUDIO_MODEL_PATH`, `THADAM_WHISPER_MODEL`, `THADAM_C2PA_TRUST_STORE`.
- **External Integrations**: `THADAM_ENABLE_EXTERNAL_SEARCH`, `THADAM_GOOGLE_FACTCHECK_API_KEY`, `THADAM_LLM_API_URL`.

## Background Workers & System Health
- `THADAM_WORKER_MODE` supports `inprocess` (default) or `redis`.
- `THADAM_MAX_CONCURRENT_INVESTIGATIONS` defaults to `4`.
- `THADAM_AGENT_TIMEOUT_SECONDS` defaults to `30`.

## Security Settings
- Change `THADAM_SECRET_KEY` and `THADAM_REPORT_SIGNING_KEY` in production.
- Set `THADAM_COOKIE_SECURE=true` when serving over HTTPS.
- Configure `THADAM_CORS_ORIGINS` to match your frontend origin(s).

## Troubleshooting
- **CORS / Failed to fetch**: Ensure the frontend origin (e.g., `http://localhost:5173` or `http://localhost:5174`) is included in `THADAM_CORS_ORIGINS`.
- **Backend tests**: Run `python -m pytest -q` inside `backend/`.
- **Frontend build**: Run `npm run build` inside `frontend/`.
