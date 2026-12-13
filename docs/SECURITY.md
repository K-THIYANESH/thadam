# THADAM Security Architecture & Threat Model

## Data Sensitivity Classification
THADAM processes potentially sensitive uploaded media, unverified claims, URL submissions, investigation notes, and user account credentials. All uploaded media and external URLs are treated as **untrusted data**.

## Threat Model & Controls

| Threat | Mitigation Implemented |
|---|---|
| **Unauthenticated / Unauthorized Access** | JWT access + refresh tokens, Argon2id/bcrypt password hashing, backend RBAC checks on every protected route, investigation ownership & team sharing enforcement. |
| **Malicious File Uploads / RCE** | Uploaded files are never executed. Allowlisted extensions & MIME types verified against file magic bytes; filenames sanitized; stored with random UUID prefixes outside executable paths; served with safe headers (`X-Content-Type-Options: nosniff`). |
| **Decompression Bombs / DoS** | Streaming chunked upload reader enforcing `MAX_UPLOAD_BYTES` (default 50 MB); image pixel count limit (`MAX_IMAGE_PIXELS`); per-request rate limiting middleware; bounded worker concurrency & timeouts. |
| **Path Traversal** | `Path(filename).name` stripping + strict storage root containment checks (`resolve().is_relative_to(storage_root)`). |
| **SSRF via URL Submission / Search** | Scheme allowlist (`http`, `https` only), DNS resolution check blocking loopback (`127.0.0.0/8`, `::1`), RFC1918 private ranges, link-local/cloud metadata (`169.254.0.0/16`), multicast, capped redirects, strict timeouts, and maximum response size. |
| **SQL Injection** | Parameterized SQLAlchemy ORM queries and bound parameters on FTS5 queries. |
| **XSS / Injection via Untrusted Captions** | React JSX automatic escaping, CSP & security headers (`X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`), `defusedxml` for XML/XMP parsing. |
| **Evidence Tampering** | SHA-256 content hashes on media and evidence records, chained audit log hashes (`prev_hash` + `record_hash`), HMAC-SHA256 signature on exported reports. |
| **Secret Exposure** | Environment-based secret configuration (`THADAM_SECRET_KEY`, API keys); secrets excluded from API responses, frontend bundles, and logs. |

## Deployment Hardening Checklist
1. Set a cryptographically random `THADAM_SECRET_KEY` (32+ bytes) and `THADAM_REPORT_SIGNING_KEY` in production `.env`.
2. Set `THADAM_ENV=production` to disable dev-mode auto-exposed verification tokens and restrict CORS origins to your deployed domain.
3. Run behind TLS-terminating reverse proxy (Nginx config provided in `deploy/nginx.conf`) with HSTS enabled.
4. Use PostgreSQL with encrypted connections and S3-compatible object storage with server-side encryption.
5. Schedule automated database backups via `scripts/backup_db.py` and configure retention policies.
6. Run `pip-audit` / `npm audit` in CI before releasing.
