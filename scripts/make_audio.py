"""Original horror score, ambience and sound effects, mixed per episode.

Everything is synthesized from scratch with numpy - no samples, no library
audio.  Music is side-chain ducked under dialogue; SFX are placed from the
shot cues authored in config.py.  Output is a 60.000 s stereo 48 kHz WAV at
-14 LUFS-ready level (finalize.py normalises).

Usage:
    python scripts/make_audio.py --episodes all
    python scripts/make_audio.py --episodes 1 --stems
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import config  # noqa: E402

SR = 48000
AUDIO = config.ROOT / "audio"
NARR = config.ROOT / "narration"
RNG = np.random.default_rng(317)


# ---------------------------------------------------------------------------
# primitives
# ---------------------------------------------------------------------------
def t_axis(n):
    return np.arange(n, dtype=np.float32) / SR


def noise(n, seed=0):
    return np.random.default_rng(seed).standard_normal(n).astype(np.float32)


def fft_filter(x, lo=None, hi=None, soft=0.1):
    n = len(x)
    if n < 8:
        return x
    spec = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(n, 1.0 / SR)
    mask = np.ones_like(freqs)
    if lo:
        mask *= 1.0 / (1.0 + np.exp(-(freqs - lo) / max(1.0, lo * soft)))
    if hi:
        mask *= 1.0 / (1.0 + np.exp((freqs - hi) / max(1.0, hi * soft)))
    return np.fft.irfft(spec * mask, n).astype(np.float32)


def env_adsr(n, a=0.01, d=0.1, s=0.6, r=0.3, sus=0.7):
    """ADSR in seconds (a/d/r), clamped to the block length."""
    e = np.ones(n, dtype=np.float32)
    ai = min(n, max(1, int(a * SR)))
    di = min(n - ai, max(1, int(d * SR))) if n > ai else 0
    ri = min(n - ai - di, max(1, int(r * SR))) if n > ai + di else 0
    e[:ai] = np.linspace(0, 1, ai, dtype=np.float32)
    if di:
        e[ai:ai + di] = np.linspace(1, sus, di, dtype=np.float32)
    if ai + di < n:
        e[ai + di:] = sus
    if ri:
        e[-ri:] *= np.linspace(1, 0, ri, dtype=np.float32)
    return e


def decay_env(n, tau=0.2):
    return np.exp(-t_axis(n) / max(1e-4, tau)).astype(np.float32)


def add(buf, t, sig, gain=1.0, pan=0.0):
    """Add a mono signal into a stereo buffer at time t."""
    if len(sig) == 0:
        return
    s = int(round(t * SR))
    if s >= buf.shape[1]:
        return
    if s < 0:
        sig = sig[-s:]
        s = 0
    n = min(len(sig), buf.shape[1] - s)
    if n <= 0:
        return
    a = (max(-1.0, min(1.0, pan)) + 1.0) * math.pi / 4.0
    buf[0, s:s + n] += sig[:n] * gain * math.cos(a)
    buf[1, s:s + n] += sig[:n] * gain * math.sin(a)


def reverb(x, decay=0.35, wet=0.25):
    """Small Schroeder-style room using feedback combs."""
    out = x.copy()
    for delay, g in ((0.031, 0.62), (0.043, 0.55), (0.059, 0.48)):
        d = int(delay * SR)
        buf = np.zeros(len(x) + d, dtype=np.float32)
        buf[:len(x)] = x
        for i in range(d, len(buf)):
            buf[i] += buf[i - d] * g * decay
        out += buf[:len(x)] * wet
    return out


# ---------------------------------------------------------------------------
# instruments
# ---------------------------------------------------------------------------
def bell(freq, dur=1.6, amp=1.0, seed=0):
    n = int(dur * SR)
    t = t_axis(n)
    sig = np.zeros(n, dtype=np.float32)
    for i, (ratio, a, tau) in enumerate([(1.0, 1.0, 0.55), (2.01, 0.45, 0.32),
                                         (3.02, 0.22, 0.22), (4.97, 0.10, 0.14),
                                         (6.8, 0.05, 0.09)]):
        sig += a * np.sin(2 * math.pi * freq * ratio * t +
                          (seed + i) * 0.3) * np.exp(-t / tau)
    return sig * amp * 0.2


def pad(freqs, dur, amp=0.1, detune=0.0, bright=0.25):
    n = int(dur * SR)
    t = t_axis(n)
    sig = np.zeros(n, dtype=np.float32)
    for f in freqs:
        for k, w in enumerate([1.0, 0.5 * bright, 0.28 * bright, 0.14 * bright]):
            sig += w * np.sin(2 * math.pi * f * (k + 1) * t + detune * k)
    lfo = 0.85 + 0.15 * np.sin(2 * math.pi * 0.06 * t)
    return (sig * lfo / max(1, len(freqs)) * amp).astype(np.float32)


def thump(freq=58.0, dur=0.55, amp=1.0):
    n = int(dur * SR)
    t = t_axis(n)
    sweep = freq * (1.0 + 0.7 * np.exp(-t / 0.03))
    sig = np.sin(2 * math.pi * sweep * t) * np.exp(-t / 0.13)
    click = noise(n, 5) * np.exp(-t / 0.006) * 0.25
    return (sig + click) * amp


def wood_knock(freq=174.0, dur=0.28, amp=1.0):
    n = int(dur * SR)
    t = t_axis(n)
    body = (np.sin(2 * math.pi * freq * t) * 0.7 +
            np.sin(2 * math.pi * freq * 2.4 * t) * 0.3) * np.exp(-t / 0.055)
    click = fft_filter(noise(n, 11), 500, 3200) * np.exp(-t / 0.012) * 0.8
    return (body + click) * amp


def creak(dur=1.4, f0=220, f1=640, amp=0.6):
    n = int(dur * SR)
    t = t_axis(n)
    f = f0 + (f1 - f0) * (t / dur) + 40 * np.sin(2 * math.pi * 7 * t)
    ph = 2 * math.pi * np.cumsum(f) / SR
    sig = (np.sin(ph) * 0.4 + np.sin(ph * 2.01) * 0.2 +
           fft_filter(noise(n, 21), 800, 4000) * 0.3)
    return sig * decay_env(n, dur * 0.6) * amp


def thunder(near=False):
    dur = 4.5 if near else 6.0
    n = int(dur * SR)
    t = t_axis(n)
    rumble = fft_filter(noise(n, 31 if near else 32), 25, 220) * 3.0
    body = rumble * (np.exp(-t / (1.6 if near else 2.6)) +
                     0.35 * np.exp(-t / 0.35))
    crack = np.zeros(n, dtype=np.float32)
    if near:
        cn = int(0.5 * SR)
        crack[:cn] = fft_filter(noise(cn, 33), 1200, 9000) * decay_env(cn, 0.09) * 2.2
    return (body + crack) * (0.9 if near else 0.55)


def rain_bed(dur=60.0, level=0.16):
    n = int(dur * SR)
    t = t_axis(n)
    base = fft_filter(noise(n, 41), 900, 9000)
    hiss = fft_filter(noise(n, 42), 3000, 15000) * 0.35
    flutter = 0.9 + 0.1 * np.sin(2 * math.pi * 0.23 * t)
    drops = np.zeros(n, dtype=np.float32)
    rng = np.random.default_rng(43)
    for _ in range(int(dur * 26)):
        s = rng.integers(0, n - 800)
        ln = rng.integers(90, 380)
        drops[s:s + ln] += (rng.uniform(0.04, 0.12) *
                            noise(ln, int(rng.integers(0, 999))) *
                            np.exp(-np.arange(ln) / (ln * 0.4)))
    return ((base + hiss) * flutter + drops * 3.0) * level


def whisper(dur=1.6, amp=0.5, seed=51):
    n = int(dur * SR)
    t = t_axis(n)
    src = fft_filter(noise(n, seed), 700, 5200)
    form = (0.6 + 0.4 * np.sin(2 * math.pi * 4.1 * t) *
            np.sin(2 * math.pi * 0.8 * t + 1.2))
    syl = np.maximum(0.0, np.sin(2 * math.pi * 3.4 * t)) ** 0.6
    return src * form * syl * decay_env(n, dur * 0.8) * amp


def heartbeat_pair(amp=0.9):
    a = thump(52, 0.35, amp)
    b = thump(46, 0.30, amp * 0.7)
    out = np.zeros(int(0.55 * SR), dtype=np.float32)
    out[:len(a)] += a
    off = int(0.20 * SR)
    out[off:off + len(b)] += b[:len(out) - off]
    return out


def riser(dur=6.0, amp=0.5, seed=61):
    n = int(dur * SR)
    t = t_axis(n)
    src = fft_filter(noise(n, seed), 200, 9000)
    sweep = np.sin(2 * math.pi * (40 + 300 * (t / dur) ** 2) * t) * 0.25
    e = (t / dur) ** 2.4
    return (src * 0.6 + sweep) * e * amp


def tick(amp=0.5):
    n = int(0.06 * SR)
    t = t_axis(n)
    click = fft_filter(noise(n, 71), 1800, 8000) * np.exp(-t / 0.004)
    ping = np.sin(2 * math.pi * 2100 * t) * np.exp(-t / 0.012)
    return (click * 0.7 + ping * 0.5) * amp


# ---------------------------------------------------------------------------
# SFX library
# ---------------------------------------------------------------------------
def sfx(name: str) -> np.ndarray:
    if name in ("knock_three",):
        out = np.zeros(int(1.25 * SR), dtype=np.float32)
        for i in range(3):
            k = wood_knock(168 + i * 6, 0.3, 0.9)
            s = int(i * 0.34 * SR)
            out[s:s + len(k)] += k
        return reverb(out, 0.4, 0.22)
    if name == "door_open":
        return reverb(creak(1.5, 180, 520, 0.7), 0.5, 0.3)
    if name == "door_slam":
        n = int(1.4 * SR)
        out = np.zeros(n, dtype=np.float32)
        th = thump(48, 0.9, 1.4)
        out[:len(th)] += th
        cn = int(0.25 * SR)
        out[:cn] += fft_filter(noise(cn, 81), 200, 5000) * decay_env(cn, 0.04) * 1.2
        return reverb(out, 0.6, 0.35)
    if name == "thunder_far":
        return thunder(False)
    if name == "thunder_near":
        return thunder(True)
    if name in ("rain_start", "rain_soft", "rain_loud"):
        return np.array([], dtype=np.float32)  # handled as a bed
    if name in ("footsteps_slow", "footstep_wood", "run_wood"):
        step = wood_knock(96, 0.22, 1.0)
        n = int(1.2 * SR)
        out = np.zeros(n, dtype=np.float32)
        gaps = {"footsteps_slow": 0.62, "footstep_wood": 0.5,
                "run_wood": 0.27}[name]
        t = 0.0
        while t * SR + len(step) < n:
            s = int(t * SR)
            out[s:s + len(step)] += step * (0.85 if name != "run_wood" else 1.0)
            t += gaps
        return reverb(out, 0.25, 0.16)
    if name == "footstep_above":
        step = fft_filter(wood_knock(80, 0.3, 0.8), 60, 420)
        return reverb(step, 0.4, 0.2)
    if name == "heartbeat":
        return heartbeat_pair(0.9)
    if name == "clock_tick":
        return tick(0.55)
    if name == "clock_stop":
        n = int(0.9 * SR)
        out = np.zeros(n, dtype=np.float32)
        out[:len(tick())] += tick(0.6)
        whir = np.sin(2 * math.pi * np.linspace(180, 60, int(0.7 * SR)) *
                      t_axis(int(0.7 * SR))) * decay_env(int(0.7 * SR), 0.25)
        out[int(0.05 * SR):int(0.05 * SR) + len(whir)] += whir * 0.12
        return out
    if name == "house_creak":
        return reverb(creak(2.2, 90, 260, 0.45), 0.6, 0.3)
    if name == "house_breath":
        n = int(3.2 * SR)
        t = t_axis(n)
        src = fft_filter(noise(n, 91), 40, 300)
        e = (0.5 - 0.5 * np.cos(2 * math.pi * t / 3.2)) ** 2
        return src * e * 0.5
    if name == "wind_high":
        n = int(4.0 * SR)
        t = t_axis(n)
        src = fft_filter(noise(n, 101), 300, 1800)
        return src * (0.35 + 0.3 * np.sin(2 * math.pi * 0.17 * t)) * 0.35
    if name == "sting_low":
        n = int(2.2 * SR)
        t = t_axis(n)
        cluster = (pad([73.4, 77.8, 110.0], 2.2, 0.5, bright=0.6) +
                   thump(41, 0.9, 0.5)[:n] if False else
                   pad([73.4, 77.8, 110.0], 2.2, 0.5, bright=0.6))
        return (cluster * decay_env(n, 0.7))[:n]
    if name == "sting_high":
        n = int(1.6 * SR)
        t = t_axis(n)
        sig = np.zeros(n, dtype=np.float32)
        for f in (1860, 2210, 2790, 3300):
            sig += np.sin(2 * math.pi * f * t + f * 0.01) * 0.25
        trem = 0.7 + 0.3 * np.sin(2 * math.pi * 17 * t)
        return sig * trem * decay_env(n, 0.45) * 0.5
    if name == "whisper_soft":
        return whisper(1.8, 0.55)
    if name == "bulb_buzz":
        n = int(1.0 * SR)
        t = t_axis(n)
        sig = (np.sin(2 * math.pi * 100 * t) * 0.4 +
               np.sin(2 * math.pi * 200 * t) * 0.2 +
               np.sin(2 * math.pi * 300 * t) * 0.08)
        return sig * (0.6 + 0.4 * np.sin(2 * math.pi * 9 * t)) * 0.18
    if name == "bulb_pop":
        n = int(0.8 * SR)
        t = t_axis(n)
        out = fft_filter(noise(n, 111), 300, 6000) * decay_env(n, 0.02) * 1.1
        glass = np.zeros(n, dtype=np.float32)
        rng = np.random.default_rng(112)
        for _ in range(12):
            s = int(rng.uniform(0.01, 0.5) * SR)
            f = rng.uniform(2400, 6200)
            ln = int(0.08 * SR)
            seg = np.sin(2 * math.pi * f * t_axis(ln)) * decay_env(ln, 0.02)
            glass[s:s + ln] += seg[:n - s] * 0.1
        return out + glass
    if name in ("hatch_creak", "box_open", "paper_touch", "keys", "cutlery",
                "wall_thump", "water_rise", "drain_gurgle", "drip", "tape_click",
                "tape_hiss", "tape_voice", "voice_far", "phone_ring",
                "phone_click", "glass_tap", "breath_shaky", "flies_buzz",
                "dawn_chime", "kitchen_hum"):
        return _sfx_misc(name)
    return thump(70, 0.4, 0.5)


def _sfx_misc(name):
    n = int(2.0 * SR)
    t = t_axis(n)
    if name == "hatch_creak":
        return reverb(creak(1.8, 120, 420, 0.55), 0.4, 0.25)
    if name == "box_open":
        return reverb(creak(0.9, 260, 520, 0.35), 0.2, 0.15)
    if name == "paper_touch":
        n2 = int(0.7 * SR)
        return fft_filter(noise(n2, 121), 1600, 9000) * decay_env(n2, 0.16) * 0.35
    if name == "keys":
        out = np.zeros(int(0.8 * SR), dtype=np.float32)
        rng = np.random.default_rng(122)
        for _ in range(14):
            s = int(rng.uniform(0, 0.6) * SR)
            ln = int(0.05 * SR)
            f = rng.uniform(2200, 5200)
            out[s:s + ln] += (np.sin(2 * math.pi * f * t_axis(ln)) *
                              decay_env(ln, 0.012) * 0.08)
        return out
    if name == "cutlery":
        out = np.zeros(int(1.2 * SR), dtype=np.float32)
        for k, f in enumerate((2700, 3400, 4100)):
            s = int(k * 0.18 * SR)
            ln = int(0.3 * SR)
            out[s:s + ln] += (np.sin(2 * math.pi * f * t_axis(ln)) *
                              decay_env(ln, 0.09) * 0.06)
        return out
    if name == "wall_thump":
        out = thump(46, 1.2, 1.0)
        return reverb(out, 0.5, 0.3)
    if name == "water_rise":
        n2 = int(3.0 * SR)
        src = fft_filter(noise(n2, 131), 120, 1200)
        e = np.linspace(0, 1, n2) ** 1.6
        return src * e * 0.4
    if name == "drain_gurgle":
        n2 = int(2.4 * SR)
        src = fft_filter(noise(n2, 141), 60, 500)
        mod = 0.4 + 0.6 * np.abs(np.sin(2 * math.pi * 2.3 * t_axis(n2)))
        return src * mod * decay_env(n2, 1.0) * 0.5
    if name == "drip":
        n2 = int(0.35 * SR)
        f = 900 + 500 * np.exp(-t_axis(n2) / 0.02)
        return np.sin(2 * math.pi * np.cumsum(f) / SR) * decay_env(n2, 0.04) * 0.3
    if name == "tape_click":
        return tick(0.8)
    if name == "tape_hiss":
        n2 = int(6.0 * SR)
        return fft_filter(noise(n2, 151), 1500, 8000) * 0.07
    if name == "tape_voice":
        n2 = int(3.2 * SR)
        src = fft_filter(noise(n2, 152), 300, 3000)
        mod = (0.5 + 0.5 * np.sin(2 * math.pi * 3.1 * t_axis(n2))) ** 2
        wobble = 0.7 + 0.3 * np.sin(2 * math.pi * 0.7 * t_axis(n2))
        return src * mod * wobble * 0.28
    if name == "voice_far":
        n2 = int(2.0 * SR)
        return reverb(whisper(1.2, 0.5, 161), 0.7, 0.4)
    if name == "phone_ring":
        n2 = int(2.4 * SR)
        out = np.zeros(n2, dtype=np.float32)
        for k in range(2):
            s = int(k * 1.2 * SR)
            ln = int(0.7 * SR)
            ring = (np.sin(2 * math.pi * 440 * t_axis(ln)) +
                    np.sin(2 * math.pi * 480 * t_axis(ln))) * 0.12
            ring *= 0.6 + 0.4 * np.sin(2 * math.pi * 20 * t_axis(ln))
            out[s:s + ln] += ring
        return out
    if name == "phone_click":
        return tick(1.0)
    if name == "glass_tap":
        n2 = int(0.5 * SR)
        return (np.sin(2 * math.pi * 1800 * t_axis(n2)) *
                decay_env(n2, 0.05) * 0.25)
    if name == "breath_shaky":
        n2 = int(2.2 * SR)
        src = fft_filter(noise(n2, 171), 300, 2400)
        e = np.abs(np.sin(2 * math.pi * 1.6 * t_axis(n2))) ** 2
        return src * e * 0.28
    if name == "flies_buzz":
        n2 = int(2.0 * SR)
        f = 210 + 40 * np.sin(2 * math.pi * 3 * t_axis(n2))
        return np.sin(2 * math.pi * np.cumsum(f) / SR) * 0.06
    if name == "dawn_chime":
        out = np.zeros(int(3.0 * SR), dtype=np.float32)
        for i, f in enumerate((523.25, 659.25, 783.99, 1046.5)):
            b = bell(f, 2.0, 1.0, i)
            s = int(i * 0.16 * SR)
            out[s:s + len(b)] += b[:len(out) - s]
        return out * 0.5
    if name == "kitchen_hum":
        n2 = int(8.0 * SR)
        sig = (np.sin(2 * math.pi * 100 * t_axis(n2)) * 0.03 +
               np.sin(2 * math.pi * 200 * t_axis(n2)) * 0.012)
        return sig
    return np.zeros(10, dtype=np.float32)


# ---------------------------------------------------------------------------
# score
# ---------------------------------------------------------------------------
NOTE = {"C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4, "F": 5, "F#": 6, "G": 7,
        "G#": 8, "A": 9, "A#": 10, "B": 11}


def freq(name: str) -> float:
    # e.g. "D2"
    pitch, octave = name[:-1], int(name[-1])
    midi = 12 * (octave + 1) + NOTE[pitch]
    return 440.0 * 2 ** ((midi - 69) / 12)


MOTIFS = {
    "music_box": [0, 3, 7, 10, 7, 3],
    "footsteps": [0, 0, 3, 0, 5, 3],
    "glass": [7, 10, 12, 10, 7, 3],
    "drone": [0, 7, 0, 3],
    "pulse": [0, 0, 7, 0, 10, 7],
    "choir": [0, 3, 7, 12, 7, 3],
    "requiem": [0, 3, 7, 3, 0, -2],
}


def build_score(ep_num: int, dur: float) -> np.ndarray:
    ep = config.EPISODE_BY_NUM[ep_num]
    mus = ep["music"]
    root = freq(mus["root"])
    tempo = mus["tempo"]
    motif = MOTIFS.get(mus["motif"], MOTIFS["drone"])
    n = int(dur * SR)
    music = np.zeros((2, n), dtype=np.float32)
    third = 3 if "minor" not in mus else 3
    minor = [1.0, 2 ** (3 / 12), 2 ** (7 / 12), 2 ** (10 / 12)]

    # --- sub drone ---
    drone = pad([root * 0.5, root, root * 1.5], dur, amp=0.16,
                bright=0.18) * 0.5
    add(music, 0, drone, 1.0)

    # --- slow chord bed ---
    chord_sec = 8.0
    k = 0
    t = 0.0
    while t < dur:
        seg = min(chord_sec + 2.0, dur - t)
        if seg <= 0.1:
            break
        chord = [root * minor[(k + i) % 3] for i in range(3)]
        block = pad(chord, seg, amp=0.09, bright=0.3)
        block *= env_adsr(len(block), 1.6, 0.5, 0.6, 2.0, 0.8)
        add(music, t, block, 0.9, pan=math.sin(k * 1.7) * 0.35)
        t += chord_sec
        k += 1

    # --- motif (music box / bells), sparse then urgent ---
    beat = 60.0 / tempo
    t = 2.0
    i = 0
    while t < dur - 1.0:
        step = motif[i % len(motif)]
        f = root * 4 * 2 ** (step / 12)
        dens = 1.0 if t < dur * 0.55 else 1.8
        amp = 0.32 if t < dur * 0.55 else 0.42
        b = bell(f, 1.8, amp, i)
        add(music, t, b, 0.7, pan=math.sin(i * 0.9) * 0.45)
        if mus["motif"] in ("drone", "pulse") and i % 2 == 0:
            add(music, t, thump(root * 0.5, 0.4, 0.25), 0.5)
        t += beat * (2.0 if i % 3 else 1.5) / dens
        i += 1

    # --- heartbeat from the second act ---
    t = dur * 0.30
    rate = 62
    while t < dur - 0.6:
        add(music, t, heartbeat_pair(0.28 if t < dur * 0.7 else 0.42), 0.8)
        t += 60.0 / rate
        rate = min(92, rate + 0.5)

    # --- final riser + impact ---
    add(music, dur - 8.4, riser(8.2, 0.45), 0.75)
    add(music, dur - 3.4, thump(38, 1.6, 1.0), 0.8)
    add(music, dur - 1.2, riser(1.2, 0.3), 0.6)

    peak = float(np.max(np.abs(music))) or 1.0
    return music / peak


# ---------------------------------------------------------------------------
# cue placement + mix
# ---------------------------------------------------------------------------
def read_mono(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        raw = w.readframes(w.getnframes())
    return np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0


def write_stereo(path: Path, buf: np.ndarray):
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(buf.T, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def build_episode(ep_num: int, with_stems=False):
    ep = config.EPISODE_BY_NUM[ep_num]
    dur = config.EPISODE_SECONDS
    n = int(dur * SR)
    narr = read_mono(NARR / f"ep{ep_num:02d}_narration.wav")
    if len(narr) < n:
        narr = np.pad(narr, (0, n - len(narr)))
    narr = narr[:n]

    sfx_buf = np.zeros((2, n), dtype=np.float32)
    amb = np.zeros((2, n), dtype=np.float32)
    rain_level = 0.0
    has_rain = False
    for shot in ep["shots"]:
        for name, rel in shot.get("sfx", []):
            if name in ("rain_start", "rain_soft", "rain_loud"):
                has_rain = True
                rain_level = max(rain_level, 0.22 if name == "rain_loud" else
                                 (0.16 if name == "rain_start" else 0.10))
                continue
            s = sfx(name)
            if len(s) == 0:
                continue
            t = shot["start_s"] + float(rel)
            pan = float(np.random.default_rng(int(t * 100) + ep_num).uniform(-0.4, 0.4))
            add(sfx_buf, t, s, 0.55 if "sting" in name or "thunder" in name else 0.5,
                pan)
    if has_rain:
        bed = rain_bed(dur, rain_level)
        stereo = np.stack([bed, np.roll(bed, 211)], axis=0)
        amb += stereo
    # room tone so silence never feels dead
    tone = fft_filter(noise(n, 201), 45, 380) * 0.012
    amb += np.stack([tone, np.roll(tone, 97)], axis=0)

    music = build_score(ep_num, dur)
    # duck music under speech
    env = np.abs(narr)
    win = int(0.12 * SR)
    ker = np.ones(win, dtype=np.float32) / win
    duck = np.convolve(env, ker, mode="same")
    duck = np.clip(duck / 0.08, 0, 1) * 0.55
    music *= (1.0 - duck)[None, :]

    mix = (np.stack([narr, narr], axis=0) * 0.95 +
           music * 0.30 + sfx_buf * 0.75 + amb * 0.8)

    # gentle tape-ish saturation + master limiter
    mix = np.tanh(mix * 1.25) * 0.82
    peak = float(np.max(np.abs(mix))) or 1.0
    mix = mix / peak * 0.92
    fade = int(0.15 * SR)
    mix[:, :fade] *= np.linspace(0, 1, fade, dtype=np.float32)
    mix[:, -fade:] *= np.linspace(1, 0, fade, dtype=np.float32)

    write_stereo(AUDIO / f"ep{ep_num:02d}_mix.wav", mix)
    report = {"episode": ep_num, "duration_s": dur, "rain": has_rain,
              "sfx_cues": sum(len(s.get("sfx", [])) for s in ep["shots"]),
              "narr_rms": round(float(np.sqrt(np.mean(narr ** 2))), 4),
              "music_rms": round(float(np.sqrt(np.mean(music ** 2))), 4),
              "mix_peak": round(float(np.max(np.abs(mix))), 4),
              "motif": ep["music"]["motif"], "tempo": ep["music"]["tempo"]}
    if with_stems:
        write_stereo(AUDIO / f"ep{ep_num:02d}_music.wav", music)
        write_stereo(AUDIO / f"ep{ep_num:02d}_sfx.wav", sfx_buf + amb)
        write_stereo(AUDIO / f"ep{ep_num:02d}_vo.wav", np.stack([narr, narr]))
    config.save_json(AUDIO / f"report_ep{ep_num:02d}.json", report)
    print(f"[audio] ep{ep_num}: {report}", flush=True)
    return report


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--episodes", default="all")
    ap.add_argument("--stems", action="store_true")
    args = ap.parse_args(argv)
    eps = list(range(1, 9)) if args.episodes == "all" else [
        int(x) for x in args.episodes.split(",") if x.strip()]
    AUDIO.mkdir(parents=True, exist_ok=True)
    for ep in eps:
        build_episode(ep, args.stems)


if __name__ == "__main__":
    main()
