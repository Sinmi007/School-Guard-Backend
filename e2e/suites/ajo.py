"""Shared helpers for the Àjò end-to-end suites.

Run a suite:   python e2e/suites/<name>.py [--target local|live] [--video]
  local  API http://localhost:4100, web http://localhost:3100 (see e2e/run.sh)
  live   the deployed Render backend + Vercel frontend, paced to respect rate limits

Super Admin credentials come from the backend .env (SUPER_ADMIN_EMAIL / _PASSWORD).
Every account a suite creates uses <name>-<digits>@example.com so
e2e/tools/cleanup.js can remove it from the live database afterwards.
Screenshots and videos go to e2e/out/<suite>/ (git-ignored).
"""
import argparse
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse

sys.stdout.reconfigure(encoding='utf-8')

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TARGETS = {
    'local': ('http://localhost:4100', 'http://localhost:3100', 0.0),
    'live': ('https://school-guard-backend.onrender.com', 'https://school-guard-psi.vercel.app', 0.4),
}

# Lagos landmarks used by the map/trip suites.
SABO = (6.5095, 3.3711)
AKOKA = (6.5170, 3.3890)
YABA = (6.5160, 3.3780)


def _dotenv():
    out = {}
    with open(os.path.join(ROOT, '.env'), encoding='utf-8') as f:
        for line in f:
            m = re.match(r'^([A-Z0-9_]+)=(.*)$', line.strip())
            if m:
                out[m.group(1)] = m.group(2).strip().strip('"')
    return out


def now_iso():
    return datetime.now(timezone.utc).isoformat()


class Suite:
    def __init__(self, name):
        ap = argparse.ArgumentParser()
        ap.add_argument('--target', choices=TARGETS, default='local')
        ap.add_argument('--video', action='store_true', help='record each browser window as .webm')
        a = ap.parse_args()
        self.name = name
        self.target = a.target
        self.api, self.web, self.pace = TARGETS[a.target]
        self.out = os.path.join(ROOT, 'e2e', 'out', name)
        os.makedirs(self.out, exist_ok=True)
        self.video = os.path.join(self.out, 'video') if a.video else None
        if self.video:
            os.makedirs(self.video, exist_ok=True)
        self.stamp = int(time.time())
        self.k = self.stamp % 1000
        self.results = []
        env = _dotenv()
        _, sa = self.call('POST', '/auth/login', {'email': env['SUPER_ADMIN_EMAIL'], 'password': env['SUPER_ADMIN_PASSWORD']})
        assert sa and sa.get('accessToken'), 'Super Admin login failed (check .env and that the backend is up)'
        self.sa = sa['accessToken']

    # ── HTTP ──────────────────────────────────────────────────────────────

    def call(self, method, path, body=None, token=None):
        """(status, json) — never raises on HTTP errors; retries network blips."""
        if self.pace:
            time.sleep(self.pace)
        data = json.dumps(body).encode() if body is not None else None
        headers = {'Content-Type': 'application/json', **({'Authorization': f'Bearer {token}'} if token else {})}
        for attempt in range(3):
            req = urllib.request.Request(self.api + path, method=method, data=data, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=90) as r:
                    raw = r.read()
                    return r.status, json.loads(raw) if raw else None
            except urllib.error.HTTPError as e:
                raw = e.read()
                try:
                    return e.code, json.loads(raw) if raw else None
                except ValueError:
                    return e.code, raw.decode(errors='replace')
            except (urllib.error.URLError, ConnectionError, TimeoutError):
                # Only reads are retried: a retried POST may already have succeeded (→ misleading 409).
                if attempt == 2 or method != 'GET':
                    raise
                time.sleep(3)

    @staticmethod
    def ok(resp, want=(200, 201)):
        status, body = resp
        assert status in want, (status, body)
        return body

    def email(self, tag):
        return f'{tag.lower()}-{self.stamp}@example.com'

    # ── Results ───────────────────────────────────────────────────────────

    def check(self, name, fn):
        try:
            fn()
            self.results.append((name, True, ''))
        except Exception as e:  # noqa: BLE001
            lines = [l for l in str(e).splitlines() if l.strip()]
            self.results.append((name, False, ' | '.join(lines[:3])[:300]))

    def setup(self, name, fn):
        """Like check(), but stops the suite (with the reason) if it fails: later checks depend on it."""
        self.check(name, fn)
        if not self.results[-1][1]:
            self.finish()

    def finish(self):
        for name, ok_, note in self.results:
            print(f"{'PASS' if ok_ else 'FAIL'}  {name}  {note}".rstrip(), flush=True)
        passed = sum(1 for _, ok_, _ in self.results if ok_)
        print(f'== {self.name}: {passed}/{len(self.results)}', flush=True)
        sys.exit(0 if passed == len(self.results) else 1)

    # ── Setup helpers ─────────────────────────────────────────────────────

    def school(self, tag, approve=True, country='Nigeria'):
        """Registers + onboards a school. Returns {'token', 'id', 'email', 'name'}."""
        reg = self.ok(self.call('POST', '/auth/register-school', {
            'firstName': tag.title(), 'lastName': 'Admin', 'email': self.email(tag), 'phone': '+2348000000000',
            'password': 'TestPass123!', 'confirmPassword': 'TestPass123!'}))
        name = f'{tag.title()} Academy {self.stamp}'
        self.ok(self.call('POST', '/schools/onboarding', {'name': name, 'country': country}, reg['accessToken']))
        if approve:
            self.ok(self.call('POST', f"/super-admin/schools/{reg['school']['id']}/approve", {}, self.sa))
        return {'token': reg['accessToken'], 'id': reg['school']['id'], 'email': self.email(tag), 'name': name}

    def driver(self, admin, first, n=1, activate=True, **extra):
        """Adds a driver; with activate=True sets up their account via the invite link.
        Returns (driver, token_or_None)."""
        d = self.ok(self.call('POST', '/drivers', {
            'firstName': first, 'lastName': 'Driver', 'email': self.email(first), 'phone': f'0807000{n:04d}',
            'licenseNumber': f'L{first[:3].upper()}{self.stamp % 100000:05d}{n}', 'licenseExpiry': '2030-01-01', **extra}, admin))
        if not activate:
            return d, None
        link = self.ok(self.call('POST', f"/drivers/{d['id']}/invite-link", {}, admin))
        token = link['path'].rsplit('/', 1)[1]
        self.ok(self.call('POST', '/driver-invitations/accept', {'token': token, 'password': 'DriverPass1!'}))
        login = self.ok(self.call('POST', '/auth/login', {'email': d['email'], 'password': 'DriverPass1!'}))
        return d, login['accessToken']

    def student(self, admin, first, last=None, dob='2015-04-15', grade='PRIMARY_4', **extra):
        return self.ok(self.call('POST', '/students', {
            'firstName': first, 'lastName': last or f'Kid{self.k}', 'dateOfBirth': dob, 'gender': 'FEMALE',
            'classGrade': grade, 'address': '1 Test St', 'guardianName': 'Guardian', 'guardianPhone': '08031234567', **extra}, admin))

    def parent(self, admin, first, students=(), relationship='MOTHER'):
        """Registers a parent via the school's link and requests links to `students` (records). Returns token."""
        url = self.ok(self.call('GET', '/parents/invite-link', None, admin))['url']
        reg = self.ok(self.call('POST', '/parent-registration', {
            'schoolToken': parse_qs(urlparse(url).query)['school'][0], 'firstName': first, 'lastName': 'Parent',
            'email': self.email(first), 'phone': '08031234567', 'password': 'ParentPass1!', 'confirmPassword': 'ParentPass1!'}))
        for s in students:
            self.ok(self.call('POST', '/parent-portal/link-requests', {
                'studentId': s['studentId'], 'dateOfBirth': s.get('dateOfBirth', '2015-04-15')[:10], 'relationship': relationship},
                reg['accessToken']))
        return reg['accessToken']

    def bus_route(self, admin, code, driver_id=None, stops=(), name=None, morning='07:00', afternoon='14:30'):
        """A bus (optionally with a driver) and an active route on it.
        stops: [(name, (lat, lng)) or (name, None)]. Returns (bus, route)."""
        bus = self.ok(self.call('POST', '/buses', {
            'code': code, 'plateNumber': f'LAG{self.stamp % 1000:03d}{code[-2:]}'.replace('-', ''), 'capacity': 20,
            **({'driverId': driver_id} if driver_id else {})}, admin))
        route = self.ok(self.call('POST', '/routes', {
            'name': name or f'{code} Run', 'busId': bus['id'], 'morningDeparture': morning, 'afternoonDeparture': afternoon,
            'stops': [{'name': n, **({'latitude': ll[0], 'longitude': ll[1]} if ll else {})} for n, ll in stops]}, admin))
        return bus, route

    def assign(self, admin, route, pairs):
        """pairs: [(student, stop_index)] → puts students on the route at those pickup stops."""
        self.ok(self.call('POST', f"/routes/{route['id']}/students", {'assignments': [
            {'studentId': s['id'], 'pickupStopId': route['stops'][i]['id']} for s, i in pairs]}, admin))

    def approve_parent_requests(self, admin):
        for r in self.ok(self.call('GET', '/parents/requests', None, admin)):
            self.ok(self.call('POST', f"/parents/requests/{r['id']}/approve", {}, admin))

    def notifications(self, token, limit=50):
        return self.ok(self.call('GET', f'/notifications?limit={limit}', None, token))['items']

    def wait_notification(self, token, pred, what, timeout=25):
        """Alerts go out in the background: poll until one matches `pred`."""
        end = time.time() + timeout
        while True:
            items = self.notifications(token)
            hit = [n for n in items if pred(n)]
            if hit:
                return hit
            if time.time() > end:
                raise AssertionError(f'no notification: {what}; have {[n["title"] for n in items][:6]}')
            time.sleep(1.5)

    # ── Browser ───────────────────────────────────────────────────────────

    def browser(self):
        return _Browser(self)

    def shot(self, page, name, full_page=False):
        page.screenshot(path=os.path.join(self.out, f'{name}.png'), full_page=full_page)


class _Browser:
    """with suite.browser() as b:  page = b.page(token, 'PARENT', mobile=True)"""

    def __init__(self, suite):
        self.s = suite
        self.errors = []
        self._pw = None
        self._browser = None
        self._contexts = []  # (context, page, video_name, persistent)

    def __enter__(self):
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(channel='chrome', slow_mo=350 if self.s.video else 0)
        return self

    def page(self, token=None, role=None, mobile=False, geo=None, push=False, name=None, permissions=()):
        """A signed-in page (token + role cookie) or an anonymous one (token=None).
        push=True uses a normal Chrome profile with background networking on: needed for web push."""
        opts = ({'viewport': {'width': 390, 'height': 844}, 'is_mobile': True, 'has_touch': True}
                if mobile else {'viewport': {'width': 1366, 'height': 900}})
        perms = list(permissions)
        if geo:
            opts['geolocation'] = {'latitude': geo[0], 'longitude': geo[1]}
            perms.append('geolocation')
        if push:
            perms.append('notifications')
        if perms:
            opts['permissions'] = perms
        if self.s.video:
            opts.update(record_video_dir=self.s.video, record_video_size=opts['viewport'])
        if push:
            ctx = self._pw.chromium.launch_persistent_context(
                tempfile.mkdtemp(), channel='chrome', slow_mo=350 if self.s.video else 0, **opts,
                ignore_default_args=['--disable-background-networking', '--disable-component-update', '--disable-sync',
                                     '--disable-field-trial-config', '--disable-default-apps'])
            pg = ctx.pages[0] if ctx.pages else ctx.new_page()
        else:
            ctx = self._browser.new_context(**opts)
            pg = ctx.new_page()
        pg.on('pageerror', lambda e: self.errors.append(str(e)))
        if token:
            ctx.add_cookies([{'name': 'sg_role', 'value': role, 'url': self.s.web}])
            pg.goto(self.s.web + '/login')
            pg.evaluate("t => localStorage.setItem('sg_token', t)", token)
        self._contexts.append((ctx, pg, name or (role or 'anon').lower(), push))
        return pg

    def check_no_errors(self, ignore=()):
        errs = [e for e in self.errors if not any(i in e for i in ignore)]
        self.s.results.append(('No page errors', not errs, '; '.join(errs)[:300]))

    def __exit__(self, *exc):
        seen = {}
        for ctx, pg, name, _persistent in self._contexts:
            try:
                ctx.close()
            except Exception:  # noqa: BLE001
                pass
            if self.s.video and pg.video:
                n = seen[name] = seen.get(name, 0) + 1
                dest = os.path.join(self.s.video, f'{self.s.name}-{name}{"" if n == 1 else f"-{n}"}.webm')
                try:
                    if os.path.exists(dest):
                        os.remove(dest)
                    try:
                        pg.video.save_as(dest)
                        pg.video.delete()
                    except Exception:  # noqa: BLE001  (persistent profiles: file already final)
                        os.replace(pg.video.path(), dest)
                    print(f'VIDEO {dest}', flush=True)
                except Exception as e:  # noqa: BLE001
                    print(f'(video not saved: {e})', flush=True)
        try:
            self._browser.close()
        finally:
            self._pw.stop()
        return False
