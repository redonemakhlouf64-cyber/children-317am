"""Caption contract: every authored line once, in slot, inside mobile safe area."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import config  # noqa: E402
import make_captions as mc  # noqa: E402


def _events(ep):
    return mc.episode_events(ep, config.EPISODE_BY_NUM[ep]["title"])


def _plain(text):
    text = re.sub(r"\{[^}]*\}", "", text)
    return text.replace("\\N", " ").strip()


def _t(s):
    h, m, sec = s.split(":")
    return int(h) * 3600 + int(m) * 60 + float(sec)


def _body_events(ep):
    out = []
    for line in _events(ep):
        if ",Dialogue," not in line:
            continue
        parts = line.split(",", 9)
        out.append((_t(parts[1]), _t(parts[2]), _plain(parts[9])))
    return out


def test_title_card_is_short_and_top_safe():
    for ep in range(1, 9):
        ev = _events(ep)
        titles = [e for e in ev if ",Title," in e or ",Kicker," in e]
        assert len(titles) == 2
        assert "EPISODE %d OF 8" % ep in ev[1]
        ends = [_t(e.split(",", 9)[2]) for e in titles]
        assert max(ends) <= 3.5, "title card must clear the first story beat"


def test_every_line_appears_once_as_a_caption():
    for ep in range(1, 9):
        lines = sorted(config.lines_for(ep), key=lambda l: l["abs_start"])
        bodies = _body_events(ep)
        assert len(bodies) == len(lines)
        for (s, e, text), ln in zip(bodies, lines):
            assert text.lower() == ln["text"].replace("\n", " ").lower()
            assert s >= ln["abs_start"] - 0.02
            assert e <= ln["abs_end"] + 0.02
            assert e > s


def test_cues_never_overlap_and_stay_in_episode():
    for ep in range(1, 9):
        bodies = _body_events(ep)
        for a, b in zip(bodies, bodies[1:]):
            assert a[1] <= b[0] + 0.02, (a, b)
        assert bodies[0][0] >= 0.0
        assert bodies[-1][1] <= 60.0


def test_wrapping_is_two_lines_or_less_and_never_orphans():
    for ep in range(1, 9):
        for ln in config.lines_for(ep):
            wrapped = mc.wrap(ln["text"])
            parts = wrapped.split("\\N")
            assert 1 <= len(parts) <= 2
            for p in parts:
                assert len(p) <= 44, p
            if len(parts) == 2:
                assert len(parts[1].split()) >= 2 or len(parts[0].split()) == 1


def test_dialogue_position_is_mobile_safe():
    for ep in range(1, 9):
        for line in _events(ep):
            if ",Dialogue," not in line:
                continue
            m = re.search(r"\\pos\((\d+),(\d+)\)", line)
            assert m, line
            x, y = int(m.group(1)), int(m.group(2))
            assert 96 <= x <= config.WIDTH - 96
            assert 240 <= y <= 1680


def test_ass_and_srt_timestamps_roundtrip():
    assert mc.ass_time(60.0) == "0:01:00.00"
    assert mc.ass_time(3.17) == "0:00:03.17"
    assert mc.srt_time(59.999) == "00:00:59,999"
    assert mc.srt_time(0.0) == "00:00:00,000"
