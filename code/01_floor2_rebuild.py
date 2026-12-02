#!/usr/bin/env python3
"""Step 0b — rebuild the Combine DB turn table at a 2.0 yd/s speed floor.

Authorisation: Conor ruled that BOTH settings use a 2.0 yd/s floor, and that the
Combine turns must be re-detected at 2.0 with every other parameter at its
committed value. This script is the only artefact of that rebuild.

It reads the read-only parquet caches directly (never ``ensure_parquet``, which
could write into the BDB27 tree), builds a project-local config copy with
exactly one line changed, runs the committed detector twice (control 2.5,
test 2.0), verifies the control against the canonical 1,179-row table, verifies
the 2.0 pass against the D190 sensitivity table, and writes the derived tables
listed in the brief.

Run from the project root:
    /home/conormalone/.openclaw/workspace/BDB27/.venv/bin/python \
        code/01_floor2_rebuild.py 2>&1 | tee results/logs/01_floor2_rebuild.log
"""

from __future__ import annotations

import hashlib
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import yaml

BDB = Path("/home/conormalone/.openclaw/workspace/BDB27")
PROJECT = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(BDB / "src"))
from bdb27 import common  # noqa: E402
from bdb27.turns import Engine, TURN_COLUMNS, TURN_SCHEMA  # noqa: E402

# --------------------------------------------------------------------- inputs

COMBINE_TRACKING = BDB / "data/interim/parquet/sample/combine_tracking.parquet"
COMBINE_RESULTS = BDB / "data/interim/parquet/sample/combine_results.parquet"
PLAYERS = BDB / "data/interim/parquet/sample/players.parquet"
CANONICAL_TURNS = BDB / "outputs/turns/turns.parquet"
GAME_TURNS = Path(
    "/mnt/project_data/conor_downloads/bdb27_interim/full_run_20261111/"
    "bdb27_full_db_turns.parquet"
)
D190 = BDB / "outputs/sensitivity/speed_floor/combine_db_turns_floor2.0.csv"

EXPECTED_ROWS = {
    "combine_tracking": 463_189,
    "combine_results": 510,
    "players": 510,
}

CONTROL_TOTAL = 1179
CONTROL_BANDS = {"30-60": 26, "60-90": 237, "90-120": 159,
                 "120-150": 499, "150-180": 128, ">180": 130}
D190_TOTAL = 1463
D190_BANDS = {"30-60": 32, "60-90": 281, "90-120": 188,
              "120-150": 684, "150-180": 140, ">180": 138}
D190_PLAYERS = 122

BAND_ORDER = ["30-60", "60-90", "90-120", "120-150", "150-180", ">180"]


# ------------------------------------------------------------------- helpers

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def make_config_copy() -> tuple[Path, Path, str, str, str]:
    """Copy BDB27/config.yaml changing exactly the Combine speed floor."""
    src = BDB / "config.yaml"
    dst_dir = PROJECT / "config"
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst = dst_dir / "config_floor2.0.yaml"

    text = src.read_text(encoding="utf-8")
    old = "speed_floor_combine: 2.5"
    new = "speed_floor_combine: 2.0"
    n = text.count(old)
    if n != 1:
        raise SystemExit(f"config copy refused: {n} occurrences of {old!r} in {src}")
    dst.write_text(text.replace(old, new), encoding="utf-8")

    diff = subprocess.run(
        ["diff", "-u", str(src), str(dst)], capture_output=True, text=True
    )
    diff_text = diff.stdout
    changed = [ln for ln in diff_text.splitlines()
               if (ln.startswith("-") and not ln.startswith("---"))
               or (ln.startswith("+") and not ln.startswith("+++"))]
    if len(changed) != 2:
        raise SystemExit(
            f"config diff refused: expected exactly one changed line, saw:\n{diff_text}"
        )
    return src, dst, sha256_file(src), sha256_file(dst), diff_text


def load_cfg(copy_path: Path) -> common.Config:
    raw = yaml.safe_load(copy_path.read_text(encoding="utf-8"))
    return common.Config(raw=raw, path=BDB / "config.yaml")


def band_of(angle: float, edges: list[float]) -> str | None:
    if not np.isfinite(angle):
        return None
    for lo, hi in zip(edges[:-1], edges[1:]):
        if lo <= angle < hi:
            return f"{int(lo)}-{int(hi)}"
    if angle >= edges[-1]:
        return f">{int(edges[-1])}"
    return None


def add_band(df: pd.DataFrame, edges: list[float]) -> pd.DataFrame:
    out = df.copy()
    out["band"] = [band_of(a, edges) for a in out["abs_turn_angle"]]
    return out


def band_counts(turns: pd.DataFrame) -> tuple[int, dict[str, int]]:
    valid = turns[turns["valid"]]
    counts = {b: int((valid["band"] == b).sum()) for b in BAND_ORDER}
    return int(len(valid)), counts


# --------------------------------------------------------------- data loading

def load_combine(cfg: common.Config, con):
    """Same read and duplicate handling as stage 02, from the fixed cache."""
    file_rows = pq.ParquetFile(COMBINE_TRACKING).metadata.num_rows
    if file_rows != EXPECTED_ROWS["combine_tracking"]:
        raise SystemExit(
            f"combine_tracking cache rows {file_rows}, "
            f"expected {EXPECTED_ROWS['combine_tracking']}"
        )
    df = con.execute(
        """
        SELECT drill_name, event_id, nfl_id, attempt, epoch_ms(time) AS ms, x, y
        FROM read_parquet(?)
        WHERE entity_type = 'PLAYER'
        ORDER BY drill_name, event_id, nfl_id, attempt, ms
        """, [str(COMBINE_TRACKING)]).df()
    dup = df.duplicated(["nfl_id", "event_id", "attempt", "ms"])
    dup_by_key = (df[dup].groupby(["event_id", "nfl_id", "attempt"]).size()
                  if bool(dup.any()) else pd.Series(dtype=int))
    if cfg.get("sampling.drop_duplicate_frames"):
        df = df[~dup]
    print(f"combine tracking cache: {file_rows:,} rows; "
          f"{len(df):,} PLAYER frames; {int(dup.sum())} duplicate frames dropped")
    return df, dup_by_key


def load_context(con):
    pos = con.execute(
        "SELECT nfl_id, combine_position FROM read_parquet(?)",
        [str(COMBINE_RESULTS)]).df()
    if len(pos) != EXPECTED_ROWS["combine_results"]:
        raise SystemExit(f"combine_results rows {len(pos)}, expected 510")
    pl = con.execute(
        "SELECT nfl_id, display_name, draft_year, nfl_position "
        "FROM read_parquet(?)", [str(PLAYERS)]).df()
    if len(pl) != EXPECTED_ROWS["players"]:
        raise SystemExit(f"players rows {len(pl)}, expected 510")
    return (pos.set_index("nfl_id").combine_position.to_dict(),
            pl.set_index("nfl_id").to_dict("index"))


# ------------------------------------------------------------------- detector

def detect(cfg: common.Config, comb: pd.DataFrame, dup_by_key, pos_map,
           players, floor: float) -> pd.DataFrame:
    """Run the committed detector with only the speed floor replaced."""
    engine = Engine.from_config(cfg, "combine")
    engine.det = replace(engine.det, speed_floor=float(floor))

    rows: list[dict] = []
    groups = comb.groupby(["drill_name", "event_id", "nfl_id", "attempt"],
                          observed=True, sort=False)
    n_attempts = n_db_attempts = 0
    for (drill, event_id, nfl_id, attempt), g in groups:
        n_attempts += 1
        pgroup = pos_map.get(int(nfl_id))
        ctx = {
            "drill_name": drill, "event_id": str(event_id),
            "attempt": int(attempt), "game_id": None, "play_id": None,
            "nfl_id": int(nfl_id),
            "player_name": players.get(int(nfl_id), {}).get("display_name"),
            "position": pgroup, "position_group": pgroup,
            "alignment": None, "snap_type": None,
            "draft_year": (int(players[int(nfl_id)]["draft_year"])
                           if int(nfl_id) in players else None),
        }
        _att, trs = engine.analyse(
            g.ms.to_numpy(), g.x.to_numpy(), g.y.to_numpy(), ctx,
            duplicate_frames=int(dup_by_key.get((event_id, nfl_id, attempt), 0)))
        if pgroup != "DB":
            continue
        n_db_attempts += 1
        rows.extend(trs)

    df = pd.DataFrame(rows, columns=TURN_COLUMNS)
    df = df.sort_values(["drill_name", "event_id", "nfl_id", "attempt",
                         "frame_centre"], kind="stable").reset_index(drop=True)
    print(f"floor {floor}: {n_attempts} attempts, {n_db_attempts} DB attempts, "
          f"{len(df)} DB turns ({int(df['valid'].sum())} valid)")
    return df


# ------------------------------------------------------------------- writing

def arrow_table(df: pd.DataFrame) -> pa.Table:
    arrays = []
    for field in TURN_SCHEMA:
        col = df[field.name]
        if pa.types.is_integer(field.type):
            arr = pa.array(pd.array(col, dtype="Int64"), type=field.type)
        elif pa.types.is_floating(field.type):
            arr = pa.array(col.astype("float64"), type=field.type)
        elif pa.types.is_boolean(field.type):
            arr = pa.array(pd.array(col, dtype="boolean"), type=field.type)
        else:
            arr = pa.array(col.astype(object).where(col.notna(), None), type=field.type)
        arrays.append(arr)
    return pa.Table.from_arrays(arrays, schema=TURN_SCHEMA)


def write_parquet(df: pd.DataFrame, path: Path) -> None:
    out = df[TURN_COLUMNS]
    if list(out.columns) != TURN_COLUMNS:
        raise SystemExit("full turn table columns differ from TURN_SCHEMA order")
    pq.write_table(arrow_table(out), path, compression="snappy")


# ----------------------------------------------------------------------- main

def main() -> int:
    src_cfg, dst_cfg, src_sha, dst_sha, diff_text = make_config_copy()
    cfg = load_cfg(dst_cfg)
    seed = cfg.seed
    edges = [float(e) for e in cfg.get("figures.hole.plot_bands.turn_angle_deg")]

    print(f"config: {src_cfg} sha256={src_sha}")
    print(f"config copy: {dst_cfg} sha256={dst_sha}")
    print(f"seed={seed} bands={edges}")

    con = common.connect(cfg)
    comb, dup_by_key = load_combine(cfg, con)
    pos_map, players = load_context(con)
    con.close()

    # ---- control pass (2.5) ------------------------------------------------
    print("control pass at 2.5 yd/s")
    control = add_band(detect(cfg, comb, dup_by_key, pos_map, players, 2.5), edges)
    c_total, c_bands = band_counts(control)
    c_players = int(control.loc[control["valid"], "nfl_id"].nunique())
    c_problems = []
    if c_total != CONTROL_TOTAL:
        c_problems.append(f"total {c_total} != {CONTROL_TOTAL}")
    for b, exp in CONTROL_BANDS.items():
        if c_bands[b] != exp:
            c_problems.append(f"{b} {c_bands[b]} != {exp}")
    if c_players != 122:
        c_problems.append(f"players {c_players} != 122")
    if c_problems:
        raise SystemExit("CONTROL FAILED: " + "; ".join(c_problems))
    print(f"control reproduced: total {c_total}, bands {c_bands}, players {c_players}")

    # ---- test pass (2.0) ---------------------------------------------------
    print("test pass at 2.0 yd/s")
    test = add_band(detect(cfg, comb, dup_by_key, pos_map, players, 2.0), edges)
    t_total, t_bands = band_counts(test)
    t_players = int(test.loc[test["valid"], "nfl_id"].nunique())

    d190 = pd.read_csv(D190)
    d190_turns = d190[d190["valid"]]
    key = ["nfl_id", "drill_name", "event_id", "attempt", "frame_centre"]
    ours = set(map(tuple, test.loc[test["valid"], key].itertuples(index=False, name=None)))
    theirs = set(map(tuple, d190_turns[key].itertuples(index=False, name=None)))
    common_keys = len(ours & theirs)

    d190_problems = []
    if t_total != D190_TOTAL:
        d190_problems.append(f"total {t_total} != {D190_TOTAL}")
    for b, exp in D190_BANDS.items():
        if t_bands[b] != exp:
            d190_problems.append(f"{b} {t_bands[b]} != {exp}")
    if t_players != D190_PLAYERS:
        d190_problems.append(f"players {t_players} != {D190_PLAYERS}")
    if ours != theirs:
        d190_problems.append(
            f"turn key set differs: {len(ours - theirs)} ours-only, "
            f"{len(theirs - ours)} D190-only")
    if d190_problems:
        raise SystemExit("2.0 PASS FAILED: " + "; ".join(d190_problems))
    print(f"2.0 reproduced: total {t_total}, bands {t_bands}, players {t_players}, "
          f"key match {common_keys}/{len(theirs)}")

    # ---- game turns (read only; never re-run) -------------------------------
    game = pd.read_parquet(GAME_TURNS)
    game = add_band(game[game["valid"]].copy(), edges)
    g_total, g_bands = band_counts(game)
    g_players = int(game["nfl_id"].nunique())
    if g_total != 58_664 or g_players != 115:
        raise SystemExit(
            f"game table unexpected: {g_total} valid turns, {g_players} players")
    print(f"game: {g_total} valid turns, {g_players} players")

    # ---- full-table column-set equality ------------------------------------
    canon = pd.read_parquet(CANONICAL_TURNS)
    canon_db = canon[(canon["setting"] == "combine") & (canon["position"] == "DB")]
    canon_cols = list(canon.columns)
    col_equal = list(test[TURN_COLUMNS].columns) == canon_cols
    col_diff = [] if col_equal else [
        f"ours-only={sorted(set(TURN_COLUMNS) - set(canon_cols))}",
        f"canonical-only={sorted(set(canon_cols) - set(TURN_COLUMNS))}",
    ]
    if not col_equal:
        raise SystemExit("column set mismatch: " + "; ".join(col_diff))

    # ---- write derived tables ---------------------------------------------
    derived = PROJECT / "derived"
    results = PROJECT / "results"
    (results / "logs").mkdir(parents=True, exist_ok=True)
    derived.mkdir(parents=True, exist_ok=True)

    write_parquet(control, derived / "combine_turns_floor2.5_control.parquet")
    write_parquet(test, derived / "combine_turns_floor2.0.parquet")

    # 3. floor bands (long, with total rows)
    rows = []
    shares = {}
    totals = {"combine_2.5": c_total, "combine_2.0": t_total, "game": g_total}
    counts = {"combine_2.5": c_bands, "combine_2.0": t_bands, "game": g_bands}
    for s in ("combine_2.5", "combine_2.0", "game"):
        shares[s] = {b: counts[s][b] / totals[s] for b in BAND_ORDER}
    for s in ("combine_2.5", "combine_2.0", "game"):
        for b in BAND_ORDER:
            rows.append({
                "set": s, "band": b, "n_turns": counts[s][b],
                "setting_total": totals[s], "share": shares[s][b],
            })
        rows.append({"set": s, "band": "total", "n_turns": totals[s],
                     "setting_total": totals[s], "share": 1.0})
    bands_df = pd.DataFrame(rows)
    ratio = []
    for _, r in bands_df.iterrows():
        if r["set"] == "game":
            ratio.append(np.nan)
        else:
            game_share = 1.0 if r["band"] == "total" else shares["game"][r["band"]]
            ratio.append(game_share / r["share"])
    bands_df["game_to_combine_share_ratio"] = ratio
    bands_df.to_csv(derived / "combine_floor_bands.csv", index=False,
                    float_format="%.6f")

    # 4. drill x band
    test_valid = test[test["valid"]]
    drill_rows = []
    for d in sorted(test_valid["drill_name"].unique()):
        sub = test_valid[test_valid["drill_name"] == d]
        for b in BAND_ORDER:
            cell = sub[sub["band"] == b]
            drill_rows.append({
                "drill_name": d, "band": b, "n_turns": int(len(cell)),
                "n_players": int(cell["nfl_id"].nunique()),
            })
    pd.DataFrame(drill_rows).to_csv(
        derived / "combine_drill_band_floor2.0.csv", index=False)

    # 5. metric coverage
    game_players = set(int(x) for x in game["nfl_id"].unique())
    cov_rows = []
    for d in sorted(test_valid["drill_name"].unique()):
        sub = test_valid[test_valid["drill_name"] == d]
        per_player = sub.groupby("nfl_id").size()
        b30 = sub[sub["band"] == "30-60"]
        b120 = sub[sub["band"] == "120-150"]
        cov_rows.append({
            "drill_name": d,
            "n_turns": int(len(sub)),
            "n_players": int(sub["nfl_id"].nunique()),
            "n_players_with_game": int(
                len(set(sub["nfl_id"]) & game_players)),
            "n_turns_per_player_median": float(per_player.median()),
            "n_30_60": int(len(b30)),
            "n_players_30_60": int(b30["nfl_id"].nunique()),
            "n_120_150": int(len(b120)),
            "n_players_120_150": int(b120["nfl_id"].nunique()),
        })
    pd.DataFrame(cov_rows).to_csv(
        derived / "combine_metric_coverage.csv", index=False,
        float_format="%.6f")

    # 6. player match
    combine_ids = sorted(int(x) for x in canon_db["nfl_id"].unique())
    if set(combine_ids) != set(int(x) for x in test_valid["nfl_id"].unique()):
        raise SystemExit("combine player set differs between canonical and 2.0 table")
    game_valid = game
    g_pos_modal = (game_valid.groupby(["nfl_id", "position"]).size()
                   .reset_index(name="n")
                   .sort_values(["nfl_id", "n", "position"],
                                ascending=[True, False, True]))
    modal = g_pos_modal.groupby("nfl_id").first()["position"].to_dict()
    g_turns = game_valid.groupby("nfl_id").size().to_dict()
    g_30 = game_valid[game_valid["band"] == "30-60"].groupby("nfl_id").size().to_dict()
    g_pg = game_valid.groupby("nfl_id")["game_id"].nunique().to_dict()

    cr = pd.read_parquet(COMBINE_RESULTS).set_index("nfl_id")
    c20 = test_valid.groupby("nfl_id").size().to_dict()
    c25 = control[control["valid"]].groupby("nfl_id").size().to_dict()
    c20_30 = test_valid[test_valid["band"] == "30-60"].groupby("nfl_id").size().to_dict()

    def position_player(nfl_position):
        if nfl_position == "CB":
            return "CB"
        if nfl_position in ("SS", "FS"):
            return "S"
        return "DB-ambiguous"

    prow = []
    for nid in combine_ids:
        info = players.get(nid, {})
        draft_year = info.get("draft_year")
        if draft_year is None and nid in cr.index:
            draft_year = cr.loc[nid].get("draft_year")
        prow.append({
            "nfl_id": nid,
            "display_name": info.get("display_name"),
            "draft_year": (int(draft_year) if pd.notna(draft_year) else None),
            "in_combine": True,
            "in_game": nid in game_players,
            "position_player": position_player(info.get("nfl_position")),
            "position_game_modal": modal.get(nid),
            "height_in": (float(cr.loc[nid, "combine_height"])
                          if nid in cr.index else np.nan),
            "weight_lb": (float(cr.loc[nid, "combine_weight"])
                          if nid in cr.index else np.nan),
            "n_combine_turns_2.0": int(c20.get(nid, 0)),
            "n_combine_turns_2.5": int(c25.get(nid, 0)),
            "n_combine_turns_30_60_2.0": int(c20_30.get(nid, 0)),
            "n_game_turns": int(g_turns.get(nid, 0)),
            "n_game_turns_30_60": int(g_30.get(nid, 0)),
            "n_game_player_games": int(g_pg.get(nid, 0)),
        })
    pd.DataFrame(prow, columns=[
        "nfl_id", "display_name", "draft_year", "in_combine", "in_game",
        "position_player", "position_game_modal", "height_in", "weight_lb",
        "n_combine_turns_2.0", "n_combine_turns_2.5",
        "n_combine_turns_30_60_2.0", "n_game_turns", "n_game_turns_30_60",
        "n_game_player_games",
    ]).to_csv(derived / "player_match_floor2.0.csv", index=False,
              float_format="%.6f")

    # ---- 7. machine checks -------------------------------------------------
    def pct(n, d):
        return f"{100.0 * n / d:.2f}%"

    g30_share = shares["game"]["30-60"]
    t30_share = shares["combine_2.0"]["30-60"]
    ratio_30 = g30_share / t30_share
    ctrl_rows = [
        f"| band | expected | got | match |",
        "|---|---:|---:|:---:|",
    ]
    for b in BAND_ORDER:
        ctrl_rows.append(
            f"| {b} | {CONTROL_BANDS[b]} | {c_bands[b]} | "
            f"{'YES' if c_bands[b] == CONTROL_BANDS[b] else 'NO'} |")
    ctrl_rows.append(
        f"| total | {CONTROL_TOTAL} | {c_total} | "
        f"{'YES' if c_total == CONTROL_TOTAL else 'NO'} |")
    ctrl_rows.append(
        f"| players | 122 | {c_players} | {'YES' if c_players == 122 else 'NO'} |")

    d190_rows = [
        "| metric | D190 | got | match |",
        "|---|---:|---:|:---:|",
        f"| total | {D190_TOTAL} | {t_total} | "
        f"{'YES' if t_total == D190_TOTAL else 'NO'} |",
    ]
    for b in BAND_ORDER:
        d190_rows.append(
            f"| {b} | {D190_BANDS[b]} | {t_bands[b]} | "
            f"{'YES' if t_bands[b] == D190_BANDS[b] else 'NO'} |")
    d190_rows.append(
        f"| players | {D190_PLAYERS} | {t_players} | "
        f"{'YES' if t_players == D190_PLAYERS else 'NO'} |")

    md = f"""# Step 0b — Combine 2.0 floor rebuild: machine checks

Aggregates only. No raw rows. Seed `{seed}` (not used by detection; recorded).

## Inputs

| input | rows | expected |
|---|---:|---:|
| combine_tracking | {EXPECTED_ROWS['combine_tracking']:,} | 463,189 |
| combine_results | 510 | 510 |
| players | 510 | 510 |
| canonical combine DB turns | {len(canon_db):,} | 1,179 |
| game DB turns (valid) | {g_total:,} | 58,664 |

## Control pass — 2.5 yd/s vs the canonical Combine table

Scored on VALID turns, denominator {c_total:,}.

{chr(10).join(ctrl_rows)}

Control reproduced: **{'YES' if not c_problems else 'NO'}**.

## Test pass — 2.0 yd/s vs D190

Scored on VALID turns, denominator {t_total:,}. D190 file has {len(d190):,} rows
({len(d190_turns):,} valid).

{chr(10).join(d190_rows)}

Turn-key set (nfl_id, drill_name, event_id, attempt, frame_centre):
{common_keys:,} of {len(theirs):,} D190 keys matched; {len(ours - theirs)} ours-only,
{len(theirs - ours)} D190-only ({len(ours):,} ours, {len(theirs):,} D190).

2.0 reproduced: **YES**.

## Full-table counts

| pass | rows (incl. invalid) | valid | players | invalid |
|---|---:|---:|---:|---:|
| combine 2.5 control | {len(control):,} | {c_total:,} | {c_players} | {len(control) - c_total} |
| combine 2.0 | {len(test):,} | {t_total:,} | {t_players} | {len(test) - t_total} |

## Full-table column set vs canonical

Canonical combine table has {len(canon_cols)} columns. Rebuilt table has
{len(TURN_COLUMNS)} columns. Same names in the same order: **{'YES' if col_equal else 'NO'}**.
{'Differences: ' + '; '.join(col_diff) if col_diff else 'No differences.'}

## Band shares

| set | total | 30-60 | 30-60 share | 120-150 | 120-150 share |
|---|---:|---:|---:|---:|---:|
| combine_2.5 | {c_total:,} | {c_bands['30-60']:,} | {pct(c_bands['30-60'], c_total)} | {c_bands['120-150']:,} | {pct(c_bands['120-150'], c_total)} |
| combine_2.0 | {t_total:,} | {t_bands['30-60']:,} | {pct(t_bands['30-60'], t_total)} | {t_bands['120-150']:,} | {pct(t_bands['120-150'], t_total)} |
| game | {g_total:,} | {g_bands['30-60']:,} | {pct(g_bands['30-60'], g_total)} | {g_bands['120-150']:,} | {pct(g_bands['120-150'], g_total)} |

Game 30-60 share **{100.0 * g30_share:.2f}%** ({g_bands['30-60']:,} / {g_total:,});
game-to-combine 2.0 share ratio **{ratio_30:.2f}x**
({100.0 * g30_share:.4f}% / {100.0 * t30_share:.4f}%).

## Config diff proof

- `{src_cfg}` sha256 `{src_sha}`
- `{dst_cfg}` sha256 `{dst_sha}`
- exactly one line changed:

```diff
{diff_text.rstrip()}
```

## Outputs written

| file | rows |
|---|---:|
| derived/combine_turns_floor2.5_control.parquet | {len(control):,} |
| derived/combine_turns_floor2.0.parquet | {len(test):,} |
| derived/combine_floor_bands.csv | {len(bands_df):,} |
| derived/combine_drill_band_floor2.0.csv | {len(drill_rows):,} |
| derived/combine_metric_coverage.csv | {len(cov_rows):,} |
| derived/player_match_floor2.0.csv | {len(prow):,} |
"""
    (results / "floor2_rebuild_checks.md").write_text(md, encoding="utf-8")
    print(f"wrote {results / 'floor2_rebuild_checks.md'}")
    print("done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
