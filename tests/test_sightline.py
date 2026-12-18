"""Pytest suite for C9 Sightline analytics, GRID streaming ingestion, and non-redistribution checks."""

from __future__ import annotations

import json
from pathlib import Path

from pipeline.analytics import (
    bucket_round_time,
    classify_angle_stance,
    classify_utility_tier,
    compute_density_grid,
    derive_anti_strat,
    format_evidence,
    wilson_ci,
)
from pipeline.generate_synthetic_demo import build_synthetic_dataset
from pipeline.ingest_grid import ingest_series_files, load_valid_sessions, merge_state


def test_utility_tier_taxonomy_prioritizes_placeable():
    assert classify_utility_tier("Cypher Trapwire") == "Placeable"
    assert classify_utility_tier("Killjoy Alarmbot") == "Placeable"
    assert classify_utility_tier("Vyse Shear") == "Placeable"
    assert classify_utility_tier("Recon Bolt") == "Recon"
    assert classify_utility_tier("Dark Cover") == "Smoke"
    assert classify_utility_tier("Snake Bite") == "Stall"
    assert classify_utility_tier("Flashpoint") == "Flash"


def test_time_bucketing_and_operator_stance():
    assert bucket_round_time(12.5) == "0-20s"
    assert bucket_round_time(25.0) == "20-40s"
    assert bucket_round_time(48.0) == "40s+"
    assert classify_angle_stance(0.75, 0.35, 14.0, "Defense") == "aggressive_forward"
    assert classify_angle_stance(0.75, 0.72, 28.0, "Defense") == "passive_pixel"


def test_evidence_wilson_ci_and_density_grid():
    assert format_evidence(75, 100) == "75/100 rounds (75.0%)"
    lo, hi = wilson_ci(75, 100)
    assert 0.65 < lo < 0.75 < hi < 0.85

    grid = compute_density_grid([(0.1, 0.1), (0.1, 0.1), (0.9, 0.9)], bins=4)
    assert len(grid) == 4
    assert grid[0][0] == 1.0
    assert grid[3][3] == 0.5


def test_anti_strat_and_self_scout_rules():
    recs = derive_anti_strat({
        "rounds_analyzed": 100,
        "early_placeable_hits": 76,
        "top_placeable_zone": "B Main Lane",
        "operator_rounds": 40,
        "operator_aggressive_hits": 28,
        "primary_op_player": "OXY",
        "top_op_zone": "A Main Peek",
        "win_rate_with_op": 0.68,
        "win_rate_without_op": 0.45,
        "is_self_scout": True,
    })
    types = {r["type"] for r in recs}
    assert {"ANTI_STRAT", "OP_COUNTER", "ECONOMY_DENIAL", "SELF_SCOUT_ALERT"} <= types


def test_streaming_ingest_valid_sessions_and_supplements(tmp_path: Path):
    meta_dir = tmp_path / "meta"
    meta_dir.mkdir()
    (meta_dir / "games.csv").write_text(
        "series_id,session,session_valid\n999001,1,true\n999001,2,false\n",
        encoding="utf-8",
    )
    valid = load_valid_sessions(meta_dir)
    assert ("999001", 1) in valid
    assert ("999001", 2) not in valid

    supp_path = tmp_path / "999001.jsonl"
    supp_path.write_text(
        json.dumps({"grid_event_id": "ev-1", "occurred_at": "2026-08-01T00:00:01Z", "x": 0.22, "y": 0.38, "zone": "B Main"}) + "\n",
        encoding="utf-8",
    )

    feed_path = tmp_path / "events_999001_grid.jsonl"
    envelopes = [
        {
            "id": "env-1",
            "seriesId": "999001",
            "sequenceNumber": 1,
            "occurredAt": "2026-08-01T00:00:01Z",
            "events": [
                {
                    "id": "ev-1",
                    "type": "player-used-ability",
                    "includesFullState": True,
                    "seriesState": {"currentMap": "Ascent"},
                    "actor": {
                        "id": "p1",
                        "state": {
                            "teamName": "Cloud9",
                            "name": "Xeppaa",
                            "character": "Cypher",
                            "side": "Defense",
                            "roundNumber": 1,
                            "roundElapsedSec": 11.0,
                        },
                    },
                    "target": {"name": "Trapwire"},
                },
                {
                    "id": "ev-2",
                    "type": "player-bought-weapon",
                    "includesFullState": False,
                    "seriesState": {},
                    "actor": {
                        "id": "p2",
                        "state": {
                            "teamName": "Cloud9",
                            "name": "OXY",
                            "character": "Jett",
                            "side": "Defense",
                            "weapon": "Operator",
                            "roundNumber": 1,
                            "roundElapsedSec": 14.0,
                            "position": {"x": 0.76, "y": 0.36},
                        },
                    },
                },
            ],
        },
        # Session 2 flagged session_valid=false in meta/games.csv -> must be ignored
        {
            "id": "env-2",
            "seriesId": "999001",
            "sequenceNumber": 1,
            "occurredAt": "2026-08-01T00:10:00Z",
            "events": [
                {
                    "id": "ev-3",
                    "type": "player-used-ability",
                    "includesFullState": True,
                    "seriesState": {"currentMap": "Haven"},
                    "actor": {"id": "p9", "state": {"teamName": "InvalidTeam", "roundNumber": 9}},
                    "target": {"name": "Trapwire"},
                }
            ],
        },
    ]
    feed_path.write_text("\n".join(json.dumps(e) for e in envelopes) + "\n", encoding="utf-8")

    merged = merge_state({"currentMap": "Ascent", "nested": {"a": 1}}, {"nested": {"b": 2}})
    assert merged == {"currentMap": "Ascent", "nested": {"a": 1, "b": 2}}

    res = ingest_series_files([feed_path], supplements_dir=tmp_path, valid_sessions=valid)
    assert res["grid_data_included"] is False
    assert len(res["matchups"]) == 1
    m = res["matchups"][0]
    assert m["team"] == "Cloud9"
    assert m["is_self_scout"] is True
    assert m["utility_events"][0]["zone"] == "B Main"
    assert m["operator_events"][0]["stance"] == "aggressive_forward"


def test_synthetic_demo_contains_no_grid_data():
    demo = build_synthetic_dataset()
    assert demo["source"] == "synthetic_non_grid_demo"
    assert demo["grid_data_included"] is False
    assert len(demo["matchups"]) >= 4
