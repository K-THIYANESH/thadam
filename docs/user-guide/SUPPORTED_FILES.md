# Supported Files and Limits

These limits are enforced by the THADAM backend configuration (`backend/app/core/config.py` and `backend/app/api/media.py`).

## File Size & Dimension Limits
- **Maximum file upload size**: **50 MB** (`50 * 1024 * 1024` bytes)
- **Maximum URL fetch size**: **25 MB** (`25 * 1024 * 1024` bytes)
- **Maximum image pixel count**: **40,000,000 pixels** (40 megapixels)

## Supported Media Types
- **Images**: JPG / JPEG, PNG, WEBP, GIF, BMP
- **Videos**: MP4, MOV, AVI, MKV, WEBM
- **Audio**: MP3, WAV, OGG, FLAC, M4A

## URL Submission Limitations
- URLs must use `http://` or `https://`.
- Private, local, or internal network addresses are blocked for security (SSRF protection).
- Pages that require login, paywalls, or anti-bot challenges cannot be fetched automatically.
