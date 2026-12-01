"""Replay a self-contained ERP event batch and print its resulting balances."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from jsonschema import Draft202012Validator


SCHEMA = json.loads(Path(__file__).with_name("workflow.schema.json").read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA)


class BatchError(ValueError):
    """A batch cannot be posted as supplied."""


def require(condition, reason):
    if not condition:
        raise BatchError(reason)


def replay(batch):
    """Compute a new snapshot, returning it only if every event is valid."""
    error = next(VALIDATOR.iter_errors(batch), None)
    if error:
        path = "/".join(str(part) for part in error.absolute_path)
        raise BatchError(f"Invalid structure at /{path}: {error.message}")

    orders, jobs, balances, posted = {}, {}, Counter(), set()
    for position, event in enumerate(batch["events"], start=1):
        try:
            event_id = event["id"]
            require(event_id not in posted, "duplicate event ID")
            apply_event(event, orders, jobs, balances)
            posted.add(event_id)
        except BatchError as exc:
            raise BatchError(f"Event {position} ({event['id']}): {exc}") from exc

    stock = [
        {"location": location, "sku": sku, "units": units}
        for (location, sku), units in sorted(balances.items())
        if units
    ]
    return {"events_posted": len(posted), "orders": orders, "stock": stock, "jobs": jobs}


def apply_event(e, orders, jobs, balances):
    kind = e["type"]
    if kind == "purchase.place":
        require(e["order"] not in orders, "purchase order already exists")
        orders[e["order"]] = {
            "sku": e["sku"], "ordered": int(e["units"]), "received": 0, "status": "ordered"
        }
        return

    if kind == "stock.receive":
        require(e["order"] in orders, "unknown purchase order")
        order = orders[e["order"]]
        units = int(e["units"])
        received = order["received"] + units
        require(received <= order["ordered"], "receipt exceeds ordered units")
        order["received"] = received
        order["status"] = "received" if received == order["ordered"] else "partial"
        balances[e["location"], order["sku"]] += units
        return

    if kind == "stock.transfer":
        require(e["source"] != e["destination"], "source and destination must differ")
        debit_stock(balances, e["source"], e["sku"], int(e["units"]))
        balances[e["destination"], e["sku"]] += int(e["units"])
        return

    job_id = e["job"]
    if kind == "maintenance.open":
        require(job_id not in jobs, "work order already exists")
        jobs[job_id] = {"asset": e["asset"], "status": "open", "consumed": {}}
        return

    require(job_id in jobs, "unknown work order")
    job = jobs[job_id]
    if kind == "maintenance.start":
        require(job["status"] == "open", "work order must be open to start")
        job["status"] = "active"
    elif kind == "maintenance.consume":
        require(job["status"] == "active", "work order must be active to consume stock")
        units = int(e["units"])
        debit_stock(balances, e["location"], e["sku"], units)
        consumed = job["consumed"]
        consumed[e["sku"]] = consumed.get(e["sku"], 0) + units
    elif kind == "maintenance.close":
        require(job["status"] == "active", "work order must be active to close")
        job["status"] = "closed"


def debit_stock(balances, location, sku, units):
    require(balances[location, sku] >= units, f"insufficient stock for {sku} at {location}")
    balances[location, sku] -= units


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path, help="JSON event batch")
    args = parser.parse_args()
    try:
        snapshot = replay(json.loads(args.batch.read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print(json.dumps(snapshot, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
