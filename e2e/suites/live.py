"""Live tracking (Milestone 8): GPS from the driver's phone, the school's live map, parents' ETA."""
import re
from datetime import datetime, timedelta, timezone

from playwright.sync_api import expect

from ajo import AKOKA, SABO, Suite

S = Suite('live')
X = {}
TWO_KM_NORTH_OF_SABO = (6.5275, 3.3711)
NEAR_SABO = (6.5100, 3.3712)
OJUELEGBA = (6.5098, 3.3640)
BODE = (6.4930, 3.3560)


def pt(ll, seconds_ago=0, **kw):
    at = (datetime.now(timezone.utc) - timedelta(seconds=seconds_ago)).isoformat()
    return {'lat': ll[0], 'lng': ll[1], 'recordedAt': at, **kw}


def gps(trip_id, points, token=None):
    return S.call('POST', f'/driver-portal/trips/{trip_id}/locations', {'points': points}, token or X['D1'])


def setup():
    X['A'] = S.school('live')['token']
    X['B'] = S.school('liveother')['token']
    X['d1'], X['D1'] = S.driver(X['A'], 'Femi', 1)
    X['d2'], X['D2'] = S.driver(X['A'], 'Kemi', 2)
    X['d3'], X['D3'] = S.driver(X['A'], 'Tayo', 3)
    _, X['r1'] = S.bus_route(X['A'], 'AJO-61', X['d1']['id'], [('Sabo', SABO), ('Akoka', AKOKA)], name='Yaba Loop')
    _, X['r2'] = S.bus_route(X['A'], 'AJO-62', X['d2']['id'], [('Ojuelegba', OJUELEGBA), ('Bode Thomas', BODE)], name='Surulere Run')
    _, X['r3'] = S.bus_route(X['A'], 'AJO-63', X['d3']['id'], [('Sabo', SABO)], name='Stale Run')
    for k in ('ada', 'bayo', 'chi', 'dayo'):
        X[k] = S.student(X['A'], k.title())
    S.assign(X['A'], X['r1'], [(X['ada'], 0), (X['bayo'], 1)])
    S.assign(X['A'], X['r2'], [(X['chi'], 1)])
    S.assign(X['A'], X['r3'], [(X['dayo'], 0)])
    X['P'] = S.parent(X['A'], 'Funke', [X['ada'], X['chi'], X['dayo']])
    S.approve_parent_requests(X['A'])
S.setup('Setup: three drivers/buses/routes with pinned stops, parent of Ada, Chi and Dayo', setup)


def api_ingest():
    X['am'] = S.ok(S.call('POST', '/driver-portal/trips', {'routeId': X['r1']['id'], 'direction': 'MORNING'}, X['D1']))
    t = X['am']['id']
    r = S.ok(gps(t, [pt((6.540, 3.371), 40, speedMps=0), pt((6.530, 3.371), 20), pt(TWO_KM_NORTH_OF_SABO, 0, speedMps=0, accuracyM=8),
                     pt((6.6, 3.4), 0, accuracyM=5000)]))
    assert r == {'accepted': 3, 'ended': False}, r
    assert gps(t, [{'lat': 99, 'lng': 3, 'recordedAt': pt(SABO)['recordedAt']}])[0] == 400, 'invalid latitude'
    assert gps(t, [pt(SABO)], X['D2'])[0] == 404, 'another driver can’t post to this trip'
S.check('API: driver posts a GPS batch; inaccurate/invalid points rejected; only the trip’s own driver', api_ingest)


def api_school_live():
    live = S.ok(S.call('GET', '/trips/live', None, X['A']))
    t = next(x for x in live if x['id'] == X['am']['id'])
    assert abs(t['location']['lat'] - TWO_KM_NORTH_OF_SABO[0]) < 1e-6 and t['location']['stale'] is False, t['location']
    assert [s['name'] for s in t['route']['stops']] == ['Sabo', 'Akoka']
    path = S.ok(S.call('GET', f"/trips/{X['am']['id']}/path", None, X['A']))
    assert len(path['points']) == 3, len(path['points'])
    assert all(x['id'] != X['am']['id'] for x in S.ok(S.call('GET', '/trips/live', None, X['B']))), 'other school sees nothing'
    assert S.call('GET', f"/trips/{X['am']['id']}/path", None, X['B'])[0] == 404
S.check('API: school live map + trip path; other schools see nothing', api_school_live)


def api_parent_eta():
    entries = S.ok(S.call('GET', '/parent-portal/live', None, X['P']))
    ada = next(e for e in entries if e['firstName'] == 'Ada')
    assert ada['eta'] and 6 <= ada['eta']['minutes'] <= 10 and not ada['eta']['arriving'], ada['eta']
    assert all(e['firstName'] != 'Bayo' for e in entries), 'never other children'
    S.ok(gps(X['am']['id'], [pt(NEAR_SABO)]))
    ada = next(e for e in S.ok(S.call('GET', '/parent-portal/live', None, X['P'])) if e['firstName'] == 'Ada')
    assert ada['eta']['arriving'] is True, ada['eta']
S.check('API: parent gets an ETA to their child’s stop (~8 min at 2 km), then “arriving”; never other children', api_parent_eta)


def api_states():
    t = X['am']['id']
    S.ok(S.call('POST', f"/driver-portal/trips/{t}/students/{X['ada']['id']}", {'status': 'BOARDED'}, X['D1']))
    ada = next(e for e in S.ok(S.call('GET', '/parent-portal/live', None, X['P'])) if e['firstName'] == 'Ada')
    assert ada['location'] and ada['eta'] is None, 'morning, on the bus: position but no ETA'
    S.ok(S.call('POST', f"/driver-portal/trips/{t}/students/{X['ada']['id']}", {'status': 'DROPPED_OFF'}, X['D1']))
    assert all(e['firstName'] != 'Ada' for e in S.ok(S.call('GET', '/parent-portal/live', None, X['P']))), 'dropped off → no position'
    S.ok(S.call('POST', f'/driver-portal/trips/{t}/end', {}, X['D1']))
    assert S.ok(gps(t, [pt(SABO)])) == {'accepted': 0, 'ended': True}
S.check('API: on the bus → position but no ETA; dropped off → hidden; an ended trip accepts nothing', api_states)


def api_stale():
    t = S.ok(S.call('POST', '/driver-portal/trips', {'routeId': X['r3']['id'], 'direction': 'MORNING'}, X['D3']))
    S.ok(gps(t['id'], [pt(TWO_KM_NORTH_OF_SABO, 180)], X['D3']))
    dayo = next(e for e in S.ok(S.call('GET', '/parent-portal/live', None, X['P'])) if e['firstName'] == 'Dayo')
    assert dayo['location']['stale'] is True and dayo['eta'] is None, dayo
    S.ok(S.call('POST', f"/driver-portal/trips/{t['id']}/end", {}, X['D3']))
S.check('API: no GPS for 3 minutes → position marked stale and no ETA', api_stale)

with S.browser() as b:
    pd = b.page(X['D2'], 'DRIVER', mobile=True, geo=(6.5300, 3.3640), name='driver')

    def ui_driver_shares():
        pd.goto(S.web + '/driver')
        pd.get_by_role('button', name=re.compile('Start afternoon trip')).click()
        status = pd.get_by_role('status', name='Location sharing')
        expect(status).to_contain_text('Sharing the bus location', timeout=30000)
        expect(status).to_contain_text('sent', timeout=40000)
        pd.get_by_role('button', name=f"Boarded: Chi Kid{S.k}").click()
        expect(pd.get_by_role('region', name='Trip in progress')).to_contain_text('1 on the bus', timeout=20000)
        S.shot(pd, 'driver-sharing')
    S.check('UI (phone, emulated GPS): starting a trip shares the location automatically', ui_driver_shares)

    pp = b.page(X['P'], 'PARENT', name='parent')

    def ui_parent_live():
        pp.goto(S.web + '/parent')
        expect(pp.get_by_text(re.compile(r'AJO-62 is about \d+ min from Bode Thomas'))).to_be_visible(timeout=45000)
        expect(pp.locator('.leaflet-container').first).to_be_visible()
        pd.context.set_geolocation({'latitude': 6.4935, 'longitude': 3.3562})
        expect(pp.get_by_text('AJO-62 is arriving at Bode Thomas now.')).to_be_visible(timeout=90000)
        S.shot(pp, 'parent-live', full_page=True)
    S.check('UI: parent sees the bus on the map with an ETA, then “arriving” as it reaches the stop', ui_parent_live)

    pa = b.page(X['A'], 'MAIN_ADMIN', name='admin')

    def ui_control_tower():
        pa.goto(S.web + '/school/control-tower')
        live = pa.get_by_role('region', name='Live map')
        expect(live.locator('.leaflet-container')).to_be_visible(timeout=30000)
        expect(live.locator('.ajo-bus').first).to_be_visible(timeout=30000)
        S.shot(pa, 'control-tower')
        pa.get_by_role('list', name='Running buses').get_by_role('link', name=re.compile('AJO-62')).click()
        expect(pa.get_by_role('region', name='Trip map').locator('.leaflet-container')).to_be_visible(timeout=30000)
    S.check('UI: Control Tower shows running buses on the map; a bus opens its trip with the GPS path', ui_control_tower)

    pf = b.page(X['D1'], 'DRIVER', mobile=True, name='driver-no-gps')

    def ui_denied():
        S.ok(S.call('POST', '/driver-portal/trips', {'routeId': X['r1']['id'], 'direction': 'AFTERNOON'}, X['D1']))
        pf.goto(S.web + '/driver')
        expect(pf.get_by_role('status', name='Location sharing')).to_contain_text(
            re.compile('Location is blocked|Can’t get a GPS signal'), timeout=45000)
    S.check('UI: a driver who blocked location sees a clear warning', ui_denied)

    b.check_no_errors(ignore=('Geolocation', 'User denied'))

S.finish()
