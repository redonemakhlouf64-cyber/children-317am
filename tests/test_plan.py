"""Structural contract for the series: 8 x 60 s, contiguous shots, valid data."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import config  # noqa: E402
import render  # noqa: E402


def test_config_validates_clean():
    assert config.validate() == []


def test_exactly_eight_episodes_of_sixty_seconds():
    assert len(config.EPISODES) == 8
    assert [e["num"] for e in config.EPISODES] == list(range(1, 9))
    for e in config.EPISODES:
        assert e["frame_count"] == 1800
        assert e["duration_s"] == 60.0
        assert sum(s["frames"] for s in e["shots"]) == 1800
        assert e["shots"][-1]["end_frame"] == 1800


def test_shots_are_contiguous_and_contiguous_across_episodes():
    for e in config.EPISODES:
        t = 0.0
        for i, s in enumerate(e["shots"]):
            assert s["start_s"] == pytest.approx(t, abs=1e-6)
            assert s["frames"] == round(s["dur"] * config.FPS)
            assert s["start_frame"] == round(t * config.FPS)
            assert s["dur"] >= 1.0
            t += s["dur"]
            if i:
                assert s["id"] != e["shots"][i - 1]["id"]
        assert t == pytest.approx(60.0, abs=1e-6)


def test_every_episode_has_a_hook_and_a_cliffhanger():
    for e in config.EPISODES:
        assert e["shots"][0]["dur"] <= 6.0, "opening shot must hook fast"
        assert e["shots"][0]["note"]
        assert e["tagline"] or e["logline"]
        assert e["logline"]
        assert e["music"]["root"] and e["music"]["tempo"] > 0
        assert e["grade"] in config.GRADES


def test_cast_and_voices_are_complete_and_distinct():
    assert set(config.CAST) == {"mira", "noor", "sami", "lily"}
    for name, c in config.CAST.items():
        for key in ("skin", "hair", "top", "bottom", "height_m", "hair_style"):
            assert c[key] is not None
    assert config.CAST["mira"]["height_m"] > config.CAST["sami"]["height_m"]
    assert config.CAST["sami"]["height_m"] > config.CAST["noor"]["height_m"]
    voices = {v["voice"] for v in config.VOICES.values()}
    assert len(voices) == len(config.VOICES)
    assert config.VOICES["narrator"]["voice"] != config.VOICES["mira"]["voice"]


def test_every_line_fits_and_no_two_voices_collide():
    for e in config.EPISODES:
        lines = sorted(config.lines_for(e["num"]), key=lambda l: l["abs_start"])
        assert lines, f"episode {e['num']} has no dialogue"
        for ln in lines:
            assert ln["text"].strip()
            assert ln["end"] - ln["start"] >= 0.45
            shot = next(s for s in e["shots"] if s["id"] == ln["shot_id"])
            assert ln["start"] >= -1e-9
            assert ln["end"] <= shot["dur"] + 1e-9
            assert 0 <= ln["abs_start"] < ln["abs_end"] <= 60.0
        for a, b in zip(lines, lines[1:]):
            assert a["abs_end"] <= b["abs_start"] + 0.02, \
                (a["text"], b["text"])


def test_every_shot_has_valid_direction():
    for e, s in config.all_shots():
        assert s["cam"] in config.CAMERA_PRESETS
        assert s["target"] in config.ENV_MARKS[s["env"]]
        assert s["fx"] and all(f in config.FX_KEYS or f == "dawn_light"
                               for f in s["fx"])
        for c in s["cast"]:
            assert c["who"] in config.CAST
            assert c["at"] in config.ENV_MARKS[s["env"]]
            assert c["action"] in config.ACTIONS
        assert s["note"]


def test_all_sfx_cues_resolve():
    import make_audio
    for _e, s in config.all_shots():
        for cue, at in s["sfx"]:
            assert 0.0 <= at <= s["dur"] + 1e-6
            buf = make_audio.sfx(cue)
            assert buf is not None


@pytest.mark.parametrize("n", [1, 3, 7, 12, 24, 48])
def test_shard_plan_covers_every_frame_exactly_once(n):
    plan = render.build_plan(1, n, "final")
    assert len(plan["shards"]) == n
    covered = []
    for shard in plan["shards"]:
        assert shard["end"] > shard["start"]
        covered.extend(range(shard["start"], shard["end"]))
    assert covered == list(range(1800))


@pytest.mark.parametrize("preset", list(config.RENDER_PRESETS))
def test_render_presets_are_vertical_and_30fps(preset):
    rp = config.render_plan(preset)
    assert rp["fps"] == 30
    assert rp["frame_count"] == 1800
    assert rp["width"] < rp["height"]
    assert rp["samples"] >= 4


def test_production_preset_is_full_hd_cycles():
    rp = config.render_plan("final")
    assert (rp["width"], rp["height"]) == (1080, 1920)
    assert rp["engine"] == "CYCLES"
    assert rp["samples"] >= 24
    assert rp["denoise"] is True


def test_episode_json_serialises():
    for ep in range(1, 9):
        d = config.episode_json(ep)
        assert d["episode"] == ep
        assert len(d["shots"]) == len(config.EPISODE_BY_NUM[ep]["shots"])
        assert d["lines"]
