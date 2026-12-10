"""Render "pass the <name>" gifs on the original track.

Track, timing, caption geometry and avatar timing are lifted from the
render.py / render_advaith.py / trajectory.py that built
pass-the-rigney-down.gif and pass-the-advaith.gif. Do not re-derive them.
"""
import bisect
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageSequence

HERE = Path(__file__).parent / 'assets'
BIG = Image.Resampling.LANCZOS
SIDE = 498
BADGE = 178
MAX_IN_FRAMES = 240
FONT = ImageFont.truetype(str(HERE / 'LiberationSans-Regular.ttf'), 224)

# --- trajectory.py, verbatim logic ---
_tr = json.load(open(HERE / 'track.json'))
_t = np.array([0] + list(np.cumsum([d for _, d, _ in _tr])))
PERIOD = int(_t[-1])  # 4030 ms
N = 121
_pos = np.array([p[0] if i < 89 else p[-1] for i, d, p in _tr])
for i in range(107, 112):  # bridge the original subpixel drift over its slowest section
    a = (i - 106) / 6
    _pos[i, 0] = -40 - 1.3 * np.sin(a * np.pi)
    _pos[i, 1] = 493.5 + a * (494.5 - 493.5)
_periodpos = np.array([0., 498.])
_ts = np.concatenate((_t[:-1] - PERIOD, _t[:-1], _t[:-1] + PERIOD))
_coords = np.concatenate((_pos - _periodpos, _pos, _pos + _periodpos))


def _point(z):
    k = int(np.floor(z / PERIOD))
    q = z - k * PERIOD
    return k * _periodpos + np.array([np.interp(q, _ts, _coords[:, ax]) for ax in range(2)])


def _smooth(z):
    return (_point(z - 18) + 2 * _point(z) + _point(z + 18)) / 4


_phase = _t[32]
TIC = np.round(np.arange(N + 1) * PERIOD / N / 10).astype(int) * 10
PTS = np.array([_smooth(_phase + dt) for dt in TIC[:-1]])
DURATIONS = [int(TIC[i + 1] - TIC[i]) for i in range(N)]
assert sum(DURATIONS) == PERIOD == 4030

# --- caption, from render.py: "Pass the " prefix + typeset name, scaled to Spoingus ink ---
_BG = Image.open(HERE / 'cleanexceptcaption.png').convert('RGB')
_COL = _BG.getpixel((290, 94))
_PREFIX = _BG.crop((257, 96, 361, 131))  # "Pass the " ink, 104px
_NAME_X = 108  # name offset from prefix left (379 - 271)
_LEFT, _RIGHT, _CENTER = 160, 494, 379.5  # ponytail: clear zone stops before the top-left arrow


def _word(s):
    m = Image.new('L', (int(FONT.getlength(s)) + 200, 400))
    ImageDraw.Draw(m).text((30, 275), s, font=FONT, fill=255, anchor='ls')
    return m.crop(m.getbbox())


_ORIG = _word('Spoingus')


def caption_frame(name):
    im = _BG.copy()
    im.paste(_COL, (255, 95, 479, 130))
    w = _word(name)
    nw = round(109 * w.width / _ORIG.width)
    nh = round(26 * w.height / _ORIG.height)
    s = min(1.0, (_RIGHT - _LEFT) / (_NAME_X + nw))  # shrink long names to fit
    pre = _PREFIX.resize((round(_PREFIX.width * s), round(_PREFIX.height * s)), BIG) if s < 1 else _PREFIX
    nw, nh = max(1, round(nw * s)), max(1, round(nh * s))
    total = round(_NAME_X * s) + nw
    x0 = round(min(_CENTER - total / 2, _RIGHT - total))
    x0 = max(_LEFT, x0)
    im.paste(_COL, (min(x0, 255), 95, max(x0 + total + 2, 479), 131))
    ytop = 96 + round((35 - 35 * s) / 2)
    im.paste(pre, (x0, ytop))
    ascent_gap = round(4 * s)  # name ink top sits 4px under prefix crop top (100 vs 96)
    im.paste((254, 254, 255), (x0 + round(_NAME_X * s), ytop + ascent_gap), w.resize((nw, nh), BIG))
    return im


def load_avatar(data):
    """Bytes -> (list of RGBA badge frames, list of ms). Animated gif/webp stay animated."""
    src = Image.open(io.BytesIO(data))
    src.load()
    frames, delays = [], []
    for i, fr in enumerate(ImageSequence.Iterator(src)):
        if i >= MAX_IN_FRAMES:
            break
        f = fr.convert('RGBA')
        f.thumbnail((720, 720), BIG)
        d = fr.info.get('duration') or 100
        frames.append(f)
        delays.append(d if d >= 20 else 100)  # browsers clamp tiny gif delays the same way
    boxes = [f.getbbox() for f in frames if f.getbbox()]
    if boxes:
        b = np.array(boxes)
        box = (*b[:, :2].min(axis=0), *b[:, 2:].max(axis=0))
        frames = [f.crop(tuple(int(v) for v in box)) for f in frames]
    w, h = frames[0].size
    k = BADGE / max(w, h)  # fit inside the original 178px badge
    size = (max(1, round(w * k)), max(1, round(h * k)))
    return [f.resize(size, BIG) for f in frames], delays


def render(name, data):
    av, delays = load_avatar(data)
    im = caption_frame(name)
    ends = np.cumsum(delays)
    cycles = max(1, round(PERIOD / ends[-1]))  # integer avatar loops per gif loop, so both wrap together
    W, H = av[0].size
    sample = im.copy()
    for j, a in enumerate(av[:: max(1, len(av) // 4)][:4]):
        sample.paste(a, (65 + 90 * (j % 2), 250 - 120 * (j // 2)), a)
    pal = sample.quantize(256, method=Image.Quantize.MEDIANCUT)
    out = []
    for i, (x, y) in enumerate(PTS):
        cx, cy = round(x), round(y % SIDE)
        aid = min(len(av) - 1, bisect.bisect_right(ends, (int(TIC[i]) * int(ends[-1]) * cycles / PERIOD) % ends[-1]))
        frame = im.copy()
        for yy in (cy - SIDE, cy, cy + SIDE):
            frame.paste(av[aid], (cx - W // 2, yy - H // 2), av[aid])
        out.append(frame.quantize(palette=pal, dither=Image.Dither.NONE))
    buf = io.BytesIO()
    out[0].save(buf, 'GIF', save_all=True, append_images=out[1:], duration=DURATIONS, loop=0, disposal=1, optimize=False)
    return buf.getvalue()


if __name__ == '__main__':
    import sys
    g = render(sys.argv[1], Path(sys.argv[2]).read_bytes())
    Path(sys.argv[3]).write_bytes(g)
    chk = Image.open(io.BytesIO(g))
    d = [f.info['duration'] for f in ImageSequence.Iterator(chk)]
    assert sum(d) == 4030 and chk.info['loop'] == 0 and chk.size == (498, 498), (sum(d), chk.info)
    print('ok', chk.n_frames, sum(d), len(g))
