"""Takes real screenshots of Àjò (with demo data) for the email product shots.
Run against the LOCAL stack only (bash e2e/run.sh up), never live: it creates
demo schools, and local has email turned off.
Usage:  python assets/email/capture-shots.py
Writes raw screenshots to assets/email/shots/raw/; then run compose-shots.py."""
import os
import sys
import time
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), '..', 'e2e', 'suites'))
DESKTOP_ONLY = '--desktop-only' in sys.argv
sys.argv = [sys.argv[0], '--target', 'local']
from ajo import AKOKA, SABO, YABA, Suite  # noqa: E402
from playwright.sync_api import expect, sync_playwright  # noqa: E402

RAW = os.path.join(HERE, 'shots', 'raw')
os.makedirs(RAW, exist_ok=True)
S = Suite('email_shots')
ok, call = S.ok, S.call


def school(first, last, tag, name, approve=True):
    reg = ok(call('POST', '/auth/register-school', {
        'firstName': first, 'lastName': last, 'email': S.email(tag), 'phone': '+2348031234567',
        'password': 'DemoPass123!', 'confirmPassword': 'DemoPass123!'}))
    ok(call('POST', '/schools/onboarding', {'name': name, 'country': 'Nigeria'}, reg['accessToken']))
    if approve:
        ok(call('POST', f"/super-admin/schools/{reg['school']['id']}/approve", {}, S.sa))
    return reg['accessToken']


A = school('Ngozi', 'Eze', 'ngozi', 'Greenfield Academy')
for first, last, tag, name in [('Kemi', 'Adebayo', 'kemi', 'Royal Crest Schools'), ('Bola', 'Martins', 'bola', 'Lekki Heights College'),
                               ('Ifeoma', 'Obi', 'ifeoma', 'Bright Stars Academy'), ('Yusuf', 'Garba', 'yusuf', 'Kings Court School')][:2 if not DESKTOP_ONLY else 4][-2:]:
    school(first, last, tag, name, approve=False)

d = ok(call('POST', '/drivers', {'firstName': 'Tunde', 'lastName': 'Bakare', 'email': S.email('tunde'), 'phone': '08031112222',
                                 'licenseNumber': f'LAG{S.stamp % 100000:05d}TB', 'licenseExpiry': '2029-06-30'}, A))
link = ok(call('POST', f"/drivers/{d['id']}/invite-link", {}, A))
ok(call('POST', '/driver-invitations/accept', {'token': link['path'].rsplit('/', 1)[1], 'password': 'DriverPass1!'}))
D = ok(call('POST', '/auth/login', {'email': d['email'], 'password': 'DriverPass1!'}))['accessToken']
bus = ok(call('POST', '/buses', {'code': 'GFA-01', 'plateNumber': 'LAG204KT', 'capacity': 18, 'driverId': d['id']}, A))
route = ok(call('POST', '/routes', {'name': 'Yaba Morning Run', 'busId': bus['id'], 'morningDeparture': '07:00', 'afternoonDeparture': '14:30',
                                    'stops': [{'name': 'Sabo', 'latitude': SABO[0], 'longitude': SABO[1], 'pickupTime': '07:00'},
                                              {'name': 'Yaba Bus Stop', 'latitude': YABA[0], 'longitude': YABA[1], 'pickupTime': '07:10'},
                                              {'name': 'Akoka', 'latitude': AKOKA[0], 'longitude': AKOKA[1], 'pickupTime': '07:20'}]}, A))
kids = {n: S.student(A, n.split()[0], n.split()[1], grade=g) for n, g in
        [('Ada Okafor', 'PRIMARY_4'), ('Tobi Adeyemi', 'PRIMARY_5'), ('Chidi Nwosu', 'PRIMARY_3'), ('Zainab Bello', 'PRIMARY_4')]}
S.assign(A, route, [(kids['Ada Okafor'], 0), (kids['Tobi Adeyemi'], 0), (kids['Chidi Nwosu'], 2), (kids['Zainab Bello'], 1)])
P = S.parent(A, 'Funke', [kids['Ada Okafor']])
S.approve_parent_requests(A)

trip = ok(call('POST', '/driver-portal/trips', {'routeId': route['id'], 'direction': 'MORNING'}, D))
now = datetime.now(timezone.utc)
path = [(6.5330, 3.3712), (6.5290, 3.3712), (6.5250, 3.3711), (6.5215, 3.3711)]  # coming down towards Sabo
ok(call('POST', f"/driver-portal/trips/{trip['id']}/locations", {'points': [
    {'lat': la, 'lng': ln, 'recordedAt': (now - timedelta(seconds=(len(path) - i) * 20)).isoformat(), 'speedMps': 6, 'accuracyM': 8}
    for i, (la, ln) in enumerate(path)]}, D))
print('demo data ready')


TIDY_JS = """() => {
  // Marketing shots: realistic contact emails instead of test addresses; no floating bell.
  const nice = { ngozi: 'ngozi.eze@greenfield.edu.ng', kemi: 'kemi@royalcrest.edu.ng', bola: 'bola@lekkiheights.edu.ng',
                 ifeoma: 'ifeoma@brightstars.edu.ng', yusuf: 'yusuf@kingscourt.edu.ng' };
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n; (n = walker.nextNode()); ) {
    n.nodeValue = n.nodeValue.replace(/([a-z]+)-\\d+@example\\.com/g, (_, t) => nice[t] || (t + '@school.ng'))
                             .replace(/[\\w.+-]+@gmail\\.com/g, 'admin@ajo.ng');
  }
  document.querySelectorAll('button[aria-label^="Notifications"]').forEach(b => { const w = b.closest('.fixed') || b.parentElement; w.style.display = 'none'; });
}"""


def tiles_loaded(pg, timeout=40):
    end = time.time() + timeout
    while time.time() < end:
        loading = pg.evaluate("document.querySelectorAll('.leaflet-tile:not(.leaflet-tile-loaded)').length")
        loaded = pg.evaluate("document.querySelectorAll('.leaflet-tile-loaded').length")
        if loaded > 0 and loading == 0:
            return
        pg.wait_for_timeout(500)


with sync_playwright() as p:
    br = p.chromium.launch(channel='chrome')

    def page(token, role, mobile, geo=None):
        opts = ({'viewport': {'width': 390, 'height': 844}, 'device_scale_factor': 3, 'is_mobile': True, 'has_touch': True}
                if mobile else {'viewport': {'width': 1440, 'height': 900}, 'device_scale_factor': 2})
        if geo:
            opts.update(geolocation={'latitude': geo[0], 'longitude': geo[1]}, permissions=['geolocation'])
        ctx = br.new_context(**opts)
        ctx.add_cookies([{'name': 'sg_role', 'value': role, 'url': S.web}])
        pg = ctx.new_page()
        pg.goto(S.web + '/login')
        pg.evaluate("t => localStorage.setItem('sg_token', t)", token)
        return pg

    if DESKTOP_ONLY:
        pp = pd = None
    else:
        pp = page(P, 'PARENT', True)
    if not DESKTOP_ONLY:
        pp.goto(S.web + '/parent')
        expect(pp.get_by_text('GFA-01 is about').first).to_be_visible(timeout=45000)
        pp.evaluate("document.querySelectorAll('[role=group][aria-label=\"Lock-screen alerts\"]').forEach(e => e.remove())")
        live = pp.locator('.leaflet-container').first
        live.scroll_into_view_if_needed()
        pp.evaluate('window.scrollBy(0, -260)')
        tiles_loaded(pp)
        pp.wait_for_timeout(1200)
        pp.screenshot(path=os.path.join(RAW, 'parent.png'))
        print('parent')

        pd = page(D, 'DRIVER', True, geo=(6.5215, 3.3711))
        pd.goto(S.web + '/driver')
        runner = pd.get_by_role('region', name='Trip in progress')
        expect(runner).to_contain_text('away', timeout=45000)
        runner.scroll_into_view_if_needed()
        pd.evaluate("document.querySelector('[aria-label=\"Trip in progress\"]').scrollIntoView({block: 'start'})")
        tiles_loaded(pd)
        pd.wait_for_timeout(1500)
        pd.screenshot(path=os.path.join(RAW, 'driver.png'))
        print('driver')

    pa = page(A, 'MAIN_ADMIN', False)
    pa.goto(S.web + '/school/control-tower')
    expect(pa.get_by_role('region', name='Live map').locator('.ajo-bus').first).to_be_visible(timeout=45000)
    tiles_loaded(pa)
    pa.evaluate(TIDY_JS)
    pa.wait_for_timeout(1500)
    pa.screenshot(path=os.path.join(RAW, 'school.png'))
    print('school')

    ps = page(S.sa, 'SUPER_ADMIN', False)
    ps.goto(S.web + '/tower/schools')
    expect(ps.get_by_text('Royal Crest Schools').first).to_be_visible(timeout=45000)
    ps.evaluate(TIDY_JS)
    ps.wait_for_timeout(1200)
    ps.screenshot(path=os.path.join(RAW, 'tower.png'))
    print('tower')
    br.close()
print('done ->', RAW)
