"""Drive the page in headless Chromium, render through the UI, verify the decoded gif.

python prove.py <base-url> <animated-input> <out-dir>
"""
import io
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageSequence
from playwright.sync_api import sync_playwright

base, src, out = sys.argv[1].rstrip('/'), Path(sys.argv[2]), Path(sys.argv[3])
out.mkdir(parents=True, exist_ok=True)
CHROME = '/root/.cache/ms-playwright/chromium-1194/chrome-linux/chrome'
NAME = 'Spoingus Jr'

LAYOUT_JS = """() => {
  const els=[...document.querySelectorAll('body *')].filter(e=>e.id!=='field'&&!e.closest('#field')&&e.offsetParent!==null&&(e.innerText||'').trim());
  const sizes=els.map(e=>parseFloat(getComputedStyle(e).fontSize));
  const st=document.getElementById('stage').getBoundingClientRect(), f=document.getElementById('f').getBoundingClientRect();
  const biggest=[...document.querySelectorAll('main *')].reduce((m,e)=>{const r=e.getBoundingClientRect();return Math.max(m,r.width*r.height)},0);
  return {minFont:Math.min(...sizes), overflow:document.documentElement.scrollWidth>innerWidth,
    stage:[Math.round(st.width),Math.round(st.height),Math.round(st.top)], formTop:Math.round(f.top),
    stageIsBiggest: st.width*st.height>=biggest-1}
}"""

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME)
    for w, h, tag in [(1440, 900, 'desktop'), (390, 844, 'mobile')]:
        ctx = b.new_context(viewport={'width': w, 'height': h}, accept_downloads=True,
                            device_scale_factor=1, has_touch=(w < 500))
        pg = ctx.new_page()
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.on('console', lambda m: errs.append(m.text) if m.type == 'error' else None)
        r = pg.goto(base + '/', wait_until='networkidle')
        pg.wait_for_timeout(600)
        pg.screenshot(path=str(out / f'{tag}-{w}x{h}.png'))
        print(tag, 'status', r.status, 'layout', pg.evaluate(LAYOUT_JS), 'errors', errs)
        if tag == 'desktop':
            pg.fill('#name', NAME)
            pg.set_input_files('#file', str(src))
            pg.click('#go')
            pg.wait_for_function("document.getElementById('out').src.startsWith('blob:')", timeout=90000)
            pg.wait_for_timeout(800)
            print('status line:', pg.inner_text('#status'))
            pg.screenshot(path=str(out / f'{tag}-{w}x{h}-rendered.png'))
            with pg.expect_download() as d:
                pg.click('#dl')
            d.value.save_as(str(out / 'test-output.gif'))
            print('download name:', d.value.suggested_filename)
        ctx.close()
    b.close()

# --- verify the downloaded gif, decoded ---
g = Image.open(out / 'test-output.gif')
frames = [f.convert('RGB') for f in ImageSequence.Iterator(g)]
g = Image.open(out / 'test-output.gif')
durs = [f.info['duration'] for f in ImageSequence.Iterator(g)]
inp = Image.open(src)
print('input frames', getattr(inp, 'n_frames', 1))
print('output', g.size, 'frames', len(frames), 'total ms', sum(durs), 'loop', g.info.get('loop'))
assert g.info.get('loop') == 0, 'not infinite loop'
assert sum(durs) == 4030, sum(durs)
# Avatar animation: compare the badge at two frames where the track barely moves (slow section).
# Cheaper and robust: count distinct badge crops at a fixed track point across the original track frames.
sys.path.insert(0, str(Path(__file__).parent))
import render  # noqa: E402
badges = set()
for i, (x, y) in enumerate(render.PTS):
    cx, cy = round(x), round(y % 498)
    if 60 < cx < 300 and 120 < cy < 380:
        crop = frames[i].crop((cx - 40, cy - 40, cx + 40, cy + 40)).resize((20, 20))
        badges.add(np.asarray(crop).tobytes())
print('distinct badge looks while on screen', len(badges))
# caption: compare against the frame with an empty caption zone
blank = render._BG.copy()
blank.paste(render._COL, (160, 95, 494, 131))
cap = ImageChops.difference(frames[0].crop((160, 95, 494, 131)), blank.crop((160, 95, 494, 131))).getbbox()
print('caption ink bbox', cap)
frames[0].crop((140, 80, 498, 150)).resize((716, 140)).save(out / 'caption-crop.png')
sheet = Image.new('RGB', (4 * 249, 2 * 249))
for j, i in enumerate([0, 15, 30, 45, 60, 75, 90, 120]):
    sheet.paste(frames[i].resize((249, 249)), ((j % 4) * 249, (j // 4) * 249))
sheet.save(out / 'test-output-sheet.png')
