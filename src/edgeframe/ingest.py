"""Intake for an edge request router.

Every raw ledger line is a six-field framing record::

    stamp;edge;route;method;lengths;codings

The parser is strict: a line that does not match the on-wire grammar is
refused and charged to exactly one of the six reason buckets.  Accepted
lines are reduced to the six columns a question can ever read; the risk
score is computed here with the same formula the offline reference uses.
"""

from __future__ import annotations

import re

from . import Tally

STAMP_LO = 1600000000
STAMP_HI = 1900000000
RISK_MAX = 120
LENGTH_MAX = 10000

EDGES = ("e01", "e02", "e03", "e04", "e05", "e06", "e07", "e08")
VERBS = ("GET", "HEAD", "POST", "PUT")
CODINGS = ("chunked", "deflate", "gzip", "identity")
SHAPES = ("none", "cl", "te", "cl+te")

# The six refusal categories, in the order the fields are checked.
CODES = (
    "bad_fields",
    "bad_stamp",
    "bad_edge",
    "bad_route",
    "bad_method",
    "bad_header",
)

_EDGE_SET = frozenset(EDGES)
_VERB_SET = frozenset(VERBS)
_CODING_SET = frozenset(CODINGS)
_EDGE_CANON = {edge: edge for edge in EDGES}
_SHAPE_CANON = {shape: shape for shape in SHAPES}

_STAMP_RE = re.compile(r"^[0-9]+$")
_CANON_INT_RE = re.compile(r"^(0|[1-9][0-9]*)$")
# Routes are lower-case path tokens (the generated ledger only ever uses
# lower-case subjects; an upper-case whole-record dump must be refused).
_ROUTE_RE = re.compile(r"^/[a-z0-9/_.-]{1,32}$")


def score(method, route, lengths, codings):
    """Exact mirror of the ledger's offline risk formula.

    ``lengths``/``codings`` are the parsed token lists (strings) or ``None``
    when the field was ``-``.
    """
    risk = 5
    if lengths is not None and codings is not None:
        risk += 45
    if lengths is not None and len(set(lengths)) > 1:
        risk += 30
    if codings is not None and "chunked" in codings and codings[-1] != "chunked":
        risk += 25
    if codings is not None and "chunked" in codings and "identity" in codings:
        risk += 20
    if lengths is not None and method == "GET" and max(int(value) for value in lengths) > 0:
        risk += 8
    if ".." in route:
        risk += 12
    if codings is not None and len(codings) > 1:
        risk += 6
    return min(RISK_MAX, risk)


def shape_of(lengths, codings):
    parts = []
    if lengths is not None:
        parts.append("cl")
    if codings is not None:
        parts.append("te")
    return "+".join(parts) if parts else "none"


def _parse_lengths(text):
    """Return the canonical length token list, or raise ``ValueError``."""
    tokens = text.split(",")
    if len(tokens) > 2:
        raise ValueError("too many length tokens")
    values = []
    for token in tokens:
        if not _CANON_INT_RE.match(token):
            raise ValueError("bad length token")
        value = int(token)
        if value > LENGTH_MAX:
            raise ValueError("length out of range")
        values.append(token)
    return values


def _parse_codings(text):
    """Return the canonical coding token list, or raise ``ValueError``."""
    tokens = text.split(",")
    if not 1 <= len(tokens) <= 2:
        raise ValueError("bad coding count")
    if len(set(tokens)) != len(tokens):
        raise ValueError("duplicate coding")
    for token in tokens:
        if token not in _CODING_SET:
            raise ValueError("unknown coding")
    return tokens


def read(lines, tally=None):
    """Split raw lines into records.

    Returns ``(records, reasons)`` where ``reasons`` maps each of the six
    codes to the number of lines refused for that reason.  Record ids are
    the ordinal among *accepted* lines, which matches the deterministic
    batch layout (rejects are inserted between contiguous good slices).
    """
    tally = Tally() if tally is None else tally
    records = []
    reasons = {}
    route_canon = {}

    def refuse(code):
        reasons[code] = reasons.get(code, 0) + 1

    for line in lines:
        # One metering point per inspected line: registration work.
        tally.charge(1)

        parts = line.strip().split(";")
        if len(parts) != 6:
            refuse("bad_fields")
            continue
        stamp_text, edge, route, method, lengths_text, codings_text = parts

        if not _STAMP_RE.match(stamp_text):
            refuse("bad_stamp")
            continue
        stamp = int(stamp_text)
        if not STAMP_LO <= stamp <= STAMP_HI:
            refuse("bad_stamp")
            continue

        if edge not in _EDGE_SET:
            refuse("bad_edge")
            continue
        edge = _EDGE_CANON[edge]

        if not _ROUTE_RE.match(route):
            refuse("bad_route")
            continue
        route = route_canon.setdefault(route, route)

        if method not in _VERB_SET:
            refuse("bad_method")
            continue

        try:
            lengths = None if lengths_text == "-" else _parse_lengths(lengths_text)
            codings = None if codings_text == "-" else _parse_codings(codings_text)
        except ValueError:
            refuse("bad_header")
            continue

        risk = score(method, route, lengths, codings)
        shape = _SHAPE_CANON[shape_of(lengths, codings)]
        records.append({
            "id": len(records),
            "stamp": stamp,
            "edge": edge,
            "route": route,
            "risk": risk,
            "shape": shape,
        })

    return records, reasons
