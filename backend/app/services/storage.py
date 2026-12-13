import hashlib
import os
import re
import struct
import subprocess
import shutil
import uuid
import zlib
from abc import ABC, abstractmethod
from pathlib import Path

from fastapi import HTTPException, UploadFile

from ..core.config import get_settings

settings = get_settings()

ALLOWED_MIME_TYPES: dict[str, tuple[str, set[str]]] = {
    # Images
    "image/jpeg": ("image", {".jpg", ".jpeg"}),
    "image/png": ("image", {".png"}),
    "image/webp": ("image", {".webp"}),
    "image/tiff": ("image", {".tif", ".tiff"}),
    # Video
    "video/mp4": ("video", {".mp4", ".m4v"}),
    "video/quicktime": ("video", {".mov"}),
    "video/webm": ("video", {".webm"}),
    "video/x-matroska": ("video", {".mkv"}),
    # Audio
    "audio/wav": ("audio", {".wav"}),
    "audio/x-wav": ("audio", {".wav"}),
    "audio/mpeg": ("audio", {".mp3"}),
    "audio/mp4": ("audio", {".m4a", ".mp4"}),
    "audio/x-m4a": ("audio", {".m4a"}),
    "audio/aac": ("audio", {".aac"}),
    "audio/flac": ("audio", {".flac"}),
    "audio/x-flac": ("audio", {".flac"}),
}


class StorageBackend(ABC):
    @abstractmethod
    def put_bytes(self, key: str, data: bytes) -> str:
        ...

    @abstractmethod
    def get_bytes(self, storage_path: str) -> bytes:
        ...

    @abstractmethod
    def local_path_or_none(self, storage_path: str) -> Path | None:
        ...

    @abstractmethod
    def delete(self, storage_path: str) -> None:
        ...


class LocalStorageBackend(StorageBackend):
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _safe_resolve(self, key_or_path: str) -> Path:
        candidate = Path(key_or_path)
        if not candidate.is_absolute():
            candidate = self.root / candidate
        resolved = candidate.resolve()
        if not resolved.is_relative_to(self.root):
            raise HTTPException(400, "Invalid storage path (path traversal blocked)")
        return resolved

    def put_bytes(self, key: str, data: bytes) -> str:
        clean_name = re.sub(r"[^a-zA-Z0-9._-]", "_", Path(key).name)
        target = self._safe_resolve(f"{uuid.uuid4().hex}_{clean_name}")
        target.write_bytes(data)
        return str(target)

    def get_bytes(self, storage_path: str) -> bytes:
        path = self._safe_resolve(storage_path)
        if not path.is_file():
            raise HTTPException(404, "Stored file not found")
        return path.read_bytes()

    def local_path_or_none(self, storage_path: str) -> Path | None:
        path = self._safe_resolve(storage_path)
        return path if path.is_file() else None

    def delete(self, storage_path: str) -> None:
        path = self._safe_resolve(storage_path)
        if path.is_file():
            path.unlink()


class S3StorageBackend(StorageBackend):
    """S3-compatible storage backend (MinIO / AWS S3) requiring boto3."""

    def __init__(self):
        try:
            import boto3  # type: ignore
        except ImportError as exc:
            raise RuntimeError("S3 storage backend selected but 'boto3' is not installed.") from exc
        if not settings.s3_endpoint or not settings.s3_access_key or not settings.s3_secret_key:
            raise RuntimeError("S3 storage backend requires THADAM_S3_ENDPOINT, ACCESS_KEY, and SECRET_KEY.")
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint,
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
            region_name=settings.s3_region,
        )
        self.bucket = settings.s3_bucket

    def put_bytes(self, key: str, data: bytes) -> str:
        clean_name = re.sub(r"[^a-zA-Z0-9._-]", "_", Path(key).name)
        obj_key = f"media/{uuid.uuid4().hex}_{clean_name}"
        self.client.put_object(Bucket=self.bucket, Key=obj_key, Body=data)
        return f"s3://{self.bucket}/{obj_key}"

    def get_bytes(self, storage_path: str) -> bytes:
        key = storage_path.replace(f"s3://{self.bucket}/", "", 1)
        resp = self.client.get_object(Bucket=self.bucket, Key=key)
        return resp["Body"].read()

    def local_path_or_none(self, storage_path: str) -> Path | None:
        return None

    def delete(self, storage_path: str) -> None:
        key = storage_path.replace(f"s3://{self.bucket}/", "", 1)
        self.client.delete_object(Bucket=self.bucket, Key=key)


def get_storage() -> StorageBackend:
    if settings.storage_backend == "s3":
        return S3StorageBackend()
    return LocalStorageBackend(settings.upload_path)


def detect_magic_mime(data: bytes, filename: str = "") -> str:
    """Detect media MIME type from binary file signature (magic bytes)."""
    head = data[:32]
    ext = Path(filename).suffix.lower()

    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head.startswith((b"II*\x00", b"MM\x00*")):
        return "image/tiff"
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "audio/wav"
    if head.startswith(b"fLaC"):
        return "audio/flac"
    if head.startswith(b"ID3") or (len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0):
        if ext == ".aac" or (len(head) >= 2 and head[0] == 0xFF and head[1] in (0xF1, 0xF9)):
            return "audio/aac"
        return "audio/mpeg"
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        if ext == ".mkv" or b"matroska" in data[:128].lower():
            return "video/x-matroska"
        return "video/webm"
    if len(head) >= 12 and head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in {b"qt  "} or ext == ".mov":
            return "video/quicktime"
        if brand in {b"M4A ", b"M4B ", b"mp42"} and ext == ".m4a":
            return "audio/mp4"
        return "video/mp4"
    return "application/octet-stream"


def inspect_image_dimensions(data: bytes, detected_mime: str) -> tuple[int | None, int | None]:
    """Parse width/height safely from headers without full pixel decompression."""
    if detected_mime == "image/png" and len(data) >= 24:
        w, h = struct.unpack(">II", data[16:24])
        return int(w), int(h)
    if detected_mime == "image/webp" and len(data) >= 30:
        if data[12:16] == b"VP8X" and len(data) >= 30:
            w = 1 + int.from_bytes(data[24:27], "little")
            h = 1 + int.from_bytes(data[27:30], "little")
            return w, h
    if detected_mime == "image/jpeg":
        idx = 2
        while idx + 9 < len(data):
            if data[idx] != 0xFF:
                idx += 1
                continue
            marker = data[idx + 1]
            if marker in {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB}:
                h, w = struct.unpack(">HH", data[idx + 5 : idx + 9])
                return int(w), int(h)
            if marker in {0xD8, 0xD9, 0x01} or 0xD0 <= marker <= 0xD7:
                idx += 2
            else:
                if idx + 4 > len(data):
                    break
                seg_len = struct.unpack(">H", data[idx + 2 : idx + 4])[0]
                if seg_len < 2:
                    break
                idx += 2 + seg_len
    return None, None


def validate_media_payload(data: bytes, declared_mime: str, filename: str) -> dict:
    """Validate uploaded or fetched media bytes against allowlist, magic bytes, and pixel limits."""
    if len(data) == 0:
        raise HTTPException(400, "Uploaded file is empty")
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(413, f"Maximum upload size is {settings.max_upload_bytes // (1024 * 1024)} MB")

    declared = (declared_mime or "").split(";")[0].strip().lower()
    detected = detect_magic_mime(data, filename)

    # Reject mismatched disguised executables or scripts
    if detected == "application/octet-stream":
        raise HTTPException(415, "Unsupported or unrecognized file signature; file rejected")

    if detected not in ALLOWED_MIME_TYPES:
        raise HTTPException(415, f"Unsupported detected media type: {detected}")

    if declared and declared != "application/octet-stream" and declared not in ALLOWED_MIME_TYPES:
        raise HTTPException(415, f"Unsupported declared MIME type: {declared}")

    kind, _ = ALLOWED_MIME_TYPES[detected]
    if declared and declared in ALLOWED_MIME_TYPES:
        declared_kind, _ = ALLOWED_MIME_TYPES[declared]
        if declared_kind != kind:
            raise HTTPException(415, f"MIME mismatch: declared '{declared}' does not match detected '{detected}'")

    width, height = (None, None)
    if kind == "image":
        width, height = inspect_image_dimensions(data, detected)
        if width and height and (width * height) > settings.max_image_pixels:
            raise HTTPException(413, "Image pixel dimensions exceed decompression bomb safety threshold")

    return {
        "detected_mime": detected,
        "media_kind": kind,
        "width": width,
        "height": height,
        "sha256": hashlib.sha256(data).hexdigest(),
        "size_bytes": len(data),
    }


async def read_upload_bounded(file: UploadFile, max_bytes: int | None = None) -> bytes:
    """Stream upload in chunks so oversized files never exhaust server memory."""
    cap = max_bytes or settings.max_upload_bytes
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > cap:
            raise HTTPException(413, f"Maximum upload size is {cap // (1024 * 1024)} MB")
        chunks.append(chunk)
    return b"".join(chunks)


def _encode_png(rgb_rows: list[bytes], width: int, height: int) -> bytes:
    """Pure-Python PNG encoder for generated visual/audio diagnostic thumbnails."""
    def chunk(tag: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + row for row in rgb_rows)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")


def generate_thumbnail(storage_path: str, media_kind: str, detected_mime: str, storage: StorageBackend) -> str | None:
    """Generate a safe preview thumbnail for images, videos (via ffmpeg), or audio waveforms."""
    local = storage.local_path_or_none(storage_path)
    if media_kind == "image" and local:
        try:
            from PIL import Image  # type: ignore

            with Image.open(local) as img:
                img.thumbnail((320, 320))
                import io
                buf = io.BytesIO()
                img.convert("RGB").save(buf, format="PNG")
                return storage.put_bytes("thumb.png", buf.getvalue())
        except Exception:
            if detected_mime in {"image/png", "image/jpeg", "image/webp"}:
                return storage_path
    if media_kind == "video" and local and shutil.which("ffmpeg"):
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            out = tmp.name
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", str(local), "-vf", "thumbnail,scale=320:-1", "-frames:v", "1", out],
                check=True,
                timeout=20,
                capture_output=True,
            )
            p = Path(out)
            if p.is_file() and p.stat().st_size > 0:
                return storage.put_bytes("video_thumb.png", p.read_bytes())
        except Exception:
            pass
        finally:
            try:
                os.unlink(out)
            except OSError:
                pass
    if media_kind == "audio" and local and detected_mime == "audio/wav":
        try:
            import wave
            import numpy as np

            with wave.open(str(local), "rb") as wf:
                frames = wf.readframes(min(wf.getnframes(), 48000 * 30))
                sw = wf.getsampwidth()
                ch = wf.getnchannels()
            dtype = {1: np.int8, 2: np.int16, 4: np.int32}.get(sw)
            if dtype and frames:
                arr = np.frombuffer(frames, dtype=dtype).astype(np.float32)
                if ch > 1:
                    arr = arr.reshape(-1, ch).mean(axis=1)
                w, h = 240, 80
                bins = np.array_split(np.abs(arr), w)
                peak = max(1.0, float(np.max(np.abs(arr))))
                grid = bytearray([14, 22, 40] * (w * h))
                for x, b in enumerate(bins):
                    amp = int((float(np.max(b)) / peak) * (h // 2 - 4)) if len(b) else 1
                    for y in range(h // 2 - amp, h // 2 + amp + 1):
                        off = (y * w + x) * 3
                        grid[off : off + 3] = b"\x38\xbd\xf8"
                rows = [bytes(grid[y * w * 3 : (y + 1) * w * 3]) for y in range(h)]
                return storage.put_bytes("wave_thumb.png", _encode_png(rows, w, h))
        except Exception:
            pass
    return None
