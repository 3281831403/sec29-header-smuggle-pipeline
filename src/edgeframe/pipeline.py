"""End to end wiring for one review."""

from __future__ import annotations

from . import Tally
from .cache import Memo
from . import index as index_mod
from . import ingest as ingest_mod
from . import query as query_mod
from . import report as report_mod

DEFAULT_CAPACITY = 8


def build(lines, capacity=DEFAULT_CAPACITY, tally=None):
    """Build the state for a batch of raw lines.

    ``tally`` (when supplied) meters intake + indexing; the returned state
    owns a separate tally for questions, matching the counted targets.
    """
    tally = Tally() if tally is None else tally
    capacity = int(capacity)
    records, reasons = ingest_mod.read(lines, tally)
    index_obj = index_mod.build(records, tally)
    rejected = sum(reasons.values())
    return {
        "capacity": capacity,
        "records": records,
        "index": index_obj,
        "cache": Memo(capacity),
        "tally": Tally(),
        "stats": {
            "seen": len(lines),
            "accepted": len(records),
            "rejected": rejected,
            "reject_reasons": reasons,
            "requests": 0,
            "hits": 0,
        },
    }


def search(state, spec):
    """Answer one question; ``{"ok": bool, "reason": str, "hits": [...]}``.

    Malformed questions are refused before any cache, tally or request/hit
    counter is touched, so a stream of junk questions leaves the run
    counters verbatim.
    """
    ok, reason = query_mod.valid(spec)
    if not ok:
        return {"ok": False, "reason": reason, "hits": []}

    normalized = query_mod.normalize(spec)
    rows = query_mod.run(state["index"], state["cache"], normalized, state["tally"])
    stats = state["stats"]
    stats["requests"] += 1
    stats["hits"] += len(rows)
    return {"ok": True, "reason": "", "hits": rows}


def summarize(state):
    """Return the run summary for a state."""
    return report_mod.build(state)


def text(state):
    """Return the rendered run summary for a state."""
    return report_mod.render(report_mod.build(state))
