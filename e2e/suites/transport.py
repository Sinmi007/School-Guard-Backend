"""Buses & Routes: buses (capacity, plate uniqueness, retire rules), routes, the stop
editor (place search, map clicks, suggest times, save), students on routes with pickup
stops, seat counts, the Driver Portal route view, tenant isolation.

Place search / reverse lookup / road routes call public OpenStreetMap services
(Photon, Nominatim, OSRM) from the browser, so those steps get generous timeouts.

python e2e/suites/transport.py [--target local]
"""
import json
import os
import re
import sys
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ajo import Suite  # noqa: E402

from playwright.sync_api import expect  # noqa: E402

S = Suite('transport')
T = 30_000
OSM = 45_000

# ── Setup (API) ───────────────────────────────────────────────────────────
A = S.school('trans')
B = S.school('transother')
admin = A['token']

musa, musa_token = S.driver(admin, 'Musa', 1, activate=True)
spare, _ = S.driver(admin, 'Sade', 2, activate=False)
kids = [S.student(admin, n) for n in ('Ada', 'Bisi', 'Chidi', 'Dayo')]

PLATE = f'LAG{S.k:03d}TR'
ROUTE = f'Ikeja Morning {S.k}'
state = {}


def bus_by_code(code):
    return next(b for b in S.ok(S.call('GET', '/buses', None, admin)) if b['code'] == code)


def get_route():
    return S.ok(S.call('GET', f"/routes/{state['route_id']}", None, admin))


# ── API checks ────────────────────────────────────────────────────────────

def capacity_validation():
    for cap in (0, 101):
        st, body = S.call('POST', '/buses', {'code': f'CAP{cap}', 'plateNumber': f'CAP{cap}XYZ', 'capacity': cap}, admin)
        assert st == 400, f'capacity {cap} should be rejected with 400, got {st} {body}'


S.check('API: bus capacity must be 1–100', capacity_validation)


# ── Browser ───────────────────────────────────────────────────────────────

with S.browser() as b:
    page = b.page(admin, 'MAIN_ADMIN')

    def reverse_lookup(route):
        """Use the real Nominatim reverse lookup; if it can't be reached from this network,
        answer with a Nominatim-shaped address so the app's "name from address" logic is still tested."""
        try:
            resp = route.fetch(timeout=15_000)
            if resp.ok:
                route.fulfill(response=resp)
                return
        except Exception:  # noqa: BLE001
            pass
        state['reverse_stubbed'] = True
        q = parse_qs(urlparse(route.request.url).query)
        route.fulfill(status=200, content_type='application/json', headers={'Access-Control-Allow-Origin': '*'},
                      body=json.dumps({'name': '', 'lat': q['lat'][0], 'lon': q['lon'][0],
                                       'display_name': 'Kudirat Abiola Way, Oregun, Ikeja, Lagos, Nigeria',
                                       'address': {'road': 'Kudirat Abiola Way', 'suburb': 'Oregun', 'city': 'Ikeja'}}))

    def photon_lookup(route):
        """Use the real Photon type-ahead; Photon blocks IPs that send many requests (our test
        machine got a 403), so fall back to a Photon-shaped reply and keep testing the app's UI."""
        try:
            resp = route.fetch(timeout=15_000)
            if resp.ok:
                route.fulfill(response=resp)
                return
        except Exception:  # noqa: BLE001
            pass
        state['photon_stubbed'] = True
        feats = [
            ([3.3577, 6.6137], {'name': 'Ikeja City Mall', 'street': 'Obafemi Awolowo Way', 'district': 'Alausa', 'city': 'Ikeja'}),
            ([3.3515, 6.6016], {'name': 'Ikeja', 'city': 'Ikeja', 'state': 'Lagos'}),
        ]
        body = {'type': 'FeatureCollection', 'features': [
            {'type': 'Feature', 'geometry': {'type': 'Point', 'coordinates': c},
             'properties': {**p, 'countrycode': 'NG', 'country': 'Nigeria', 'state': 'Lagos'}} for c, p in feats]}
        route.fulfill(status=200, content_type='application/json', headers={'Access-Control-Allow-Origin': '*'},
                      body=json.dumps(body))

    page.route(re.compile(r'https://nominatim\.openstreetmap\.org/reverse'), reverse_lookup)
    page.route(re.compile(r'https://photon\.komoot\.io/api'), photon_lookup)
    dialog = page.get_by_role('dialog')
    toast = page.get_by_role('status').filter(has_not_text=re.compile(r'^(Click the map|Search above)'))
    rows = page.locator('tbody tr')

    def chk(name, fn):
        """S.check, plus a screenshot of the admin page when the check fails."""
        def run():
            try:
                fn()
            except Exception:
                S.shot(page, 'FAIL-' + fn.__name__)
                raise
        S.check(name, run)

    def open_buses():
        page.goto(S.web + '/school/routes?tab=buses')
        expect(page.get_by_role('heading', name='Buses & Routes')).to_be_visible(timeout=60_000)
        expect(page.get_by_role('tab', name=re.compile(r'^Buses \(\d+\)'))).to_be_visible(timeout=T)

    def add_bus_ui():
        open_buses()
        page.get_by_role('button', name='Add Bus').first.click()
        expect(dialog.get_by_role('heading', name='Add Bus')).to_be_visible()
        dialog.get_by_label('Bus code').fill('ajo 01')
        dialog.get_by_label('Plate number').fill(PLATE.lower()[:3] + ' ' + PLATE.lower()[3:])
        dialog.get_by_label('Student seats').fill('3')
        drv = dialog.get_by_label('Driver', exact=False).first
        expect(drv.locator('option', has_text='Musa Driver')).to_have_count(1, timeout=T)
        drv.select_option(musa['id'])
        dialog.get_by_label('Make').fill('Toyota')
        dialog.get_by_role('button', name='Add Bus').click()
        expect(toast).to_contain_text('AJO01 added to your fleet.', timeout=T)
        row = rows.filter(has_text='AJO01')
        expect(row).to_contain_text(PLATE)
        expect(row).to_contain_text('Musa Driver')
        bus = bus_by_code('AJO01')
        assert bus['plateNumber'] == PLATE and bus['capacity'] == 3 and bus['driverId'] == musa['id'], f'bad bus {bus}'
        state['bus_id'] = bus['id']

    def plate_unique_ui():
        page.get_by_role('button', name='Add Bus').first.click()
        dialog.get_by_label('Bus code').fill('AJO02')
        dialog.get_by_label('Plate number').fill(PLATE.lower())
        dialog.get_by_label('Student seats').fill('20')
        dialog.get_by_role('button', name='Add Bus').click()
        expect(dialog.get_by_role('alert')).to_contain_text(f'AJO01 already has plate number {PLATE}', timeout=T)
        dialog.get_by_label('Plate number').fill(f'LAG{S.k:03d}T2')
        dialog.get_by_role('button', name='Add Bus').click()
        expect(toast).to_contain_text('AJO02 added to your fleet.', timeout=T)
        state['bus2_id'] = bus_by_code('AJO02')['id']

    def edit_bus_ui():
        rows.filter(has_text='AJO02').click()
        expect(dialog.get_by_role('heading', name='Edit AJO02')).to_be_visible(timeout=T)
        dialog.get_by_label('Colour').fill('Yellow')
        dialog.get_by_label('Student seats').fill('25')
        dialog.get_by_role('button', name='Save Changes').click()
        expect(toast).to_contain_text('AJO02 saved.', timeout=T)
        bus = S.ok(S.call('GET', f"/buses/{state['bus2_id']}", None, admin))
        assert bus['color'] == 'Yellow' and bus['capacity'] == 25, f"edit not saved: {bus['color']} {bus['capacity']}"

    def create_route_ui():
        page.get_by_role('tab', name=re.compile('^Routes')).click()
        page.get_by_role('button', name='New Route').first.click()
        expect(dialog.get_by_role('heading', name='New Route')).to_be_visible()
        dialog.get_by_label('Route name').fill(ROUTE)
        sel = dialog.get_by_label('Bus')
        expect(sel.locator('option', has_text='AJO01')).to_have_count(1, timeout=T)
        sel.select_option(state['bus_id'])
        dialog.get_by_label('Morning departure').fill('07:00')
        dialog.get_by_label('Afternoon departure').fill('14:30')
        dialog.get_by_role('button', name='Create Route').click()
        expect(page).to_have_url(re.compile(r'/school/routes/[0-9a-f-]+\?new=1'), timeout=T)
        state['route_id'] = page.url.split('/school/routes/')[1].split('?')[0]
        expect(page.get_by_role('heading', name=ROUTE)).to_be_visible(timeout=60_000)
        # A brand-new route opens straight into the stop editor.
        expect(page.get_by_label('Stop 1 name')).to_be_visible(timeout=T)
        r = get_route()
        assert r['busId'] == state['bus_id'] and r['morningDeparture'] == '07:00' and r['afternoonDeparture'] == '14:30', f'route {r}'
        st, _ = S.call('POST', '/routes', {'name': ROUTE.upper()}, admin)
        assert st == 409, f'a second route with the same name (other case) should be 409, got {st}'

    def place_search_suggestions():
        box = page.get_by_role('combobox', name='Search for a place')
        expect(box).to_be_visible(timeout=T)
        box.press_sequentially('ikeja ci', delay=180)
        lb = page.get_by_role('listbox', name='Places found')
        opt = lb.get_by_role('option', name=re.compile('Ikeja City Mall'))
        expect(opt.first).to_be_visible(timeout=OSM)
        expect(box).to_have_attribute('aria-expanded', 'true')
        S.shot(page, 'place-suggestions')

    def place_search_pick():
        box = page.get_by_role('combobox', name='Search for a place')
        lb = page.get_by_role('listbox', name='Places found')
        options = lb.get_by_role('option')
        n = options.count()
        names = [options.nth(i).inner_text() for i in range(n)]
        target = next(i for i, t in enumerate(names) if 'Ikeja City Mall' in t)
        for _ in range(target + 1):
            box.press('ArrowDown')
        expect(options.nth(target)).to_have_attribute('aria-selected', 'true')
        box.press('Enter')
        expect(lb).to_have_count(0, timeout=T)
        expect(page.get_by_label('Stop 1 name')).to_have_value(re.compile('Ikeja City Mall'), timeout=T)
        assert page.get_by_label('Stop 1 landmark').input_value().strip(), 'landmark should be filled from the place'
        expect(page.get_by_label('Place stop 1 on the map')).to_have_attribute('title', 'Pinned. Click to move the pin.')
        expect(box).to_have_value('')

    def map_click_adds_stop():
        m = page.locator('.leaflet-container')
        box = m.bounding_box()
        # Away from the search box (top-left), zoom control (top-right), hint (bottom-left) and stop 1 (centre).
        m.click(position={'x': box['width'] * 0.72, 'y': box['height'] * 0.62})
        expect(page.get_by_label('Stop 2 name')).to_be_visible(timeout=T)
        expect(page.get_by_label('Place stop 2 on the map')).to_have_attribute('title', 'Pinned. Click to move the pin.')
        expect(page.get_by_label('Stop 2 name')).not_to_have_value('', timeout=OSM)
        expect(page.locator('.leaflet-marker-icon')).to_have_count(2)

    def enter_adds_row():
        name2 = page.get_by_label('Stop 2 name')
        name2.click()
        name2.press('End')
        name2.press('Enter')
        name3 = page.get_by_label('Stop 3 name')
        expect(name3).to_be_visible(timeout=T)
        expect(name3).to_be_focused()
        page.keyboard.type('School Gate')
        expect(name3).to_have_value('School Gate')
        expect(page.get_by_label('Stop 4 name')).to_have_count(0)

    def suggest_times():
        page.get_by_role('button', name='⏱ Suggest times').click()
        val = lambda lab: page.get_by_label(lab).input_value()  # noqa: E731
        expect(page.get_by_label('Stop 1 pickup time')).to_have_value('07:00')
        expect(page.get_by_label('Stop 3 drop-off time')).to_have_value('14:40')
        p = [val(f'Stop {i} pickup time') for i in (1, 2, 3)]
        d = [val(f'Stop {i} drop-off time') for i in (1, 2, 3)]
        assert p[0] < p[1] < p[2], f'pickups should increase along the route: {p}'
        assert d[2] < d[1] < d[0], f'drop-offs should run in reverse (last stop first): {d}'
        expect(page.get_by_text(re.compile(r'Estimated pickups from 7:00 AM \(stop 1 first\), drop-offs from 2:30 PM'))).to_be_visible()
        state['times'] = (p, d)
        state['names'] = [page.get_by_label(f'Stop {i} name').input_value() for i in (1, 2, 3)]
        S.shot(page, 'stop-editor')

    def save_stops():
        page.get_by_role('button', name='Save Stops').click()
        expect(toast).to_contain_text('Stops saved (3).', timeout=T)
        expect(page.get_by_role('button', name='Edit stops')).to_be_visible()
        r = get_route()
        stops = r['stops']
        assert [s['name'] for s in stops] == state['names'], f"names {[s['name'] for s in stops]} != {state['names']}"
        p, d = state['times']
        assert [s['pickupTime'] for s in stops] == p, f"pickups {[s['pickupTime'] for s in stops]} != {p}"
        assert [s['dropoffTime'] for s in stops] == d, f"drop-offs {[s['dropoffTime'] for s in stops]} != {d}"
        s1, s2, s3 = stops
        assert s1['latitude'] and abs(s1['latitude'] - 6.61) < 0.05 and abs(s1['longitude'] - 3.36) < 0.05, \
            f"stop 1 should be pinned at Ikeja City Mall, got {s1['latitude']},{s1['longitude']}"
        assert s1['landmark'], 'stop 1 landmark should be saved'
        assert s2['latitude'] is not None and s2['longitude'] is not None, 'stop 2 (map click) should be pinned'
        assert s3['latitude'] is None, 'stop 3 was typed only, no pin'
        state['stops'] = stops
        page.reload()
        expect(page.get_by_text('School Gate')).to_be_visible(timeout=60_000)
        expect(page.get_by_text('Pickup 7:00 AM')).to_be_visible()

    def assign_students():
        page.get_by_role('button', name='Add Students').click()
        expect(dialog.get_by_role('heading', name='Add Students')).to_be_visible()
        for k in kids[:2]:
            cb = dialog.get_by_label(f"{k['firstName']} {k['lastName']}")
            expect(cb).to_be_visible(timeout=T)
            cb.check()
        dialog.get_by_label('Pickup stop for the selected students').select_option(state['stops'][0]['id'])
        expect(dialog).to_contain_text('2 selected · 3 seats left')
        dialog.get_by_role('button', name='Add 2 to Route').click()
        expect(toast).to_contain_text(f'2 students added to {ROUTE}.', timeout=T)
        r = get_route()
        assert r['studentCount'] == 2, f"studentCount {r['studentCount']}"
        assert all(s['pickupStop'] and s['pickupStop']['id'] == state['stops'][0]['id'] for s in r['students']), \
            f"students should be picked up at stop 1: {[s['pickupStop'] for s in r['students']]}"
        # Change one student's stop from the table.
        k = kids[1]
        page.get_by_label(f"Pickup stop for {k['firstName']} {k['lastName']}").select_option(state['stops'][1]['id'])
        expect(toast).to_contain_text(f"Pickup stop updated for {k['firstName']}.", timeout=T)
        st = next(s for s in get_route()['students'] if s['id'] == k['id'])
        assert st['pickupStop']['id'] == state['stops'][1]['id'], 'pickup stop change not saved'
        stu = S.ok(S.call('GET', f"/students/{k['id']}", None, admin))
        ta = stu.get('transportAssignment') or {}
        assert ta.get('route', {}).get('name') == ROUTE and ta.get('bus', {}).get('code') == 'AJO01', f'student transportAssignment {ta}'

    def seat_counts():
        expect(page.get_by_text('2 / 3 used · 1 left')).to_be_visible(timeout=T)
        # Over capacity is refused by the API.
        st, body = S.call('POST', f"/routes/{state['route_id']}/students",
                          {'assignments': [{'studentId': kids[2]['id']}, {'studentId': kids[3]['id']}]}, admin)
        assert st == 409, f'4 students on a 3-seat bus should be 409, got {st} {body}'
        st, _ = S.call('PATCH', f"/buses/{state['bus_id']}", {'capacity': 1}, admin)
        assert st == 409, f'lowering capacity below the route load should be 409, got {st}'
        page.goto(S.web + '/school/routes')
        row = rows.filter(has_text=ROUTE)
        expect(row).to_contain_text('2 / 3 seats', timeout=60_000)
        expect(row).to_contain_text('3 stops')
        expect(row).to_contain_text(f"{state['names'][0]} → School Gate")
        expect(row).to_contain_text('Musa Driver')
        page.get_by_role('tab', name=re.compile('^Buses')).click()
        expect(rows.filter(has_text='AJO01')).to_contain_text('2 / 3 seats')
        expect(rows.filter(has_text='AJO01')).to_contain_text(ROUTE)

    def retire_rules():
        # UI: a bus on a route can't be retired.
        rows.filter(has_text='AJO01').click()
        expect(dialog.get_by_role('heading', name='Edit AJO01')).to_be_visible(timeout=T)
        dialog.get_by_label('Status').select_option('RETIRED')
        expect(dialog).to_contain_text('Retiring removes the driver. The bus must not be on any route.')
        expect(dialog.get_by_label('Driver', exact=False).first).to_be_disabled()
        dialog.get_by_role('button', name='Save Changes').click()
        expect(dialog.get_by_role('alert')).to_contain_text(f'Move {ROUTE} to another bus before retiring AJO01', timeout=T)
        dialog.get_by_role('button', name='Cancel').click()
        assert S.ok(S.call('GET', f"/buses/{state['bus_id']}", None, admin))['status'] == 'ACTIVE', 'AJO01 must stay ACTIVE'
        # API: retiring a bus off-route drops its driver; a retired bus can't take a driver.
        S.ok(S.call('PATCH', f"/buses/{state['bus2_id']}", {'driverId': spare['id']}, admin))
        bus = S.ok(S.call('PATCH', f"/buses/{state['bus2_id']}", {'status': 'RETIRED'}, admin))
        assert bus['status'] == 'RETIRED' and bus['driverId'] is None, f"retiring should remove the driver: {bus['driverId']}"
        st, body = S.call('PATCH', f"/buses/{state['bus2_id']}", {'driverId': spare['id']}, admin)
        assert st == 400 and "retired bus can't have a driver" in str(body), f'retired bus + driver should be 400: {st} {body}'
        st, _ = S.call('POST', '/routes', {'name': f'Retired Bus Route {S.k}', 'busId': state['bus2_id']}, admin)
        assert st == 400, f'a route on a retired bus should be 400, got {st}'

    def driver_portal_route():
        portal = b.page(musa_token, 'DRIVER', mobile=True, name='driver-portal')
        portal.goto(S.web + '/driver')
        expect(portal.get_by_role('heading', name='Hello, Musa')).to_be_visible(timeout=60_000)
        expect(portal.get_by_text('AJO01', exact=True)).to_be_visible(timeout=T)
        expect(portal.get_by_role('heading', name=ROUTE)).to_be_visible()
        expect(portal.get_by_text(re.compile(r'Morning 7:00 AM · Afternoon 2:30 PM · 2 students'))).to_be_visible()
        for n in state['names']:
            expect(portal.get_by_text(n, exact=True).first).to_be_visible()
        for k in kids[:2]:
            expect(portal.get_by_text(f"{k['firstName']} {k['lastName']}").first).to_be_visible()
        S.shot(portal, 'driver-route', full_page=True)
        me = S.ok(S.call('GET', '/driver-portal/me', None, musa_token))
        r = me['bus']['routes'][0]
        assert r['name'] == ROUTE and len(r['stops']) == 3, f'portal route {r}'
        by_stop = {s['name']: [x['firstName'] for x in s['students']] for s in r['stops']}
        assert by_stop[state['names'][0]] == [kids[0]['firstName']], f'pickups per stop {by_stop}'
        assert by_stop[state['names'][1]] == [kids[1]['firstName']], f'pickups per stop {by_stop}'

    chk('Add a bus in the modal (plate normalised, capacity, driver)', add_bus_ui)
    chk('Duplicate plate number (any case/spacing) is rejected; a new plate saves', plate_unique_ui)
    chk('Edit a bus (colour, capacity)', edit_bus_ui)
    chk('Create a route in the modal → opens the route page in the stop editor; names are unique', create_route_ui)
    chk('Place search shows suggestions while typing ("ikeja ci" → Ikeja City Mall)', place_search_suggestions)
    chk('ArrowDown + Enter picks the place: stop name, landmark and pin filled', place_search_pick)
    chk('Clicking the map adds a pinned stop and fills its name from the address', map_click_adds_stop)
    chk('Enter in the last stop name adds a new row and focuses it', enter_adds_row)
    chk('⏱ Suggest times: pickups from morning departure, drop-offs reversed from afternoon + 10 min', suggest_times)
    chk('Save Stops persists names, pins, landmarks and times', save_stops)
    chk('Add students with a pickup stop; change a pickup stop from the table', assign_students)
    chk('Seat counts on route and lists; over-capacity and capacity shrink refused', seat_counts)
    chk("Retire rules: can't retire a bus on a route; retiring drops the driver; retired bus takes no driver", retire_rules)
    chk('Driver Portal shows the route, stops, times and students per stop', driver_portal_route)
    b.check_no_errors()


# ── Tenant isolation ──────────────────────────────────────────────────────

def tenant_isolation():
    other = B['token']
    rid, bid = state.get('route_id'), state.get('bus_id')
    assert rid and bid, 'route/bus were not created'
    for method, path, body in [('GET', f'/routes/{rid}', None), ('GET', f'/buses/{bid}', None),
                               ('PATCH', f'/buses/{bid}', {'capacity': 50}), ('PATCH', f'/routes/{rid}', {'name': 'Hijack'}),
                               ('PUT', f'/routes/{rid}/stops', {'stops': []}),
                               ('DELETE', f"/routes/{rid}/students/{kids[0]['id']}", None)]:
        st, _ = S.call(method, path, body, other)
        assert st == 404, f'{method} {path} as another school should be 404, got {st}'
    st, _ = S.call('POST', '/routes', {'name': f'Other {S.k}', 'busId': bid}, other)
    assert st in (400, 404), f"creating a route on another school's bus should fail, got {st}"
    assert S.ok(S.call('GET', '/routes', None, other)) == [], 'other school should see no routes'
    assert S.ok(S.call('GET', '/buses', None, other)) == [], 'other school should see no buses'
    assert get_route()['studentCount'] == 2, 'our route must be unchanged'


S.check("Tenant isolation: another school can't see or change our buses and routes", tenant_isolation)
if state.get('photon_stubbed'):
    print('NOTE  photon.komoot.io was unreachable (blocked this IP): place suggestions used a stubbed reply', flush=True)
if state.get('reverse_stubbed'):
    print('NOTE  nominatim.openstreetmap.org was unreachable: the map-click address lookup used a stubbed reply', flush=True)
S.finish()
