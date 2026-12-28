"""Parents: invite link, self-registration on a phone, link requests, school review,
the parent home, suspension, unlinking, notifications and tenant isolation."""
import os
import re
import sys
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ajo import Suite  # noqa: E402

S = Suite('parents')
T = 30_000  # UI timeout (ms)
NO_MATCH = 'No student matches that ID and date of birth'

# ── Setup ─────────────────────────────────────────────────────────────────
school = S.school('parentsch')
pending_school = S.school('parentpend', approve=False)
other = S.school('parentother')
admin = school['token']

amaka = S.student(admin, 'Amaka', dob='2016-02-03')                               # approved for mum
bisi = S.student(admin, 'Bisi', dob='2017-06-09', guardianPhone='08099999999')    # rejected for mum
chidi = S.student(admin, 'Chidi', dob='2015-11-20')                               # dad's child

# Amaka rides a bus: route, stop and driver so her card has details.
drv, _ = S.driver(admin, 'Dayo', activate=False)
bus = S.ok(S.call('POST', '/buses', {'code': 'PB-01', 'plateNumber': f'LAG{S.k:03d}PB', 'capacity': 20,
                                     'color': 'Yellow', 'make': 'Toyota', 'driverId': drv['id']}, admin))
route = S.ok(S.call('POST', '/routes', {
    'name': 'Sabo Morning Run', 'busId': bus['id'], 'morningDeparture': '06:45', 'afternoonDeparture': '14:30',
    'stops': [{'name': 'Sabo Junction', 'landmark': 'the yellow church', 'pickupTime': '06:55', 'dropoffTime': '15:10'}]}, admin))
stop = S.ok(S.call('GET', f"/routes/{route['id']}", None, admin))['stops'][0]
S.ok(S.call('POST', f"/routes/{route['id']}/students",
            {'assignments': [{'studentId': amaka['id'], 'pickupStopId': stop['id']}]}, admin))

# A second parent (dad) registered via API, asking for Chidi.
dad_token = S.parent(admin, 'Dadparent', [chidi], relationship='FATHER')

MUM = {'first': 'Mumparent', 'last': 'Okafor', 'email': S.email('mumparent'), 'phone': '08031234567'}
st = {}  # values shared between checks (mum's token, ids…)


def token_of(url):
    return parse_qs(urlparse(url).query)['school'][0]


def no_sideways_scroll(page, where):
    w = page.evaluate('() => [document.documentElement.scrollWidth, window.innerWidth]')
    assert w[0] <= w[1], f'{where} scrolls sideways at phone width: content {w[0]}px > viewport {w[1]}px'


# ── API: invite link ──────────────────────────────────────────────────────

def invite_link_needs_approved_school():
    r = S.ok(S.call('GET', '/parents/invite-link', None, admin))
    assert '/register/parent?school=' in r['url'], f"unexpected invite url {r['url']}"
    assert r['schoolName'] == school['name'], r
    pub = S.ok(S.call('GET', f"/parent-registration/{token_of(r['url'])}"))
    assert pub['schoolName'] == school['name'], pub
    status, body = S.call('GET', '/parents/invite-link', None, pending_school['token'])
    assert status == 403, f'a pending school got a parent invite link: {status} {body}'
    st['link1'] = r['url']


def rotate_invite_link():
    old = token_of(st['link1'])
    r = S.ok(S.call('POST', '/parents/invite-link/rotate', {}, admin))
    new = token_of(r['url'])
    assert new != old, 'rotating did not change the link'
    status, _ = S.call('GET', f'/parent-registration/{old}')
    assert status == 404, f'old link still resolves after rotate ({status})'
    status, body = S.call('POST', '/parent-registration', {
        'schoolToken': old, 'firstName': 'Late', 'lastName': 'Parent', 'email': S.email('lateparent'),
        'phone': '08030000000', 'password': 'ParentPass1!', 'confirmPassword': 'ParentPass1!'})
    assert status == 404, f'registering with the old link was not refused: {status} {body}'
    assert S.ok(S.call('GET', f'/parent-registration/{new}'))['schoolName'] == school['name']
    assert S.ok(S.call('GET', '/parents/invite-link', None, admin))['url'] == r['url'], 'GET invite-link not the rotated one'
    st['link'] = r['url']


def email_invite():
    r = S.ok(S.call('POST', '/parents/invite-link/email', {'emails': [S.email('invitee')]}, admin))
    assert r.get('sent') == 1, f'expected sent=1, got {r}'
    status, _ = S.call('POST', '/parents/invite-link/email', {'emails': []}, admin)
    assert status == 400, f'empty email list accepted ({status})'
    status, _ = S.call('POST', '/parents/invite-link/email', {'emails': [S.email('invitee')]}, pending_school['token'])
    assert status == 403, f'pending school could email invites ({status})'


S.check('Approved school gets a parent invite link; a pending school gets 403', invite_link_needs_approved_school)
S.check('Rotating the parent link creates a new one and the old one stops working', rotate_invite_link)
S.check('School can email the parent link (empty list rejected)', email_invite)

with S.browser() as b:
    mum = b.page(None, mobile=True, name='parent')

    def register_on_phone():
        mum.goto(st['link'].replace(urlparse(st['link']).scheme + '://' + urlparse(st['link']).netloc, S.web))
        from playwright.sync_api import expect
        expect(mum.get_by_role('heading', name=f"Join {school['name']}")).to_be_visible(timeout=T)
        no_sideways_scroll(mum, 'parent registration page')
        mum.get_by_label('First name').fill(MUM['first'])
        mum.get_by_label('Last name').fill(MUM['last'])
        mum.get_by_label('Email').fill(MUM['email'])
        mum.get_by_label('Phone').fill(MUM['phone'])
        mum.get_by_label('Password', exact=True).fill('ParentPass1!')
        mum.get_by_label('Confirm').fill('ParentPass1!')
        S.shot(mum, '01-register-phone')
        mum.get_by_role('button', name=re.compile('Create parent account')).click()
        mum.wait_for_url(re.compile(r'/parent$'), timeout=T)
        expect(mum.get_by_role('heading', name=re.compile(f"Hello, {MUM['first']}"))).to_be_visible(timeout=T)
        expect(mum.get_by_text(school['name'])).to_be_visible()
        expect(mum.get_by_text('Add your child to get started')).to_be_visible()
        st['mum'] = mum.evaluate("() => localStorage.getItem('sg_token')")
        me = S.ok(S.call('GET', '/parent-portal/me', None, st['mum']))
        assert me['status'] == 'PENDING', f"new parent account should be PENDING, is {me['status']}"
        assert me['email'] == MUM['email'] and me['links'] == [], me

    def request_link_in_ui():
        from playwright.sync_api import expect
        mum.get_by_label('Student ID').fill(amaka['studentId'])
        mum.get_by_label('Date of birth').fill('2016-03-02')  # wrong day/month
        mum.get_by_label('You are their').select_option('MOTHER')
        mum.get_by_role('button', name='Send Request').click()
        expect(mum.locator('form').get_by_role('alert')).to_contain_text(NO_MATCH, timeout=T)
        mum.get_by_label('Date of birth').fill('2016-02-03')
        mum.get_by_role('button', name='Send Request').click()
        expect(mum.locator('main').get_by_role('status')).to_contain_text('Request sent', timeout=T)
        req = mum.locator('li', has_text=amaka['studentId'])
        expect(req).to_contain_text('Mother', timeout=T)
        expect(req).to_contain_text(re.compile('pending|waiting', re.I))
        S.shot(mum, '02-request-pending')
        me = S.ok(S.call('GET', '/parent-portal/me', None, st['mum']))
        assert [(l['studentCode'], l['status'], l['student']) for l in me['links']] == [(amaka['studentId'], 'PENDING', None)], \
            f"pending link should carry no student details: {me['links']}"

    def request_link_api_rules():
        tok = st['mum']
        S.ok(S.call('POST', '/parent-portal/link-requests',
                    {'studentId': bisi['studentId'], 'dateOfBirth': '2017-06-09', 'relationship': 'MOTHER'}, tok))
        status, body = S.call('POST', '/parent-portal/link-requests',
                              {'studentId': 'AJO-999999', 'dateOfBirth': '2016-02-03', 'relationship': 'MOTHER'}, tok)
        assert status == 404 and NO_MATCH in str(body), f'unknown student ID: {status} {body}'
        status, body = S.call('POST', '/parent-portal/link-requests',
                              {'studentId': chidi['studentId'], 'dateOfBirth': '2016-02-03', 'relationship': 'MOTHER'}, tok)
        assert status == 404 and NO_MATCH in str(body), f'wrong DOB: {status} {body}'
        status, body = S.call('POST', '/parent-portal/link-requests',
                              {'studentId': amaka['studentId'], 'dateOfBirth': '2016-02-03', 'relationship': 'MOTHER'}, tok)
        assert status == 409 and 'already asked' in str(body), f'duplicate request: {status} {body}'

    def admins_notified_of_request():
        S.wait_notification(admin, lambda n: n['type'] == 'PARENT_LINK_REQUESTED' and amaka['studentId'] in n['body'],
                            f"PARENT_LINK_REQUESTED for {amaka['studentId']}")
        S.wait_notification(admin, lambda n: n['type'] == 'PARENT_LINK_REQUESTED' and chidi['studentId'] in n['body'],
                            f"PARENT_LINK_REQUESTED for {chidi['studentId']}")

    S.check('Parent registers from the school link on a phone and lands on /parent as PENDING', register_on_phone)
    S.check('Parent adds a child in the app: wrong date of birth gets a clear message, right one goes to Pending', request_link_in_ui)
    S.check('Link requests: unknown ID / wrong DOB give the same 404 message; a duplicate is 409', request_link_api_rules)
    S.check('School admins get a PARENT_LINK_REQUESTED notification for each request', admins_notified_of_request)

    school_page = b.page(admin, 'MAIN_ADMIN', name='school')

    def school_sees_requests():
        from playwright.sync_api import expect
        school_page.goto(S.web + '/school/parents')
        expect(school_page.get_by_role('heading', name='Parents', exact=True)).to_be_visible(timeout=T)
        expect(school_page.get_by_role('textbox', name='Parent registration link')).to_have_value(st['link'], timeout=T)
        cards = school_page.locator('article', has_text=f"{MUM['first']} {MUM['last']}")
        a = cards.filter(has_text=amaka['studentId'])
        b_ = cards.filter(has_text=bisi['studentId'])
        expect(a).to_be_visible(timeout=T)
        expect(a).to_contain_text(MUM['email'])
        expect(a).to_contain_text('New account')
        expect(a).to_contain_text('phone matches the guardian phone')
        expect(b_).to_contain_text('phone is different from the guardian phone')
        expect(school_page.locator('article', has_text='Dadparent').filter(has_text=chidi['studentId'])).to_be_visible()
        S.shot(school_page, '03-school-requests')

    def approve_and_reject():
        from playwright.sync_api import expect
        cards = school_page.locator('article', has_text=f"{MUM['first']} {MUM['last']}")
        cards.filter(has_text=amaka['studentId']).get_by_role('button', name='Approve').click()
        expect(school_page.get_by_role('status')).to_contain_text(f"linked to {amaka['firstName']}", timeout=T)
        expect(cards.filter(has_text=amaka['studentId'])).to_have_count(0, timeout=T)
        b_ = cards.filter(has_text=bisi['studentId'])
        b_.get_by_role('button', name='Reject', exact=True).click()
        b_.get_by_label('Reason for rejecting').fill('Not on our guardian list')
        b_.get_by_role('button', name='Reject Request').click()
        expect(school_page.get_by_role('status')).to_contain_text('rejected', timeout=T)
        expect(cards).to_have_count(0, timeout=T)
        links = {l['studentCode']: l for l in S.ok(S.call('GET', '/parent-portal/me', None, st['mum']))['links']}
        assert links[amaka['studentId']]['status'] == 'APPROVED', links
        assert links[bisi['studentId']]['status'] == 'REJECTED', links
        assert links[bisi['studentId']]['rejectionReason'] == 'Not on our guardian list', links

    def parent_notified_of_approval():
        S.wait_notification(st['mum'], lambda n: n['type'] == 'PARENT_LINK_APPROVED' and amaka['firstName'] in n['title'],
                            'PARENT_LINK_APPROVED for Amaka')
        me = S.ok(S.call('GET', '/parent-portal/me', None, st['mum']))
        assert me['status'] == 'APPROVED', f"approving a link should approve the account, is {me['status']}"

    def parent_home_shows_child():
        from playwright.sync_api import expect
        mum.goto(S.web + '/parent')
        card = mum.locator('section', has=mum.get_by_role('heading', name=f"{amaka['firstName']} {amaka['lastName']}"))
        expect(card).to_be_visible(timeout=T)
        expect(mum.get_by_text(school['name'])).to_be_visible()
        for txt in (amaka['studentId'], 'Sabo Junction', 'the yellow church', 'Sabo Morning Run', 'PB-01',
                    'Dayo Driver', re.compile('Pickup')):
            expect(card).to_contain_text(txt, timeout=T)
        rejected = mum.locator('li', has_text=bisi['studentId'])
        expect(rejected).to_contain_text('Not on our guardian list')
        expect(rejected).to_contain_text(re.compile('rejected|not approved|declined', re.I))
        assert mum.get_by_text(bisi['firstName']).count() == 0, 'the rejected child’s name is shown to the parent'
        expect(mum.get_by_role('heading', name=re.compile(bisi['firstName']))).to_have_count(0)
        S.shot(mum, '04-parent-home', full_page=True)

    def phone_width():
        no_sideways_scroll(mum, '/parent home (with a child card)')
        anon = b.page(None, mobile=True, name='anon')
        anon.goto(S.web + f"/register/parent?school={token_of(st['link'])}")
        from playwright.sync_api import expect
        expect(anon.get_by_role('heading', name=re.compile('Join'))).to_be_visible(timeout=T)
        no_sideways_scroll(anon, 'parent registration page')
        anon.goto(S.web + '/register/parent?school=not-a-real-token')
        expect(anon.get_by_text('This link isn’t valid')).to_be_visible(timeout=T)
        no_sideways_scroll(anon, 'invalid-link page')

    S.check('School Parents page lists requests with the phone-matches-guardian hint', school_sees_requests)
    S.check('School approves one request and rejects another with a reason', approve_and_reject)
    S.check('Parent gets PARENT_LINK_APPROVED and the account becomes APPROVED', parent_notified_of_approval)
    S.check('Parent home shows the approved child (school, route, bus, stop, driver) and not the rejected one', parent_home_shows_child)
    S.check('Parent pages fit a phone: nothing scrolls sideways', phone_width)

    # ── API: access rules ─────────────────────────────────────────────────

    def parents_cannot_see_others():
        mum_tok = st['mum']
        dad = S.ok(S.call('GET', '/parent-portal/me', None, dad_token))
        assert all(l['studentCode'] != amaka['studentId'] for l in dad['links']), 'dad sees mum’s child'
        assert all(l['student'] is None for l in dad['links']), f"dad's pending link leaks details: {dad['links']}"
        me = S.ok(S.call('GET', '/parent-portal/me', None, mum_tok))
        assert all(l['studentCode'] != chidi['studentId'] for l in me['links']), 'mum sees dad’s child'
        for path in (f"/students/{amaka['id']}", f"/students/{chidi['id']}", '/students', '/parents', '/parents/requests'):
            status, _ = S.call('GET', path, None, dad_token)
            assert status in (403, 404), f'parent could read {path}: {status}'
        req = next(r for r in S.ok(S.call('GET', '/parents/requests', None, admin)) if r['student']['studentId'] == chidi['studentId'])
        status, _ = S.call('POST', f"/parents/requests/{req['id']}/approve", {}, dad_token)
        assert status == 403, f'a parent approved their own request: {status}'
        st['dad_req'] = req

    def tenant_isolation():
        o = other['token']
        listed = S.ok(S.call('GET', '/parents', None, o))
        emails = {p['email'] for p in (listed if isinstance(listed, list) else listed.get('data', []))}
        assert MUM['email'] not in emails and S.email('dadparent') not in emails, 'other school sees our parents'
        reqs = S.ok(S.call('GET', '/parents/requests', None, o))
        assert not reqs, f'other school sees our requests: {reqs}'
        status, _ = S.call('POST', f"/parents/requests/{st['dad_req']['id']}/approve", {}, o)
        assert status in (403, 404), f"other school approved our request: {status}"
        mum_id = next(p['id'] for p in S.ok(S.call('GET', f"/parents?search={MUM['email']}", None, admin)) if p['email'] == MUM['email'])
        st['mum_id'] = mum_id
        status, _ = S.call('PATCH', f'/parents/{mum_id}/status', {'status': 'SUSPENDED'}, o)
        assert status in (403, 404), f'other school suspended our parent: {status}'
        status, _ = S.call('POST', f"/parents/links/{st['dad_req']['id']}/remove", {}, o)
        assert status in (403, 404), f'other school removed our link: {status}'
        assert S.ok(S.call('GET', '/parent-portal/me', None, st['mum']))['status'] == 'APPROVED'

    def remove_link():
        S.ok(S.call('POST', f"/parents/requests/{st['dad_req']['id']}/approve", {}, admin))
        dad = S.ok(S.call('GET', '/parent-portal/me', None, dad_token))
        assert any(l['studentCode'] == chidi['studentId'] and l['student'] for l in dad['links']), 'approval did not show Chidi'
        S.ok(S.call('POST', f"/parents/links/{st['dad_req']['id']}/remove", {}, admin))
        dad = S.ok(S.call('GET', '/parent-portal/me', None, dad_token))
        assert not any(l['student'] for l in dad['links']), f"dad still sees a child after unlinking: {dad['links']}"
        p = next(p for p in S.ok(S.call('GET', '/parents', None, admin)) if p['email'] == S.email('dadparent'))
        live = [l['status'] for l in p['links'] if l['student']['studentId'] == chidi['studentId'] and l['status'] != 'REMOVED']
        assert not live, f'school still lists the unlinked child as {live}'

    def suspend_parent():
        from playwright.sync_api import expect
        r = S.ok(S.call('PATCH', f"/parents/{st['mum_id']}/status", {'status': 'SUSPENDED'}, admin))
        assert r.get('status', 'SUSPENDED') == 'SUSPENDED', r
        status, body = S.call('GET', '/parent-portal/me', None, st['mum'])
        assert status == 403, f'suspended parent can still load the portal: {status} {body}'
        mum.goto(S.web + '/parent')
        expect(mum.get_by_text(re.compile('access is paused', re.I))).to_be_visible(timeout=T)
        assert mum.get_by_text('Sabo Junction').count() == 0, 'suspended parent still sees bus details'
        S.shot(mum, '05-access-paused')
        status, _ = S.call('POST', '/parent-portal/link-requests',
                           {'studentId': chidi['studentId'], 'dateOfBirth': '2015-11-20', 'relationship': 'MOTHER'}, st['mum'])
        assert status == 403, f'suspended parent could request a link: {status}'

    S.check('A parent can never see or act on another parent’s children (403/404)', parents_cannot_see_others)
    S.check('Another school’s admin can’t see or act on these parents', tenant_isolation)
    S.check('Unlinking a parent removes their access to that child', remove_link)
    S.check('Suspending a parent blocks the portal (403) and the app shows “access paused”', suspend_parent)

    b.check_no_errors()

S.finish()
