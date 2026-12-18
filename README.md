# C9 Sightline — VALORANT Utility Heatmap & Operator Profiler

**Cloud9 x JetBrains Sky's The Limit Hackathon 2026 — Category 1 (VALORANT Tactical Scouting, Utility Placement & Operator Profiler)**

- **Live Tactical Scouting UI (GitHub Pages):** https://random-solver.github.io/c9-sightline/

## Methodology & Blueprint Alignment

1. **Priority Utility Taxonomy (`pipeline/analytics.py`):**
   - Classifies ability casts into `Placeable` (Cypher Trapwire, Killjoy Alarmbot/Turret, Vyse Arc Rose/Shear, Chamber Trademark), followed by `Recon`, `Smoke`, `Stall`, and `Flash`.
   - Generates normalized `12x12` 2D spatial density heatmaps, hard-number sample evidence (`"76/100 rounds (76.0%)"`), and 95% Wilson confidence intervals (`wilson_ci`).
2. **Operator Tendency & Economy Profiler:**
   - Tracks `Operator`/`Odin` round presence, `0–20s` aggressive forward peaks vs. `20–40s`/`40s+` passive pixel lines, and Operator round win-rate delta (`win_rate_with_op - win_rate_without_op`).
3. **Self-Scouting & Deterministic Anti-Strat Playbook:**
   - Avoids generic chatbot wrappers in favor of coach-ready multi-facet filtering (Team, Map, Side, Utility Tier, Round Window, Player) + `SELF_SCOUT_ALERT` predictability warnings for Cloud9 defenses.

## Zero-Redistribution GRID Data Pipeline

This repository contains **zero** proprietary GRID `.jsonl.zst` files or `meta/*.csv` tables. The live GitHub Pages dashboard runs on 100% synthetic non-GRID demo data (`docs/data/demo_aggregates.json`).

To run on your own local clone of [`stl-hackathon-2026-grid-starter`](https://github.com/cloud9esports/stl-hackathon-2026-grid-starter) stored **outside** this repository:

```bash
python -m pipeline.ingest_grid --data-dir ../stl-hackathon-2026-grid-starter --out derived_local/grid_aggregates.json
```

Then click **Import Local GRID Aggregate JSON** in the web dashboard to inspect your local aggregates entirely inside your browser without uploading data anywhere.

## Local Verification

```bash
python -m pipeline.generate_synthetic_demo
python -m pytest -q
```
