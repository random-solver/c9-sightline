"""Pure analytics helpers for VALORANT tactical scouting, utility tiers, and Operator profiling."""

from __future__ import annotations

import math
from typing import Any, Iterable

UTILITY_TIERS: dict[str, tuple[str, ...]] = {
    "Placeable": (
        "trapwire",
        "cyber cage",
        "alarmbot",
        "turret",
        "nanoswarm",
        "arc rose",
        "shear",
        "razorvine",
        "trademark",
        "sonic sensor",
        "gravnet",
        "spycam",
        "stealth",
    ),
    "Recon": (
        "recon bolt",
        "owl drone",
        "haunt",
        "prowler",
        "seize",
        "seek",
        "trailblazer",
        "guiding light",
        "zero/point",
        "neural theft",
    ),
    "Smoke": (
        "dark cover",
        "sky smoke",
        "cloudburst",
        "poison cloud",
        "toxic screen",
        "nebula",
        "high tide",
        "cove",
        "ruse",
    ),
    "Stall": (
        "snake bite",
        "hot hands",
        "mosh pit",
        "incendiary",
        "aftershock",
        "frag/ment",
        "barrier orb",
        "slow orb",
        "cascade",
    ),
    "Flash": (
        "flashpoint",
        "leer",
        "paranoia",
        "curveball",
        "blindside",
        "dizzy",
        "wingman",
        "flash/drive",
        "nova pulse",
    ),
}

HEAVY_SNIPER_WEAPONS = {"operator", "odin"}


def classify_utility_tier(ability_name: str) -> str:
    """Classify a VALORANT ability into Priority scouting tiers (Placeable > Recon > Smoke > Stall > Flash)."""
    norm = (ability_name or "").strip().lower()
    if not norm:
        return "Other"
    for tier, keywords in UTILITY_TIERS.items():
        if any(kw in norm for kw in keywords):
            return tier
    return "Other"


def bucket_round_time(seconds_elapsed: float) -> str:
    """Group round elapsed seconds into early setup (0-20s), mid-round (20-40s), or late (40s+)."""
    sec = max(0.0, float(seconds_elapsed))
    if sec < 20.0:
        return "0-20s"
    if sec < 40.0:
        return "20-40s"
    return "40s+"


def classify_angle_stance(
    norm_x: float,
    norm_y: float,
    seconds_elapsed: float,
    side: str = "Defense",
) -> str:
    """Heuristic stance classifier distinguishing forward aggressive lines vs passive deep pixel anchors."""
    y = max(0.0, min(1.0, float(norm_y)))
    sec = max(0.0, float(seconds_elapsed))
    side_low = (side or "defense").strip().lower()

    if side_low == "defense":
        if y <= 0.44 and sec < 22.0:
            return "aggressive_forward"
        if y >= 0.62:
            return "passive_pixel"
        return "site_anchor"

    # Attack post-plant / main-lane holding
    if y >= 0.56 and sec < 25.0:
        return "aggressive_forward"
    return "passive_pixel"


def format_evidence(hits: int, total: int) -> str:
    """Format coach-friendly hard-number evidence strings such as '75/100 rounds (75.0%)'."""
    safe_total = max(0, int(total))
    safe_hits = max(0, min(int(hits), safe_total)) if safe_total else 0
    if safe_total == 0:
        return "0/0 rounds (0.0%)"
    pct = (safe_hits / safe_total) * 100.0
    return f"{safe_hits}/{safe_total} rounds ({pct:.1f}%)"


def wilson_ci(hits: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Return 95% Wilson score confidence interval (lower, upper) in [0.0, 1.0]."""
    n = int(total)
    if n <= 0:
        return (0.0, 0.0)
    k = max(0, min(int(hits), n))
    p = k / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    margin = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n)) / denom
    return (round(max(0.0, center - margin), 4), round(min(1.0, center + margin), 4))


def compute_density_grid(
    points: Iterable[tuple[float, float]],
    bins: int = 12,
) -> list[list[float]]:
    """Compute a normalized [0.0..1.0] 2D spatial density grid from normalized (x, y) coordinates."""
    size = max(2, int(bins))
    counts = [[0 for _ in range(size)] for _ in range(size)]
    peak = 0
    for raw_x, raw_y in points:
        x = max(0.0, min(0.9999, float(raw_x)))
        y = max(0.0, min(0.9999, float(raw_y)))
        col = int(x * size)
        row = int(y * size)
        counts[row][col] += 1
        if counts[row][col] > peak:
            peak = counts[row][col]

    if peak == 0:
        return [[0.0 for _ in range(size)] for _ in range(size)]

    return [[round(cell / peak, 4) for cell in row] for row in counts]


def derive_anti_strat(record: dict[str, Any]) -> list[dict[str, str]]:
    """Generate deterministic, evidence-backed Anti-Strat recommendations from tactical metrics."""
    recs: list[dict[str, str]] = []
    rounds = int(record.get("rounds_analyzed", 0))
    if rounds <= 0:
        return recs

    early_hits = int(record.get("early_placeable_hits", 0))
    early_rate = early_hits / rounds
    if early_rate >= 0.55:
        zone = record.get("top_placeable_zone", "Main Choke")
        recs.append({
            "type": "ANTI_STRAT",
            "title": f"Neutralize early Placeable stack at {zone}",
            "evidence": format_evidence(early_hits, rounds),
            "action": (
                f"Commit Sova Shock/Raze Paint Shells or Yoru/Fade prowler to clear {zone} "
                "before 0:18; trigger default traps remotely before late-hit exec."
            ),
        })

    op_rounds = int(record.get("operator_rounds", 0))
    op_agg_hits = int(record.get("operator_aggressive_hits", 0))
    if op_rounds >= 5 and (op_agg_hits / op_rounds) >= 0.5:
        op_player = record.get("primary_op_player", "Primary AWPer")
        op_zone = record.get("top_op_zone", "Mid/Main Peek")
        recs.append({
            "type": "OP_COUNTER",
            "title": f"Punish {op_player}'s 0-20s forward Operator line ({op_zone})",
            "evidence": format_evidence(op_agg_hits, op_rounds),
            "action": (
                f"Pair flash + instant dash/re-peek or double-utility pinch onto {op_zone} within "
                "first 14s; denying first pick cuts Op round win-rate sharply."
            ),
        })

    op_win_with = float(record.get("win_rate_with_op", 0.0))
    op_win_without = float(record.get("win_rate_without_op", 0.0))
    if op_rounds >= 5 and (op_win_with - op_win_without) >= 0.15:
        delta_pct = (op_win_with - op_win_without) * 100.0
        recs.append({
            "type": "ECONOMY_DENIAL",
            "title": "Target Operator carrier economy & force save cycles",
            "evidence": f"+{delta_pct:.1f}% round WR with Operator ({op_rounds} Op rounds)",
            "action": (
                "Track 4,700+ credit thresholds; run anti-Op exit hunts on bonus rounds "
                "to prevent consecutive multi-round Operator holds."
            ),
        })

    if record.get("is_self_scout"):
        repeat_zone = record.get("top_placeable_zone", "Primary Anchor")
        if early_rate >= 0.65:
            recs.append({
                "type": "SELF_SCOUT_ALERT",
                "title": f"High predictability warning on Cloud9 setup ({repeat_zone})",
                "evidence": format_evidence(early_hits, rounds),
                "action": (
                    f"Opponents can counter-utility {repeat_zone} deterministically; rotate deep "
                    "off-angle Cypher/Killjoy placements in ≥30% of full-buy defenses."
                ),
            })

    return recs
