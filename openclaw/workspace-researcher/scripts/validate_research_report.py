#!/usr/bin/env python3
import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

REQUIRED_HEADING_GROUPS = [
    ["## Executive Summary", "## Research Questions"],
    ["## Method"],
    ["## Findings"],
    ["## Conflicts / Unverified"],
    ["## Recommendations"],
    ["## Source Notes"],
    ["## Bibliography"],
]

SOURCE_REQUIRED_FIELDS = [
    "url",
    "title",
    "domain",
    "source_type",
    "freshness",
    "relevance",
    "fetched",
    "fulltext_status",
    "duplicate_cluster",
    "query_family",
]

CLAIM_REQUIRED_FIELDS = [
    "claim",
    "supporting_sources",
    "contradicting_sources",
    "confidence",
    "verdict",
    "impact",
]

COVERAGE_REQUIRED_FIELDS = [
    "coverage_score",
    "publication_ready",
    "covered_questions",
    "open_questions",
    "gaps",
    "quality_notes",
    "evidence_gaps",
    "encoding_hygiene_issues",
]

MOJIBAKE_MARKERS = ("\u0420", "\u0421\u0453", "\u0421\u201a", "\u0432\u2030", "\u0432\u045a")
WEAK_SOURCE_MARKERS = ("linkedin.com", "reddit.com", "medium.com", "substack.com", "dev.to", "blog.")
ALLOWED_TMP_PY = {"merge_sources.py", "new_sources.json", "tavily_last.json"}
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


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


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


def extract_year_candidates(text: str):
    return {int(match) for match in re.findall(r"\b(20\d{2})\b", text or "")}


def file_mtime(path: Path):
    return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc) if path.exists() else None


def get_queries(query_log):
    if isinstance(query_log, dict):
        return ensure_list(query_log.get("queries"))
    if isinstance(query_log, list):
        return query_log
    return []


def has_mojibake(value):
    if isinstance(value, dict):
        return any(has_mojibake(item) for item in value.values())
    if isinstance(value, list):
        return any(has_mojibake(item) for item in value)
    if isinstance(value, str):
        return any(marker in value for marker in MOJIBAKE_MARKERS)
    return False


def section_text(markdown: str, heading: str) -> str:
    pattern = re.compile(rf"^{re.escape(heading)}\s*$", re.MULTILINE)
    match = pattern.search(markdown)
    if not match:
        return ""
    start = match.end()
    next_heading = re.search(r"^##\s+.+$", markdown[start:], flags=re.MULTILINE)
    if not next_heading:
        return markdown[start:]
    return markdown[start:start + next_heading.start()]


def contains_local_reference(text: str) -> bool:
    lowered = (text or "").lower()
    return any(marker in lowered for marker in LOCAL_REFERENCE_MARKERS)


def is_wide_topic(plan: dict) -> bool:
    topic = str((plan or {}).get("topic", "")).lower()
    if not topic:
        return False
    markers = ("best", "top", "landscape", "compare", "comparison", "deep research", "open source", "llm")
    return any(marker in topic for marker in markers)


def is_weak_source(source: dict) -> bool:
    domain = str(source.get("domain") or "").lower()
    if source.get("source_type") != "tertiary":
        return False
    return any(marker in domain for marker in WEAK_SOURCE_MARKERS)


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Deep Research artifacts and report")
    parser.add_argument("--report", required=True, help="Absolute or relative path to markdown report")
    parser.add_argument("--workspace", default=".", help="Workspace root")
    args = parser.parse_args()

    workspace = Path(args.workspace).resolve()
    report_path = Path(args.report)
    if not report_path.is_absolute():
        report_path = (workspace / report_path).resolve()

    tmp_dir = workspace / "tmp"
    required_files = {
        "research_plan": tmp_dir / "research_plan.json",
        "query_log": tmp_dir / "query_log.json",
        "source_registry": tmp_dir / "source_registry.json",
        "claim_ledger": tmp_dir / "claim_ledger.json",
        "coverage_report": tmp_dir / "coverage_report.json",
    }

    issues = []
    artifacts = {}
    artifact_mtimes = {}
    artifact_data = {}
    for key, path in required_files.items():
        artifacts[key] = str(path)
        if not path.exists():
            issues.append(f"Missing artifact: {path.name}")
            continue
        artifact_mtimes[key] = file_mtime(path)
        artifact_data[key] = load_json(path)

    if not report_path.exists():
        issues.append(f"Missing report: {report_path}")
        print(json.dumps({"status": "FAIL", "issues": issues}, ensure_ascii=False, indent=2))
        return 1

    report_mtime = file_mtime(report_path)
    report_text = report_path.read_text(encoding="utf-8")
    for variants in REQUIRED_HEADING_GROUPS:
        if not any(heading in report_text for heading in variants):
            issues.append(f"Missing heading group: {' | '.join(variants)}")

    inline_links = re.findall(r"\[[^\]]+\]\((https?://[^)]+)\)", report_text)
    normalized_report_urls = {normalize_url(url) for url in inline_links}
    bibliography_section = section_text(report_text, "## Bibliography")
    bibliography_lines = re.findall(r"^\d+\.\s+.+https?://\S+.*$", bibliography_section, flags=re.MULTILINE)
    bibliography_urls = re.findall(r"(https?://[^\s)]+)", bibliography_section)
    legacy_citations = re.findall(r"\[source:\d+(?:\s*,\s*\d+)*\]", report_text)
    if not inline_links:
        issues.append("Report has no inline markdown links")
    if not bibliography_lines:
        issues.append("Report has no numbered bibliography entries")
    if legacy_citations:
        issues.append("Report still uses legacy [source:N] citations")
    if bibliography_section and (contains_local_reference(bibliography_section) or any(not is_web_url(url) for url in bibliography_urls)):
        issues.append("Bibliography contains local paths or pseudo-URLs instead of external web sources")

    source_count = 0
    verified_claim_count = 0
    coverage_score = 0.0
    open_questions = []
    conflicts = []

    source_registry = artifact_data.get("source_registry", {"sources": []})
    claim_ledger = artifact_data.get("claim_ledger", {"claims": []})
    coverage_report = artifact_data.get("coverage_report", {"open_questions": [], "conflicts": [], "coverage_score": 0.0})

    task_date = None
    research_plan_mtime = artifact_mtimes.get("research_plan")
    research_plan = artifact_data.get("research_plan")
    if research_plan:
        for field in ["topic", "language", "task_date", "research_questions", "sufficiency_criteria", "stop_conditions"]:
            if field not in research_plan:
                issues.append(f"research_plan.json is missing field: {field}")
        task_date = str(research_plan.get("task_date", "")).strip()
        combined_plan_text = json.dumps(research_plan, ensure_ascii=False).lower()
        if "50+" in combined_plan_text or "raw source count" in combined_plan_text:
            issues.append("research_plan.json still contains old hard source quota language")
        questions = ensure_list(research_plan.get("research_questions"))
        if not questions:
            issues.append("research_plan.json has no research questions")
        if task_date and task_date not in report_text:
            issues.append("Report does not mention the exact task date from research_plan.json")
        if task_date:
            task_year = int(task_date[:4])
            question_years = extract_year_candidates("\n".join(str(item) for item in questions))
            stale_years = sorted(year for year in question_years if year < task_year)
            historical_markers = ("historical", "history", "historical analysis")
            if stale_years and not any(marker in combined_plan_text for marker in historical_markers):
                issues.append(f"research_plan.json frames the task around past-year markers instead of the task date: {stale_years}")
        if has_mojibake(research_plan):
            issues.append("research_plan.json has encoding hygiene issues (mojibake detected)")

    if research_plan_mtime:
        if report_mtime and report_mtime < research_plan_mtime:
            issues.append("Report file predates the current research_plan.json run state")
        for artifact_key, artifact_mtime in artifact_mtimes.items():
            if artifact_key == "research_plan" or not artifact_mtime:
                continue
            if artifact_mtime < research_plan_mtime:
                issues.append(f"{artifact_key}.json predates the current research_plan.json run state")

    tmp_py_files = sorted(p.name for p in tmp_dir.glob("*.py") if p.name not in ALLOWED_TMP_PY)
    if tmp_py_files:
        issues.append("Ad hoc helper scripts detected in tmp/: " + ", ".join(tmp_py_files))
        latest_tmp_py_mtime = max(file_mtime(tmp_dir / name) for name in tmp_py_files)
        if research_plan_mtime and latest_tmp_py_mtime and (latest_tmp_py_mtime - research_plan_mtime).total_seconds() > 900:
            issues.append("research_plan.json was not freshly re-initialized before later tmp/ mutations")

    query_log = artifact_data.get("query_log")
    if query_log:
        queries = get_queries(query_log)
        if isinstance(query_log, list):
            issues.append("query_log.json is still using the legacy top-level list format")
        if not queries:
            issues.append("query_log.json has no queries")
        if any("query_family" not in query for query in queries if isinstance(query, dict)):
            issues.append("query_log.json contains entries without query_family")
        providers = {str(query.get("provider") or "") for query in queries if isinstance(query, dict)}
        families = {str(query.get("query_family") or "") for query in queries if isinstance(query, dict)}
        if "tavily" not in providers and len(families - {""}) < 4:
            issues.append("query_log.json lacks discovery diversity: no Tavily-backed queries and fewer than 4 active query families")
        if has_mojibake(query_log):
            issues.append("query_log.json has encoding hygiene issues (mojibake detected)")

    source_index = {}
    sources = ensure_list(source_registry.get("sources")) if isinstance(source_registry, dict) else []
    if not sources:
        issues.append("source_registry.json has no sources")
    for idx, item in enumerate(sources, start=1):
        for field in SOURCE_REQUIRED_FIELDS:
            if field not in item:
                issues.append(f"source_registry.json source #{idx} is missing field: {field}")
        if item.get("url") and (not is_web_url(item.get("url", "")) or contains_local_reference(item.get("url", ""))):
            issues.append(f"source_registry.json source #{idx} has a non-web or pseudo-local URL")
        if item.get("url"):
            source_index[normalize_url(item["url"])] = item
    urls = [normalize_url(item.get("url", "")) for item in sources if item.get("url")]
    unique_urls = sorted(set(urls))
    source_count = len(unique_urls)
    unique_domains = {domain_of(url) for url in unique_urls if domain_of(url)}
    if source_count and len(unique_domains) < 3:
        issues.append("Domain diversity is too low (< 3 unique domains)")
    if is_wide_topic(research_plan if isinstance(research_plan, dict) else {}) and source_count < 5:
        issues.append("source_registry.json is suspiciously small (< 5 sources) for a broad deep-research run")
    fetched_count = sum(1 for item in sources if item.get("fetched") is True)
    fetched_primary_count = sum(1 for item in sources if item.get("fetched") is True and item.get("source_type") == "primary")
    if source_count >= 5 and fetched_count < 3:
        issues.append("Too few fetched sources for a completed run (< 3)")
    if any(item.get("source_type") == "primary" for item in sources) and fetched_primary_count == 0:
        issues.append("No fetched primary sources found in source_registry.json")
    if normalized_report_urls:
        overlap = normalized_report_urls & set(unique_urls)
        overlap_ratio = len(overlap) / max(1, len(normalized_report_urls))
        if len(normalized_report_urls) >= 5 and len(overlap) < 3:
            issues.append("Too few report links are traceable to source_registry.json (< 3)")
        if overlap_ratio < 0.5:
            issues.append("Report link traceability to source_registry.json is below 50%")
    if has_mojibake(source_registry):
        issues.append("source_registry.json has encoding hygiene issues (mojibake detected)")

    claims = ensure_list(claim_ledger.get("claims")) if isinstance(claim_ledger, dict) else []
    if not claims:
        issues.append("claim_ledger.json has no claims")
    verified_claim_count = sum(1 for claim in claims if claim.get("verdict") == "verified")
    for idx, claim in enumerate(claims, start=1):
        for field in CLAIM_REQUIRED_FIELDS:
            if field not in claim:
                issues.append(f"claim_ledger.json claim #{idx} is missing field: {field}")
        verdict = claim.get("verdict")
        impact = claim.get("impact", "normal")
        supporting = ensure_list(claim.get("supporting_sources"))
        invalid_supporting = [url for url in supporting if not is_web_url(str(url)) or contains_local_reference(str(url))]
        if invalid_supporting:
            issues.append(f"claim_ledger.json claim #{idx} uses non-web supporting sources")
        missing_registry_supporting = [url for url in supporting if is_web_url(str(url)) and not contains_local_reference(str(url)) and normalize_url(str(url)) not in source_index]
        if missing_registry_supporting and verdict == "verified":
            issues.append(f"claim_ledger.json claim #{idx} is verified but cites supporting URLs outside source_registry.json")
        supporting_records = [source_index.get(normalize_url(url), {}) for url in supporting if is_web_url(str(url)) and not contains_local_reference(str(url))]
        supporting_domains = {domain_of(url) for url in supporting if domain_of(url)}
        supporting_primary = any(item.get("source_type") == "primary" for item in supporting_records)
        supporting_fetched = [item for item in supporting_records if item.get("fetched") is True]
        weak_without_primary = any(is_weak_source(item) for item in supporting_records) and not supporting_primary
        if impact == "high" and verdict in {"verified", "partially_verified"} and len(supporting_domains) < 2:
            issues.append(f"High-impact claim lacks 2 independent supporting domains: {claim.get('claim', '')[:80]}")
        if impact == "high" and verdict in {"verified", "partially_verified"} and not supporting_primary:
            issues.append(f"High-impact claim lacks a primary or official supporting source: {claim.get('claim', '')[:80]}")
        if impact == "high" and verdict in {"verified", "partially_verified"} and supporting and len(supporting_fetched) < len(supporting):
            issues.append(f"High-impact claim lacks fetched support for all supporting sources: {claim.get('claim', '')[:80]}")
        if weak_without_primary and verdict != "unverified":
            issues.append(f"Weak-source-backed claim was not downgraded to unverified: {claim.get('claim', '')[:80]}")
    if has_mojibake(claim_ledger):
        issues.append("claim_ledger.json has encoding hygiene issues (mojibake detected)")

    if not isinstance(coverage_report, dict):
        coverage_report = {}
        issues.append("coverage_report.json is not an object")
    for field in COVERAGE_REQUIRED_FIELDS:
        if field not in coverage_report:
            issues.append(f"coverage_report.json is missing field: {field}")
    coverage_score = float(coverage_report.get("coverage_score", 0.0) or 0.0)
    open_questions = ensure_list(coverage_report.get("open_questions"))
    conflicts = ensure_list(coverage_report.get("conflicts"))
    if coverage_score < 0.6:
        issues.append("Coverage score is below 0.60")
    if not ensure_list(coverage_report.get("covered_questions")):
        issues.append("coverage_report.json has no covered_questions")
    if has_mojibake(coverage_report):
        issues.append("coverage_report.json has encoding hygiene issues (mojibake detected)")

    status = "PASS" if not issues else "FAIL"
    summary = {
        "status": status,
        "report_path": str(report_path),
        "source_count": source_count,
        "verified_claim_count": verified_claim_count,
        "coverage_score": coverage_score,
        "open_questions": open_questions,
        "conflicts": conflicts,
        "artifacts": artifacts,
        "issues": issues,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
