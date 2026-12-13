import struct
import zlib


def _make_png_bytes(width: int = 8, height: int = 8) -> bytes:
    def chunk(tag: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + (b"\x20\x60\xc0" * width) for _ in range(height))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def _make_minimal_jpeg_with_exif_and_tail() -> bytes:
    # Minimal valid JPEG SOI + APP1 (Exif software tag) + SOF0 (16x16) + EOI + trailing bytes
    exif_tiff = (
        b"Exif\x00\x00"
        b"II*\x00"
        + struct.pack("<I", 8)
        + struct.pack("<H", 1)  # 1 IFD entry
        + struct.pack("<HHII", 0x0131, 2, 10, 26)  # Software tag ASCII at offset 26
        + struct.pack("<I", 0)
        + b"Photoshop\x00"
    )
    app1 = b"\xff\xe1" + struct.pack(">H", 2 + len(exif_tiff)) + exif_tiff
    sof0 = b"\xff\xc0" + struct.pack(">H", 11) + struct.pack(">BHHB", 8, 16, 16, 1) + b"\x01\x11\x00"
    return b"\xff\xd8" + app1 + sof0 + b"\xff\xd9" + (b"TRAILING_DATA_PAYLOAD" * 2)


def test_png_upload_duplicate_detection_and_security_headers(client, investigator_headers):
    png = _make_png_bytes(12, 12)
    up1 = client.post(
        "/api/v1/media/upload",
        files={"file": ("../../evil/sample.png", png, "image/png")},
        headers=investigator_headers,
    )
    assert up1.status_code == 200, up1.text
    d1 = up1.json()
    assert d1["media_kind"] == "image"
    assert d1["width"] == 12 and d1["height"] == 12
    assert ".." not in d1["filename"]
    assert d1["duplicate_match"] is False

    # Second identical upload triggers duplicate detection
    up2 = client.post(
        "/api/v1/media/upload",
        files={"file": ("copy.png", png, "image/png")},
        headers=investigator_headers,
    )
    assert up2.status_code == 200
    assert up2.json()["duplicate_match"] is True
    assert up2.json()["duplicate_of_media_id"] == d1["media_asset_id"]

    # Download has nosniff header
    dl = client.get(f"/api/media/{d1['media_asset_id']}", headers=investigator_headers)
    assert dl.status_code == 200
    assert dl.headers.get("X-Content-Type-Options") == "nosniff"
    assert dl.content == png


def test_disguised_executable_and_decompression_bomb_rejected(client, investigator_headers):
    # MZ executable disguised as image/png
    fake_exe = b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 64
    res = client.post(
        "/api/v1/media/upload",
        files={"file": ("payload.png", fake_exe, "image/png")},
        headers=investigator_headers,
    )
    assert res.status_code == 415

    # Huge PNG header dimensions (20000 x 20000 = 400M pixels > 40M pixel limit)
    bomb_png = _make_png_bytes(1, 1)
    ihdr_bomb = struct.pack(">IIBBBBB", 20000, 20000, 8, 2, 0, 0, 0)
    bomb_header = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + ihdr_bomb + struct.pack(">I", 0) + bomb_png[33:]
    res_bomb = client.post(
        "/api/v1/media/upload",
        files={"file": ("bomb.png", bomb_header, "image/png")},
        headers=investigator_headers,
    )
    assert res_bomb.status_code == 413


def test_jpeg_visual_forensics_inspects_exif_and_trailing_bytes(client, investigator_headers):
    jpg = _make_minimal_jpeg_with_exif_and_tail()
    up = client.post(
        "/api/v1/media/upload",
        files={"file": ("test.jpg", jpg, "image/jpeg")},
        headers=investigator_headers,
    )
    assert up.status_code == 200
    mid = up.json()["media_asset_id"]

    vf = client.post(f"/api/v1/forensics/visual/{mid}", headers=investigator_headers)
    assert vf.status_code == 200
    findings = vf.json()["findings"]
    assert findings["result"] == "LIKELY_SYNTHETIC_OR_MANIPULATED"
    exif = findings["checks"]["exif_inspection"]
    assert exif["exif"]["Software"] == "Photoshop"
    assert exif["trailing_bytes_after_eoi"] > 16
    assert len(exif["exif_inconsistencies"]) >= 2


def test_ssrf_protection_blocks_localhost_private_and_metadata_urls(client, investigator_headers):
    for bad_url in [
        "http://127.0.0.1:8000/api/health",
        "http://localhost:5173/",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/internal.mp4",
        "file:///etc/passwd",
    ]:
        r = client.post("/api/v1/media/fetch-url", json={"url": bad_url}, headers=investigator_headers)
        assert r.status_code == 400, f"Expected 400 for {bad_url}, got {r.status_code}"

    # Also blocked in investigation submitted_url
    r_inv = client.post(
        "/api/v1/investigations",
        json={"submitted_url": "http://127.0.0.1:9000/secret", "start_immediately": False},
        headers=investigator_headers,
    )
    assert r_inv.status_code == 400
