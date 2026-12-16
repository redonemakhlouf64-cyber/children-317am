"""Build burned-in ASS captions and sidecar SRT files for every episode.

The vertical frame is 1080x1920 with generous mobile-safe margins:
  * dialogue sits at y=1530 (above the 16:9 safe band of most players),
  * 96 px side margins, 8 words / 42 characters per cue,
  * speaker names are uppercased and tinted, narrator cues are italic,
  * cue timing is clamped into each line's authored slot and never overlaps
    the next cue.
The first 3 s of each episode carries a subtle episode title card in the
upper safe area; the series title only appears in episode one.

Outputs
-------
captions/epNN.en.ass   burned by finalize.py
captions/epNN.en.srt   accessibility sidecar
captions/en.srt        concatenated series subtitle file (timeline restarts)

Usage
-----
python scripts/make_captions.py [--episodes 1,2]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import config  # noqa: E402

CAPS = config.ROOT / "captions"

W, H = config.WIDTH, config.HEIGHT
MARGIN_X = 96
DIALOGUE_Y = 1536
TITLE_Y = 300
FONT = "DejaVu Sans"
SPEAKER_COLORS = {
    "narrator": "&H00C8C8C8&",   # silver
    "mira": "&H00E6D9C3&",       # warm bone
    "noor": "&H00A8B8E8&",       # cool blue
    "sami": "&H00B8D0B8&",       # muted green
    "lily": "&H00D8B8D8&",       # pale lilac
}


def ass_time(t: float) -> str:
    t = max(0.0, t)
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = t % 60
    return f"{h:d}:{m:02d}:{s:05.2f}"


def srt_time(t: float) -> str:
    t = max(0.0, t)
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = int(t % 60)
    ms = int(round((t - int(t)) * 1000))
    if ms == 1000:
        s, ms = s + 1, 0
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def esc(text: str) -> str:
    return (text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")
            .replace("\n", "\\N"))


def wrap(text: str, max_chars: int = 40) -> str:
    words = text.split()
    lines, cur = [], ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if len(cand) > max_chars and cur:
            lines.append(cur)
            cur = w
        else:
            cur = cand
    if cur:
        lines.append(cur)
    # balance two-line cues so the second line is not a single orphan word
    if len(lines) == 2 and len(lines[1].split()) == 1 and len(lines[0].split()) > 1:
        moved = lines[0].rsplit(" ", 1)
        lines = [moved[0], moved[1] + " " + lines[1]]
    return "\\N".join(lines)


def header(ep_num: int, title: str) -> str:
    return f"""[Script Info]
Title: {config.SERIES_TITLE} - Episode {ep_num}: {title}
ScriptType: v4.00+
WrapStyle: 0
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709
PlayResX: {W}
PlayResY: {H}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Dialogue,{FONT},54,&H00F2EEE8,&H000000FF,&H00101010,&H78000000,0,0,0,0,100,100,0.4,0,1,3.2,1.2,2,{MARGIN_X},{MARGIN_X},340,1
Style: Speaker,{FONT},34,&H00C8C8C8,&H000000FF,&H00101010,&H78000000,1,0,0,0,100,100,1.4,0,1,2.6,0.8,2,{MARGIN_X},{MARGIN_X},392,1
Style: Title,{FONT},46,&H00E8E2D8,&H000000FF,&H00101010,&H78000000,0,0,0,0,100,100,2.6,0,1,2.8,0,8,120,120,{TITLE_Y},1
Style: Kicker,{FONT},26,&H0098A0A8,&H000000FF,&H00101010,&H78000000,0,0,0,0,100,100,4.0,0,1,2.0,0,8,120,120,{TITLE_Y + 66},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def episode_events(ep_num: int, title: str) -> list[str]:
    e = config.EPISODE_BY_NUM[ep_num]
    events = []
    # title card, upper safe area, fades out before the first real beat
    kicker = "EPISODE %d OF 8" % ep_num
    if ep_num == 1:
        kicker = config.SERIES_TITLE + "  \u00b7  EPISODE 1 OF 8"
    events.append(
        f"Dialogue: 1,{ass_time(0.35)},{ass_time(3.30)},Title,,0,0,0,,"
        f"{{\\fad(260,420)}}{esc(title)}")
    events.append(
        f"Dialogue: 1,{ass_time(0.55)},{ass_time(3.30)},Kicker,,0,0,0,,"
        f"{{\\fad(300,420)}}{esc(kicker)}")

    lines = sorted(config.lines_for(ep_num), key=lambda l: l["abs_start"])
    for i, ln in enumerate(lines):
        start = ln["abs_start"] + 0.04
        end = ln["abs_end"] - 0.04
        # keep cues legible: min 0.9 s, never past the next cue
        end = max(end, min(start + 0.9, ln["abs_end"]))
        if i + 1 < len(lines):
            end = min(end, lines[i + 1]["abs_start"] - 0.02)
        end = max(end, start + 0.35)
        speaker = ln["speaker"]
        color = SPEAKER_COLORS.get(speaker, "&H00E8E8E8&")
        italic = 1 if speaker == "narrator" else 0
        name = config.CAST.get(speaker, {}).get("name", speaker.title())
        body = wrap(ln["text"])
        events.append(
            f"Dialogue: 2,{ass_time(start)},{ass_time(end)},Dialogue,,0,0,0,,"
            f"{{\\an2\\pos({W // 2},{DIALOGUE_Y})\\c{color}\\i{italic}}}"
            f"{{\\fs54\\bord3.2\\shad1.2}}{body}")
        events.append(
            f"Dialogue: 2,{ass_time(start)},{ass_time(end)},Speaker,,0,0,0,,"
            f"{{\\an2\\pos({W // 2},{DIALOGUE_Y - 74})\\c{color}}}"
            f"{esc(name.upper())}")
    return events


def episode_srt(ep_num: int) -> str:
    lines = sorted(config.lines_for(ep_num), key=lambda l: l["abs_start"])
    out = []
    for i, ln in enumerate(lines, 1):
        name = config.CAST.get(ln["speaker"], {}).get("name", ln["speaker"].title())
        text = ln["text"].replace("\n", " ")
        out.append(f"{i}\n{srt_time(ln['abs_start'] + 0.04)} --> "
                   f"{srt_time(ln['abs_end'] - 0.04)}\n{name}: {text}\n")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--episodes", default="all")
    args = ap.parse_args(argv)
    eps = list(range(1, 9)) if args.episodes == "all" else [
        int(x) for x in args.episodes.split(",") if x.strip()]
    CAPS.mkdir(parents=True, exist_ok=True)
    series_srt, offset, cue = [], 0.0, 1
    for ep in eps:
        title = config.EPISODE_BY_NUM[ep]["title"]
        ev = episode_events(ep, title)
        ass = header(ep, title) + "\n".join(ev) + "\n"
        (CAPS / f"ep{ep:02d}.en.ass").write_text(ass, encoding="utf-8")
        srt = episode_srt(ep)
        (CAPS / f"ep{ep:02d}.en.srt").write_text(srt, encoding="utf-8")
        for block in episode_srt(ep).strip().split("\n\n"):
            rows = block.splitlines()
            if len(rows) < 3:
                continue
            a, b = rows[1].split(" --> ")

            def shift(x):
                h, m, rest = x.replace(",", ".").split(":")
                return float(h) * 3600 + float(m) * 60 + float(rest) + offset

            series_srt.append(f"{cue}\n{srt_time(shift(a))} --> "
                              f"{srt_time(shift(b))}\n" + "\n".join(rows[2:]) + "\n")
            cue += 1
        offset += config.EPISODE_SECONDS
        print(f"[caps] ep{ep:02d} {len(ev)} events, {len(config.lines_for(ep))} cues",
              flush=True)
    if len(eps) == 8:
        (CAPS / "en.srt").write_text("\n".join(series_srt), encoding="utf-8")
        print(f"[caps] wrote {CAPS / 'en.srt'}", flush=True)


if __name__ == "__main__":
    main()
