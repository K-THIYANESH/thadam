# THADAM Deployment & Operations Guide

## Prerequisites

- **Local Development**: Python 3.11+, Node.js 20+, npm. Optional: `ffmpeg` & `ffprobe` for full video frame/audio codec extraction.
- **Production**: Docker 24+ & Docker Compose v2 (includes PostgreSQL 16, Redis 7, MinIO S3-compatible object storage, Backend API, Worker, Frontend + Nginx reverse proxy).

## 1. Local Development (Clean Install)

### Windows (PowerShell)
```powershell
copy .env.example .env
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```
In a second terminal:
```powershell
cd frontend
npm install
npm run dev
```

### macOS / Linux
```bash
cp .env.example .env
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```
In a second terminal:
```bash
cd frontend
npm install
npm run dev
```

Or use the convenience scripts `start-backend.bat` / `start-backend.sh` and `start-frontend.bat` / `start-frontend.sh`.

## 2. Docker Compose (Development & Production)

### Development Stack
```bash
docker compose up --build
```
- Frontend: `http://localhost:5173`
- Backend API & Docs: `http://localhost:8000/docs`

### Production Stack
```bash
cp .env.example .env
# Edit .env: set THADAM_ENV=production, strong THADAM_SECRET_KEY, POSTGRES_PASSWORD, MINIO credentials
docker compose -f docker-compose.prod.yml up -d --build
```
The production stack runs:
- `postgres`: PostgreSQL 16 with persistent volume
- `redis`: Redis 7 for async job coordination & rate limiting
- `minio`: S3-compatible object storage for uploaded media & thumbnails
- `api`: FastAPI + Gunicorn/Uvicorn workers (runs Alembic migrations on startup)
- `worker`: Dedicated background investigation processor
- `nginx`: TLS-ready reverse proxy serving built React static assets and proxying `/api/`

## 3. Database Migrations, Backup & Restore

- Run migrations: `cd backend && alembic upgrade head`
- Create backup: `python scripts/backup_db.py --output backups/`
- Restore backup: `python scripts/restore_db.py --input backups/<archive>`

## 4. HTTPS / Reverse Proxy Guidance

Terminate TLS at Nginx (or cloud load balancer) using Let's Encrypt / ACME certificates. Ensure `X-Forwarded-Proto: https` and `X-Forwarded-For` headers are passed to FastAPI, and set `THADAM_CORS_ORIGINS` to your HTTPS origin.
