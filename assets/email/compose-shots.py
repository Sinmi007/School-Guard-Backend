"""Frames the raw screenshots as email product shots (1200×680 JPEG, shown at 600px).
Usage (from the backend repo root):  python assets/email/compose-shots.py [out_dir]
Default out_dir: ../School-Guard/public/email/shots (served by the frontend)."""
import os
import sys

from PIL import Image
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, '..', 'School-Guard', 'public', 'email', 'shots')
SHOTS = ['parent', 'driver', 'school', 'tower']

os.makedirs(OUT, exist_ok=True)
with sync_playwright() as p:
    b = p.chromium.launch(channel='chrome')
    pg = b.new_page(viewport={'width': 600, 'height': 340}, device_scale_factor=2)
    for s in SHOTS:
        pg.goto('file:///' + os.path.join(HERE, 'compose.html').replace('\\', '/') + f'?shot={s}')
        pg.wait_for_load_state('networkidle')
        pg.wait_for_timeout(300)
        tmp = os.path.join(OUT, f'{s}.tmp.png')
        pg.locator('#canvas').screenshot(path=tmp)
        # JPEG keeps emails light on mobile data (no transparency needed).
        dest = os.path.join(OUT, f'{s}.jpg')
        Image.open(tmp).convert('RGB').save(dest, quality=86, optimize=True, progressive=True)
        os.remove(tmp)
        print('wrote', os.path.basename(dest), os.path.getsize(dest) // 1024, 'KB')
    b.close()
