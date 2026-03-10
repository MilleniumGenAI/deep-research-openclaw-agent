#!/usr/bin/env python3
"""Normalize claim impact/verdict based on evidence quality before synthesis."""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

MOJIBAKE_MARKERS = ("\u0420", "\u0421\u0453", "\u0421\u201a", "\u0432\u2030", "\u0432\u045a")
WEAK_SOURCE_MARKERS = (
    "linkedin.com",
    "reddit.com",
    "medium.com",
    "substack.com",
    "dev.to",
    "blog.",
)
LOCAL_REFERENCE_MARKERS = (
    "https://tmp/",
    "file://",
    "tmp/",
    "tavily_last.json",
    "query_log.json",
    "source_registry.json",
    "claim_ledger.json",
    "coverage_report.json",
    "research_plan.json",
)


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_json(path: Path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, payload) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")


def normalize_url(url: str) -> str:
    parsed = urlparse((url or "").strip())
    path_part = (parsed.path or "").rstrip("/")
    return f"{parsed.scheme}://{parsed.netloc}{path_part}" if parsed.scheme and parsed.netloc else (url or "").strip().rstrip("/")


def domain_of(url: str) -> str:
    return urlparse(url).netloc.lower()


def is_web_url(url: str) -> bool:
    parsed = urlparse((url or "").strip())
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def ensure_list(value):
    return value if isinstance(value, list) else []


def coerce_question_text(item) -> str:
    if isinstance(item, dict):
        return str(item.get("question") or item.get("text") or "").strip()
    if isinstance(item, str):
        return item.strip()
    return str(item or "").strip()


def contains_local_reference(text: str) -> bool:
    lowered = (text or "").lower()
    return any(marker in lowered for marker in LOCAL_REFERENCE_MARKERS)


def is_weak_source(source: dict) -> bool:
    domain = str(source.get("domain") or "").lower()
    if source.get("source_type") != "tertiary":
        return False
    return any(marker in domain for marker in WEAK_SOURCE_MARKERS)


def has_mojibake(value) -> bool:
    if isinstance(value, dict):
        return any(has_mojibake(item) for item in value.values())
    if isinstance(value, list):
        return any(has_mojibake(item) for item in value)
    if isinstance(value, str):
        return any(marker in value for marker in MOJIBAKE_MARKERS)
    return False


def canonicalize_claim_ledger(claim_ledger: dict) -> None:
    canonical_claims = []
    for index, claim in enumerate(ensure_list(claim_ledger.get("claims")), start=1):
        if not isinstance(claim, dict):
            continue
        canonical = dict(claim)
        canonical["id"] = canonical.get("id") or canonical.get("claim_id") or index
        canonical["claim"] = str(canonical.get("claim") or canonical.get("claim_text") or "").strip()
        canonical["supporting_sources"] = ensure_list(canonical.get("supporting_sources"))
        canonical["contradicting_sources"] = ensure_list(canonical.get("contradicting_sources"))
        canonical["confidence"] = canonical.get("confidence", 0.0)
        canonical["verdict"] = canonical.get("verdict", "unverified")
        canonical["impact"] = canonical.get("impact", "normal")
        legacy_notes = canonical.pop("notes", None)
        if legacy_notes:
            note_list = ensure_list(canonical.get("normalization_notes"))
            if isinstance(legacy_notes, str) and legacy_notes.strip():
                note_list.append(legacy_notes.strip())
            canonical["normalization_notes"] = sorted(dict.fromkeys(note_list))
        canonical_claims.append(canonical)
    claim_ledger["claims"] = canonical_claims


def canonicalize_coverage_report(coverage_report: dict) -> None:
    raw_covered = ensure_list(coverage_report.get("covered_questions"))
    raw_open = ensure_list(coverage_report.get("open_questions"))
    covered_questions = []
    open_questions = []
    gaps = ensure_list(coverage_report.get("gaps"))

    for item in raw_covered:
        question_text = coerce_question_text(item)
        if not question_text:
            continue
        notes = str(item.get("notes") or "").strip() if isinstance(item, dict) else ""
        covered_questions.append(question_text)
        if notes:
            gaps.append(notes)

    for item in raw_open:
        question_text = coerce_question_text(item)
        if question_text:
            open_questions.append(question_text)

    coverage_report["covered_questions"] = sorted(dict.fromkeys(covered_questions))
    coverage_report["open_questions"] = sorted(dict.fromkeys(open_questions))
    coverage_report["gaps"] = sorted(dict.fromkeys(gaps))


def main() -> int:
    parser = argparse.ArgumentParser(description="Normalize research artifacts before synthesis")
    parser.add_argument("--workspace", default=".", help="Workspace root")
    args = parser.parse_args()

    workspace = Path(args.workspace).resolve()
    tmp_dir = workspace / "tmp"
    claim_path = tmp_dir / "claim_ledger.json"
    source_path = tmp_dir / "source_registry.json"
    coverage_path = tmp_dir / "coverage_report.json"

    claim_ledger = load_json(claim_path, {"claims": []})
    source_registry = load_json(source_path, {"sources": []})
    coverage_report = load_json(coverage_path, {
        "coverage_score": 0.0,
        "publication_ready": False,
        "covered_questions": [],
        "open_questions": [],
        "gaps": [],
        "conflicts": [],
        "quality_notes": [],
        "evidence_gaps": [],
        "encoding_hygiene_issues": [],
    })

    canonicalize_claim_ledger(claim_ledger)
    canonicalize_coverage_report(coverage_report)

    source_index = {
        normalize_url(item.get("url", "")): item
        for item in ensure_list(source_registry.get("sources"))
        if item.get("url")
    }

    evidence_gaps = []
    for claim in ensure_list(claim_ledger.get("claims")):
        raw_supporting_urls = [url for url in ensure_list(claim.get("supporting_sources")) if isinstance(url, str) and url.strip()]
        invalid_supporting_urls = [url for url in raw_supporting_urls if not is_web_url(url) or contains_local_reference(url)]
        supporting_urls = [normalize_url(url) for url in raw_supporting_urls if is_web_url(url) and not contains_local_reference(url) and normalize_url(url)]
        supporting_sources = [source_index.get(url, {}) for url in supporting_urls]
        missing_registry_urls = [url for url in supporting_urls if url not in source_index]
        supporting_domains = {domain_of(url) for url in supporting_urls if domain_of(url)}
        fetched_supports = [item for item in supporting_sources if item.get("fetched") is True]
        has_primary = any(item.get("source_type") == "primary" for item in supporting_sources)
        tertiary_only = bool(supporting_sources) and all(item.get("source_type") == "tertiary" for item in supporting_sources)
        weak_without_primary = any(is_weak_source(item) for item in supporting_sources) and not has_primary

        notes = ensure_list(claim.get("normalization_notes"))

        if invalid_supporting_urls:
            claim["verdict"] = "unverified"
            claim["impact"] = "normal"
            notes.append("Downgraded: local files or non-web URLs cannot be used as supporting evidence.")
            evidence_gaps.append(f"Claim uses invalid supporting sources: {claim.get('claim', '')[:120]}")

        if len(supporting_urls) <= 1 and claim.get("verdict") == "verified":
            claim["verdict"] = "partially_verified"
            notes.append("Downgraded: a single supporting source cannot sustain a verified verdict.")

        if missing_registry_urls and claim.get("verdict") == "verified":
            claim["verdict"] = "partially_verified"
            notes.append("Downgraded: supporting URLs must be registered in source_registry.json before a claim can stay verified.")
            evidence_gaps.append(f"Claim cites supporting URLs outside source_registry.json: {claim.get('claim', '')[:120]}")

        if tertiary_only and claim.get("verdict") == "verified":
            claim["verdict"] = "partially_verified"
            notes.append("Downgraded: tertiary-only evidence cannot sustain a verified verdict.")

        if claim.get("impact") == "high":
            if len(supporting_domains) < 2 and claim.get("verdict") in {"verified", "partially_verified"}:
                claim["impact"] = "normal"
                claim["verdict"] = "partially_verified"
                notes.append("Downgraded: high-impact claim needs two independent supporting domains.")
            if not has_primary and claim.get("verdict") in {"verified", "partially_verified"}:
                claim["impact"] = "normal"
                claim["verdict"] = "partially_verified"
                notes.append("Downgraded: no primary or official source supports this high-impact claim.")
            if supporting_urls and len(fetched_supports) < len(supporting_urls) and claim.get("verdict") in {"verified", "partially_verified"}:
                claim["verdict"] = "partially_verified"
                notes.append("Downgraded: all supporting sources for high-impact claims must be fetched.")
            if supporting_urls and len(fetched_supports) == 0:
                evidence_gaps.append(f"High-impact claim lacks fetched support: {claim.get('claim', '')[:120]}")

        if weak_without_primary:
            claim["verdict"] = "unverified"
            claim["impact"] = "normal"
            notes.append("Downgraded: weak-source evidence without primary corroboration is unverified.")

        if notes:
            claim["normalization_notes"] = sorted(dict.fromkeys(notes))

    encoding_issues = []
    for artifact_name, artifact in {
        "claim_ledger": claim_ledger,
        "source_registry": source_registry,
        "coverage_report": coverage_report,
    }.items():
        if has_mojibake(artifact):
            encoding_issues.append(f"Mojibake detected in {artifact_name}.")

    coverage_report.setdefault("quality_notes", [])
    coverage_report.setdefault("gaps", [])
    coverage_report["evidence_gaps"] = sorted(dict.fromkeys(evidence_gaps))
    coverage_report["encoding_hygiene_issues"] = sorted(dict.fromkeys(encoding_issues))
    coverage_report["publication_ready"] = False
    if evidence_gaps:
        coverage_report["quality_notes"].append("Evidence normalization downgraded one or more claims before synthesis.")
        coverage_report["gaps"].extend(evidence_gaps)
    if encoding_issues:
        coverage_report["quality_notes"].append("Encoding hygiene issues detected in machine-readable artifacts.")

    coverage_report["quality_notes"] = sorted(dict.fromkeys(ensure_list(coverage_report["quality_notes"])))
    coverage_report["gaps"] = sorted(dict.fromkeys(ensure_list(coverage_report["gaps"])))
    coverage_report["updated_at"] = iso_now()

    save_json(claim_path, claim_ledger)
    save_json(coverage_path, coverage_report)

    print(json.dumps({
        "status": "ok",
        "claims_normalized": len(ensure_list(claim_ledger.get("claims"))),
        "evidence_gaps": coverage_report["evidence_gaps"],
        "encoding_hygiene_issues": coverage_report["encoding_hygiene_issues"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
