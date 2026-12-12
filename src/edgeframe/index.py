"""Grouped postings over accepted routed requests.

Each route bucket stores record ids already in the global answer order
``(-risk, stamp, id)``, so a question only has to walk the risk prefix and
take its head.  The volume format is a compact, deterministic JSON table
with code dictionaries for the few repeated string columns; it contains no
wall-clock or random material, so two builds of the same batch serialize
byte-for-byte identically and a restored volume answers identically.
"""

from __future__ import annotations

import json

from . import Tally
from .ingest import EDGES, SHAPES

_MAGIC = "EF1"

# Column order inside a table row: id, stamp, edge-code, route-code, risk,
# shape-code.  Record ids equal their row position in ``records`` but are
# still emitted explicitly so the table is self-describing.
_ROW_ID, _ROW_STAMP, _ROW_EDGE, _ROW_ROUTE, _ROW_RISK, _ROW_SHAPE = range(6)


def _rank_key(by_id, rid):
    record = by_id[rid]
    return (-record["risk"], record["stamp"], record["id"])


def build(records, tally=None):
    """File every accepted item under its route label, ranked once."""
    tally = Tally() if tally is None else tally
    groups = {}
    by_id = {}
    for record in records:
        tally.charge(1)  # one filing point per accepted record
        rid = record["id"]
        by_id[rid] = record
        groups.setdefault(record["route"], []).append(rid)

    for ids in groups.values():
        ids.sort(key=lambda rid, _by_id=by_id: _rank_key(_by_id, rid))

    keys = sorted(groups)
    return {
        "records": list(records),
        "by_id": by_id,
        "groups": groups,
        # Alias under the contract's bucket key.
        "routes": groups,
        "keys": keys,
    }


def serialize(index):
    """Write the table out as deterministic compact bytes."""
    records = index["records"]
    routes = list(index["keys"])
    route_code = {route: i for i, route in enumerate(routes)}
    edge_code = {edge: i for i, edge in enumerate(EDGES)}
    shape_code = {shape: i for i, shape in enumerate(SHAPES)}

    rows = []
    for record in records:
        rows.append([
            record["id"],
            record["stamp"],
            edge_code[record["edge"]],
            route_code[record["route"]],
            record["risk"],
            shape_code[record["shape"]],
        ])

    payload = {
        "m": _MAGIC,
        "e": list(EDGES),
        "s": list(SHAPES),
        "r": routes,
        "t": rows,
    }
    return json.dumps(
        payload, separators=(",", ":"), sort_keys=False, ensure_ascii=False
    ).encode("utf-8")


def _records_from_table(payload):
    edges = payload["e"]
    shapes = payload["s"]
    routes = payload["r"]
    records = []
    for row in payload["t"]:
        if not isinstance(row, list) or len(row) != 6:
            raise ValueError("malformed table row")
        rid, stamp, edge_i, route_i, risk, shape_i = row
        if not (isinstance(rid, int) and not isinstance(rid, bool)):
            raise ValueError("bad id column")
        if not (isinstance(stamp, int) and not isinstance(stamp, bool)):
            raise ValueError("bad stamp column")
        if not (isinstance(risk, int) and not isinstance(risk, bool)):
            raise ValueError("bad risk column")
        if not (isinstance(edge_i, int) and 0 <= edge_i < len(edges)):
            raise ValueError("bad edge code")
        if not (isinstance(route_i, int) and 0 <= route_i < len(routes)):
            raise ValueError("bad route code")
        if not (isinstance(shape_i, int) and 0 <= shape_i < len(shapes)):
            raise ValueError("bad shape code")
        records.append({
            "id": rid,
            "stamp": stamp,
            "edge": edges[edge_i],
            "route": routes[route_i],
            "risk": risk,
            "shape": shapes[shape_i],
        })
    return records


def deserialize(data):
    """Rebuild a table from :func:`serialize` output (or the old envelope)."""
    if isinstance(data, (bytes, bytearray)):
        data = bytes(data).decode("utf-8")
    payload = json.loads(data)
    if not isinstance(payload, dict) or payload.get("m") != _MAGIC:
        raise ValueError("unknown table payload")

    if "t" in payload:
        records = _records_from_table(payload)
    else:  # pragma: no cover - compatibility with the original envelope
        records = [dict(record) for record in payload["records"]]

    return build(records)
