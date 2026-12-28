"""Notifications (Milestone 9): in-app bell, trip alerts, web push (lock-screen) delivery."""
import re
import time

from playwright.sync_api import expect

from ajo import AKOKA, SABO, Suite, now_iso

S = Suite('notifications')
X = {}
NEAR_SABO = (6.5185, 3.3711)  # ~1 km north: about 4 min at 20 km/h; Akoka is ~2 km away


def unread(tok):
    return S.ok(S.call('GET', '/notifications/unread-count', None, tok))['count']


def setup():
    X['A'] = S.school('notes')['token']
    X['d'], X['D'] = S.driver(X['A'], 'Sola', 7)
    X['bus'], X['route'] = S.bus_route(X['A'], 'AJO-41', X['d']['id'], [('Sabo', SABO), ('Akoka', AKOKA)], name='Akoka Run')
    for k in ('ada', 'bayo', 'chi'):
        X[k] = S.student(X['A'], k.title())
    S.assign(X['A'], X['route'], [(X['ada'], 0), (X['bayo'], 1), (X['chi'], 1)])
    X['P1'] = S.parent(X['A'], 'Funke', [X['ada'], X['bayo']])
    X['P2'] = S.parent(X['A'], 'Dayo', [X['chi']])
    S.approve_parent_requests(X['A'])
S.setup('Setup: driver on AJO-41, 2-stop route, Funke (Ada + Bayo) and Dayo (Chi) approved', setup)


def api_basics():
    dn = S.notifications(X['D'])
    assert any(n['type'] == 'BUS_ASSIGNED' and 'AJO-41' in n['title'] and n['link'] == '/driver' for n in dn), [n['title'] for n in dn]
    an = S.notifications(X['A'])
    assert any(n['type'] == 'PARENT_LINK_REQUESTED' and n['link'] == '/school/parents' for n in an), [n['title'] for n in an]
    page = S.ok(S.call('GET', '/notifications?limit=50', None, X['P1']))
    links = [n for n in page['items'] if n['type'] == 'PARENT_LINK_APPROVED']
    assert len(links) == 2 and all(n['link'] == '/parent' for n in links), [n['title'] for n in page['items']]
    assert page['unreadCount'] == len([n for n in page['items'] if not n['readAt']]) >= 2
    p1 = S.ok(S.call('GET', '/notifications?limit=1', None, X['P1']))
    assert len(p1['items']) == 1 and p1['nextBefore'], p1
    p2 = S.ok(S.call('GET', f"/notifications?limit=1&before={p1['nextBefore']}", None, X['P1']))
    assert p2['items'][0]['id'] != p1['items'][0]['id'], 'paging'
    assert S.ok(S.call('POST', f"/notifications/{links[0]['id']}/read", {}, X['P1']))['readAt']
    assert S.call('POST', f"/notifications/{links[1]['id']}/read", {}, X['P2'])[0] == 404, 'another parent can’t touch it'
    assert unread(X['P1']) == page['unreadCount'] - 1
S.check('API: driver told about their bus; admin about link requests; parent list, paging, read, 404 for others', api_basics)


def api_push_endpoints():
    key = S.ok(S.call('GET', '/notifications/push/key', None, X['P1']))['publicKey']
    assert key and len(key) > 60, f'push is not configured on this backend (publicKey={key!r})'
    sub = {'endpoint': f'https://push.example.com/send/{S.stamp}', 'expirationTime': None,
           'keys': {'p256dh': 'BOr' + 'a' * 84, 'auth': 'abcdefghijklmnopqrstuv'}}
    assert S.ok(S.call('POST', '/notifications/push/subscriptions', sub, X['P1']))['subscribed'] is True
    assert S.call('POST', '/notifications/push/subscriptions', {**sub, 'endpoint': 'http://insecure.example.com/x'}, X['P1'])[0] == 400
    assert S.ok(S.call('POST', '/notifications/push/subscriptions/remove', {'endpoint': sub['endpoint']}, X['P1']))['subscribed'] is False
S.check('API: push key published; subscribe (browser shape, https only) and remove', api_push_endpoints)


def api_morning():
    X['am'] = S.ok(S.call('POST', '/driver-portal/trips', {'routeId': X['route']['id'], 'direction': 'MORNING'}, X['D']))
    t = X['am']['id']
    f = S.wait_notification(X['P1'], lambda n: n['type'] == 'TRIP_STARTED', 'trip started (Funke)')
    assert len(f) == 1 and 'Ada and Bayo' in f[0]['body'] and 'AJO-41' in f[0]['body'], f
    d = S.wait_notification(X['P2'], lambda n: n['type'] == 'TRIP_STARTED', 'trip started (Dayo)')
    assert 'Chi' in d[0]['body'] and 'Ada' not in d[0]['body'], d
    for _ in range(2):
        S.ok(S.call('POST', f'/driver-portal/trips/{t}/locations',
                    {'points': [{'lat': NEAR_SABO[0], 'lng': NEAR_SABO[1], 'recordedAt': now_iso(), 'accuracyM': 10}]}, X['D']))
        time.sleep(1.5)
    near = S.wait_notification(X['P1'], lambda n: n['type'] == 'BUS_APPROACHING', 'bus near Sabo')
    assert len(near) == 1 and 'Sabo' in near[0]['body'] and 'Ada' in near[0]['body'], near
    time.sleep(2)
    assert not [n for n in S.notifications(X['P2']) if n['type'] == 'BUS_APPROACHING'], 'Chi’s stop is still far'
    for st in ('BOARDED', 'PENDING', 'BOARDED'):  # board, undo, board again → one alert
        S.ok(S.call('POST', f"/driver-portal/trips/{t}/students/{X['ada']['id']}", {'status': st}, X['D']))
    S.wait_notification(X['P1'], lambda n: n['type'] == 'STUDENT_BOARDED', 'Ada boarded')
    time.sleep(2)
    boarded = [n for n in S.notifications(X['P1']) if n['type'] == 'STUDENT_BOARDED']
    assert len(boarded) == 1 and boarded[0]['title'] == '✅ Ada is on the bus' and 'Picked up at Sabo' in boarded[0]['body'], boarded
    S.ok(S.call('POST', f"/driver-portal/trips/{t}/students/{X['bayo']['id']}", {'status': 'ABSENT'}, X['D']))
    S.wait_notification(X['P1'], lambda n: n['title'] == 'Bayo was marked absent', 'Bayo absent')
    S.ok(S.call('POST', f"/driver-portal/trips/{t}/students/{X['chi']['id']}", {'status': 'BOARDED'}, X['D']))
    S.ok(S.call('POST', f'/driver-portal/trips/{t}/end', {}, X['D']))
    S.wait_notification(X['P1'], lambda n: n['title'] == '🏫 Ada arrived at school', 'Ada arrived')
    S.wait_notification(X['P2'], lambda n: 'Chi arrived at school' in n['title'], 'Chi arrived')
S.check('API morning: started (per parent, own kids), bus ~5 min away (once), boarded (deduped), absent, arrived', api_morning)


def api_afternoon_onboard():
    pm = S.ok(S.call('POST', '/driver-portal/trips', {'routeId': X['route']['id'], 'direction': 'AFTERNOON'}, X['D']))
    X['pm'] = pm['id']
    S.ok(S.call('POST', f"/driver-portal/trips/{pm['id']}/students/{X['chi']['id']}", {'status': 'BOARDED'}, X['D']))
    S.wait_notification(X['P2'], lambda n: n['title'] == '✅ Chi is on the bus home', 'Chi on the bus home')
    assert S.call('POST', f"/driver-portal/trips/{pm['id']}/end", {}, X['D'])[0] == 409
    S.ok(S.call('POST', f"/driver-portal/trips/{pm['id']}/end", {'force': True}, X['D']))
    p = S.wait_notification(X['P2'], lambda n: n['type'] == 'TRIP_ENDED_WITH_ONBOARD', 'still on bus (parent)')
    assert p[0]['title'] == '⚠️ Chi may still be on the bus', p
    a = S.wait_notification(X['A'], lambda n: n['type'] == 'TRIP_ENDED_WITH_ONBOARD', 'still on board (admin)')
    assert a[0]['link'] == f"/school/runs/{pm['id']}" and 'Chi' in a[0]['body'], a
    assert not [n for n in S.notifications(X['P1']) if n['type'] == 'TRIP_ENDED_WITH_ONBOARD'], 'Funke’s kids weren’t on board'
S.check('API afternoon: “on the bus home”; ended with Chi on board → urgent alert to Dayo and the school', api_afternoon_onboard)

SHOWN = "Promise.race([navigator.serviceWorker.ready.then(r => r.getNotifications()).then(ns => ns.map(n => n.title + ' | ' + n.body)), new Promise(r => setTimeout(() => r([]), 3000))])"

with S.browser() as b:
    pp = b.page(X['P1'], 'PARENT', mobile=True, push=True, name='parent')

    def ui_parent_bell():
        pp.goto(S.web + '/parent')
        bell = pp.get_by_role('button', name=re.compile(r'Notifications \(\d+ unread\)'))
        expect(bell).to_be_visible(timeout=30000)
        bell.click()
        panel = pp.get_by_role('dialog', name='Notifications')
        expect(panel).to_contain_text('Ada arrived at school', timeout=15000)
        expect(panel).to_contain_text('The bus is about')
        box = panel.bounding_box()
        assert box['x'] >= 0 and box['x'] + box['width'] <= 390, f'panel off screen: {box}'
        pp.wait_for_timeout(600)
        S.shot(pp, 'parent-bell')
        panel.get_by_role('button', name=re.compile('Bayo was marked absent')).click()
        expect(panel).to_be_hidden()
        pp.get_by_role('button', name=re.compile('^Notifications')).click()
        pp.get_by_role('button', name='Mark all read').click()
        expect(pp.get_by_role('button', name='Notifications', exact=True)).to_be_visible(timeout=10000)
        pp.keyboard.press('Escape')
        for _ in range(20):  # the badge clears at once; the server call lands a moment later
            if unread(X['P1']) == 0:
                break
            time.sleep(1)
        assert unread(X['P1']) == 0, 'server still has unread notifications after “Mark all read”'
    S.check('UI (phone): bell shows unread count; panel fits the screen, lists trip alerts; tap opens; mark all read', ui_parent_bell)

    def ui_push_on():
        pp.keyboard.press('Escape')  # make sure the bell panel is closed
        card = pp.get_by_role('group', name='Lock-screen alerts').filter(has_text='Know when the bus is close')
        expect(card).to_be_visible(timeout=15000)
        card.get_by_role('button', name='Turn on alerts').click()
        expect(card).to_have_count(0, timeout=40000)
        pp.get_by_role('button', name=re.compile('^Notifications')).click()
        panel = pp.get_by_role('dialog', name='Notifications')
        expect(panel).to_contain_text('Lock-screen alerts are on for this device', timeout=15000)
        panel.get_by_role('button', name='Send a test').click()
        expect(panel.get_by_role('status')).to_contain_text('Test sent', timeout=20000)
        shown = []
        for _ in range(25):
            shown = pp.evaluate(SHOWN)
            if any('Notifications are on' in t for t in shown):
                break
            pp.wait_for_timeout(1000)
        assert any('Notifications are on' in t for t in shown), f'test push not shown by the service worker: {shown}'
        S.shot(pp, 'push-on')
        pp.keyboard.press('Escape')
    S.check('UI (phone): “Turn on alerts” subscribes this device; a test push arrives and is shown', ui_push_on)

    def push_trip_alert():
        # A second route on the driver's bus, with a new child for Funke.
        r2 = S.ok(S.call('POST', '/routes', {'name': 'Second Run', 'busId': X['bus']['id'],
                                             'stops': [{'name': 'Sabo', 'latitude': SABO[0], 'longitude': SABO[1]}]}, X['A']))
        dami = S.student(X['A'], 'Dami', grade='PRIMARY_2')
        S.assign(X['A'], r2, [(dami, 0)])
        S.ok(S.call('POST', '/parent-portal/link-requests', {'studentId': dami['studentId'], 'dateOfBirth': '2015-04-15',
                                                             'relationship': 'MOTHER'}, X['P1']))
        S.approve_parent_requests(X['A'])
        S.ok(S.call('POST', '/driver-portal/trips', {'routeId': r2['id'], 'direction': 'MORNING'}, X['D']))
        shown = []
        for _ in range(30):
            shown = pp.evaluate(SHOWN)
            if any('The bus is on its way' in t and 'Dami' in t for t in shown):
                break
            pp.wait_for_timeout(1000)
        assert any('The bus is on its way' in t and 'Dami' in t for t in shown), f'trip alert not shown on the phone: {shown}'
    S.check('Push end-to-end: driver starts a run → “The bus is on its way” pops up on the parent’s phone', push_trip_alert)

    pa = b.page(X['A'], 'MAIN_ADMIN', name='admin')

    def ui_admin():
        pa.goto(S.web + '/school/dashboard')
        pa.get_by_role('button', name=re.compile('^Notifications')).click()
        panel = pa.get_by_role('dialog', name='Notifications')
        expect(panel).to_contain_text('Trip ended with 1 child still on board', timeout=15000)
        S.shot(pa, 'admin-bell')
        panel.get_by_role('button', name=re.compile('Trip ended with 1 child')).click()
        pa.wait_for_url(f"**/school/runs/{X['pm']}", timeout=20000)
    S.check('UI (desktop): admin bell → “Trip ended with 1 child still on board” opens that trip', ui_admin)

    pd = b.page(X['D'], 'DRIVER', mobile=True, name='driver')

    def ui_driver():
        pd.goto(S.web + '/driver')
        pd.get_by_role('button', name=re.compile('^Notifications')).click()
        expect(pd.get_by_role('dialog', name='Notifications')).to_contain_text("You're now driving AJO-41", timeout=20000)
    S.check('UI (phone): driver bell shows “You’re now driving AJO-41”', ui_driver)

    b.check_no_errors()

S.finish()
