"""Run summary (the fixed ten-column footer).

The report is a pure function of the run state: no clock, no randomness and
no extra columns, so building the same batch twice yields byte-identical
footer text.  Refused lines only appear as counters/reason totals; their
content never reaches the footer or the volume.
"""

from __future__ import annotations

import json

from . import __version__


def build(state):
    """Collect the ten fixed columns for a run."""
    stats = state["stats"]
    cache = state["cache"]
    index_obj = state["index"]
    return {
        "accepted": int(stats["accepted"]),
        "rejected": int(stats["rejected"]),
        "reject_reasons": dict(stats["reject_reasons"]),
        "records": int(stats["accepted"]),
        "routes": len(index_obj.get("groups", {})),
        "requests": int(stats["requests"]),
        "hits": int(stats["hits"]),
        "cache_hits": int(cache.hits),
        "cache_misses": int(cache.misses),
        "version": __version__,
    }


def render(report):
    """Render a summary as deterministic JSON text."""
    return json.dumps(report, indent=1, sort_keys=True, ensure_ascii=False)
