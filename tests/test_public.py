"""Public checks for sec29-header-smuggle-pipeline.

The batch below is generated deterministically, so a failure is reproducible.
Nothing here counts work units; it pins the contract the counted targets rest
on: what a batch reports about itself, what an answer row looks like, how the
floor narrows a bucket, and that a broken line never reaches the payload.
"""

from __future__ import annotations

import json

from edgeframe import pipeline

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


def test_batch_reports_clean_and_broken_lines():
    lines = make_lines(11, 46) + bad_lines()
    state = pipeline.build(lines)
    report = pipeline.summarize(state)
    assert report["accepted"] == 46
    assert report["rejected"] == len(bad_lines())
    assert report["records"] == 46
    assert sum(report["reject_reasons"].values()) == len(bad_lines())


def test_hit_shape_and_ranking():
    lines = make_lines(12, 104) + bad_lines()
    state = pipeline.build(lines)
    report = pipeline.summarize(state)
    assert report["rejected"] == len(bad_lines())
    spec = spec_at(SUBJECTS[0], FLOORS[0], 5)
    answer = pipeline.search(state, spec)
    assert answer["ok"] is True
    hits = answer["hits"]
    assert isinstance(hits, list)
    assert 0 < len(hits) <= 5
    for hit in hits:
        assert set(hit) == HIT_KEYS
        assert isinstance(hit["id"], int) and not isinstance(hit["id"], bool)
        assert isinstance(hit["stamp"], int)
        assert isinstance(hit[VALUE_KEY], int)
        assert hit[SUBJECT_KEY] == spec[SUBJECT_KEY].lower()
    order = [order_key(hit) for hit in hits]
    assert order == sorted(order)


def test_bucket_selection_and_order():
    lines = make_lines(13, 152) + bad_lines()
    records = make_records(13, 152)
    state = pipeline.build(lines)
    report = pipeline.summarize(state)
    assert report["accepted"] == 152
    assert report["records"] == 152
    spec = spec_at(SUBJECTS[1], FLOORS[1], 8)
    got = [hit["id"] for hit in pipeline.search(state, spec)["hits"]]
    want = [hit["id"] for hit in reference_hits(records, spec)]
    assert got
    assert got == want
    assert all(hit[VALUE_KEY] >= FLOORS[1] for hit in pipeline.search(state, spec)["hits"])


def test_broken_lines_stay_out_of_the_payload():
    good = make_lines(14, 24)
    lines = good[:12] + bad_lines() + good[12:]
    state = pipeline.build(lines)
    report = pipeline.summarize(state)
    assert report["accepted"] == 24
    assert report["rejected"] == len(bad_lines())
    assert report["records"] == 24


def test_summary_column_set():
    lines = make_lines(15, 40)
    state = pipeline.build(lines)
    report = pipeline.summarize(state)
    assert set(report) == REPORT_KEYS
    assert report["version"] == "1"
    assert report["accepted"] == 40
    rendered = pipeline.text(state)
    assert json.loads(rendered)["accepted"] == 40
