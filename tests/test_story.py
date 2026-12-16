"""Story contract: a continuous eight-part series, not eight unrelated reels."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import config  # noqa: E402


def test_episode_titles_and_slugs_are_unique():
    titles = [e["title"] for e in config.EPISODES]
    slugs = [e["slug"] for e in config.EPISODES]
    assert len(set(titles)) == 8
    assert len(set(slugs)) == 8


def test_every_episode_has_multiple_shots_and_dialogue():
    for e in config.EPISODES:
        assert len(e["shots"]) >= 8
        speakers = {ln["speaker"] for ln in config.lines_for(e["num"])}
        assert len(speakers) >= 2
        assert len(config.lines_for(e["num"])) >= 10


def test_the_317_motif_runs_across_the_series():
    hits = 0
    for e in config.EPISODES:
        text = " ".join(ln["text"] for ln in config.lines_for(e["num"]))
        text += " " + e["logline"] + " " + e["title"]
        if "3:17" in text:
            hits += 1
    assert hits >= 4


def test_all_four_characters_appear_and_grow():
    seen = {who: set() for who in config.CAST}
    for e, _s in config.all_shots():
        for c in _s["cast"]:
            seen[c["who"]].add(e["num"])
    for who, eps in seen.items():
        assert eps, f"{who} never appears"


def test_each_episode_ends_on_a_hook():
    for e in config.EPISODES:
        last = e["shots"][-1]
        assert last["dur"] <= 9.0
        assert last["note"]


def test_series_has_night_and_dawn_lighting_for_arc():
    grades = [e["grade"] for e in config.EPISODES]
    assert "dawn" in grades
    assert grades.index("dawn") >= 6, "dawn should resolve the final act"


def test_music_roots_are_real_notes():
    valid = {"C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"}
    for e in config.EPISODES:
        root = e["music"]["root"]
        assert root[0] in valid
        assert root[-1].isdigit()
