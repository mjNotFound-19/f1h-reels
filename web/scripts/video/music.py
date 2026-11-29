"""The f1.h reel score: original drum and bass (174 BPM, D minor), written to the reel's edit, the way a promo editor
scores a cut. The edit runs at 116 BPM, so two beats of picture are exactly three beats of music and every cut falls
on the drum grid. The bar starts again at lights out and on each cut. Instruments are in synth.py; nothing is sampled.

  intro      (start -> lights out)   pads opening up, a filtered break fading in, a snare roll, a breath of silence
  the drop   (lights out)            crash + sub impact; the two-step break, sub and growling bass land together
  each cut   (the reel's "cut" cues) a snare fill into a crash, and the next section is bigger: a ride and ghost
                                     notes, then a bass that moves faster and an arpeggio, then all of it brighter
  the end    ("end" cue)             the band stops on a final D minor stab and impact, ringing out in the room

    build(cues, duration) -> stereo float array [n, 2] at 44.1 kHz, peak -1 dBFS
"""
import numpy as np

from synth import (SR, crash, dnb_kick, filt, hat, hz, impact, pluck, reese, reverb, ride, riser, snare, sub, supersaw)

BEAT = 60 / 174
CHORDS = {                                     # wide minor voicings, and the bass note for each
    'Dm9': (('D3', 'F3', 'A3', 'E4'), 'D1'),
    'Bbmaj7': (('D3', 'F3', 'A3', 'Bb3'), 'Bb0'),
    'Gm9': (('D3', 'F3', 'A3', 'Bb3'), 'G1'),
    'C': (('C3', 'E3', 'G3', 'D4'), 'C1'),
}
PROGRESSION = ['Dm9', 'Bbmaj7', 'C', 'Gm9']    # one bar each, from the start of every section

# positions in beats within a 4-beat bar
KICKS = (0.0, 2.5)                             # the two-step: kick, snare, (gap) kick, snare
SNARES = (1.0, 3.0)
GHOSTS = ((1.75, 0.16), (2.25, 0.2), (3.75, 0.14))
BASS = (((0.0, 0.9, 1.0), (1.5, 0.45, 1.0), (2.0, 0.45, 1.5), (3.5, 0.45, 1.0)),          # (beat, length, pitch)
        ((0.0, 0.7, 1.0), (0.75, 0.45, 1.0), (1.5, 0.45, 2.0), (2.0, 0.45, 1.0), (2.75, 0.7, 1.5), (3.5, 0.45, 2.0)))


def _add(buf, x, t, gain=1.0):
    """Mix a mono or stereo sound into the stereo buffer at time t (seconds)."""
    i = int(round(t * SR))
    if i >= len(buf) or i + len(x) <= 0: return
    x = x if x.ndim == 2 else np.stack([x, x], axis=1)
    if i < 0: x, i = x[-i:], 0
    r = min(len(x), int(0.0008 * SR)); x = x.copy(); x[:r] *= np.linspace(0, 1, r)[:, None]   # no clicks on onsets
    j = min(len(buf), i + len(x)); buf[i:j] += x[: j - i] * gain


def _pan(x, p):
    """p from -1 (left) to 1 (right), constant power."""
    a = (p + 1) * np.pi / 4
    return np.stack([x * np.cos(a), x * np.sin(a)], axis=1)


def _comp(x, thr=0.25, ratio=3.0, attack=0.004, release=0.12):
    """Glue compressor on a stereo bus: linked peak detector, smooth gain."""
    from scipy.signal import lfilter
    level = np.max(np.abs(x), axis=1)
    a = np.exp(-1 / (release * SR))
    envl = lfilter([1 - a], [1, -a], level)              # release-shaped envelope
    envl = np.maximum(envl, filt(level, 'low', 1 / (2 * np.pi * attack)))
    g = np.where(envl > thr, (thr / np.maximum(envl, 1e-9)) ** (1 - 1 / ratio), 1.0)
    return x * g[:, None]


def _ducker(n, kicks, depth=0.6, recover=0.13):
    """Sidechain: the bass and chords dip on every kick and swell back (the pumping feel)."""
    g = np.ones(n); t = np.arange(n) / SR
    for k in kicks:
        i = int(k * SR); j = min(n, i + int(4 * recover * SR))
        g[i:j] = np.minimum(g[i:j], 1 - depth * np.exp(-(t[i:j] - k) / recover))
    return g


def build(cues, duration):
    n = int(duration * SR) + SR
    out_t = next((q['t'] for q in cues if q['type'] == 'lightsout'), 9 * BEAT)
    end_t = next((q['t'] for q in cues if q['type'] == 'end'), duration - 3)
    cuts = sorted(q['t'] for q in cues if q['type'] == 'cut' and out_t < q['t'] < end_t)
    marks = [out_t] + cuts + [end_t]                       # section boundaries: the bar restarts at each one

    drums, tops, bass, growl, synths, fx = (np.zeros((n, 2)) for _ in range(6))
    kicks = []

    def hit_kick(t, g=0.9):
        _add(drums, dnb_kick(g), t); kicks.append(t)

    # ---- intro: tension under the start lights --------------------------------------------------------------
    k = int(out_t * SR); t = np.arange(k) / SR
    pad = sum(supersaw(hz(x), out_t, voices=7, bright=1.0) for x in CHORDS['Dm9'][0]) / 4
    dark, open_ = filt(pad, 'low', 350), filt(pad, 'low', 4000)
    m = min(k, len(pad)); o = ((t[:m] / out_t) ** 2)[:, None]
    _add(synths, (dark[:m] * (1 - o) + open_[:m] * o) * (0.3 + 0.7 * t[:m] / out_t)[:, None], 0, 1.5)
    drone = np.sin(2 * np.pi * hz('D1') * t) + 0.5 * np.sin(2 * np.pi * hz('D2') * t)
    _add(bass, (drone * (t / out_t) ** 1.5 * 0.35)[: max(0, k - int(0.07 * SR))], 0)    # a breath of silence at the end
    tease = np.zeros((n, 2))                               # the break through a closed filter, counted back from the drop
    for q in range(5, int(out_t / (BEAT / 2) + 1e-6) + 1):
        tb, pos = max(0.0, out_t - q * BEAT / 2), (-q / 2) % 4
        g = 0.25 + 0.75 * tb / out_t
        if pos in KICKS: _add(tease, dnb_kick(0.6 * g), tb)
        if pos in SNARES: _add(tease, snare(0.6 * g), tb)
        _add(tease, hat(level=0.2 * g), tb)
    drums += filt(tease, 'low', 900)
    for q in range(8, 1, -1):                              # the roll: 16ths over the last two beats, louder as it goes
        _add(drums, snare(0.2 + 0.055 * (8 - q), tight=True), out_t - q * BEAT / 4)
    rise = min(6 * BEAT, out_t)
    _add(fx, riser(rise, 0.6), out_t - rise)

    # ---- sections: each one starts a new phrase and adds a layer -----------------------------------------------
    for si in range(len(marks) - 1):
        a, b = marks[si], marks[si + 1]
        total = int(round((b - a) / BEAT))                 # whole beats in this section (9 or 12 in the result reel)
        _add(drums, crash(0.55 if si == 0 else 0.45), a)
        _add(bass, impact(0.45 if si == 0 else 0.22), a)
        bright = (0.4, 0.55, 0.75, 0.95)[min(si, 3)]
        fill = 1 if total > 2 else 0                       # the last beat before the next mark is a snare fill
        groove = total - fill

        def inside(x):
            return x < groove - 1e-6 and a + x * BEAT < b - 1e-6

        for bar in range(int(np.ceil(total / 4))):
            t0 = 4 * bar
            for p in KICKS:
                if inside(t0 + p): hit_kick(a + (t0 + p) * BEAT)
            if si >= 2 and bar % 2 == 1 and inside(t0 + 1.5): hit_kick(a + (t0 + 1.5) * BEAT, 0.6)
            for p in SNARES:
                if inside(t0 + p): _add(drums, _pan(snare(0.95), 0.03), a + (t0 + p) * BEAT)
            if si >= 1 or bar % 2 == 1:
                for p, g in GHOSTS:
                    if inside(t0 + p): _add(drums, _pan(snare(g, tight=True), -0.15), a + (t0 + p) * BEAT)
            for e in range(16):                            # 16th hats with a little swing
                x = t0 + e / 4 + (0.03 if e % 2 else 0)
                if not inside(x): continue
                if e % 4 == 2: _add(tops, _pan(hat(open_=si >= 2 and e == 14, level=0.3), 0.25), a + x * BEAT)
                elif e % 2 == 0: _add(tops, _pan(hat(level=0.2), -0.2), a + x * BEAT)
                elif si >= 1: _add(tops, _pan(hat(level=0.09), -0.4), a + x * BEAT)
            if si >= 1:
                for e in range(4):
                    if inside(t0 + e): _add(tops, _pan(ride(0.13 + 0.03 * min(si, 3)), 0.35), a + (t0 + e) * BEAT)

            # harmony for this bar
            notes, root = CHORDS[PROGRESSION[bar % len(PROGRESSION)]]
            f0 = hz(root)
            if f0 < 32: f0 *= 2                            # nothing so low that it only eats headroom
            ta, tz = a + t0 * BEAT, min(b, a + (t0 + 4) * BEAT)
            if tz - ta > 0.1:
                chord = sum(supersaw(hz(x), tz - ta, voices=7, detune=0.012, bright=bright) for x in notes) / len(notes)
                mm = len(chord)
                fade = np.minimum(1, np.arange(mm) / (0.02 * SR)) * np.minimum(1, (mm - np.arange(mm)) / (0.04 * SR))
                _add(synths, chord * fade[:, None], ta, 1.25 + 0.2 * si)
            for p, ln, mult in BASS[1 if si >= 2 or bar % 2 else 0]:
                x = t0 + p
                if not inside(x): continue
                ln = min(ln, groove - x) * BEAT
                if ln < 0.06: continue
                f = f0 * mult
                _add(bass, sub(f if f < 75 else f / 2, ln, 0.6), a + x * BEAT)
                _add(growl, reese(f * 2, ln, bright, wobble=(0, 0, 174 / 60, 174 / 30)[min(si, 3)]), a + x * BEAT, 0.5 + 0.06 * si)
            if si >= 2:                                    # a fast arpeggio over the top
                tones = [hz(x) * (4 if si >= 3 else 2) for x in notes]
                for e, deg in enumerate((0, 2, 3, 1, 3, 2, 0, 3)):
                    x = t0 + e / 2
                    if inside(x): _add(synths, _pan(pluck(tones[deg], 0.2, 0.42), -0.5 if e % 2 else 0.5), a + x * BEAT)

        if fill:                                           # into the cut (or the end): a rising 16th snare fill and a riser
            for e in range(4):
                _add(drums, _pan(snare(0.4 + 0.13 * e, tight=e < 3), (-0.3, 0.3, -0.15, 0)[e]), b - (4 - e) * BEAT / 4)
            hit_kick(b - BEAT, 0.6)
            _add(fx, riser(2 * BEAT, 0.5), b - 2 * BEAT)

    # ---- the end: a final stab, ringing out -----------------------------------------------------------------------
    notes = CHORDS['Dm9'][0]
    stab = sum(supersaw(hz(x), 3.2, voices=7, detune=0.014, bright=0.8) for x in notes + ('A4', 'D5')) / 6
    stab *= np.exp(-np.arange(len(stab)) / (0.9 * SR))[:, None]
    _add(synths, stab, end_t, 2.2)
    tail = reese(hz('D2'), 1.4, 0.7)
    _add(growl, tail * np.exp(-np.arange(len(tail)) / (0.4 * SR))[:, None], end_t, 0.6)
    _add(bass, sub(hz('D1'), 2.6, 0.55) * np.exp(-np.arange(int(2.6 * SR)) / (0.8 * SR)), end_t)
    _add(bass, impact(0.5), end_t)
    _add(drums, crash(0.6), end_t)
    hit_kick(end_t)

    # ---- mix ------------------------------------------------------------------------------------------------------
    pump = _ducker(n, kicks, depth=0.55, recover=0.07)[:, None]        # quick, so the bass is back before the next hit
    low = filt(bass, 'high', 28).mean(axis=1, keepdims=True) * pump    # the sub is mono
    growl = filt(growl, 'high', 90) * pump
    synths = reverb(filt(synths, 'high', 220), 1.8, 0.28) * (0.5 + 0.5 * pump)
    drums = reverb(_comp(filt(drums, 'high', 35), thr=0.5, ratio=3.0), 0.5, 0.07)
    tops = reverb(tops, 0.6, 0.08)
    fx = reverb(filt(fx, 'high', 200), 1.8, 0.3)
    mixdown = 1.2 * drums + 0.85 * tops + 0.5 * low + 0.8 * growl + 1.0 * synths + 0.5 * fx
    mixdown = _comp(mixdown, thr=0.4, ratio=2.5)
    mixdown = mixdown / (np.sqrt(np.mean(mixdown[: int(end_t * SR)] ** 2)) + 1e-9) * 0.2   # about -14 dBFS RMS
    mixdown = 0.9 * np.tanh(mixdown / 0.9)                                                  # soft ceiling at -1 dBFS
    return mixdown[:n]


if __name__ == '__main__':                     # python music.py cues.json out.wav  (the score alone, for listening)
    import json, sys, wave
    c = json.load(open(sys.argv[1]))
    x = build(c['cues'], c['duration'])[: int(c['duration'] * SR)]
    with wave.open(sys.argv[2], 'wb') as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
    print(f'score: {c["duration"]:.2f} s, peak {np.max(np.abs(x)):.2f}, rms {np.sqrt(np.mean(x ** 2)):.3f}')
