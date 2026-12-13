import hashlib
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from defusedxml import ElementTree as SafeET

from ..core.config import get_settings

settings = get_settings()

_C2PA_MP4_UUID = bytes.fromhex("d8fec3d61b0e483c92975828877ec481")


def _scan_xmp_blocks(raw: bytes) -> dict[str, Any]:
    """Safely extract XMP XML provenance/edit-history fields via defusedxml."""
    start_idx = raw.find(b"<x:xmpmeta")
    if start_idx == -1:
        start_idx = raw.find(b"<?xpacket begin")
    if start_idx == -1:
        return {}
    end_idx = raw.find(b"</x:xmpmeta>", start_idx)
    if end_idx == -1:
        return {}
    xml_bytes = raw[start_idx : end_idx + len(b"</x:xmpmeta>")]
    if len(xml_bytes) > 512_000:
        return {"xmp_present": True, "note": "XMP block exceeded 512 KB parse limit"}
    try:
        root = SafeET.fromstring(xml_bytes)
        creators: list[str] = []
        tools: list[str] = []
        history: list[str] = []
        for elem in root.iter():
            tag = elem.tag.lower()
            txt = (elem.text or "").strip()
            if "creatortool" in tag and txt:
                tools.append(txt)
            elif tag.endswith("creator") and txt:
                creators.append(txt)
            elif tag.endswith("action") and txt:
                history.append(txt)
            for k, v in elem.attrib.items():
                kl = k.lower()
                if "creatortool" in kl and v:
                    tools.append(v)
                elif kl.endswith("action") and v:
                    history.append(v)
        return {
            "xmp_present": True,
            "creator_tools": sorted(set(tools)),
            "creators": sorted(set(creators)),
            "edit_actions": history[:30],
        }
    except Exception:
        return {"xmp_present": True, "parse_error": "Malformed XMP XML"}


def _scan_c2pa_markers(raw: bytes) -> dict[str, Any]:
    """Detect JUMBF / C2PA manifests and X.509 certificate blobs inside media containers."""
    has_jumbf = b"jumb" in raw[:2_000_000] and (b"c2pa" in raw[:2_000_000] or b"c2ma" in raw[:2_000_000])
    has_mp4_uuid = _C2PA_MP4_UUID in raw[:4_000_000]
    has_png_cabx = b"caBX" in raw[:2_000_000]
    manifest_detected = has_jumbf or has_mp4_uuid or has_png_cabx

    assertions_found = []
    for marker in [b"c2pa.actions", b"c2pa.hash.data", b"stds.exif", b"stds.iptc", b"c2pa.claim"]:
        if marker in raw[:4_000_000]:
            assertions_found.append(marker.decode("ascii"))

    return {
        "manifest_detected": manifest_detected,
        "jumbf_c2pa_box": has_jumbf,
        "mp4_c2pa_uuid": has_mp4_uuid,
        "png_cabx_chunk": has_png_cabx,
        "detected_assertions": assertions_found,
    }


def _verify_with_c2pa_sdk(path: Path) -> dict[str, Any] | None:
    """Use c2pa-python SDK if installed to perform full cryptographic manifest verification."""
    try:
        import c2pa  # type: ignore

        reader = c2pa.Reader.from_file(str(path))
        manifest_json = reader.json()
        return {"sdk": "c2pa-python", "manifest": manifest_json}
    except ImportError:
        return None
    except Exception as exc:
        return {"sdk": "c2pa-python", "error": str(exc)[:250]}


def _check_trust_store() -> dict[str, Any]:
    if not settings.c2pa_trust_store:
        return {"configured": False, "certificate_count": 0}
    p = Path(settings.c2pa_trust_store)
    if not p.is_file():
        return {"configured": False, "error": "Configured THADAM_C2PA_TRUST_STORE file not found"}
    try:
        from cryptography import x509

        pem = p.read_bytes()
        certs = pem.split(b"-----END CERTIFICATE-----")
        loaded = 0
        for chunk in certs:
            if b"-----BEGIN CERTIFICATE-----" in chunk:
                x509.load_pem_x509_certificate(chunk + b"-----END CERTIFICATE-----")
                loaded += 1
        return {"configured": True, "certificate_count": loaded, "path": str(p)}
    except Exception as exc:
        return {"configured": False, "error": str(exc)[:200]}


def analyze_media_provenance(inv_id: str, post_id: str, media_path: str | None = None) -> dict[str, Any]:
    start = time.perf_counter()
    info: dict[str, Any] = {
        "sha256": None,
        "duplicate_match": False,
        "c2pa_status": "MANIFEST_UNAVAILABLE",
        "provenance": "MANIFEST_UNAVAILABLE",
        "first_observed_post_id": post_id,
        "trust_store": _check_trust_store(),
        "c2pa_scan": None,
        "xmp_metadata": None,
        "processing_timestamp": datetime.now(timezone.utc).isoformat(),
    }

    status_label = "PARTIAL"
    uncertainty = "No signed C2PA credential or trusted origin record was found."

    if media_path and Path(media_path).is_file():
        p = Path(media_path)
        raw = p.read_bytes()
        info["sha256"] = hashlib.sha256(raw).hexdigest()
        c2pa_scan = _scan_c2pa_markers(raw)
        xmp_meta = _scan_xmp_blocks(raw)
        info["c2pa_scan"] = c2pa_scan
        info["xmp_metadata"] = xmp_meta or {"xmp_present": False}

        sdk_res = _verify_with_c2pa_sdk(p)
        if sdk_res:
            info["c2pa_sdk"] = sdk_res
            if "manifest" in sdk_res:
                m_str = str(sdk_res["manifest"]).lower()
                if "validation_status" in m_str and ("invalid" in m_str or "mismatch" in m_str or "untrusted" in m_str):
                    info["c2pa_status"] = "INVALID_SIGNATURE" if ("invalid" in m_str or "mismatch" in m_str) else "SIGNATURE_UNVERIFIABLE"
                    info["provenance"] = info["c2pa_status"]
                    uncertainty = "C2PA manifest present, but cryptographic validation reported invalid or untrusted signature."
                else:
                    info["c2pa_status"] = "VALID_PROVENANCE_FOUND"
                    info["provenance"] = "VALID_PROVENANCE_FOUND"
                    status_label = "COMPLETED"
                    uncertainty = "C2PA manifest verified via c2pa-python; verify signer identity against operational trust policy."
            else:
                err_txt = str(sdk_res.get("error", "")).lower()
                if "invalid" in err_txt or "mismatch" in err_txt or "tamper" in err_txt:
                    info["c2pa_status"] = "INVALID_SIGNATURE"
                    info["provenance"] = "INVALID_SIGNATURE"
                else:
                    info["c2pa_status"] = "SIGNATURE_UNVERIFIABLE"
                    info["provenance"] = "SIGNATURE_UNVERIFIABLE"
        elif c2pa_scan["manifest_detected"]:
            info["c2pa_status"] = "SIGNATURE_UNVERIFIABLE"
            info["provenance"] = "SIGNATURE_UNVERIFIABLE"
            uncertainty = "C2PA/JUMBF container markers detected, but cryptographic verification requires c2pa-python and a configured trust store."
        elif xmp_meta.get("xmp_present"):
            info["c2pa_status"] = "PROVENANCE_INCOMPLETE"
            info["provenance"] = "PROVENANCE_INCOMPLETE"
            uncertainty = "Unsigned XMP edit metadata present without a cryptographically signed C2PA manifest."
    else:
        info["c2pa_status"] = "PROVENANCE_NOT_SUPPORTED"
        info["provenance"] = "PROVENANCE_NOT_SUPPORTED"
        uncertainty = "No binary media file attached for provenance inspection."

    prov_state = info["provenance"]
    if prov_state == "VALID_PROVENANCE_FOUND":
        layman_prov = "Original creator or camera credentials were verified."
    elif prov_state == "INVALID_SIGNATURE":
        layman_prov = "A digital signature was found, but it failed verification (the file may have been altered)."
    elif prov_state == "PROVENANCE_INCOMPLETE":
        layman_prov = "Basic editing history was found, but there is no verified creator signature."
    else:
        layman_prov = "No original camera or creator signature was found (this is common on social media and does not by itself prove the file is fake)."

    findings = {
        **info,
        "limitations": [
            "Absence of C2PA metadata is common after social media re-encoding and is NOT proof of manipulation.",
            "SHA-256 proves byte identity only, not content authenticity or creator identity.",
        ],
        "interpretation": layman_prov,
    }
    return {
        "agent_name": "Media Provenance",
        "investigation_id": inv_id,
        "status": status_label,
        "findings": findings,
        "evidence_ids": [],
        "confidence": 0.9 if info["provenance"] == "VALID_PROVENANCE_FOUND" else 0.0,
        "uncertainty": uncertainty,
        "execution_time_ms": int((time.perf_counter() - start) * 1000),
        "errors": "",
        "recommended_next_action": "CORRELATE",
    }
