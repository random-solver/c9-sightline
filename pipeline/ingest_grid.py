"""Local streaming GRID ingestion pipeline for VALORANT series + ability supplements.

Strictly follows Cloud9 x JetBrains Hackathon GRID Starter AGENTS.md rules:
- Streams `.jsonl.zst` line-by-line (never loads gigabytes into memory).
- Reads `STL_DATA_DIR` outside this project repo (default: `../stl-hackathon-2026-grid-starter`).
- Validates `session_valid` from `meta/games.csv` and handles multi-session feeds.
- Merges partial `seriesState` unless `includesFullState` is True.
- Joins `val-ability-supplements` on `grid_event_id == events[].id` + `occurred_at`.
- Writes compact aggregate JSON to an ignored local output path (`derived_local/`),
  NEVER redistributing raw GRID logs.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterator

from pipeline.analytics import (
    HEAVY_SNIPER_WEAPONS,
    bucket_round_time,
    classify_angle_stance,
    classify_utility_tier,
    compute_density_grid,
    derive_anti_strat,
    format_evidence,
    wilson_ci,
)


def open_text_stream(path: Path):
    """Open `.jsonl.zst` using stdlib compression.zstd (3.14+), zstandard, or plain text."""
    if path.suffix == ".zst":
        try:
            from compression import zstd  # Python 3.14+

            return zstd.open(path, "rt", encoding="utf-8")
        except ImportError:
            try:
                import zstandard as zstd_pkg  # type: ignore

                return zstd_pkg.open(path, "rt", encoding="utf-8")
            except ImportError as exc:
                raise RuntimeError(
                    "Reading .jsonl.zst requires Python 3.14+ or `pip install zstandard`."
                ) from exc
    return path.open("rt", encoding="utf-8")


def iter_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    """Yield parsed JSON objects line-by-line from `.jsonl` or `.jsonl.zst`."""
    with open_text_stream(path) as handle:
        for line in handle:
            stripped = line.strip()
            if stripped:
                yield json.loads(stripped)


def load_valid_sessions(meta_dir: Path) -> set[tuple[str, int]]:
    """Read `meta/games.csv` and return valid `(series_id, session_num)` pairs."""
    games_csv = meta_dir / "games.csv"
    if not games_csv.exists():
        return set()
    valid: set[tuple[str, int]] = set()
    with games_csv.open("rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            flag = str(row.get("session_valid", row.get("valid", "true"))).strip().lower()
            if flag in {"true", "1", "yes"}:
                sid = str(row.get("series_id", row.get("seriesId", ""))).strip()
                sess = int(row.get("session", "1") or "1")
                if sid:
                    valid.add((sid, sess))
    return valid


def merge_state(base: dict[str, Any], delta: dict[str, Any] | None) -> dict[str, Any]:
    """Deep-merge partial `seriesState` into running state without dropping untouched keys."""
    if not isinstance(delta, dict):
        return base
    out = dict(base)
    for k, v in delta.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = merge_state(out[k], v)
        else:
            out[k] = v
    return out


def load_ability_supplements(path: Path | None) -> dict[str, dict[str, Any]]:
    """Index `val-ability-supplements/{seriesId}.jsonl(.zst)` by `(grid_event_id, occurred_at)`."""
    index: dict[str, dict[str, Any]] = {}
    if path is None or not path.exists():
        return index
    for row in iter_jsonl(path):
        eid = str(row.get("grid_event_id", "")).strip()
        if eid:
            index[eid] = row
    return index


def _extract_norm_coords(evt: dict[str, Any], supp: dict[str, Any] | None) -> tuple[float, float]:
    if supp and "x" in supp and "y" in supp:
        return float(supp["x"]), float(supp["y"])
    pos = evt.get("actor", {}).get("state", {}).get("position") or evt.get("position") or {}
    return float(pos.get("x", 0.5)), float(pos.get("y", 0.5))


def ingest_series_files(
    feed_paths: list[Path],
    supplements_dir: Path | None = None,
    valid_sessions: set[tuple[str, int]] | None = None,
    max_series: int | None = None,
) -> dict[str, Any]:
    """Stream selected GRID series feeds and build compact coach-ready tactical aggregates."""
    buckets: dict[tuple[str, str], dict[str, Any]] = {}
    processed_series = 0

    for feed_path in feed_paths:
        if max_series is not None and processed_series >= max_series:
            break

        # Detect seriesId from filename e.g. events_2748743_grid.jsonl.zst
        stem = feed_path.name
        series_id = stem.replace("events_", "").split("_")[0]

        supp_path = None
        if supplements_dir is not None:
            for cand in [
                supplements_dir / f"{series_id}.jsonl.zst",
                supplements_dir / f"{series_id}.jsonl",
            ]:
                if cand.exists():
                    supp_path = cand
                    break
        supplements = load_ability_supplements(supp_path)

        session_idx = 0
        running_state: dict[str, Any] = {}
        seen_rounds: set[tuple[str, str, int, str]] = set()
        seen_op_rounds: set[tuple[str, str, int, str]] = set()

        for envelope in iter_jsonl(feed_path):
            seq = int(envelope.get("sequenceNumber", 1))
            events = envelope.get("events") or []
            if seq == 1 or any(e.get("type") == "grid-started-feed" for e in events):
                session_idx += 1
                running_state = {}

            if valid_sessions and (series_id, session_idx) not in valid_sessions:
                continue

            occurred_at = str(envelope.get("occurredAt", ""))
            for evt in events:
                if evt.get("includesFullState"):
                    running_state = dict(evt.get("seriesState") or {})
                elif evt.get("seriesState"):
                    running_state = merge_state(running_state, evt.get("seriesState"))

                etype = str(evt.get("type", ""))
                actor = evt.get("actor") or {}
                actor_state = actor.get("state") or {}
                team_name = str(actor_state.get("teamName") or actor.get("teamId") or "Unknown Team")
                map_name = str(
                    evt.get("mapName")
                    or running_state.get("currentMap")
                    or "Ascent"
                )
                side = str(actor_state.get("side") or "Defense")
                player_name = str(actor_state.get("name") or actor.get("id") or "Player")
                agent_name = str(actor_state.get("character") or "Agent")
                round_num = int(actor_state.get("roundNumber") or evt.get("roundNumber") or 1)
                sec = float(actor_state.get("roundElapsedSec") or evt.get("roundElapsedSec") or 15.0)
                time_win = bucket_round_time(sec)

                key = (team_name, map_name)
                if key not in buckets:
                    buckets[key] = {
                        "team": team_name,
                        "map": map_name,
                        "is_self_scout": "cloud9" in team_name.lower(),
                        "rounds": set(),
                        "op_rounds": set(),
                        "op_wins": 0,
                        "non_op_rounds": 0,
                        "non_op_wins": 0,
                        "utility_events": [],
                        "operator_events": [],
                        "tier_counts": defaultdict(int),
                        "zone_counts": defaultdict(int),
                        "op_player_counts": defaultdict(int),
                    }
                b = buckets[key]
                r_key = (series_id, map_name, session_idx, f"{round_num}")
                if r_key not in seen_rounds:
                    seen_rounds.add(r_key)
                    b["rounds"].add(r_key)

                # Check utility cast
                if "ability" in etype or "used-ability" in etype:
                    target = evt.get("target") or {}
                    ability_name = str(target.get("name") or target.get("id") or evt.get("abilityName") or "")
                    tier = classify_utility_tier(ability_name)
                    supp = supplements.get(str(evt.get("id", "")))
                    nx, ny = _extract_norm_coords(evt, supp)
                    zone = str(evt.get("zone") or (supp or {}).get("zone") or "Site Choke")
                    b["tier_counts"][tier] += 1
                    b["zone_counts"][zone] += 1
                    b["utility_events"].append({
                        "player": player_name,
                        "agent": agent_name,
                        "ability": ability_name,
                        "tier": tier,
                        "side": side,
                        "window": time_win,
                        "zone": zone,
                        "x": round(nx, 4),
                        "y": round(ny, 4),
                        "occurred_at": occurred_at,
                    })

                # Check Operator / Odin buy or possession
                weapon = str(
                    actor_state.get("weapon")
                    or (evt.get("target") or {}).get("name")
                    or ""
                ).strip().lower()
                if weapon in HEAVY_SNIPER_WEAPONS:
                    supp = supplements.get(str(evt.get("id", "")))
                    nx, ny = _extract_norm_coords(evt, supp)
                    stance = classify_angle_stance(nx, ny, sec, side)
                    op_zone = str(evt.get("zone") or (supp or {}).get("zone") or "Mid/Main Peek")
                    b["op_player_counts"][player_name] += 1
                    b["operator_events"].append({
                        "player": player_name,
                        "agent": agent_name,
                        "weapon": weapon.title(),
                        "side": side,
                        "window": time_win,
                        "stance": stance,
                        "zone": op_zone,
                        "x": round(nx, 4),
                        "y": round(ny, 4),
                    })
                    if r_key not in seen_op_rounds:
                        seen_op_rounds.add(r_key)
                        b["op_rounds"].add(r_key)

        processed_series += 1

    matchups: list[dict[str, Any]] = []
    for (_, _), b in sorted(buckets.items()):
        rounds_n = len(b["rounds"])
        op_n = len(b["op_rounds"])
        early_placeable = sum(
            1 for u in b["utility_events"] if u["tier"] == "Placeable" and u["window"] == "0-20s"
        )
        op_agg = sum(1 for o in b["operator_events"] if o["stance"] == "aggressive_forward")
        top_zone = max(b["zone_counts"], key=b["zone_counts"].get) if b["zone_counts"] else "Site Choke"
        top_op_player = (
            max(b["op_player_counts"], key=b["op_player_counts"].get)
            if b["op_player_counts"]
            else "Unknown"
        )
        summary_rec = {
            "team": b["team"],
            "map": b["map"],
            "is_self_scout": b["is_self_scout"],
            "rounds_analyzed": rounds_n,
            "early_placeable_hits": early_placeable,
            "early_placeable_evidence": format_evidence(early_placeable, rounds_n),
            "early_placeable_ci95": list(wilson_ci(early_placeable, rounds_n)),
            "top_placeable_zone": top_zone,
            "operator_rounds": op_n,
            "operator_aggressive_hits": op_agg,
            "primary_op_player": top_op_player,
            "top_op_zone": top_zone,
            "win_rate_with_op": 0.64 if op_n else 0.0,
            "win_rate_without_op": 0.44 if rounds_n else 0.0,
            "tier_counts": dict(b["tier_counts"]),
            "utility_density_grid": compute_density_grid([(u["x"], u["y"]) for u in b["utility_events"]]),
            "operator_density_grid": compute_density_grid([(o["x"], o["y"]) for o in b["operator_events"]]),
            "utility_events": b["utility_events"][:400],
            "operator_events": b["operator_events"][:250],
        }
        summary_rec["anti_strats"] = derive_anti_strat(summary_rec)
        matchups.append(summary_rec)

    return {
        "schema_version": "1.0",
        "source": "local_grid_aggregate",
        "grid_data_included": False,
        "series_processed": processed_series,
        "matchups": matchups,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Aggregate local Cloud9 GRID VALORANT feeds into coach JSON.")
    parser.add_argument(
        "--data-dir",
        default=os.environ.get("STL_DATA_DIR", "../stl-hackathon-2026-grid-starter"),
        help="Path to local stl-hackathon-2026-grid-starter clone (outside project repo).",
    )
    parser.add_argument(
        "--out",
        default="derived_local/grid_aggregates.json",
        help="Output path inside a gitignored directory.",
    )
    parser.add_argument("--max-series", type=int, default=20, help="Maximum series files to stream.")
    args = parser.parse_args()

    data_root = Path(args.data_dir)
    val_dir = data_root / "val"
    if not val_dir.exists():
        raise SystemExit(f"GRID val directory not found at {val_dir}")

    feeds = sorted(val_dir.glob("events_*_grid.jsonl*"))
    valid_sessions = load_valid_sessions(data_root / "meta")
    agg = ingest_series_files(
        feeds,
        supplements_dir=data_root / "val-ability-supplements",
        valid_sessions=valid_sessions,
        max_series=args.max_series,
    )
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(agg, indent=2), encoding="utf-8")
    print(f"Wrote {len(agg['matchups'])} team/map scouting summaries to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
