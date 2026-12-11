"""Intake for an edge request router."""

from __future__ import annotations

from . import Tally

STAMP_LO = 1600000000
STAMP_HI = 1900000000
RISK_MAX = 120
VERBS = ("GET", "HEAD", "POST", "PUT")


def read(lines, tally=None):
    """Split raw lines into records; returns ``(records, reasons)``."""
    tally = Tally() if tally is None else tally
    records = []
    reasons = {}

    def refuse(code):
        reasons[code] = reasons.get(code, 0) + 1

    for line in lines:
        tally.charge(1)
        parts = line.strip().split(";")
        if len(parts) != 6:
            refuse("bad_fields")
            continue
        stamp_text, edge, route, method, lengths_text, codings_text = parts
        if not stamp_text.isdigit():
            refuse("bad_stamp")
            continue
        stamp = int(stamp_text)
        hints = int(lengths_text != "-") + int(codings_text != "-")
        risk = 4 + 6 * hints
        tally.charge(2)
        records.append({
            "id": len(records),
            "stamp": stamp,
            "edge": edge,
            "route": route,
            "risk": risk,
            "shape": "mixed" if hints == 2 else ("cl" if hints == 1 else "none"),
        })
    return records, reasons
