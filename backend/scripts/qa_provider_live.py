"""Live external-provider verification harness (API-02).

This script only runs when real, legally authorized credentials are configured
through PARTSTOW_DIGIKEY_CLIENT_ID and PARTSTOW_DIGIKEY_CLIENT_SECRET (or the
_FILE variant). It performs real DigiKey API queries by MPN, supplier SKU, and
keyword, retrieves one candidate detail, and writes a JSON verification report
without ever printing credentials or raw provider payloads.

Run (from backend/):
    .venv/bin/python scripts/qa_provider_live.py \
        --output ../docs/qa/provider-live-v1.0.0.json

Exit codes: 0 = live verification passed, 1 = verification failed,
2 = credentials not configured (API-02 remains unverified).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app import __version__  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.modules.external.digikey import DigiKeyProvider  # noqa: E402
from app.modules.external.providers import (  # noqa: E402
    ProviderError,
    ProviderQuery,
)
from app.modules.external.schemas import ExternalCandidate  # noqa: E402

FORBIDDEN_CANDIDATE_KEYS = {
    "price",
    "prices",
    "currency",
    "cost",
    "standard_pricing",
    "pricing",
    "unit_price",
}


def load_settings() -> Settings:
    if not os.environ.get("PARTSTOW_SECRET_KEY") and not os.environ.get("PARTSTOW_SECRET_KEY_FILE"):
        # The script never creates sessions or touches the database; Settings
        # still validates that a secret key exists, so supply a process-local
        # placeholder rather than requiring unrelated deployment secrets.
        os.environ["PARTSTOW_SECRET_KEY"] = "provider-live-verification-" + "x" * 32
    return Settings()


def summarize_candidate(candidate: ExternalCandidate) -> dict:
    payload = candidate.model_dump()
    leaked_forbidden = sorted(
        key
        for key in payload
        if any(fragment in key.casefold() for fragment in FORBIDDEN_CANDIDATE_KEYS)
    )
    return {
        "external_id": candidate.external_id,
        "mpn": candidate.mpn,
        "manufacturer": candidate.manufacturer,
        "name": candidate.name,
        "package": candidate.package,
        "supplier_sku": candidate.supplier_sku,
        "parameter_count": len(candidate.parameters),
        "parameter_keys": [param.key for param in candidate.parameters[:20]],
        "has_datasheet_url": bool(candidate.datasheet_url),
        "has_product_url": bool(candidate.product_url),
        "has_image_url": bool(candidate.image_url),
        "warnings": candidate.warnings,
        "forbidden_pricing_keys": leaked_forbidden,
        "source": candidate.source,
    }


def run_query(
    provider: DigiKeyProvider,
    *,
    name: str,
    query: ProviderQuery,
    timeout_seconds: float,
) -> dict:
    try:
        result = provider.search(query, timeout_seconds=timeout_seconds)
    except ProviderError as exc:
        return {
            "name": name,
            "ok": False,
            "error_type": exc.code,
            "upstream_status": exc.status_code,
            "upstream_request_id": exc.upstream_request_id,
        }
    except Exception as exc:  # pragma: no cover - defensive live script
        return {"name": name, "ok": False, "error_type": type(exc).__name__}
    return {
        "name": name,
        "ok": True,
        "count": len(result.items),
        "total": result.total,
        "candidates": [summarize_candidate(item) for item in result.items[:3]],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--mpn", default="RC0603FR-0710KL")
    parser.add_argument("--sku", default="311-10.0KHRCT-ND")
    parser.add_argument("--keyword", default="MOSFET")
    args = parser.parse_args()

    settings = load_settings()
    now = datetime.now(UTC).isoformat()
    base_report: dict = {
        "version": __version__,
        "generated_at": now,
        "provider": "digikey",
        "query_samples": {
            "mpn": args.mpn,
            "sku": args.sku,
            "keyword": args.keyword,
        },
    }
    if not settings.digikey_configured:
        report = {
            **base_report,
            "status": "not_configured",
            "passed": False,
            "message": (
                "DigiKey credentials are not configured. API-02 remains "
                "unverified; configure server-side credentials before running."
            ),
            "required_configuration": [
                "PARTSTOW_DIGIKEY_CLIENT_ID",
                "PARTSTOW_DIGIKEY_CLIENT_SECRET or PARTSTOW_DIGIKEY_CLIENT_SECRET_FILE",
            ],
        }
        serialized = json.dumps(report, ensure_ascii=False, indent=2)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(serialized + "\n", encoding="utf-8")
        print(serialized)
        return 2

    provider = DigiKeyProvider(settings)
    timeout = settings.external_api_request_timeout_seconds
    queries = [
        ("mpn", ProviderQuery(mpn=args.mpn, page=1, page_size=5)),
        ("sku", ProviderQuery(sku=args.sku, page=1, page_size=5)),
        ("keyword", ProviderQuery(keyword=args.keyword, page=1, page_size=5)),
    ]
    query_results = [
        run_query(provider, name=name, query=query, timeout_seconds=timeout)
        for name, query in queries
    ]

    detail_result: dict = {"ok": False}
    detail_source: dict | None = None
    for item in query_results:
        candidates = item.get("candidates") or []
        if item.get("ok") and candidates:
            detail_source = candidates[0]
            break
    if detail_source is not None:
        try:
            detail = provider.detail(detail_source["external_id"], timeout_seconds=timeout)
        except ProviderError as exc:
            detail_result = {
                "ok": False,
                "error_type": exc.code,
                "upstream_status": exc.status_code,
                "upstream_request_id": exc.upstream_request_id,
            }
        except Exception as exc:  # pragma: no cover - defensive live script
            detail_result = {"ok": False, "error_type": type(exc).__name__}
        else:
            detail_result = {
                "ok": True,
                "requested_external_id": detail_source["external_id"],
                "candidate": summarize_candidate(detail),
            }

    by_name = {item["name"]: item for item in query_results}
    forbidden_found = any(
        candidate.get("forbidden_pricing_keys")
        for item in query_results
        for candidate in item.get("candidates", [])
    ) or bool(detail_result.get("candidate", {}).get("forbidden_pricing_keys"))
    checks = {
        "all_queries_succeeded": all(item.get("ok") for item in query_results),
        "mpn_query_returned_candidates": bool(by_name.get("mpn", {}).get("count", 0)),
        "sku_query_returned_candidates": bool(by_name.get("sku", {}).get("count", 0)),
        "keyword_query_returned_candidates": bool(by_name.get("keyword", {}).get("count", 0)),
        "detail_query_succeeded": bool(detail_result.get("ok")),
        "no_pricing_fields_returned": not forbidden_found,
    }
    report = {
        **base_report,
        "status": "verified" if all(checks.values()) else "failed",
        "passed": all(checks.values()),
        "credential_source": provider.credential_source(),
        "timeout_seconds": timeout,
        "queries": query_results,
        "detail": detail_result,
        "checks": checks,
    }
    serialized = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(serialized + "\n", encoding="utf-8")
    print(serialized)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
