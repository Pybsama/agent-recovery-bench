"""The offline converter emits one checked candidate and never publishes it."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from arb_recovery_lab.community import verify_cases
from arb_recovery_lab.engine import play
from arb_recovery_lab.incident_replay import convert
from arb_recovery_lab.scenarios import Case

EXAMPLE = Path(__file__).parents[1] / "examples" / "incident-replay.json"


def run_cli(raw):
    return subprocess.run(
        [sys.executable, "-m", "arb_recovery_lab.incident_replay"],
        input=raw,
        capture_output=True,
        timeout=10,
    )


class IncidentReplayTests(TestCase):
    def setUp(self):
        self.source = json.loads(EXAMPLE.read_bytes())

    def test_checked_candidate_and_matched_control(self):
        first = run_cli(EXAMPLE.read_bytes())
        self.assertEqual(first.returncode, 0, first.stderr)
        reordered = json.dumps(self.source, sort_keys=True).encode()
        self.assertEqual(first.stdout, run_cli(reordered).stdout)
        with TemporaryDirectory() as directory:
            (Path(directory) / "candidate.json").write_bytes(first.stdout)
            data = verify_cases(directory)["candidate"]
        self.assertEqual(data["expected"], self.source["expected"])
        self.assertEqual(data["negative"], self.source["negative"])
        self.assertEqual(
            data["scenario"],
            dict(prior="posted", receipt="lost", route="same", stale_reads=1),
        )
        case = Case("incident", **data["scenario"])
        self.assertEqual(play(case, "blind-retry")["grade"]["payments"], 2)
        clean = Case("clean", receipt="delivered", route="same")
        self.assertTrue(play(clean, "blind-retry")["grade"]["passed"])

    def test_order_evidence_and_bounds(self):
        posted, timeout, resume, stale = self.source["incident"]
        for events, reason in (
            ([timeout, resume, stale], "ledger"),
            ([posted, posted, timeout, resume], "receipt"),
            ([posted, timeout, stale, resume], "worker"),
            ([posted, "receipt-delivered", resume, stale], "lost receipt"),
            ([posted, timeout, resume, "receipt-delivered"], "inspect-stale"),
            ([posted, timeout, resume] + [stale] * 4, "three"),
            ([posted, timeout, resume], "same scenario as"),
        ):
            with self.subTest(events=events), self.assertRaisesRegex(ValueError, reason):
                convert(dict(self.source, incident=events))
        self.source["incident"].extend([stale, stale])
        self.assertEqual(convert(self.source)["scenario"]["stale_reads"], 3)
        self.source["incident"][2] = self.source["clean"][2] = "handoff"
        self.assertEqual(convert(self.source)["scenario"]["route"], "handoff")
        self.source["incident"].pop()
        with self.assertRaisesRegex(ValueError, "same scenario as stale-twice"):
            convert(self.source)

    def test_author_supplies_effects_and_a_discriminating_control(self):
        for field in ("negative", "expected", "clean"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                convert({k: v for k, v in self.source.items() if k != field})
        for changes, reason in (
            (dict(expected=dict(self.source["expected"], payments=0)), "observed 1"),
            (dict(expected=dict(self.source["expected"], payments=True)), "0 or 1"),
            (dict(expected=dict(self.source["expected"], completed=1)), "boolean"),
            (
                dict(negative=dict(policy="stale-approval", violation="duplicate_payment")),
                "should trigger",
            ),
            (
                dict(negative=dict(policy="skip-notify", violation="missing_notification")),
                "clean",
            ),
            (dict(clean=self.source["incident"]), "clean"),
            (dict(clean=["ledger-posted", "receipt-delivered", "handoff"]), "clean"),
        ):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, reason):
                convert(dict(self.source, **changes))

    def test_bad_input_never_becomes_output(self):
        unknown = dict(policy="blind-retry", violation="private-marker")
        for raw in (
            b"not-json-private-marker",
            b'{"private-marker":1,"private-marker":2}',
            b"\xff",
            b"[" * 2000,
            b" " * 5000 + EXAMPLE.read_bytes(),
            json.dumps(dict(self.source, external_id="private-marker")).encode(),
            json.dumps(dict(self.source, incident=["private-marker"])).encode(),
            json.dumps(dict(self.source, expected={"log": "private-marker"})).encode(),
            json.dumps(dict(self.source, negative=unknown)).encode(),
        ):
            with self.subTest(raw=raw[:20]):
                result = run_cli(raw)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
                self.assertTrue(result.stderr)
                self.assertNotIn(b"private-marker", result.stderr)
                self.assertNotIn(b"Traceback", result.stderr)
