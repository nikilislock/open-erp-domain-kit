# Open ERP Domain Kit

A small reference model for tracing purchased parts from a purchase order to a maintenance job. Use the JSON Schema independently or run the Python example to check stock balances and work-order transitions. All sample records are fictional.

## Run the example

Use Python 3.10 or later in a virtual environment. From the repository root, run:

```sh
python -m pip install -r requirements.txt
python erpkit.py example.json
python -m unittest -v
```

The sample orders ten cart wheels, receives them in two deliveries, moves three to the repair bench and fits two to a cart. The output records **7 wheels in STORE, 1 at BENCH and 2 consumed by JOB-5**. The purchase order is fully received and the job is closed.

Try changing the second receipt in `example.json` from 4 to 5 units. Posting stops at event 3 with `receipt exceeds ordered units`. To try the model with your own fictional records, keep the same envelope and post events in chronological order.

## Event contract

[workflow.schema.json](workflow.schema.json) uses JSON Schema Draft 2020-12 to describe a versioned batch and its seven event shapes. Each event has an ID unique within the batch. Quantities are positive, whole units. The reference [replay function](erpkit.py) checks relationships across events and returns a fresh snapshot on every successful call.

| Event | Required fields besides id and type | Posting rule |
| --- | --- | --- |
| purchase.place | order, sku, units | Start a single-SKU order. The order ID must be unused. |
| stock.receive | order, location, units | Credit the ordered SKU to a location. Multiple receipts may total up to the ordered quantity. |
| stock.transfer | source, destination, sku, units | Move available stock between distinct locations. |
| maintenance.open | job, asset | Open a new work order against an asset. |
| maintenance.start | job | Start an open work order. |
| maintenance.consume | job, location, sku, units | Debit available stock and record consumption against an active job. |
| maintenance.close | job | Close an active work order. |

```mermaid
flowchart LR
    P[Purchase order] -->|receipt| S[Warehouse stock]
    S -->|transfer| B[Bench stock]
    B -->|consume| J[Active work order]
    O[Open work order] -->|start| J
    J -->|close| C[Closed work order]
```

The CLI prints JSON on success. A malformed batch, repeated event, invalid transition or stock shortage produces a diagnostic on stderr and exits with status 1. A failed replay produces no partial snapshot. For an embedded integration, import `replay` and catch `BatchError`.

## Scope and next contributions

Version 0.1 models one SKU per purchase order, fungible whole units and a single ordered event batch. Persistence, concurrency, serial numbers, valuation and authorization belong to the integrating application.

The next candidate feature is demonstrating a supplier return after a partial receipt. A contribution should include a small fictional event sequence, the expected final balances, and a test of what happens when a return exceeds the received quantity. See [CONTRIBUTING.md](CONTRIBUTING.md) for the workflow.

## License

[MIT](LICENSE)
