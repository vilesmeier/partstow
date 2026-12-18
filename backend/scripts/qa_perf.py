"""QA-03 performance benchmark for PartStow.

Creates an isolated SQLite database with a synthetic 20,000-part / 100,000-
movement dataset, starts the real FastAPI application with uvicorn in-process,
runs the HTTP benchmark with 5 concurrent readers, measures a 500-row CSV
import, and verifies concurrent issue/receipt invariants.

Usage (from backend/):
    .venv/bin/python scripts/qa_perf.py --output ../docs/qa/performance-v1.0.0.json
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import platform
import shutil
import socket
import statistics
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

import httpx  # noqa: E402
import uvicorn  # noqa: E402
from sqlalchemy import insert, select  # noqa: E402

from app import __version__  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.core.context import ServiceContext  # noqa: E402
from app.core.db import Base, Database  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import (  # noqa: E402
    Category,
    CodeSequence,
    Location,
    Manufacturer,
    Part,
    StockItem,
    StockLot,
    StockMovement,
    User,
)
from app.modules.auth.schemas import UserCreate  # noqa: E402
from app.modules.auth.service import AuthService, seed_roles  # noqa: E402
from app.modules.material.service import _normalize_party_name  # noqa: E402

ADMIN_USERNAME = "perfadmin"
ADMIN_PASSWORD = "Perf-admin-password-123"
CATEGORY_CODE = "PERF-CAT"
MANUFACTURER_NAME = "PerfMaker"


def find_free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def cpu_model() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.lower().startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or platform.machine()


def memory_total_gb() -> float | None:
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                return round(int(line.split()[1]) / 1024 / 1024, 2)
    except (OSError, ValueError):
        pass
    return None


def seed_database(db: Database, parts_count: int, movements_count: int) -> dict[str, object]:
    settings = db.settings
    AuthService(db, settings).create_local_user(
        ServiceContext(actor_id=None, request_id=None, ip_address=None),
        UserCreate(
            username=ADMIN_USERNAME,
            display_name="Performance Admin",
            password=ADMIN_PASSWORD,
            role="Admin",
        ),
    )
    with db.session() as session:
        admin = session.scalar(select(User).where(User.username == ADMIN_USERNAME))
        assert admin is not None
        admin_id = admin.id
        category = Category(
            id=str(uuid4()), code=CATEGORY_CODE, name="Perf Category", status="active"
        )
        manufacturer = Manufacturer(
            id=str(uuid4()),
            name=MANUFACTURER_NAME,
            normalized_name=_normalize_party_name(MANUFACTURER_NAME),
            status="active",
        )
        session.add_all([category, manufacturer])
        session.flush()
        category_id = category.id
        manufacturer_id = manufacturer.id
        location_ids = [str(uuid4()) for _ in range(10)]
        session.add_all(
            [
                Location(
                    id=location_ids[index],
                    code=f"PERF-LOC-{index:02d}",
                    name=f"Perf Location {index}",
                    status="active",
                    availability="normal",
                    sort_order=index,
                )
                for index in range(10)
            ]
        )
        session.commit()

    now = datetime.now(UTC)
    with db.engine.begin() as connection:
        parts_rows = [
            {
                "id": str(uuid4()),
                "internal_code": f"PERF-{index:06d}",
                "name": f"Perf Part {index:05d}",
                "category_id": category_id,
                "manufacturer_id": manufacturer_id,
                "mpn": f"MPN-{index:06d}",
                "mpn_normalized": f"MPN-{index:06d}",
                "package": ("0603", "0805", "SOT-23", "LQFP-48")[index % 4],
                "description": f"Synthetic part {index} for performance testing",
                "base_unit": "pcs",
                "quantity_scale": 0,
                "min_stock": 5 if index % 10 == 0 else None,
                "status": "active",
                "revision": 1,
                "created_at": now - timedelta(days=index % 365),
                "updated_at": now - timedelta(days=index % 30),
            }
            for index in range(parts_count)
        ]
        for start in range(0, len(parts_rows), 2000):
            connection.execute(insert(Part), parts_rows[start : start + 2000])
        part_ids = [row["id"] for row in parts_rows]

        # Stock for a subset of parts: every 20th part gets one lot at location 0.
        stock_part_indices = list(range(0, parts_count, 20))
        lot_rows = []
        item_rows = []
        for index in stock_part_indices:
            lot_id = str(uuid4())
            lot_rows.append(
                {
                    "id": lot_id,
                    "part_id": part_ids[index],
                    "lot_code": f"PERF-LOT-{index:06d}",
                    "received_at": now - timedelta(days=30),
                    "status": "active",
                    "created_at": now - timedelta(days=30),
                    "updated_at": now - timedelta(days=30),
                }
            )
            item_rows.append(
                {
                    "id": str(uuid4()),
                    "lot_id": lot_id,
                    "location_id": location_ids[index % len(location_ids)],
                    "quantity": movements_count // max(1, len(stock_part_indices)),
                    "revision": 1,
                    "created_at": now - timedelta(days=30),
                    "updated_at": now - timedelta(days=30),
                }
            )
        if lot_rows:
            connection.execute(insert(StockLot), lot_rows)
            connection.execute(insert(StockItem), item_rows)

        if item_rows:
            per_item = max(1, movements_count // len(item_rows))
            movement_rows = []
            remaining = movements_count
            for item in item_rows:
                count = min(per_item, remaining)
                if count <= 0:
                    break
                before = 0
                base_time = now - timedelta(days=20)
                for step in range(count):
                    after = before + 1
                    movement_rows.append(
                        {
                            "id": str(uuid4()),
                            "stock_item_id": item["id"],
                            "type": "receive",
                            "delta_qty": 1,
                            "before_qty": before,
                            "after_qty": after,
                            "group_id": str(uuid4()),
                            "reversal_of_id": None,
                            "actor_id": admin_id,
                            "occurred_at": base_time + timedelta(seconds=step * 5),
                            "reason": "performance seed",
                            "project_id": None,
                            "bom_version_id": None,
                            "receipt_item_id": None,
                            "import_job_id": None,
                            "import_row_number": None,
                            "created_at": base_time + timedelta(seconds=step * 5),
                        }
                    )
                    before = after
                remaining -= count
            for start in range(0, len(movement_rows), 5000):
                connection.execute(insert(StockMovement), movement_rows[start : start + 5000])
    return {
        "category_id": category_id,
        "manufacturer_id": manufacturer_id,
        "location_id": location_ids[0],
        "part_id": part_ids[0],
    }


def percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    position = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[position], 2)


def benchmark_requests(
    base_url: str,
    cookies: dict[str, str],
    requests_spec: list[tuple[str, str, dict[str, object] | None]],
    *,
    concurrency: int,
    total_requests: int,
) -> dict[str, dict[str, float]]:
    results: dict[str, dict[str, float]] = {}
    per_thread = max(1, total_requests // concurrency)
    for name, path, params in requests_spec:
        # Warm up.
        with httpx.Client(base_url=base_url, cookies=cookies, timeout=60) as warm:
            for _ in range(2):
                response = warm.get(path, params=params)
                if response.status_code != 200:
                    raise RuntimeError(
                        f"warmup {name} failed: {response.status_code} {response.text[:300]}"
                    )
        latencies: list[float] = []
        lock = threading.Lock()

        def worker(
            *,
            path: str = path,
            params: dict[str, object] | None = params,
            name: str = name,
            lock: threading.Lock = lock,
            all_latencies: list[float] = latencies,
        ) -> None:
            local: list[float] = []
            with httpx.Client(base_url=base_url, cookies=cookies, timeout=60) as client:
                for _ in range(per_thread):
                    started = time.perf_counter()
                    response = client.get(path, params=params)
                    elapsed = (time.perf_counter() - started) * 1000
                    if response.status_code != 200:
                        raise RuntimeError(
                            f"{name} failed: {response.status_code} {response.text[:300]}"
                        )
                    local.append(elapsed)
            with lock:
                all_latencies.extend(local)

        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            futures = [pool.submit(worker) for _ in range(concurrency)]
            for future in futures:
                future.result()
        results[name] = {
            "requests": len(latencies),
            "concurrency": concurrency,
            "p50_ms": round(statistics.median(latencies), 2),
            "mean_ms": round(statistics.mean(latencies), 2),
            "p95_ms": percentile(latencies, 95),
            "p99_ms": percentile(latencies, 99),
            "max_ms": round(max(latencies), 2),
        }
    return results


def benchmark_csv_import(
    base_url: str,
    headers: dict[str, str],
    cookies: dict[str, str],
    rows: int,
    *,
    category_code: str,
    manufacturer: str,
) -> dict[str, object]:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["internal_code", "name", "category_code", "base_unit", "mpn", "manufacturer", "package"]
    )
    for index in range(rows):
        writer.writerow(
            [
                f"CSV-{index:05d}",
                f"CSV imported part {index}",
                category_code,
                "pcs",
                f"CSV-MPN-{index:05d}",
                manufacturer,
                "0603",
            ]
        )
    payload = buffer.getvalue().encode("utf-8")
    client = httpx.Client(base_url=base_url, cookies=cookies, headers=headers, timeout=120)
    started = time.perf_counter()
    preview = client.post(
        "/api/v1/imports/preview",
        data={
            "import_type": "parts",
            "options": json.dumps(
                {
                    "mode": "create",
                    "field_mapping": {
                        "internal_code": "internal_code",
                        "name": "name",
                        "category_code": "category_code",
                        "base_unit": "base_unit",
                        "mpn": "mpn",
                        "manufacturer": "manufacturer",
                        "package": "package",
                    },
                }
            ),
        },
        files={"file": ("perf-500.csv", payload, "text/csv")},
    )
    preview_elapsed = time.perf_counter() - started
    if preview.status_code != 200:
        raise RuntimeError(f"import preview failed: {preview.status_code} {preview.text[:500]}")
    preview_body = preview.json()
    if preview_body.get("invalid_rows", 0) or preview_body.get("valid_rows") != rows:
        raise RuntimeError(
            "import preview had invalid rows: "
            f"valid={preview_body.get('valid_rows')} invalid={preview_body.get('invalid_rows')}"
        )
    started_commit = time.perf_counter()
    commit = client.post(
        f"/api/v1/imports/{preview_body['job_id']}/commit",
        json={},
    )
    commit_elapsed = time.perf_counter() - started_commit
    if commit.status_code != 200:
        raise RuntimeError(f"import commit failed: {commit.status_code} {commit.text[:500]}")
    commit_body = commit.json()
    if commit_body.get("failed_rows", 0):
        raise RuntimeError(f"import commit had failed rows: {commit_body}")
    return {
        "rows": rows,
        "preview_seconds": round(preview_elapsed, 2),
        "commit_seconds": round(commit_elapsed, 2),
        "total_seconds": round(preview_elapsed + commit_elapsed, 2),
        "target_seconds": 30,
        "passed_target": (preview_elapsed + commit_elapsed) <= 30,
        "applied_rows": commit_body.get("applied_rows"),
    }


def concurrent_inventory_checks(
    base_url: str,
    headers: dict[str, str],
    cookies: dict[str, str],
    *,
    category_id: str,
    location_id: str,
) -> dict[str, object]:
    def new_client() -> httpx.Client:
        return httpx.Client(base_url=base_url, cookies=cookies, headers=headers, timeout=60)

    with new_client() as client:
        part = client.post(
            "/api/v1/parts",
            json={
                "internal_code": "PERF-CONC-ISSUE",
                "name": "Concurrent issue part",
                "category_id": category_id,
                "base_unit": "pcs",
                "quantity_scale": 0,
            },
        )
        if part.status_code != 201:
            raise RuntimeError(part.text)
        part_id = part.json()["id"]
        receive = client.post(
            "/api/v1/inventory/receive",
            json={
                "part_id": part_id,
                "location_id": location_id,
                "lot_code": "PERF-ISS-LOT",
                "quantity": "10",
            },
        )
        if receive.status_code != 200:
            raise RuntimeError(receive.text)
        stock_item_id = receive.json()["stock_item"]["id"]

        def issue(quantity: str, key: str) -> httpx.Response:
            with new_client() as worker:
                return worker.post(
                    "/api/v1/inventory/issue",
                    headers={"Idempotency-Key": key},
                    json={"stock_item_id": stock_item_id, "quantity": quantity},
                )

        barrier = threading.Barrier(2)

        def issue_wrapper(quantity: str, key: str) -> httpx.Response:
            barrier.wait()
            return issue(quantity, key)

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(
                pool.map(
                    lambda args: issue_wrapper(*args),
                    [("8", "perf-issue-a"), ("7", "perf-issue-b")],
                )
            )
        issue_statuses = sorted(response.status_code for response in responses)
        stock_after = client.get("/api/v1/stock", params={"part_id": part_id}).json()
        quantities_after = [row["quantity"] for row in stock_after["items"]]
        issue_ok = (
            issue_statuses.count(200) == 1
            and issue_statuses.count(409) == 1
            and all(float(value) >= 0 for value in quantities_after)
        )

        # Concurrent receipts against an order for 10 units.
        supplier = client.post("/api/v1/suppliers", json={"name": "Perf Supplier"})
        if supplier.status_code != 201:
            raise RuntimeError(supplier.text)
        part2 = client.post(
            "/api/v1/parts",
            json={
                "internal_code": "PERF-CONC-RECEIPT",
                "name": "Concurrent receipt part",
                "category_id": category_id,
                "base_unit": "pcs",
                "quantity_scale": 0,
            },
        )
        if part2.status_code != 201:
            raise RuntimeError(part2.text)
        order = client.post(
            "/api/v1/purchase-orders",
            json={
                "supplier_id": supplier.json()["id"],
                "order_no": "PERF-CONC-PO",
                "items": [{"part_id": part2.json()["id"], "quantity": "10"}],
            },
        )
        if order.status_code != 201:
            raise RuntimeError(order.text)
        order_id = order.json()["id"]
        confirm = client.post(f"/api/v1/purchase-orders/{order_id}/confirm", json={})
        if confirm.status_code != 200:
            raise RuntimeError(confirm.text)
        order_detail = client.get(f"/api/v1/purchase-orders/{order_id}").json()
        item_id = order_detail["items"][0]["id"]

        def receipt(quantity: str, key: str) -> httpx.Response:
            with new_client() as worker:
                return worker.post(
                    f"/api/v1/purchase-orders/{order_id}/receipts",
                    headers={"Idempotency-Key": key},
                    json={
                        "items": [
                            {
                                "purchase_item_id": item_id,
                                "disposition": "qualified",
                                "quantity": quantity,
                                "location_id": location_id,
                                "lot_code": f"PERF-REC-{key}",
                            }
                        ],
                        "notes": "performance concurrency check",
                    },
                )

        barrier2 = threading.Barrier(2)

        def receipt_wrapper(quantity: str, key: str) -> httpx.Response:
            barrier2.wait()
            return receipt(quantity, key)

        with ThreadPoolExecutor(max_workers=2) as pool:
            receipt_responses = list(
                pool.map(
                    lambda args: receipt_wrapper(*args),
                    [("6", "perf-receipt-a"), ("6", "perf-receipt-b")],
                )
            )
        receipt_statuses = sorted(response.status_code for response in receipt_responses)
        final_order = client.get(f"/api/v1/purchase-orders/{order_id}").json()
        received = final_order["items"][0]["qty_received"]
        receipt_ok = (
            receipt_statuses.count(200) == 1
            and receipt_statuses.count(409) == 1
            and float(received) <= 10
        )
        return {
            "concurrent_issue": {
                "statuses": issue_statuses,
                "quantities_after": quantities_after,
                "no_negative_stock": all(float(value) >= 0 for value in quantities_after),
                "passed": issue_ok,
            },
            "concurrent_receipt": {
                "statuses": receipt_statuses,
                "qty_received": received,
                "over_receive_prevented": float(received) <= 10,
                "passed": receipt_ok,
            },
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parts", type=int, default=20_000)
    parser.add_argument("--movements", type=int, default=100_000)
    parser.add_argument("--concurrency", type=int, default=5)
    parser.add_argument("--requests", type=int, default=60)
    parser.add_argument("--import-rows", type=int, default=500)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--keep-data", action="store_true")
    args = parser.parse_args()

    workdir = Path(tempfile.mkdtemp(prefix="partstow-perf-"))
    data_dir = workdir / "data"
    database_path = workdir / "perf.db"
    settings = Settings(
        _env_file=None,
        secret_key="perf-benchmark-secret-" + "x" * 32,
        data_dir=data_dir,
        database_url=f"sqlite:///{database_path}",
        base_url="http://127.0.0.1",
        log_level="WARNING",
        frontend_dist=None,
        upload_max_size=10 * 1024 * 1024,
        import_max_rows=2000,
        external_api_retry_backoff_seconds=0.0,
    )
    db = Database(settings)
    started_seed = time.perf_counter()
    Base.metadata.create_all(db.engine)
    with db.session() as session:
        seed_roles(session)
        session.add(CodeSequence(name="part", next_value=1))
        session.commit()
    seed_info = seed_database(db, args.parts, args.movements)
    seed_seconds = round(time.perf_counter() - started_seed, 2)

    app = create_app(settings)
    port = find_free_port()
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", access_log=False)
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{port}"
    deadline = time.time() + 30
    while time.time() < deadline:
        try:
            ready = httpx.get(base_url + "/api/v1/health/ready", timeout=2)
            if ready.status_code == 200:
                break
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    else:
        raise RuntimeError("server did not become ready")

    try:
        with httpx.Client(base_url=base_url, timeout=60) as client:
            login = client.post(
                "/api/v1/auth/local/login",
                json={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD},
            )
            if login.status_code != 200:
                raise RuntimeError(f"login failed: {login.text}")
            csrf = login.json()["csrf_token"]
            cookies = {cookie.name: cookie.value for cookie in client.cookies.jar}
            admin_headers = {"X-CSRF-Token": csrf}

            page_results = benchmark_requests(
                base_url,
                cookies,
                [
                    ("parts_page_1", "/api/v1/parts", {"page": 1, "page_size": 20}),
                    ("parts_page_500", "/api/v1/parts", {"page": 500, "page_size": 20}),
                    (
                        "parts_search_internal_code",
                        "/api/v1/parts",
                        {"q": "PERF-012345", "page": 1, "page_size": 20},
                    ),
                    (
                        "parts_search_mpn",
                        "/api/v1/parts",
                        {"q": "MPN-012345", "page": 1, "page_size": 20},
                    ),
                    (
                        "global_search",
                        "/api/v1/search",
                        {"q": "Perf Part 01234", "limit": 20},
                    ),
                    (
                        "parts_manufacturer_filter",
                        "/api/v1/parts",
                        {
                            "manufacturer_id": seed_info["manufacturer_id"],
                            "page": 1,
                            "page_size": 20,
                        },
                    ),
                    (
                        "movements_page_1",
                        "/api/v1/movements",
                        {"page": 1, "page_size": 20, "sort": "-occurred_at"},
                    ),
                    (
                        "movements_part_filter",
                        "/api/v1/movements",
                        {
                            "part_id": seed_info["part_id"],
                            "page": 1,
                            "page_size": 20,
                            "sort": "-occurred_at",
                        },
                    ),
                ],
                concurrency=args.concurrency,
                total_requests=args.requests,
            )

            import_result = benchmark_csv_import(
                base_url,
                admin_headers,
                cookies,
                args.import_rows,
                category_code=CATEGORY_CODE,
                manufacturer=MANUFACTURER_NAME,
            )

            concurrency_result = concurrent_inventory_checks(
                base_url,
                admin_headers,
                cookies,
                category_id=str(seed_info["category_id"]),
                location_id=str(seed_info["location_id"]),
            )

            # Export performance (CSV of all parts is a separate large response).
            export_started = time.perf_counter()
            export_response = client.get(
                "/api/v1/exports/parts",
                params={"format": "csv"},
                headers=admin_headers,
            )
            export_seconds = round(time.perf_counter() - export_started, 2)
            export_ok = export_response.status_code == 200 and len(export_response.content) > 0
    finally:
        server.should_exit = True
        thread.join(timeout=20)

    report = {
        "version": __version__,
        "generated_at": datetime.now(UTC).isoformat(),
        "environment": {
            "cpu_model": cpu_model(),
            "cpu_count": os.cpu_count(),
            "memory_total_gb": memory_total_gb(),
            "platform": platform.platform(),
            "python": platform.python_version(),
            "sqlite": __import__("sqlite3").sqlite_version,
            "database": "sqlite",
            "worker": "uvicorn single process",
        },
        "dataset": {
            "parts": args.parts,
            "stock_movements": args.movements,
            "stock_items": args.movements // 100 if args.movements else 0,
            "seed_seconds": seed_seconds,
        },
        "targets": {
            "ordinary_pagination_p95_ms": 500,
            "indexed_search_p95_ms": 500,
            "csv_import_500_rows_seconds": 30,
        },
        "pagination_and_search": page_results,
        "csv_import": import_result,
        "export_parts_csv_seconds": export_seconds,
        "export_parts_csv_ok": export_ok,
        "concurrency": concurrency_result,
    }
    report["acceptance"] = {
        "parts_page_1_p95_within_target": page_results["parts_page_1"]["p95_ms"] <= 500,
        "parts_search_p95_within_target": page_results["parts_search_mpn"]["p95_ms"] <= 500,
        "csv_import_within_target": import_result["passed_target"],
        "concurrent_issue_no_negative": concurrency_result["concurrent_issue"]["passed"],
        "concurrent_receipt_no_over_receive": concurrency_result["concurrent_receipt"]["passed"],
    }

    serialized = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(serialized + "\n", encoding="utf-8")
    print(serialized)
    db.dispose()
    if not args.keep_data:
        shutil.rmtree(workdir, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
