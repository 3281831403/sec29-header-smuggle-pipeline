"""Question checking and answer assembly."""

from __future__ import annotations

import re

from . import Tally
from .ingest import RISK_MAX

TAKE_MIN = 1
TAKE_MAX = 40
FLOOR_MIN = 0

# Questions name the same lower-case path subjects as the ledger; an upper
# case spelling is still normalized for lookup because the reference oracle
# lower-cases the route, but spaces / missing slashes / weird characters are
# rejected outright.
_SUBJECT = re.compile(r"^/[A-Za-z0-9/_.-]{1,32}$")
_SPEC_KEYS = frozenset(("route", "min_risk", "limit"))


def valid(spec):
    """Return ``(ok, reason)`` for a question.

    A question must be a dict with exactly the three contract columns and
    strictly typed integer bounds (``bool`` is not an integer here).
    """
    if not isinstance(spec, dict):
        return False, "bad_spec"
    if frozenset(spec.keys()) != _SPEC_KEYS:
        return False, "bad_spec"

    route = spec["route"]
    if not isinstance(route, str) or not _SUBJECT.match(route):
        return False, "bad_route"

    floor = spec["min_risk"]
    if isinstance(floor, bool) or not isinstance(floor, int):
        return False, "bad_floor"
    if not FLOOR_MIN <= floor <= RISK_MAX:
        return False, "bad_floor"

    take = spec["limit"]
    if isinstance(take, bool) or not isinstance(take, int):
        return False, "bad_limit"
    if not TAKE_MIN <= take <= TAKE_MAX:
        return False, "bad_limit"

    return True, ""


def normalize(spec):
    """Canonical lookup key/parameters for an already validated spec."""
    return {
        "route": spec["route"].lower(),
        "min_risk": spec["min_risk"],
        "limit": spec["limit"],
    }


def _hit(record):
    return {
        "id": record["id"],
        "stamp": record["stamp"],
        "edge": record["edge"],
        "route": record["route"],
        "risk": record["risk"],
        "shape": record["shape"],
    }


def run(index_obj, memo, spec, tally=None):
    """Assemble the answer list for an already checked question.

    The bucket is pre-ranked by ``(-risk, stamp, id)`` and risk is its
    primary descending key, so the floor filter is a prefix walk and the
    limit is a head slice.  Cached values are tuples of canonical hit dicts;
    every call returns fresh copies so a caller mutating an answer can never
    corrupt the store or a later question.  Cache hits charge no work units
    (the second pass over a warm group is nearly free).
    """
    tally = Tally() if tally is None else tally
    label = spec["route"]
    floor = spec["min_risk"]
    take = spec["limit"]
    key = (label, floor, take)

    cached = memo.fetch(key)
    if cached is not None:
        return [dict(hit) for hit in cached]

    by_id = index_obj["by_id"]
    bucket = index_obj["groups"].get(label, ())

    hits = []
    for rid in bucket:
        record = by_id[rid]
        if record["risk"] < floor:
            # Remaining ids have equal-or-lower risk due to the rank key.
            break
        hits.append(_hit(record))

    rows = hits[:take]
    memo.hold(key, tuple(rows))
    # One point for assembling the question plus one per delivered row.
    tally.charge(1 + len(rows))
    return [dict(hit) for hit in rows]
