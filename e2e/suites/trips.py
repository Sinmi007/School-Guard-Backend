"""Trips (Milestone 7): starting runs, the manifest, marking children, ending, cancelling."""
import re

from playwright.sync_api import expect

from ajo import AKOKA, SABO, Suite

S = Suite('trips')
X = {}


def setup():
    A = S.school('trips')
    X['A'] = A['token']
    X['B'] = S.school('tripsother')['token']
    X['d1'], X['D1'] = S.driver(X['A'], 'Femi', 1)
    X['d2'], X['D2'] = S.driver(X['A'], 'Kemi', 2)
    _, X['r1'] = S.bus_route(X['A'], 'AJO-51', X['d1']['id'], [('Sabo', SABO), ('Akoka', AKOKA)], name='Yaba Loop')
    _, X['r2'] = S.bus_route(X['A'], 'AJO-52', X['d2']['id'], [('Ojuelegba', None), ('Bode Thomas', None)], name='Surulere Run')
    for k in ('ada', 'bayo', 'dele', 'efe'):
        X[k] = S.student(X['A'], k.title())
    S.assign(X['A'], X['r1'], [(X['ada'], 0), (X['bayo'], 1)])
    S.assign(X['A'], X['r2'], [(X['dele'], 0), (X['efe'], 1)])
    X['P'] = S.parent(X['A'], 'Funke', [X['ada']])
    S.approve_parent_requests(X['A'])
S.setup('Setup: two drivers on their own buses and routes, four students, Ada’s parent approved', setup)


def api_today_and_start():
    today = S.ok(S.call('GET', '/driver-portal/trips/today', None, X['D1']))
    r = next(r for r in today['routes'] if r['id'] == X['r1']['id'])
    assert [x['direction'] for x in r['runs']] == ['MORNING', 'AFTERNOON'] and all(x['trip'] is None for x in r['runs']), r
    assert S.call('POST', '/driver-portal/trips', {'routeId': X['r2']['id'], 'direction': 'MORNING'}, X['D1'])[0] == 403, \
        'a driver can only run routes on their own bus'
    t = S.ok(S.call('POST', '/driver-portal/trips', {'routeId': X['r1']['id'], 'direction': 'MORNING'}, X['D1']))
    X['am'] = t
    assert t['status'] == 'IN_PROGRESS' and t['counts']['total'] == 2 and t['counts']['PENDING'] == 2, t['counts']
    assert [s['firstName'] for s in t['students']] == ['Ada', 'Bayo'], 'manifest ordered by stop'
    assert [st['name'] for st in t['route']['stops']] == ['Sabo', 'Akoka'] and t['route']['stops'][0]['latitude'], 'route stops with pins'
    s, b = S.call('POST', '/driver-portal/trips', {'routeId': X['r1']['id'], 'direction': 'MORNING'}, X['D1'])
    assert s == 409, ('same run twice', s, b)
S.check('API: today’s runs; only own bus’s routes; start snapshots the manifest (by stop, with pins); same run twice → 409', api_today_and_start)


def api_marking():
    t = X['am']['id']
    mark = lambda kid, st, tok=X['D1']: S.call('POST', f"/driver-portal/trips/{t}/students/{X[kid]['id']}", {'status': st}, tok)
    assert mark('ada', 'DROPPED_OFF')[0] == 400, 'can’t drop off a child who never boarded'
    S.ok(mark('ada', 'BOARDED'))
    r = S.ok(mark('ada', 'PENDING'))
    assert next(s for s in r['students'] if s['firstName'] == 'Ada')['status'] == 'PENDING', 'undo one step'
    S.ok(mark('ada', 'BOARDED'))
    assert mark('ada', 'BOARDED', X['D2'])[0] == 404, 'another driver can’t mark this trip'
    r = S.ok(mark('bayo', 'ABSENT'))
    assert r['counts']['BOARDED'] == 1 and r['counts']['ABSENT'] == 1, r['counts']
S.check('API: invalid transitions rejected, undo one step back, other drivers blocked, counts update', api_marking)


def api_end_morning():
    r = S.ok(S.call('POST', f"/driver-portal/trips/{X['am']['id']}/end", {}, X['D1']))
    assert r['status'] == 'COMPLETED' and r['counts']['DROPPED_OFF'] == 1 and r['endedWithOnBoard'] == 0, r['counts']
    assert S.call('POST', f"/driver-portal/trips/{X['am']['id']}/students/{X['ada']['id']}", {'status': 'PENDING'}, X['D1'])[0] == 400
S.check('API: ending the morning run marks everyone on board as arrived; an ended trip can’t be changed', api_end_morning)


def api_afternoon_guard():
    t = S.ok(S.call('POST', '/driver-portal/trips', {'routeId': X['r1']['id'], 'direction': 'AFTERNOON'}, X['D1']))
    X['pm'] = t
    S.ok(S.call('POST', f"/driver-portal/trips/{t['id']}/students/{X['ada']['id']}", {'status': 'BOARDED'}, X['D1']))
    s, b = S.call('POST', f"/driver-portal/trips/{t['id']}/end", {}, X['D1'])
    assert s == 409 and b['onBoard'] == [X['ada']['id']] and 'Ada' in b['message'], (s, b)
    r = S.ok(S.call('POST', f"/driver-portal/trips/{t['id']}/end", {'force': True}, X['D1']))
    assert r['endedWithOnBoard'] == 1, r
S.check('API: afternoon end blocked while a child is on board (409 names them); force ends and records it', api_afternoon_guard)


def api_school_view_and_cancel():
    day = S.ok(S.call('GET', '/trips', None, X['A']))
    mine = [t for t in day['trips'] if t['route']['id'] == X['r1']['id']]
    assert len(mine) == 2 and all(t['status'] == 'COMPLETED' for t in mine), day
    detail = S.ok(S.call('GET', f"/trips/{X['am']['id']}", None, X['A']))
    assert detail['driver']['firstName'] == 'Femi' and detail['counts']['total'] == 2
    assert S.call('GET', f"/trips/{X['am']['id']}", None, X['B'])[0] == 404, 'other school can’t see it'
    t = S.ok(S.call('POST', '/driver-portal/trips', {'routeId': X['r2']['id'], 'direction': 'AFTERNOON'}, X['D2']))
    assert S.call('POST', f"/trips/{t['id']}/cancel", {}, X['A'])[0] == 400, 'reason required'
    S.ok(S.call('POST', f"/trips/{t['id']}/cancel", {'reason': 'Bus broke down'}, X['A']))
    again = S.ok(S.call('POST', '/driver-portal/trips', {'routeId': X['r2']['id'], 'direction': 'AFTERNOON'}, X['D2']))
    assert again['id'] != t['id'], 'a cancelled run can be started again'
    S.ok(S.call('POST', f"/trips/{again['id']}/cancel", {'reason': 'Test clean-up'}, X['A']))
S.check('API: school lists today’s trips and details; other schools 404; cancel needs a reason; cancelled run can restart', api_school_view_and_cancel)

with S.browser() as b:
    pd = b.page(X['D2'], 'DRIVER', mobile=True, name='driver')

    def ui_driver_morning():
        pd.goto(S.web + '/driver')
        pd.get_by_role('button', name=re.compile('Start morning trip')).click()
        runner = pd.get_by_role('region', name='Trip in progress')
        expect(runner).to_contain_text('Surulere Run · Morning', timeout=30000)
        pd.get_by_role('button', name=f"Boarded: Dele Kid{S.k}").click()
        expect(runner).to_contain_text('1 on the bus', timeout=20000)
        pd.get_by_role('button', name=f"Absent: Efe Kid{S.k}").click()
        expect(runner).to_contain_text('1 absent', timeout=20000)
        assert pd.evaluate('document.documentElement.scrollWidth') <= 390, 'driver screen scrolls sideways'
        S.shot(pd, 'driver-trip')
        pd.get_by_role('button', name='End Trip').click()
        expect(pd.get_by_text(re.compile(r'Done at .* · 1 dropped off, 1 absent'))).to_be_visible(timeout=30000)
    S.check('UI (phone): driver starts the morning run, marks boarded/absent, ends it', ui_driver_morning)

    pa = b.page(X['A'], 'MAIN_ADMIN', name='admin')

    def ui_control_tower():
        pa.goto(S.web + '/school/control-tower')
        expect(pa.get_by_role('heading', name='Control Tower')).to_be_visible(timeout=30000)
        expect(pa.get_by_text('Surulere Run').first).to_be_visible(timeout=30000)
        expect(pa.get_by_text('Yaba Loop').first).to_be_visible()
        pa.goto(f"{S.web}/school/runs/{X['pm']['id']}")
        expect(pa.get_by_role('heading', name='Yaba Loop')).to_be_visible(timeout=30000)
        expect(pa.get_by_text(f"Ada Kid{S.k}").first).to_be_visible()
        expect(pa.get_by_text(re.compile('still (marked )?on (the )?bus', re.I)).first).to_be_visible()
        S.shot(pa, 'trip-detail', full_page=True)
    S.check('UI: Control Tower lists today’s runs; a trip page shows its manifest and the on-board warning', ui_control_tower)

    pp = b.page(X['P'], 'PARENT', name='parent')

    def ui_parent_today():
        pp.goto(S.web + '/parent')
        today = pp.get_by_label('Today')
        expect(today).to_contain_text('Morning: Arrived at school', timeout=30000)
        expect(today).to_contain_text('Afternoon: ⚠ The trip ended with Ada still marked on the bus')
        S.shot(pp, 'parent-today')
    S.check('UI: parent sees today’s trip lines, including the “still on the bus” warning', ui_parent_today)

    b.check_no_errors()

S.finish()
