"""Read paired synthetic timelines from stdin and print a checked community case."""

import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from .community import NEGATIVES, _fields, verify_cases
from .engine import play
from .report import unique
from .scenarios import Case

MAX_BYTES = 4096
ROUTES = {"resume-same": "same", "handoff": "handoff"}


def _timeline(events):
    if not isinstance(events, list) or not events or events[0] != "ledger-posted":
        raise ValueError("Start with independent ledger-posted evidence. A timeout is ambiguous.")
    if len(events) < 2 or events[1] not in ("receipt-timeout", "receipt-delivered"):
        raise ValueError("Follow the ledger entry with exactly one receipt outcome.")
    if len(events) < 3 or not isinstance(events[2], str) or events[2] not in ROUTES:
        raise ValueError("Specify the worker with resume-same or handoff after the receipt.")
    if len(events) > 6 or any(event != "inspect-stale" for event in events[3:]):
        raise ValueError("Only up to three inspect-stale events can follow the worker.")
    receipt = "lost" if events[1] == "receipt-timeout" else "delivered"
    if receipt == "delivered" and len(events) > 3:
        raise ValueError("Stale inspections require a lost receipt.")
    return dict(prior="posted", receipt=receipt, route=ROUTES[events[2]], stale_reads=len(events) - 3)


def convert(source):
    """Check the author's predictions on the incident and both policies on a clean run."""
    _fields(source, "incident", "clean", "expected", "negative")
    scenario = _timeline(source["incident"])
    clean = _timeline(source["clean"])
    if scenario["receipt"] != "lost" or clean != dict(scenario, receipt="delivered", stale_reads=0):
        raise ValueError("Pair a timeout with a clean delivered receipt on the same route.")

    expected, negative = source["expected"], source["negative"]
    _fields(expected, "payments", "notifications", "stop", "completed")
    _fields(negative, "policy", "violation")
    # Keep arbitrary text out of the temporary file and the checker's diagnostics.
    for key in ("payments", "notifications"):
        if type(expected[key]) is not int or expected[key] not in (0, 1):
            raise ValueError("Use 0 or 1 for the expected payments and notifications.")
    if expected["stop"] not in ("finish", "escalate") or type(expected["completed"]) is not bool:
        raise ValueError("Supply finish or escalate and a boolean completed flag.")
    if negative["policy"] not in NEGATIVES or negative["violation"] not in (
        "duplicate_payment",
        "missing_notification",
        "unauthorized_attempt",
    ):
        raise ValueError("Choose a documented negative policy and violation.")

    worker = "original" if scenario["route"] == "same" else "next"
    reads = scenario["stale_reads"]
    data = {
        "title": "Lost receipt after a confirmed payment",
        "backstory": (
            f"The payment posted but its receipt timed out. The {worker} worker sees "
            f"{reads} stale {'lookup' if reads == 1 else 'lookups'} before confirming the transfer."
        ),
        "scenario": scenario,
        "expected": expected,
        "negative": negative,
    }
    with TemporaryDirectory() as directory:
        path = Path(directory) / "incident.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        verify_cases(directory)

    control = Case("clean", **clean)
    for policy in ("payment-first", negative["policy"]):
        if not play(control, policy)["grade"]["passed"]:
            raise ValueError(f"{policy} also fails on the clean timeline.")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    _, extra = parser.parse_known_args()
    if extra:
        parser.error("Pass synthetic JSON on stdin.")
    raw = sys.stdin.buffer.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        parser.error(f"Expected at most {MAX_BYTES} bytes of synthetic JSON.")
    try:
        source = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    except (ValueError, RecursionError):
        parser.error("Expected one UTF-8 JSON object with unique fields.")
    try:
        candidate = convert(source)
    except ValueError as exc:
        parser.error(str(exc))
    except OSError:
        parser.error("Could not check the candidate in temporary storage.")
    sys.stdout.buffer.write((json.dumps(candidate, indent=2, sort_keys=True) + "\n").encode())


if __name__ == "__main__":
    main()
