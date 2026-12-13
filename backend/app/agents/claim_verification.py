import re
import time
from datetime import datetime, timezone
from typing import Any

import httpx

from ..core.config import get_settings
from ..services.ssrf import validate_public_url
from .model_registry import run_ai_text_detector_adapter, run_llm_claim_synthesis, run_nli_stance_adapter

settings = get_settings()

_STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "from", "are", "was", "were", "have",
    "has", "had", "not", "but", "they", "their", "about", "into", "over", "near",
}


def decompose_claims(text: str) -> list[str]:
    """Break complex text into individual candidate verifiable claim statements."""
    raw = re.split(r"(?<=[.!?])\s+|\s*;\s*", text.strip())
    claims = [c.strip() for c in raw if len(c.strip()) >= 8]
    return claims or ([text.strip()] if text.strip() else [])


def extract_entities(text: str) -> dict[str, list[str]]:
    """Deterministic extraction of dates, quantities, locations, events, and capitalized entities."""
    years = sorted(set(re.findall(r"\b(?:19|20)\d{2}\b", text)))
    dates = sorted(set(re.findall(r"\b\d{4}-\d{2}-\d{2}\b|\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2}(?:,\s*\d{4})?\b", text)))
    quantities = sorted(set(re.findall(r"\b\d+(?:[.,]\d+)?\s*(?:%|percent|million|billion|thousand|km|meters|people|hours|days)\b", text, flags=re.I)))
    locations = sorted(
        set(
            re.findall(
                r"\b(?:in|at|near|from)\s+(?:the\s+)?([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}|[a-z]+\s+(?:bridge|station|square|city|harbor|port|hospital|airport))\b",
                text,
            )
        )
    )
    events = sorted(
        set(
            re.findall(
                r"\b(?:collapse|storm|flood|briefing|update|outage|explosion|election|protest|earthquake|fire)\b",
                text,
                flags=re.I,
            )
        )
    )
    entities = sorted(set(re.findall(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+\b", text)))
    return {
        "years": years,
        "dates": dates,
        "quantities": quantities,
        "locations": locations[:10],
        "events": [e.lower() for e in events[:10]],
        "named_entities": entities[:12],
    }


def _classify_source_tier(source_id: str, reliability: str) -> tuple[str, str]:
    sid = (source_id or "").lower()
    rel = (reliability or "").lower()
    if "synthetic" in rel or "fixture" in rel or sid.startswith("scenario_"):
        return "synthetic_fixture", "Synthetic scenario fixture (not real-world adjudication)"
    if "official" in sid or "city-" in sid or "public-record" in sid or "archive" in sid:
        return "primary_or_official", "Official or archival record (verify chain of provenance)"
    if sid.startswith("external:factcheck"):
        return "secondary_fact_check", "Published fact-check review"
    if sid.startswith("external:"):
        return "secondary_reference", "External encyclopedia/reference source"
    return "analyst_submitted", reliability or "User-submitted source; requires human validation"


def _query_external_providers(claim_text: str) -> list[dict[str, Any]]:
    """Query configured external search providers (only when enabled) with strict SSRF/timeout safety."""
    if not settings.enable_external_search:
        return []
    results: list[dict[str, Any]] = []
    # Wikipedia OpenSearch/Summary adapter (public API)
    try:
        terms = [w for w in re.findall(r"[A-Za-z0-9]{4,}", claim_text) if w.lower() not in _STOPWORDS][:4]
        if terms:
            q = " ".join(terms)
            url = validate_public_url("https://en.wikipedia.org/w/api.php")
            with httpx.Client(timeout=6.0) as client:
                r = client.get(
                    url,
                    params={"action": "query", "list": "search", "srsearch": q, "format": "json", "srlimit": 2},
                    headers={"User-Agent": "THADAM-ClaimVerifier/2.0"},
                )
                if r.status_code == 200:
                    for item in r.json().get("query", {}).get("search", []):
                        title = item.get("title", "")
                        snippet = re.sub(r"<[^>]+>", "", item.get("snippet", ""))
                        results.append(
                            {
                                "provider": "wikipedia",
                                "source_id": f"external:wikipedia:{title.replace(' ', '_')}",
                                "source_url": f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}",
                                "source_tier": "secondary",
                                "publication_date": item.get("timestamp"),
                                "excerpt": snippet,
                            }
                        )
    except Exception:
        pass

    # Google Fact Check Tools API adapter (requires API key)
    if settings.google_factcheck_api_key:
        try:
            url = validate_public_url("https://factchecktools.googleapis.com/v1alpha1/claims:search")
            with httpx.Client(timeout=6.0) as client:
                r = client.get(
                    url,
                    params={"query": claim_text[:200], "key": settings.google_factcheck_api_key, "pageSize": 3},
                )
                if r.status_code == 200:
                    for c in r.json().get("claims", []):
                        for rev in c.get("claimReview", [])[:1]:
                            results.append(
                                {
                                    "provider": "google_factcheck",
                                    "source_id": f"external:factcheck:{rev.get('publisher', {}).get('name', 'publisher')}",
                                    "source_url": rev.get("url"),
                                    "source_tier": "secondary_fact_check",
                                    "publication_date": rev.get("reviewDate"),
                                    "excerpt": f"{c.get('text', '')} — Rating: {rev.get('textualRating', 'Unknown')}",
                                }
                            )
        except Exception:
            pass
    return results


def verify_claim_text(inv_id: str, caption: str, evidence_rows: list[Any], allow_external: bool = True) -> dict[str, Any]:
    start = time.perf_counter()
    sub_claims = decompose_claims(caption)
    entities = extract_entities(caption)
    terms = {w for w in re.findall(r"[a-z0-9]{3,}", caption.lower()) if w not in _STOPWORDS}

    ranked = []
    for ev in evidence_rows:
        obs_text = f"{getattr(ev, 'observation', '')} {getattr(ev, 'reliability_information', '')}".lower()
        words = set(re.findall(r"[a-z0-9]{3,}", obs_text))
        overlap = len(terms & words) / max(1, len(terms))
        if overlap > 0:
            ranked.append((overlap, ev))
    ranked.sort(key=lambda x: x[0], reverse=True)
    selected = [(s, e) for s, e in ranked if s >= 0.10][:8]

    supporting = [e for _, e in selected if e.supports_claim is True]
    contradicting = [e for _, e in selected if e.contradicts_claim is True]
    outdated = [
        e
        for _, e in selected
        if "archive" in e.source_id.lower()
        or "prior year" in e.observation.lower()
        or "2023" in e.observation
    ]

    if supporting and contradicting:
        verdict = "CONFLICTING_EVIDENCE"
    elif outdated and not supporting:
        verdict = "OUTDATED_CONTEXT"
    elif contradicting and not supporting:
        verdict = "CONTRADICTED"
    elif supporting:
        verdict = "SUPPORTED"
    else:
        verdict = "INSUFFICIENT_EVIDENCE"

    sub_claim_assessments = []
    for sc in sub_claims:
        sc_terms = {w for w in re.findall(r"[a-z0-9]{3,}", sc.lower()) if w not in _STOPWORDS}
        sc_sup = 0
        sc_con = 0
        for _, ev in selected:
            words = set(re.findall(r"[a-z0-9]{3,}", getattr(ev, "observation", "").lower()))
            if sc_terms & words:
                if ev.supports_claim is True:
                    sc_sup += 1
                elif ev.contradicts_claim is True:
                    sc_con += 1
        if sc_sup and sc_con:
            sc_verdict = "PARTIALLY_SUPPORTED"
        elif sc_con:
            sc_verdict = "CONTRADICTED"
        elif sc_sup:
            sc_verdict = "SUPPORTED"
        else:
            sc_verdict = "UNVERIFIED"
        sub_claim_assessments.append(
            {
                "claim_text": sc,
                "verdict": sc_verdict,
                "supporting_count": sc_sup,
                "contradicting_count": sc_con,
            }
        )

    external_hits = _query_external_providers(caption) if allow_external else []

    citations = []
    nli_sup = 0
    nli_con = 0
    for s, e in selected:
        tier, credibility_note = _classify_source_tier(e.source_id, getattr(e, "reliability_information", ""))
        nli_res = run_nli_stance_adapter(getattr(e, "observation", ""), caption)
        if e.supports_claim is True:
            stance = "supports"
        elif e.contradicts_claim is True:
            stance = "contradicts"
        else:
            stance = nli_res.get("stance", "neutral")
            if stance == "supports":
                nli_sup += 1
            elif stance == "contradicts":
                nli_con += 1
        citations.append(
            {
                "evidence_id": e.id,
                "source_id": e.source_id,
                "source_url": getattr(e, "source_url", None),
                "source_tier": tier,
                "credibility_note": credibility_note,
                "excerpt": getattr(e, "observation", "")[:400],
                "relevance": round(s, 3),
                "stance": stance,
                "nli": nli_res,
                "collection_timestamp": e.created_at.isoformat() if getattr(e, "created_at", None) else None,
            }
        )

    ai_text_res = run_ai_text_detector_adapter(caption)

    total_sup = len(supporting) + nli_sup
    total_con = len(contradicting) + nli_con
    if verdict == "OUTDATED_CONTEXT":
        layman_interp = "This media is real, but it is older footage being shared as if it were recent."
    elif total_sup and total_con:
        verdict = "CONFLICTING_EVIDENCE"
        layman_interp = "Trusted sources disagree on this claim, so a human reviewer should check it."
    elif total_con:
        verdict = "CONTRADICTED"
        layman_interp = "This claim contradicts verified evidence."
    elif total_sup:
        verdict = "SUPPORTED"
        layman_interp = "This claim matches verified evidence."
    elif ai_text_res.get("status") == "EXECUTED" and ai_text_res.get("ai_probability") is not None:
        ai_prob = float(ai_text_res["ai_probability"])
        if ai_prob >= 0.70:
            verdict = "LIKELY_AI_GENERATED"
            layman_interp = f"This text shows strong signs of being AI-generated ({int(ai_prob * 100)}% confidence)."
        elif ai_prob <= 0.30:
            verdict = "LIKELY_HUMAN_WRITTEN"
            layman_interp = f"This text appears to be human-written ({int((1.0 - ai_prob) * 100)}% confidence)."
        else:
            verdict = "INSUFFICIENT_EVIDENCE"
            layman_interp = "This text has mixed signals and could not be clearly classified as AI or human."
    else:
        verdict = "INSUFFICIENT_EVIDENCE"
        layman_interp = "Not enough verified evidence was found to confirm or deny this claim."

    llm_synthesis = run_llm_claim_synthesis(caption, citations) if citations else {"status": "UNCONFIGURED"}

    findings = {
        "claim_text": caption,
        "decomposed_claims": sub_claims,
        "sub_claim_assessments": sub_claim_assessments,
        "extracted_entities": entities,
        "verdict": verdict,
        "interpretation": layman_interp,
        "ai_text_detection": ai_text_res,
        "citations": citations,
        "external_search_enabled": settings.enable_external_search,
        "external_results": external_hits,
        "llm_synthesis": llm_synthesis,
        "supporting_evidence": len(supporting),
        "contradicting_evidence": len(contradicting),
        "method": "Atomic claim decomposition + SQLite FTS5 / SQL lexical retrieval + optional external search & structured LLM synthesis",
        "processing_timestamp": datetime.now(timezone.utc).isoformat(),
        "note": "Every citation resolves to a persisted evidence record or verified external provider response; search snippets alone are never treated as definitive proof.",
    }
    return {
        "agent_name": "Claim Verification",
        "investigation_id": inv_id,
        "status": "COMPLETED",
        "findings": findings,
        "evidence_ids": [e.id for _, e in selected],
        "confidence": 0.65 if selected else 0.0,
        "uncertainty": (
            "Local evidence corpus may be incomplete; external search is disabled."
            if not settings.enable_external_search
            else "Retrieved external sources require primary-source verification by an analyst."
        ),
        "execution_time_ms": int((time.perf_counter() - start) * 1000),
        "errors": "",
        "recommended_next_action": "CORRELATE",
    }
