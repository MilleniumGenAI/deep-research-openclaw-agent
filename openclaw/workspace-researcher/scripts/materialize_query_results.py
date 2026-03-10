#!/usr/bin/env python3
"""Materialize generic discovery results from web_search or similar tools into research artifacts."""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, List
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
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")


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


def unique_urls(urls: List[str]) -> List[str]:
    seen = set()
    items = []
    for url in urls:
        norm = normalize_url(url)
        if not norm or norm in seen:
            continue
        seen.add(norm)
        items.append(norm)
    return items


def main() -> int:
    parser = argparse.ArgumentParser(description="Append generic search results into query_log.json and source_registry.json")
    parser.add_argument("--provider", required=True, help="Result provider label, e.g. web_search")
    parser.add_argument("--query", required=True, help="The discovery query that produced these URLs")
    parser.add_argument("--query-family", default="baseline", help="Why the query was executed")
    parser.add_argument("--urls", nargs="+", required=True, help="External result URLs to materialize")
    parser.add_argument("--append-query-log", required=True, help="Path to query_log.json")
    parser.add_argument("--append-source-registry", required=True, help="Path to source_registry.json")
    args = parser.parse_args()

    urls = [url for url in unique_urls(args.urls) if is_web_url(url) and not contains_local_reference(url)]

    query_log_path = Path(args.append_query_log)
    query_log = load_json(query_log_path, {"queries": []})
    query_log.setdefault("queries", []).append(
        {
            "ts": iso_now(),
            "provider": args.provider,
            "query": args.query,
            "query_family": args.query_family,
            "result_count": len(urls),
            "result_urls": urls,
        }
    )
    save_json(query_log_path, query_log)

    source_registry_path = Path(args.append_source_registry)
    source_registry = load_json(source_registry_path, {"sources": []})
    existing_urls = {normalize_url(item.get("url", "")) for item in source_registry.get("sources", []) if item.get("url")}
    domain_counts = {}
    for item in source_registry.get("sources", []):
        domain = domain_of(item.get("url", ""))
        if domain:
            domain_counts[domain] = domain_counts.get(domain, 0) + 1

    added = 0
    for rank, url in enumerate(urls, start=1):
        if url in existing_urls:
            continue
        domain = domain_of(url)
        if domain_counts.get(domain, 0) >= 2:
            continue
        source_registry.setdefault("sources", []).append(
            {
                "id": len(source_registry["sources"]) + 1,
                "url": url,
                "title": f"Discovery result from {args.provider}",
                "domain": domain,
                "source_type": classify_source_type(url),
                "freshness": "unknown",
                "relevance": "discovery",
                "fetched": False,
                "fulltext_status": "snippet_only",
                "duplicate_cluster": domain,
                "query_family": args.query_family,
                "rank": rank,
            }
        )
        existing_urls.add(url)
        domain_counts[domain] = domain_counts.get(domain, 0) + 1
        added += 1
        if added >= 2:
            break

    save_json(source_registry_path, source_registry)

    print(json.dumps({
        "status": "ok",
        "provider": args.provider,
        "query_family": args.query_family,
        "urls_recorded": len(urls),
        "sources_added": added,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
