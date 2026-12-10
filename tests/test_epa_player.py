"""Fast synthetic tests for ``epa_player`` (no full-data fit)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

import epa_player as ep


def make_panel(rows) -> pd.DataFrame:
    """Build a panel frame with the columns the models read."""
    frame = pd.DataFrame(rows)
    defaults = {
        "game_id": "G",
        "play_id": np.arange(len(frame)),
        "band_project": frame["band"].map(ep.PROJECT_MAP),
        "pass_result": "C",
        "play_nullified_by_penalty": "N",
        "max_abs_turn_angle": np.nan,
    }
    for column, value in defaults.items():
        if column not in frame:
            frame[column] = value
    return frame


def balanced_panel(shifts=None) -> pd.DataFrame:
    """Three players, equal counts per cell, exact player and band effects."""
    shifts = shifts or {"none": 0.0, "60-90": 0.5, "90-120": -0.25}
    effects = {0: 0.0, 1: 0.7, 2: 1.4}
    rows = []
    play = 0
    for player, effect in effects.items():
        for band, shift in shifts.items():
            for _ in range(5):
                rows.append({"nfl_id": player, "band": band,
                             "game_id": "G", "play_id": play,
                             "epa": effect + shift})
                play += 1
    return make_panel(rows)


# 1 --------------------------------------------------- known effects recovered
def test_known_player_and_band_effects_recovered():
    panel = balanced_panel()
    for player_fe in (False, True):
        fit = ep.fit_band_model(panel, "7band", player_fe=player_fe,
                                compute_se=False)
        assert abs(fit["beta"]["60-90"] - 0.5) < 1e-6
        assert abs(fit["beta"]["90-120"] + 0.25) < 1e-6


# 2 -------------------------------------------------- clustering and PSD math
def test_two_way_cluster_se_exceeds_naive_and_psd_is_stable():
    rng = np.random.default_rng(0)
    n_players, n_plays = 8, 100
    rows = []
    for g in range(n_plays):
        shock = rng.normal(0.0, 2.0)
        band = "none" if rng.random() < 0.5 else "60-90"
        for player in rng.choice(n_players, 4, replace=False):
            rows.append({
                "nfl_id": int(player), "band": band, "game_id": f"G{g}",
                "play_id": g,
                "epa": 0.3 * player + 0.6 * (band == "60-90")
                       + shock + rng.normal(0.0, 0.4),
            })
    panel = make_panel(rows)
    fit = ep.fit_band_model(panel, "7band", player_fe=True, compute_se=True)
    assert fit["se_cluster_play"]["60-90"] > fit["se_naive"]["60-90"]
    assert fit["se_two_way"]["60-90"] > fit["se_naive"]["60-90"]

    v = np.array([[1.0, 0.9], [0.9, -0.5]])
    first, before, after, clipped = ep.project_psd(v)
    second, *_ = ep.project_psd(first)
    assert first[0, 0] != v[0, 0] and clipped >= 1
    assert after >= -1e-10
    assert np.allclose(first, second)
    again, *_ = ep.project_psd(v)
    assert np.array_equal(first, again)


# 3 --------------------------------------------------------- DerSimonian-Laird
def test_dl_tau_zero_equals_inverse_variance_mean():
    d = np.array([0.1, 0.1, 0.1])
    se = np.array([0.2, 0.4, 0.5])
    res = ep.dl_meta(d, se)
    weights = 1.0 / se ** 2
    assert res["tau2"] == 0.0
    assert abs(res["estimate"] - float(np.sum(weights * d) / weights.sum())) < 1e-12


def test_dl_known_heterogeneous_tau2():
    res = ep.dl_meta([0.0, 2.0], [1.0, 1.0])
    assert abs(res["tau2_raw"] - 1.0) < 1e-12
    assert abs(res["tau2"] - 1.0) < 1e-12
    assert abs(res["estimate"] - 1.0) < 1e-12


# 4 ------------------------------------------------------- project band mapping
def test_project_mapping_and_combined_contrast():
    assert ep.PROJECT_MAP["30-45"] == "30-60"
    assert ep.PROJECT_MAP["45-60"] == "30-60"
    assert ep.PROJECT_MAP[">180"] == ">180"

    rows = []
    bands = {30: ("30-45", [0.8, 1.2]), 31: ("45-60", [2.8, 3.2]),
             40: ("none", [-0.2, 0.2, -0.1, 0.1])}
    play = 0
    for _, (band, values) in bands.items():
        for value in values:
            rows.append({"nfl_id": 1, "band": band, "game_id": "G",
                         "play_id": play, "epa": value})
            play += 1
    panel = make_panel(rows)
    contrasts = ep.player_contrasts(panel, "project")
    row = contrasts[contrasts["band"] == "30-60"].iloc[0]
    assert row["n_band"] == 4
    assert abs(row["mean_band"] - 2.0) < 1e-12
    assert abs(row["d"] - 2.0) < 1e-12
    assert row["var_source_band"] == "cell"


# 5 ------------------------------------------------------------ duplicate key
def test_duplicate_panel_key_raises():
    turns = pd.DataFrame({
        "valid": [True], "setting": ["game"], "position_group": ["DB"],
        "nfl_id": [1], "game_id": ["G"], "play_id": [1],
        "abs_turn_angle": [70.0],
    })
    play = pd.DataFrame([
        {"game_id": "G", "play_id": 1, "nfl_id": 1, "team_abbr": "A",
         "pass_result": "C", "expected_points_added": 0.0,
         "play_nullified_by_penalty": "N"},
        {"game_id": "G", "play_id": 1, "nfl_id": 1, "team_abbr": "A",
         "pass_result": "C", "expected_points_added": 0.0,
         "play_nullified_by_penalty": "N"},
    ])
    with pytest.raises(AssertionError, match="not unique"):
        ep.build_panel(turns, play)


# 6 --------------------------------------------------- provenance classifier
def _turns_frame(n_rows: int) -> pd.DataFrame:
    return pd.DataFrame({
        "valid": np.ones(n_rows, bool), "setting": "game",
        "position_group": "DB", "nfl_id": np.arange(n_rows) % 115,
        "game_id": "G", "play_id": np.arange(n_rows),
        "abs_turn_angle": 70.0,
    })


def test_provenance_classifier():
    assert ep.provenance_of(_turns_frame(58665)) == "FULL"
    assert ep.provenance_of(_turns_frame(12679)) == "SAMPLE"


# 7 ------------------------------------------------------- zero-turn player
def test_zero_turn_player_counted_but_no_band_coefficient():
    rows = []
    play = 0
    for player, effect in {0: 0.0, 1: 1.0}.items():
        for band in ("none", "60-90"):
            for _ in range(6):
                rows.append({"nfl_id": player, "band": band,
                             "game_id": "G", "play_id": play,
                             "epa": effect + (0.4 if band == "60-90" else 0.0)})
                play += 1
    for _ in range(8):
        rows.append({"nfl_id": 2, "band": "none", "game_id": "G",
                     "play_id": play, "epa": 2.0})
        play += 1
    panel = make_panel(rows)

    full = ep.fit_band_model(panel, "7band", player_fe=True, compute_se=False)
    without = ep.fit_band_model(panel[panel["nfl_id"] != 2], "7band",
                                player_fe=True, compute_se=False)
    assert abs(full["beta"]["60-90"] - without["beta"]["60-90"]) < 1e-12

    summary = ep.panel_summary_table(panel, {"provenance": "SAMPLE"})
    metric = dict(zip(summary["metric"], summary["value"]))
    assert metric["players_zero_turns"] == 1
    assert metric["rows_zero_turn_players"] == 8


# 8 ------------------------------------------------- single contributing player
def test_single_player_band_has_no_tau2_and_does_not_raise():
    rows = []
    play = 0
    for band, values in (("none", [0.0, 0.2, -0.1]),
                         ("60-90", [1.0, 1.2])):
        for value in values:
            rows.append({"nfl_id": 1, "band": band, "game_id": "G",
                         "play_id": play, "epa": value})
            play += 1
    panel = make_panel(rows)
    meta = ep.meta_analysis(panel, "7band")
    row = meta[(meta["band"] == "60-90")
               & (meta["method"] == "DL_random")].iloc[0]
    assert int(row["k_players"]) == 1
    assert np.isnan(row["tau2"])
    assert np.isnan(row["estimate"])
    assert row["notes"]


# 9 ------------------------------------------------------------- determinism
def test_two_runs_produce_byte_identical_csvs(tmp_path):
    panel = balanced_panel()

    def snapshot(tag):
        effects = ep.band_effects_table(panel, boot_reps=0)
        meta = ep.meta_analysis(panel, "7band")
        paths = []
        for name, frame in (("effects", effects), ("meta", meta)):
            path = tmp_path / f"{name}_{tag}.csv"
            frame.to_csv(path, index=False)
            paths.append(path)
        return [path.read_bytes() for path in paths]

    first = snapshot("a")
    second = snapshot("b")
    assert first == second
