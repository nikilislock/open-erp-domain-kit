import json
import subprocess
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from erpkit import BatchError, SCHEMA, VALIDATOR, replay


ROOT = Path(__file__).resolve().parent
EXAMPLE = json.loads((ROOT / "example.json").read_text(encoding="utf-8"))


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.batch = deepcopy(EXAMPLE)
        self.events = self.batch["events"]

    def test_schema_matches_published_dialect(self):
        VALIDATOR.check_schema(SCHEMA)
        VALIDATOR.validate(self.batch)

    def test_end_to_end_conserves_units(self):
        result = replay(self.batch)
        self.assertEqual(result["events_posted"], 8)
        self.assertEqual(result["orders"]["PO-7"]["received"], 10)
        self.assertEqual(result["orders"]["PO-7"]["status"], "received")
        self.assertEqual(result["stock"], [
            {"location": "BENCH", "sku": "WHEEL", "units": 1},
            {"location": "STORE", "sku": "WHEEL", "units": 7},
        ])
        self.assertEqual(result["jobs"]["JOB-5"], {
            "asset": "CART-1", "status": "closed", "consumed": {"WHEEL": 2},
        })

    def test_partial_receipt_and_replay(self):
        del self.events[2:]
        result = replay(self.batch)
        self.assertEqual(result["orders"]["PO-7"]["status"], "partial")
        self.assertEqual(result["stock"][0]["units"], 6)
        self.assertEqual(result, replay(self.batch))

    def test_supported_structure(self):
        cases = [
            (0, {"sku": ""}), (0, {"units": True}), (0, {"units": 0}),
            (1, {"units": 0.5}), (1, {"unexpected": "field"}),
            (1, {"type": "stock.unknown"}),
        ]
        for index, changes in cases:
            with self.subTest(changes=changes):
                batch = deepcopy(self.batch)
                batch["events"][index].update(changes)
                with self.assertRaisesRegex(BatchError, "Invalid structure"):
                    replay(batch)

    def test_posting_rules(self):
        cases = [
            (1, {"id": "E1"}, "duplicate event ID"),
            (1, {"order": "PO-8"}, "unknown purchase order"),
            (2, {"units": 5}, "receipt exceeds ordered units"),
            (3, {"destination": "STORE"}, "source and destination must differ"),
            (3, {"units": 11}, "insufficient stock"),
            (5, {"job": "JOB-X"}, "unknown work order"),
            (6, {"units": 4}, "insufficient stock"),
        ]
        for index, changes, expected in cases:
            with self.subTest(changes=changes):
                batch = deepcopy(self.batch)
                batch["events"][index].update(changes)
                with self.assertRaisesRegex(BatchError, expected):
                    replay(batch)

    def test_state_transitions(self):
        for index, earlier, expected in [
            (1, 0, "purchase order already exists"),
            (5, 4, "work order already exists"),
            (5, 6, "must be active to consume"),
            (5, 7, "must be active to close"),
            (6, 5, "must be open to start"),
        ]:
            with self.subTest(index=index, earlier=earlier):
                batch = deepcopy(self.batch)
                batch["events"][index] = {**self.events[earlier], "id": "NEW"}
                with self.assertRaisesRegex(BatchError, expected):
                    replay(batch)
        self.events.append({**self.events[6], "id": "E9"})
        with self.assertRaisesRegex(BatchError, "must be active to consume"):
            replay(self.batch)

    def test_locations_and_skus_are_independent(self):
        for changes in ({"location": "MISSING"}, {"sku": "SPROCKET"}):
            with self.subTest(changes=changes):
                batch = deepcopy(self.batch)
                batch["events"][6].update(changes)
                with self.assertRaisesRegex(BatchError, "insufficient stock"):
                    replay(batch)

    def test_cli_exits_without_partial_output(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "input.json"
            self.events[6]["units"] = 4
            path.write_text(json.dumps(self.batch), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(ROOT / "erpkit.py"), str(path)],
                capture_output=True, text=True,
            )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("Event 7 (E7)", result.stderr)


if __name__ == "__main__":
    unittest.main()
