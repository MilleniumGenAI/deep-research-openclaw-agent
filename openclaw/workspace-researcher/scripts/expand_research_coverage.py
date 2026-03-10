#!/usr/bin/env python3
"""Expand discovery breadth and normalize coverage against core research questions."""

import argparse
import ast
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import urlparse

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


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")


def ensure_list(value: Any) -> List[Any]:
    return value if isinstance(value, list) else []


def normalize_url(url: str) -> str:
    parsed = urlparse((url or "").strip())
    path_part = (parsed.path or "").rstrip("/")
    return f"{parsed.scheme}://{parsed.netloc}{path_part}" if parsed.scheme and parsed.netloc else (url or "").strip().rstrip("/")


def domain_of(url: str) -> str:
    return urlparse(url).netloc.lower()


def contains_local_reference(text: str) -> bool:
    lowered = (text or "").lower()
    return any(marker in lowered for marker in LOCAL_REFERENCE_MARKERS)


def is_web_url(url: str) -> bool:
    parsed = urlparse((url or "").strip())
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def classify_source_type(url: str) -> str:
    domain = domain_of(url)
    primary_markers = (".gov", ".edu", "github.com", "huggingface.co", "arxiv.org", "docs.")
    secondary_markers = ("wikipedia.org", "medium.com", "substack.com", "blog.")
    if any(marker in domain for marker in primary_markers):
        return "primary"
    if any(marker in domain for marker in secondary_markers):
        return "secondary"
    return "tertiary"


def query_result_urls(entry: Dict[str, Any]) -> List[str]:
    urls = []
    for field in ("result_urls", "sources_found", "top_urls"):
        for value in ensure_list(entry.get(field)):
            if isinstance(value, str) and value.strip():
                urls.append(value.strip())
    seen = set()
    normalized = []
    for url in urls:
        norm = normalize_url(url)
        if norm in seen:
            continue
        seen.add(norm)
        normalized.append(url)
    return normalized


def normalize_text_tokens(text: str) -> List[str]:
    return [token for token in re.findall(r"[\w-]+", (text or "").lower(), flags=re.UNICODE) if len(token) >= 4]


def token_overlap_score(left: str, right: str) -> int:
    left_tokens = set(normalize_text_tokens(left))
    right_tokens = set(normalize_text_tokens(right))
    return len(left_tokens & right_tokens)


def question_is_covered(question: str, covered_questions: List[str]) -> bool:
    return any(token_overlap_score(question, item) >= 3 for item in covered_questions)


def question_is_open(question: str, open_questions: List[str]) -> bool:
    return any(token_overlap_score(question, item) >= 3 for item in open_questions)


def claim_supports_anchor(anchor: str, claims: List[Dict[str, Any]]) -> bool:
    if not anchor:
        return False
    return any(token_overlap_score(anchor, str(claim.get("claim", ""))) >= 2 for claim in claims)


def claim_has_traceable_external_source(claim: Dict[str, Any]) -> bool:
    sources = ensure_list(claim.get("supporting_sources"))
    return any(is_web_url(str(source)) and not contains_local_reference(str(source)) for source in sources)


def question_has_substantive_partial_coverage(
    question: str,
    anchor: str,
    matched_claims: List[Dict[str, Any]],
    covered_questions: List[str],
) -> bool:
    if not matched_claims:
        return False
    if not any(str(claim.get("verdict")) == "partially_verified" for claim in matched_claims):
        return False
    if not any(claim_has_traceable_external_source(claim) for claim in matched_claims):
        return False
    if any(token_overlap_score(question, str(claim.get("claim", ""))) >= 3 for claim in matched_claims):
        return True
    return question_is_covered(question, covered_questions) or claim_supports_anchor(anchor or question, matched_claims)


def coerce_question_text(item: Any) -> str:
    if isinstance(item, dict):
        return str(item.get("question") or item.get("text") or "").strip()
    if isinstance(item, str):
        stripped = item.strip()
        if stripped.startswith("{") and stripped.endswith("}"):
            try:
                parsed = ast.literal_eval(stripped)
                if isinstance(parsed, dict):
                    return str(parsed.get("question") or parsed.get("text") or stripped).strip()
            except Exception:
                return stripped
        return stripped
    return str(item or "").strip()


def coerce_question_id(item: Any) -> str:
    if isinstance(item, dict):
        return str(item.get("id") or "").strip()
    return ""


def claims_for_question(question_id: str, question_text: str, claims: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    matched = []
    for claim in claims:
        claim_qid = str(claim.get("question_id") or "").strip()
        if question_id and claim_qid == question_id:
            matched.append(claim)
            continue
        if question_text and token_overlap_score(question_text, str(claim.get("claim", ""))) >= 3:
            matched.append(claim)
    return matched


def claims_for_anchor(anchor: str, claims: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not anchor:
        return []
    return [claim for claim in claims if token_overlap_score(anchor, str(claim.get("claim", ""))) >= 2]


def build_query_pair(question: str, anchor: str) -> List[Dict[str, Any]]:
    lowered = f"{question} {anchor}".lower()
    if any(marker in lowered for marker in ("license", "mit", "apache", "llama")):
        return [
            {"query": f"{anchor or question} official license model card", "query_family": "source-seeking", "include_domains": ["huggingface.co", "github.com"]},
            {"query": f"{anchor or question} contradiction commercial use restrictions", "query_family": "contradiction", "include_domains": ["github.com", "huggingface.co"]},
        ]
    if any(marker in lowered for marker in ("vram", "quant", "deployment", "gpu")):
        return [
            {"query": f"{anchor or question} quantization requirements official docs", "query_family": "source-seeking", "include_domains": ["github.com", "huggingface.co"]},
            {"query": f"{anchor or question} benchmark spec inference memory", "query_family": "benchmark-spec", "include_domains": ["github.com", "arxiv.org"]},
        ]
    if any(marker in lowered for marker in ("context", "128k", "200k")):
        return [
            {"query": f"{anchor or question} official context window model card", "query_family": "source-seeking", "include_domains": ["huggingface.co", "github.com"]},
            {"query": f"{anchor or question} benchmark spec long context", "query_family": "benchmark-spec", "include_domains": ["arxiv.org", "huggingface.co"]},
        ]
    if any(marker in lowered for marker in ("integrat", "tool", "framework", "langchain", "autogen", "crewai")):
        return [
            {"query": f"{anchor or question} official integration docs github", "query_family": "source-seeking", "include_domains": ["github.com"]},
            {"query": f"{anchor or question} contradiction framework example", "query_family": "contradiction", "include_domains": ["github.com"]},
        ]
    return [
        {"query": f"{anchor or question} official model card benchmarks", "query_family": "source-seeking", "include_domains": ["huggingface.co", "github.com", "arxiv.org"]},
        {"query": f"{anchor or question} benchmark spec 2026", "query_family": "benchmark-spec", "include_domains": ["huggingface.co", "arxiv.org"]},
    ]


def materialize_discovery(query_log: Dict[str, Any], source_registry: Dict[str, Any]) -> int:
    sources = ensure_list(source_registry.get("sources"))
    existing_urls = {normalize_url(item.get("url", "")) for item in sources if item.get("url")}
    domain_counts: Dict[str, int] = {}
    for item in sources:
        domain = domain_of(item.get("url", ""))
        if domain:
            domain_counts[domain] = domain_counts.get(domain, 0) + 1

    added = 0
    for entry in ensure_list(query_log.get("queries")):
        query_family = str(entry.get("query_family") or "baseline")
        provider = str(entry.get("provider") or "unknown")
        per_query_added = 0
        for rank, raw_url in enumerate(query_result_urls(entry), start=1):
            norm = normalize_url(raw_url)
            if not norm or norm in existing_urls or not is_web_url(norm) or contains_local_reference(norm):
                continue
            domain = domain_of(norm)
            if domain_counts.get(domain, 0) >= 2:
                continue
            sources.append(
                {
                    "id": len(sources) + 1,
                    "url": norm,
                    "title": f"Discovery result from {provider}",
                    "domain": domain,
                    "source_type": classify_source_type(norm),
                    "freshness": "unknown",
                    "relevance": "discovery",
                    "fetched": False,
                    "fulltext_status": "snippet_only",
                    "duplicate_cluster": domain,
                    "query_family": query_family,
                    "rank": rank,
                }
            )
            existing_urls.add(norm)
            domain_counts[domain] = domain_counts.get(domain, 0) + 1
            per_query_added += 1
            added += 1
            if per_query_added >= 2:
                break

    source_registry["sources"] = sources
    return added


def normalize_coverage(research_plan: Dict[str, Any], claim_ledger: Dict[str, Any], coverage_report: Dict[str, Any]) -> Dict[str, Any]:
    raw_questions = ensure_list(research_plan.get("research_questions"))
    core_questions = []
    for item in raw_questions:
        question_text = coerce_question_text(item)
        if not question_text:
            continue
        core_questions.append({
            "id": coerce_question_id(item),
            "text": question_text,
        })
    must_cover = [str(item) for item in ensure_list(research_plan.get("must_cover"))]
    covered_questions = [coerce_question_text(item) for item in ensure_list(coverage_report.get("covered_questions")) if coerce_question_text(item)]
    open_questions = [coerce_question_text(item) for item in ensure_list(coverage_report.get("open_questions")) if coerce_question_text(item)]
    claims = ensure_list(claim_ledger.get("claims"))

    if not core_questions:
        return {
            "coverage_score": float(coverage_report.get("coverage_score", 0.0) or 0.0),
            "covered_questions": covered_questions,
            "open_questions": open_questions,
            "secondary_gaps": [],
            "suggested_queries": [],
        }

    matched_covered = []
    matched_open = []
    partial_questions = []
    score = 0.0
    secondary_gaps = []
    for item in open_questions:
        if not any(question_is_open(core["text"], [item]) or question_is_covered(core["text"], [item]) for core in core_questions):
            secondary_gaps.append(item)

    for index, question_entry in enumerate(core_questions):
        question = question_entry["text"]
        question_id = question_entry["id"]
        anchor = must_cover[index] if index < len(must_cover) else ""
        matched_claims = claims_for_question(question_id, question, claims)
        anchor_claims = claims_for_anchor(anchor, claims)
        evidence_claims = matched_claims or anchor_claims
        has_verified = any(str(claim.get("verdict")) == "verified" for claim in evidence_claims)
        has_partial = any(str(claim.get("verdict")) == "partially_verified" for claim in evidence_claims)
        if question_is_covered(question, covered_questions) and has_verified:
            matched_covered.append(question)
            score += 1.0
            continue
        if has_verified:
            matched_covered.append(question)
            score += 1.0
            continue
        if question_has_substantive_partial_coverage(question, anchor, evidence_claims, covered_questions):
            matched_covered.append(question)
            score += 1.0
            continue
        if has_partial:
            partial_questions.append(question)
            score += 0.5
            continue
        if claim_supports_anchor(anchor or question, matched_claims or claims):
            partial_questions.append(question)
            score += 0.5
            continue
        matched_open.append(question)

    coverage_score = round(score / max(1, len(core_questions)), 2)
    suggested_queries = []
    for idx, question in enumerate(matched_open[:4]):
        core_index = next((i for i, item in enumerate(core_questions) if item["text"] == question), idx)
        anchor = must_cover[core_index] if core_index < len(must_cover) else ""
        suggested_queries.extend(build_query_pair(question, anchor))
        if len(suggested_queries) >= 8:
            break

    return {
        "coverage_score": coverage_score,
        "covered_questions": matched_covered,
        "open_questions": matched_open,
        "secondary_gaps": secondary_gaps,
        "suggested_queries": suggested_queries[:8],
        "partial_questions": partial_questions,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Expand discovery breadth and normalize coverage against core questions")
    parser.add_argument("--workspace", default=".", help="Workspace root")
    args = parser.parse_args()

    workspace = Path(args.workspace).resolve()
    tmp_dir = workspace / "tmp"
    research_plan_path = tmp_dir / "research_plan.json"
    query_log_path = tmp_dir / "query_log.json"
    source_registry_path = tmp_dir / "source_registry.json"
    claim_ledger_path = tmp_dir / "claim_ledger.json"
    coverage_report_path = tmp_dir / "coverage_report.json"

    research_plan = load_json(research_plan_path, {})
    query_log = load_json(query_log_path, {"queries": []})
    source_registry = load_json(source_registry_path, {"sources": []})
    claim_ledger = load_json(claim_ledger_path, {"claims": []})
    coverage_report = load_json(coverage_report_path, {
        "coverage_score": 0.0,
        "publication_ready": False,
        "coverage_expansion": {"needed": False, "suggested_queries": []},
        "covered_questions": [],
        "open_questions": [],
        "gaps": [],
        "conflicts": [],
        "quality_notes": [],
        "evidence_gaps": [],
        "encoding_hygiene_issues": [],
    })

    added_sources = materialize_discovery(query_log, source_registry)
    before_score = float(coverage_report.get("coverage_score", 0.0) or 0.0)
    normalized = normalize_coverage(research_plan, claim_ledger, coverage_report)

    coverage_report["coverage_score"] = normalized["coverage_score"]
    coverage_report["covered_questions"] = normalized["covered_questions"]
    coverage_report["open_questions"] = normalized["open_questions"]
    coverage_report.setdefault("gaps", [])
    coverage_report.setdefault("quality_notes", [])
    coverage_report["gaps"] = sorted(dict.fromkeys(ensure_list(coverage_report.get("gaps")) + normalized["secondary_gaps"]))
    coverage_report["quality_notes"] = sorted(dict.fromkeys(ensure_list(coverage_report.get("quality_notes")) + [
        "Coverage score normalized against core research questions only.",
        "Discovery-only sources may be retained in source_registry.json to preserve breadth accounting.",
    ]))
    coverage_report["coverage_expansion"] = {
        "needed": bool(normalized["open_questions"] or normalized["coverage_score"] < 0.85),
        "generated_at": iso_now(),
        "suggested_queries": normalized["suggested_queries"],
    }
    coverage_report["publication_ready"] = False

    save_json(source_registry_path, source_registry)
    save_json(coverage_report_path, coverage_report)

    print(json.dumps({
        "status": "ok",
        "sources_added": added_sources,
        "coverage_score_before": before_score,
        "coverage_score_after": normalized["coverage_score"],
        "open_core_questions": normalized["open_questions"],
        "suggested_query_count": len(normalized["suggested_queries"]),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
