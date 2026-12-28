"""Exports each <svg id="..."> in banners.html to a 1200×520 PNG for emails.
Usage (from the backend repo root):  python assets/email/render-banners.py [out_dir]
Default out_dir: ../School-Guard/public/email/banners (served by the frontend)."""
import os
import sys

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, '..', 'School-Guard', 'public', 'email', 'banners')
IDS = ['parent', 'driver', 'approved', 'action', 'manager', 'review', 'child', 'account']

os.makedirs(OUT, exist_ok=True)
with sync_playwright() as p:
    b = p.chromium.launch(channel='chrome')
    pg = b.new_page(viewport={'width': 640, 'height': 3000}, device_scale_factor=2)
    pg.goto('file:///' + os.path.join(HERE, 'banners.html').replace('\\', '/'))
    pg.wait_for_timeout(300)
    for i in IDS:
        pg.locator(f'svg#{i}').screenshot(path=os.path.join(OUT, f'{i}.png'))
        print('wrote', os.path.relpath(os.path.join(OUT, f'{i}.png'), ROOT))
    b.close()
