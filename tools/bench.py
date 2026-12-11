"""Print the current value of every counted target next to its threshold.

Run from the repository root::

    python tools/bench.py

The batch is generated here, so the numbers move only when the implementation
moves.  Every line is one target: current value, comparison, threshold, verdict.
The last line repeats the readings in machine readable form.
"""

from __future__ import annotations

import gc
import json
import sys
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from edgeframe import Tally, index, pipeline  # noqa: E402

import random

CORPUS = 480
BAD = 19
QUERIES = 30
CAPACITY = 8
LARGE_CORPUS = 4800
LARGE_BAD = 190
LARGE_QUERIES = 300
ACCEPTED = CORPUS - BAD
LARGE_ACCEPTED = LARGE_CORPUS - LARGE_BAD
CAPACITIES = (0, 1, 4, 7)
SUBJECTS = ('/api/orders', '/api/pay', '/assets', '/auth/login', '/edge/cache', '/health', '/hooks', '/upload')
FLOORS = (0, 25, 50, 75)
SUBJECT_KEY = 'route'
VALUE_KEY = 'risk'
FLOOR_KEY = 'min_risk'
TAKE_KEY = 'limit'
HIT_KEYS = set(('id', 'stamp', 'edge', 'route', 'risk', 'shape'))
REPORT_KEYS = set(('accepted', 'rejected', 'reject_reasons', 'records', 'routes', 'requests', 'hits', 'cache_hits', 'cache_misses', 'version'))
BUCKET_KEY = 'routes'
CODES = ('bad_fields', 'bad_stamp', 'bad_edge', 'bad_route', 'bad_method', 'bad_header')
ACC_MIN = 0.95
QOPS_MAX = 243
QOPS_ONE_MAX = 86
WARM_RATIO_MAX = 0.05
BYTES_MAX = 23487
BUILD_MAX = 1957
LARGE_QOPS_MAX = 2624
MEM_MAX = 2573711
EDGES = ("e01", "e02", "e03", "e04", "e05", "e06", "e07", "e08")
VERBS = ("GET", "HEAD", "POST", "PUT")
CODINGS = ("chunked", "deflate", "gzip", "identity")


def score(method, route, lengths, codings):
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
    return min(120, risk)


def shape_of(lengths, codings):
    parts = []
    if lengths is not None:
        parts.append("cl")
    if codings is not None:
        parts.append("te")
    return "+".join(parts) if parts else "none"


def make_records(seed, n):
    rng = random.Random(seed)
    stamp = 1651000000
    out = []
    for _ in range(n):
        stamp += rng.randint(1, 13)
        edge = rng.choice(EDGES)
        route = rng.choice(SUBJECTS)
        if rng.random() < 0.08:
            route = route + "/../x"
        method = rng.choice(VERBS)
        roll = rng.random()
        if roll < 0.22:
            lengths = None
        elif roll < 0.50:
            lengths = [str(rng.randint(0, 900))]
        elif roll < 0.72:
            value = str(rng.randint(0, 900))
            lengths = [value, value]
        else:
            lengths = [str(rng.randint(0, 900)), str(rng.randint(901, 1800))]
        roll = rng.random()
        if roll < 0.38:
            codings = None
        elif roll < 0.68:
            codings = ["chunked"]
        elif roll < 0.84:
            codings = ["chunked", "identity"]
        else:
            codings = ["gzip", "chunked"]
        out.append({
            "id": len(out),
            "stamp": stamp,
            "edge": edge,
            "route": route,
            "risk": score(method, route, lengths, codings),
            "shape": shape_of(lengths, codings),
            "method": method,
            "lengths": lengths,
            "codings": codings,
        })
    return out


def render(record):
    lengths = "-" if record["lengths"] is None else ",".join(record["lengths"])
    codings = "-" if record["codings"] is None else ",".join(record["codings"])
    return "%d;%s;%s;%s;%s;%s" % (
        record["stamp"], record["edge"], record["route"], record["method"],
        lengths, codings,
    )


def hit_of(record):
    return {key: record[key] for key in HIT_KEYS}


def reference_hits(records, spec):
    hits = [hit_of(row) for row in records
            if row[SUBJECT_KEY] == spec[SUBJECT_KEY].lower()
            and row[VALUE_KEY] >= spec[FLOOR_KEY]]
    hits.sort(key=lambda hit: (-hit[VALUE_KEY], hit["stamp"], hit["id"]))
    return hits[:spec[TAKE_KEY]]


def bad_lines():
    s = "1651000000"
    return [
        "",
        "%s;e01;/api/orders;POST;12" % s,
        "%s;e01;/api/orders;POST;12;chunked;extra" % s,
        "16510000;e01;/api/orders;POST;12;-",
        "1651000x00;e01;/api/orders;POST;12;-",
        "1500000000;e01;/api/orders;POST;12;-",
        "%s;e1;/api/orders;POST;12;-" % s,
        "%s;edge01;/api/orders;POST;12;-" % s,
        "%s;e-1;/api/orders;POST;12;-" % s,
        "%s;e01;api/orders;POST;12;-" % s,
        "%s;e01;/api orders;POST;12;-" % s,
        "%s;e01;/api/orders;FETCH;12;-" % s,
        "%s;e01;/api/orders;POST;-1;-" % s,
        "%s;e01;/api/orders;POST;007;-" % s,
        "%s;e01;/api/orders;POST;1,2,3,4;-" % s,
        "%s;e01;/api/orders;POST;100000;-" % s,
        "%s;e01;/api/orders;POST;12;chunk" % s,
        "%s;e01;/api/orders;POST;12;chunked,chunked,gzip,identity" % s,
        "%s;e01;/api/orders;POST;12;," % s,
    ]


BAD_SPECS = [
    "not a question",
    None,
    17,
    {},
    {"route": "/api/orders", "min_risk": 0},
    {"route": "/api/orders", "min_risk": 0, "limit": 5, "extra": 1},
    {"route": "/api orders", "min_risk": 0, "limit": 5},
    {"route": "", "min_risk": 0, "limit": 5},
    {"route": "/api/orders", "min_risk": 0, "limit": 0},
    {"route": "/api/orders", "min_risk": 0, "limit": 41},
    {"route": "/api/orders", "min_risk": -1, "limit": 5},
    {"route": "/api/orders", "min_risk": 121, "limit": 5},
    {"route": "/api/orders", "min_risk": True, "limit": 5},
    {"route": "/api/orders", "min_risk": 0, "limit": True},
    {"route": 7, "min_risk": 0, "limit": 5},
]

def spec_at(label, floor, take):
    return {SUBJECT_KEY: label, FLOOR_KEY: floor, TAKE_KEY: take}


def make_specs(seed, n, take=None):
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        width = take if take is not None else rng.choice((2, 3, 4, 5, 6))
        out.append(spec_at(rng.choice(SUBJECTS), rng.choice(FLOORS), width))
    return out


def make_lines(seed, n):
    return [render(record) for record in make_records(seed, n)]


def upper_lines(seed, n):
    return [line.upper() for line in make_lines(seed, n)]


def batch_with_rejects(seed, total, bad):
    records = make_records(seed, total - bad)
    good = [render(record) for record in records]
    half = len(good) // 2
    noisy = bad_lines() * (bad // len(bad_lines()))
    return good[:half] + noisy + good[half:]


def f1(got, want):
    got_ids = {hit["id"] for hit in got}
    want_ids = {hit["id"] for hit in want}
    if not want_ids:
        return 1.0 if not got_ids else 0.0
    if not got_ids:
        return 0.0
    common = len(got_ids & want_ids)
    if not common:
        return 0.0
    precision = common / len(got_ids)
    recall = common / len(want_ids)
    return 2 * precision * recall / (precision + recall)


def ids(hits):
    return [hit["id"] for hit in hits]


def order_key(hit):
    return (-hit[VALUE_KEY], hit["stamp"], hit["id"])



def rows():
    out = []
    base = batch_with_rejects(21, CORPUS, BAD)
    records = make_records(21, CORPUS - BAD)
    tally = Tally()
    state = pipeline.build(base, capacity=CAPACITY, tally=tally)
    out.append(("intake+build units", tally.units, "<=", BUILD_MAX))
    report = pipeline.summarize(state)
    out.append(("accepted lines", report["accepted"], "==", ACCEPTED))
    out.append(("rejected lines", report["rejected"], "==", BAD))
    out.append(("payload bytes", len(index.serialize(state["index"])), "<=", BYTES_MAX))

    asked = pipeline.build(base, capacity=CAPACITY)
    scores = []
    for spec in make_specs(31, QUERIES):
        scores.append(f1(pipeline.search(asked, spec)["hits"], reference_hits(records, spec)))
    out.append(("mean overlap", round(sum(scores) / len(scores), 4), ">=", ACC_MIN))
    out.append(("question units", asked["tally"].units, "<=", QOPS_MAX))

    tight = pipeline.build(base, capacity=CAPACITY)
    for spec in make_specs(32, QUERIES, take=1):
        pipeline.search(tight, spec)
    out.append(("take1 units", tight["tally"].units, "<=", QOPS_ONE_MAX))

    warm = pipeline.build(base, capacity=CAPACITY)
    warm_specs = [spec_at(SUBJECTS[i % 3], FLOORS[i % 4], 5) for i in range(8)]
    before = warm["tally"].units
    first = [pipeline.search(warm, spec)["hits"] for spec in warm_specs]
    first_cost = warm["tally"].units - before
    before = warm["tally"].units
    second = [pipeline.search(warm, spec)["hits"] for spec in warm_specs]
    second_cost = warm["tally"].units - before
    out.append(("warm ratio", round(0.0 if not first_cost else second_cost / first_cost, 3),
                "<=", WARM_RATIO_MAX))
    wrong = sum(
        1 for spec, hits in zip(warm_specs, second)
        if ids(hits) != ids(reference_hits(records, spec))
    )
    out.append(("warm mismatch", wrong + (0 if first == second else 1), "==", 0))

    large_lines = batch_with_rejects(71, LARGE_CORPUS, LARGE_BAD)
    large_records = make_records(71, LARGE_CORPUS - LARGE_BAD)
    large = pipeline.build(large_lines, capacity=CAPACITY)
    large_scores = []
    for spec in make_specs(201, LARGE_QUERIES):
        large_scores.append(
            f1(pipeline.search(large, spec)["hits"], reference_hits(large_records, spec))
        )
    out.append(("tenfold overlap", round(sum(large_scores) / len(large_scores), 4),
                ">=", ACC_MIN))
    out.append(("tenfold units", large["tally"].units, "<=", LARGE_QOPS_MAX))

    memory_lines = batch_with_rejects(72, LARGE_CORPUS, LARGE_BAD)
    gc.collect()
    tracemalloc.start()
    memory_state = pipeline.build(memory_lines, capacity=CAPACITY)
    for spec in make_specs(202, 100):
        pipeline.search(memory_state, spec)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    out.append(("tenfold peak", peak, "<=", MEM_MAX))
    out.append(("tenfold accepted", pipeline.summarize(memory_state)["accepted"],
                "==", LARGE_ACCEPTED))

    faulty = pipeline.build(bad_lines())
    out.append(("faulty refused", pipeline.summarize(faulty)["rejected"], "==", BAD))

    probe = pipeline.build(make_lines(22, 80), capacity=CAPACITY)
    leaked = 0
    for spec in BAD_SPECS[:12]:
        try:
            if pipeline.search(probe, spec).get("ok"):
                leaked += 1
        except Exception:
            leaked += 1
    out.append(("invalid accepted", leaked, "==", 0))

    one = pipeline.build(make_lines(23, CORPUS), capacity=CAPACITY)
    two = pipeline.build(make_lines(23, CORPUS), capacity=CAPACITY)
    out.append(("same payload",
                1 if index.serialize(one["index"]) == index.serialize(two["index"]) else 0,
                "==", 1))
    out.append(("same summary", 1 if pipeline.text(one) == pipeline.text(two) else 0, "==", 1))
    out.append(("summary keys", len(pipeline.summarize(one)), "==", len(REPORT_KEYS)))
    return out


def main():
    print("%-22s %14s   %-12s %s" % ("target", "value", "threshold", "verdict"))
    failures = 0
    try:
        measured = rows()
    except Exception as exc:  # pragma: no cover - the shipped build can raise
        print("measurement failed: %r" % (exc,))
        return 1
    metrics = {}
    for name, value, op, limit in measured:
        if op == "<=":
            ok = value <= limit
        elif op == ">=":
            ok = value >= limit
        else:
            ok = value == limit
        failures += 0 if ok else 1
        metrics[name] = value
        print("%-22s %14s   %-12s %s" % (name, value, op + " " + str(limit),
                                         "PASS" if ok else "FAIL"))
    print("\n%d/%d targets met" % (len(measured) - failures, len(measured)))
    print("METRICS " + json.dumps(metrics, sort_keys=True))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
