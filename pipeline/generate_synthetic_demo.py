"""Generate 100% synthetic (non-GRID) tactical aggregates for GitHub Pages live demo."""

from __future__ import annotations

import json
import random
from pathlib import Path

from pipeline.analytics import (
    compute_density_grid,
    derive_anti_strat,
    format_evidence,
    wilson_ci,
)

DEMO_SCENARIOS = [
    {
        "team": "Cloud9 (Self-Scout)",
        "is_self_scout": True,
        "map": "Ascent",
        "rounds_analyzed": 100,
        "players": [
            ("OXY", "Jett", "Operator", "A Main Peek", (0.76, 0.36), "0-20s", "aggressive_forward"),
            ("Xeppaa", "Cypher", "Trapwire", "B Main Lane", (0.21, 0.39), "0-20s", "site_anchor"),
            ("v1c", "Omen", "Dark Cover", "A Tree Choke", (0.64, 0.44), "0-20s", "site_anchor"),
            ("neT", "Sova", "Recon Bolt", "B Lobby Reveal", (0.27, 0.25), "0-20s", "passive_pixel"),
            ("mitch", "Killjoy", "Alarmbot", "Mid Market Door", (0.48, 0.56), "20-40s", "site_anchor"),
        ],
        "early_placeable_hits": 76,
        "op_rounds": 44,
        "op_agg_hits": 29,
        "win_rate_with_op": 0.68,
        "win_rate_without_op": 0.47,
    },
    {
        "team": "G2 Esports",
        "is_self_scout": False,
        "map": "Ascent",
        "rounds_analyzed": 92,
        "players": [
            ("jawgemo", "Jett", "Operator", "Mid Catwalk", (0.52, 0.33), "0-20s", "aggressive_forward"),
            ("leaf", "Vyse", "Shear", "B Boathouse Choke", (0.23, 0.42), "0-20s", "site_anchor"),
            ("valyn", "Omen", "Dark Cover", "A Main", (0.74, 0.41), "0-20s", "site_anchor"),
            ("trent", "Sova", "Recon Bolt", "A Wine", (0.81, 0.31), "0-20s", "passive_pixel"),
            ("JonahP", "KAY/O", "ZERO/point", "A Main", (0.73, 0.37), "20-40s", "site_anchor"),
        ],
        "early_placeable_hits": 67,
        "op_rounds": 38,
        "op_agg_hits": 24,
        "win_rate_with_op": 0.71,
        "win_rate_without_op": 0.50,
    },
    {
        "team": "Fnatic",
        "is_self_scout": False,
        "map": "Haven",
        "rounds_analyzed": 84,
        "players": [
            ("kaajak", "Jett", "Operator", "C Long Line", (0.83, 0.35), "0-20s", "aggressive_forward"),
            ("Alfajer", "Killjoy", "Turret", "C Garage / Site", (0.72, 0.48), "0-20s", "passive_pixel"),
            ("Boaster", "Omen", "Dark Cover", "Mid Window", (0.51, 0.45), "0-20s", "site_anchor"),
            ("Chronicle", "Vyse", "Arc Rose", "A Short", (0.22, 0.38), "0-20s", "site_anchor"),
            ("crashies", "Sova", "Owl Drone", "C Long", (0.80, 0.32), "20-40s", "passive_pixel"),
        ],
        "early_placeable_hits": 63,
        "op_rounds": 34,
        "op_agg_hits": 22,
        "win_rate_with_op": 0.67,
        "win_rate_without_op": 0.48,
    },
    {
        "team": "Paper Rex",
        "is_self_scout": False,
        "map": "Bind",
        "rounds_analyzed": 80,
        "players": [
            ("something", "Jett", "Operator", "B Long Angle", (0.24, 0.30), "0-20s", "aggressive_forward"),
            ("f0rsakeN", "Cypher", "Trapwire", "A Lamps Exit", (0.71, 0.47), "0-20s", "site_anchor"),
            ("d4v41", "Skye", "Trailblazer", "A Showers", (0.82, 0.34), "0-20s", "aggressive_forward"),
            ("mindfreak", "Brimstone", "Sky Smoke", "B Hookah", (0.33, 0.44), "20-40s", "site_anchor"),
            ("Jinggg", "Raze", "Paint Shells", "A Short", (0.63, 0.35), "0-20s", "aggressive_forward"),
        ],
        "early_placeable_hits": 49,
        "op_rounds": 31,
        "op_agg_hits": 25,
        "win_rate_with_op": 0.69,
        "win_rate_without_op": 0.46,
    },
    {
        "team": "Cloud9 (Self-Scout)",
        "is_self_scout": True,
        "map": "Lotus",
        "rounds_analyzed": 76,
        "players": [
            ("OXY", "Neon", "Operator", "C Mound Peek", (0.82, 0.38), "0-20s", "aggressive_forward"),
            ("Xeppaa", "Cypher", "Trapwire", "A Rubble", (0.21, 0.36), "0-20s", "site_anchor"),
            ("v1c", "Omen", "Dark Cover", "B Main", (0.50, 0.41), "0-20s", "site_anchor"),
            ("neT", "Killjoy", "Alarmbot", "C Waterfall", (0.78, 0.54), "20-40s", "passive_pixel"),
            ("mitch", "Fade", "Haunt", "A Lobby", (0.19, 0.28), "0-20s", "passive_pixel"),
        ],
        "early_placeable_hits": 57,
        "op_rounds": 24,
        "op_agg_hits": 16,
        "win_rate_with_op": 0.66,
        "win_rate_without_op": 0.49,
    },
]


def build_synthetic_dataset(seed: int = 2026) -> dict:
    """Create a 100% synthetic, clearly labeled non-GRID demo dataset."""
    rng = random.Random(seed)
    matchups = []

    for sc in DEMO_SCENARIOS:
        utility_events = []
        operator_events = []
        tier_counts = {"Placeable": 0, "Recon": 0, "Smoke": 0, "Stall": 0, "Flash": 0}

        for player, agent, item, zone, (bx, by), win_lbl, stance in sc["players"]:
            if item in {"Operator", "Odin"}:
                for i in range(sc["op_rounds"]):
                    side = "Defense" if i % 3 != 0 else "Attack"
                    w = "0-20s" if i < sc["op_agg_hits"] else ("20-40s" if i % 2 == 0 else "40s+")
                    st = "aggressive_forward" if w == "0-20s" else "passive_pixel"
                    operator_events.append({
                        "player": player,
                        "agent": agent,
                        "weapon": item,
                        "side": side,
                        "window": w,
                        "stance": st,
                        "zone": zone,
                        "x": round(max(0.05, min(0.95, bx + rng.gauss(0, 0.045))), 4),
                        "y": round(max(0.05, min(0.95, by + rng.gauss(0, 0.045))), 4),
                    })
            else:
                from pipeline.analytics import classify_utility_tier

                tier = classify_utility_tier(item)
                tier_counts[tier] = tier_counts.get(tier, 0) + 42
                for i in range(42):
                    w = win_lbl if i < 30 else ("20-40s" if i % 2 == 0 else "40s+")
                    side = "Defense" if i < 28 else "Attack"
                    utility_events.append({
                        "player": player,
                        "agent": agent,
                        "ability": item,
                        "tier": tier,
                        "side": side,
                        "window": w,
                        "zone": zone,
                        "x": round(max(0.05, min(0.95, bx + rng.gauss(0, 0.04))), 4),
                        "y": round(max(0.05, min(0.95, by + rng.gauss(0, 0.04))), 4),
                    })

        op_players = [p for p in sc["players"] if p[2] in {"Operator", "Odin"}]
        primary_op_player = op_players[0][0] if op_players else "Primary AWPer"
        top_op_zone = op_players[0][3] if op_players else "Mid Peek"
        placeable_players = [p for p in sc["players"] if p[2] in {"Trapwire", "Alarmbot", "Turret", "Shear", "Arc Rose"}]
        top_placeable_zone = placeable_players[0][3] if placeable_players else "Primary Choke"

        rec = {
            "team": sc["team"],
            "map": sc["map"],
            "is_self_scout": sc["is_self_scout"],
            "rounds_analyzed": sc["rounds_analyzed"],
            "early_placeable_hits": sc["early_placeable_hits"],
            "early_placeable_evidence": format_evidence(sc["early_placeable_hits"], sc["rounds_analyzed"]),
            "early_placeable_ci95": list(wilson_ci(sc["early_placeable_hits"], sc["rounds_analyzed"])),
            "top_placeable_zone": top_placeable_zone,
            "operator_rounds": sc["op_rounds"],
            "operator_aggressive_hits": sc["op_agg_hits"],
            "primary_op_player": primary_op_player,
            "top_op_zone": top_op_zone,
            "win_rate_with_op": sc["win_rate_with_op"],
            "win_rate_without_op": sc["win_rate_without_op"],
            "tier_counts": tier_counts,
            "utility_density_grid": compute_density_grid([(u["x"], u["y"]) for u in utility_events]),
            "operator_density_grid": compute_density_grid([(o["x"], o["y"]) for o in operator_events]),
            "utility_events": utility_events,
            "operator_events": operator_events,
        }
        rec["anti_strats"] = derive_anti_strat(rec)
        matchups.append(rec)

    return {
        "schema_version": "1.0",
        "source": "synthetic_non_grid_demo",
        "grid_data_included": False,
        "notice": "100% synthetic tactical demo data (zero proprietary GRID match data committed or redistributed).",
        "matchups": matchups,
    }


if __name__ == "__main__":
    out_file = Path(__file__).resolve().parent.parent / "docs" / "data" / "demo_aggregates.json"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    payload = build_synthetic_dataset()
    out_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Generated synthetic demo dataset at {out_file} ({len(payload['matchups'])} matchups)")
