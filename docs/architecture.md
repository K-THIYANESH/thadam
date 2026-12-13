# THADAM Architecture

## Overview

THADAM is an AI-powered Media Forensics, Misinformation Intelligence, and Digital Evidence Platform designed to help investigators, journalists, researchers, and analysts evaluate suspicious media, verify factual claims, analyze social propagation networks, inspect media provenance, and generate explainable, traceable evidence reports.

## System Topology

```mermaid
flowchart TB
    UI["React + TypeScript Forensic Console"] -->|HTTPS / REST + SSE| API["FastAPI Backend (/api/v1 & /api)"]
    API --> AUTH["Auth, RBAC, Teams & Audit Middleware"]
    API --> DB[("SQLite (Dev) / PostgreSQL (Prod) + FTS5")]
    API --> OBJ["Object Storage Abstraction (Local FS / S3-Compatible)"]
    API --> QUEUE["Async Investigation Worker / Queue"]

    QUEUE --> ORCH["Multi-Agent Investigation Orchestrator"]
    ORCH --> VF["Visual Forensics Engine"]
    ORCH --> AI["Audio Intelligence Engine"]
    ORCH --> CV["Claim Verification Engine"]
    ORCH --> SP["Social Propagation Engine"]
    ORCH --> MP["Media Provenance Engine"]
    ORCH --> RR["Response & Report Engine"]

    VF --> EV["Evidence Vault & Chain-of-Custody Log"]
    AI --> EV
    CV --> EV
    SP --> EV
    MP --> EV
    RR --> REP["Versioned Reports (PDF, DOCX, JSON, CSV)"]
```

## Core Design Principles

1. **Independence of Dimensions**: Visual/audio authenticity, factual claim verification, media provenance, and social propagation are treated as independent investigative questions. A true claim can accompany manipulated media, and authentic media can accompany a false or out-of-context caption.
2. **Honest Capability Reporting**: Heuristic/signal-processing checks (EXIF, Error Level Analysis, frame sampling, spectral analysis, lexical matching) are never labeled as trained AI deepfake classifiers. Unconfigured pretrained model adapters explicitly return `MODEL_UNAVAILABLE`.
3. **Traceability & Immutability**: Every piece of evidence is SHA-256 hashed, attributed to an agent or analyst identity, linked to parent/derived assets, and persisted with timestamps and software/model versions.
4. **Defense in Depth**: All user actions enforce backend RBAC authorization, media uploads are validated via magic-byte inspection and never executed, URL submissions enforce SSRF protections, and audit logs record state transitions and security events.

## Directory Structure

- `backend/app/core/`: Database engine, Alembic integration, configuration (`pydantic-settings`), security/JWT/hashing, RBAC, SQLAlchemy ORM models, audit logging.
- `backend/app/services/`: Media ingestion & object storage, investigation orchestrator, report exporter, SimuSocial engine, evaluation runner, seed service.
- `backend/app/agents/`: Specialist forensic engines (`visual_forensics`, `audio_intelligence`, `claim_verification`, `social_propagation`, `media_provenance`, `report_agent`) and model adapter registry.
- `backend/app/api/`: Modular FastAPI routers for v1 endpoints (and backward-compatible `/api/*` aliases).
- `backend/alembic/`: Database schema migration scripts.
- `frontend/src/`: Dark forensic investigator command center built with React 18, TypeScript, Vite, Recharts, and modular views/components.
- `data/`: Deterministic SimuSocial synthetic fixtures (`data/synthetic/`), isolated evaluation benchmarks (`data/evaluation/`), and manifest checksums (`data/manifests/`).
- `scripts/`: Dataset generation, validation, evaluation, and database backup/restore utilities.
