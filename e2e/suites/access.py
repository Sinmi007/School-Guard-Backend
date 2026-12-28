"""Access: school registration, onboarding and the Super Admin approval gate.

A school registers (always becoming MAIN_ADMIN), onboards, waits in PENDING with
operational modules locked in the UI *and* on the server, is rejected (reason
required), fixes its details and resubmits, is approved from the Control Tower,
and then sees its modules unlock. Also covers the sidebar, Control Tower,
Administrators (incl. the 5-manager limit), Audit Logs and phone width.

    python e2e/suites/access.py [--target local|live] [--video]
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ajo import Suite  # noqa: E402
from playwright.sync_api import expect  # noqa: E402

S = Suite('access')
T = 25_000  # UI timeout (ms)

# ── Setup ──────────────────────────────────────────────────────────────────
ADMIN_EMAIL = S.email('gate-admin')
SCHOOL_NAME = f'Gate Academy {S.stamp}'
REJECT_REASON = 'Please add your full school address and official phone.'
REG = {'firstName': 'Gate', 'lastName': 'Admin', 'email': ADMIN_EMAIL, 'phone': '+2348000000001',
       'password': 'TestPass123!', 'confirmPassword': 'TestPass123!'}
ctx = {}  # token / school id, filled by the first checks

EXPECTED_SIDEBAR = ['Dashboard', 'School Profile', 'Students', 'Administrators', 'Audit Logs',
                    'Drivers', 'Buses & Routes', 'Parents', 'Control Tower', 'Fuel Audit']


def school_api():
    return S.ok(S.call('GET', f"/super-admin/schools/{ctx['id']}", None, S.sa))


def school_of(body):
    """GET /super-admin/schools/:id may wrap the school; accept both shapes."""
    return body.get('school', body) if isinstance(body, dict) else body


# ── API: registration + onboarding + server-side gate ──────────────────────

def register():
    status, body = S.call('POST', '/auth/register-school', {**REG, 'email': S.email('role-try'), 'role': 'SUPER_ADMIN'})
    assert status == 400, f'a client-supplied role must be rejected with 400, got {status} {body}'
    reg = S.ok(S.call('POST', '/auth/register-school', REG))
    assert reg['user']['role'] == 'MAIN_ADMIN', f"registrant should be MAIN_ADMIN, got {reg['user'].get('role')}"
    assert reg['school']['approvalStatus'] == 'PENDING', reg['school']
    assert reg['school']['onboardingStatus'] == 'IN_PROGRESS', reg['school']
    assert reg.get('redirectTo') == '/onboarding', f"redirectTo should be /onboarding, got {reg.get('redirectTo')}"
    me = S.ok(S.call('GET', '/auth/me', None, reg['accessToken']))
    assert 'MAIN_ADMIN' in str(me), f'/auth/me should report MAIN_ADMIN: {str(me)[:200]}'
    ctx.update(token=reg['accessToken'], id=reg['school']['id'])


def onboard():
    res = S.ok(S.call('POST', '/schools/onboarding', {
        'name': SCHOOL_NAME, 'type': 'Primary', 'ownership': 'Private', 'country': 'Nigeria', 'state': 'Lagos',
        'city': 'Yaba', 'busCount': 3, 'driverCount': 3, 'studentCount': 120, 'transportationModel': 'School-owned'},
        ctx['token']))
    assert res['school']['onboardingStatus'] == 'COMPLETED', res
    assert res['school']['approvalStatus'] == 'PENDING', f'onboarding must never auto-approve: {res}'
    status, _ = S.call('POST', '/schools/onboarding', {'name': SCHOOL_NAME}, ctx['token'])
    assert status == 409, f'a second onboarding submit should be 409, got {status}'


def pending_api_gate():
    t = ctx['token']
    for method, path, body in [('GET', '/students', None), ('GET', '/drivers', None),
                               ('POST', '/students', {'firstName': 'X'}),
                               ('POST', '/schools/administrators/invitations',
                                {'firstName': 'M', 'lastName': 'Gr', 'email': S.email('pending-mgr')})]:
        status, body_ = S.call(method, path, body, t)
        assert status == 403, f'{method} {path} while PENDING should be 403, got {status} {str(body_)[:120]}'
    S.ok(S.call('GET', '/schools/me', None, t))
    S.ok(S.call('GET', '/schools/me/overview', None, t))
    status, _ = S.call('PATCH', '/schools/me', {'city': 'Ikeja'}, t)
    assert status == 409, f'editing details while under review should be 409, got {status}'


S.check('Register-school ignores roles (400 if sent) and makes the registrant MAIN_ADMIN', register)
S.check('Onboarding completes and leaves the school PENDING (second submit 409)', onboard)
S.check('While PENDING, operational APIs return 403 (students, drivers, invites); status stays readable', pending_api_gate)


# ── Browser ────────────────────────────────────────────────────────────────

def sidebar_link(page, label):
    return page.locator('aside nav a').filter(has_text=re.compile(rf'^{re.escape(label)}'))


def no_sideways_scroll(page, where):
    w = page.evaluate('() => [document.documentElement.scrollWidth, document.body.scrollWidth, window.innerWidth]')
    assert max(w[0], w[1]) <= w[2] + 1, f'{where} scrolls sideways at 390px: scrollWidth {max(w[0], w[1])} > {w[2]}'


with S.browser() as b:
    admin = b.page(ctx.get('token'), 'MAIN_ADMIN', name='admin')
    tower = b.page(S.sa, 'SUPER_ADMIN', name='tower')

    def pending_dashboard():
        admin.goto(S.web + '/school/dashboard')
        expect(admin.get_by_text('Awaiting approval from the Àjò team')).to_be_visible(timeout=T)
        expect(admin.get_by_text(SCHOOL_NAME).first).to_be_visible()
        for mod in ('Students', 'Drivers', 'Parents'):
            expect(sidebar_link(admin, mod).locator('svg[aria-label="Locked"]'),
                   f'{mod} should show a lock in the sidebar while pending').to_have_count(1)
        card = admin.locator('main a, section a').filter(has_text='Add students one by one')
        expect(card.get_by_text('After approval')).to_be_visible()
        S.shot(admin, '01-pending-dashboard')

    def locked_pages():
        for mod in ('Students', 'Drivers'):
            admin.goto(S.web + f'/school/{mod.lower()}')
            expect(admin.get_by_role('heading', name=f'{mod} unlocks after approval')).to_be_visible(timeout=T)
            expect(admin.get_by_text('The Àjò team is reviewing your school')).to_be_visible()

    def tower_lists_pending():
        tower.goto(S.web + '/tower')
        expect(tower.get_by_role('heading', name='Platform Overview')).to_be_visible(timeout=T)
        expect(tower.get_by_text('Awaiting review')).to_be_visible(timeout=T)
        review = tower.locator('section').filter(has=tower.get_by_role('heading', name='Needs your review'))
        expect(review.get_by_text(SCHOOL_NAME)).to_be_visible(timeout=T)
        tower.goto(S.web + '/tower/schools')
        expect(tower.get_by_role('heading', name='School Approval Queue')).to_be_visible(timeout=T)
        tower.get_by_placeholder('Search schools, admins, city…').fill(SCHOOL_NAME)
        row = tower.locator('tbody tr').filter(has_text=ADMIN_EMAIL)
        expect(row).to_have_count(1, timeout=T)
        for text in (ADMIN_EMAIL, 'Gate Admin', 'Yaba, Lagos', 'PENDING', 'Primary · Private'):
            expect(row.get_by_text(text).first, f'queue row should show {text!r}').to_be_visible()
        expect(row.get_by_text('🚌 3')).to_be_visible()
        S.shot(tower, '02-tower-queue')

    def reject_needs_reason():
        for body in ({}, {'reason': ''}):
            status, _ = S.call('POST', f"/super-admin/schools/{ctx['id']}/reject", body, S.sa)
            assert status == 400, f'reject with {body} should be 400, got {status}'
        row = tower.locator('tbody tr').filter(has_text=ADMIN_EMAIL)
        row.get_by_role('button', name='Reject…').click()
        reason = row.get_by_placeholder(re.compile('Rejection reason'))
        send = row.get_by_role('button', name='Send')
        expect(send, 'Send must be disabled without a reason').to_be_disabled()
        reason.fill('too short')
        expect(send, 'Send must be disabled for a <10 char reason').to_be_disabled()
        reason.fill(REJECT_REASON)
        send.click()
        expect(row).to_have_count(0, timeout=T)
        s = school_of(school_api())
        assert s['approvalStatus'] == 'REJECTED', s.get('approvalStatus')
        assert s.get('rejectionReason') == REJECT_REASON, s.get('rejectionReason')

    def fix_and_resubmit():
        admin.goto(S.web + '/school/dashboard')
        expect(admin.get_by_text('Your registration was not approved')).to_be_visible(timeout=T)
        expect(admin.get_by_text(REJECT_REASON).first).to_be_visible()
        admin.goto(S.web + '/school/profile')
        admin.get_by_role('button', name='Edit Details').click(timeout=T)
        admin.get_by_label('City / town').fill('Surulere')
        admin.get_by_label('Full address').fill('12 Adeniran Ogunsanya St, Surulere, Lagos')
        admin.get_by_role('button', name='Save Changes').click()
        expect(admin.get_by_text('Saved. When you’re ready, resubmit for review.')).to_be_visible(timeout=T)
        admin.get_by_role('button', name='Resubmit for Review').click()
        expect(admin.get_by_text('Resubmitted. Your school is back in the review queue.')).to_be_visible(timeout=T)
        s = school_of(school_api())
        assert s['approvalStatus'] == 'PENDING', f"resubmitted school should be PENDING, got {s['approvalStatus']}"
        assert not s.get('rejectionReason'), f"rejection reason should be cleared, got {s.get('rejectionReason')!r}"
        assert s.get('city') == 'Surulere', f"corrected city not saved: {s.get('city')!r}"
        logs = S.ok(S.call('GET', '/audit-logs', None, ctx['token']))
        assert any(l['action'] == 'school_resubmitted' for l in logs), 'no school_resubmitted audit entry'

    def approve():
        tower.goto(S.web + '/tower/schools')
        tower.get_by_placeholder('Search schools, admins, city…').fill(SCHOOL_NAME)
        row = tower.locator('tbody tr').filter(has_text=ADMIN_EMAIL)
        expect(row.get_by_text('Surulere, Lagos')).to_be_visible(timeout=T)
        row.get_by_role('button', name='Approve').click()
        expect(row).to_have_count(0, timeout=T)
        s = school_of(school_api())
        assert s['approvalStatus'] == 'APPROVED', s['approvalStatus']

    def unlocked():
        admin.goto(S.web + '/school/dashboard')
        expect(admin.get_by_text('Getting started')).to_be_visible(timeout=T)
        expect(admin.get_by_text('Awaiting approval from the Àjò team')).to_have_count(0)
        expect(admin.get_by_text('After approval')).to_have_count(0)
        for mod in ('Students', 'Drivers', 'Parents', 'Control Tower'):
            expect(sidebar_link(admin, mod).locator('svg[aria-label="Locked"]'),
                   f'{mod} should be unlocked after approval').to_have_count(0)
        S.shot(admin, '03-approved-dashboard')
        sidebar_link(admin, 'Students').click()
        expect(admin.get_by_role('heading', name='Student Roster')).to_be_visible(timeout=T)
        S.ok(S.call('GET', '/students', None, ctx['token']))

    def sidebar_modules():
        admin.goto(S.web + '/school/dashboard')
        expect(admin.get_by_text('Getting started')).to_be_visible(timeout=T)
        texts = admin.locator('aside nav a').all_inner_texts()
        labels = [re.sub(r'\s*soon$', '', t.strip(), flags=re.I) for t in texts]
        assert labels == EXPECTED_SIDEBAR, f'sidebar modules {labels} != {EXPECTED_SIDEBAR}'
        expect(sidebar_link(admin, 'Fuel Audit').get_by_text('Soon')).to_be_visible()
        soon = [l for l in texts if re.search(r'soon$', l.strip(), re.I)]
        assert len(soon) == 1, f'only Fuel Audit should be "Soon": {soon}'
        card = admin.locator('a').filter(has_text='Track fuel spend')
        expect(card.get_by_text('Coming soon')).to_be_visible()
        sidebar_link(admin, 'Fuel Audit').click()
        expect(admin.get_by_role('heading', name='Fuel Audit is coming soon')).to_be_visible(timeout=T)

    def control_tower():
        admin.goto(S.web + '/school/control-tower')
        expect(admin.get_by_role('heading', name='Control Tower', exact=True)).to_be_visible(timeout=T)
        for label in ('Trips running', 'Students on buses', 'Dropped off', 'Absent'):
            expect(admin.get_by_text(label, exact=True)).to_be_visible(timeout=T)
        expect(admin.get_by_label('Day')).to_be_visible()

    def invite_manager():
        admin.goto(S.web + '/school/administrators')
        expect(admin.get_by_role('heading', name='Administrators')).to_be_visible(timeout=T)
        expect(admin.get_by_text('0 of 5 manager slots used')).to_be_visible(timeout=T)
        admin.get_by_role('button', name='Invite Manager').click()
        admin.get_by_placeholder('First name *').fill('Mgr')
        admin.get_by_placeholder('Last name *').fill('One')
        admin.get_by_placeholder('Email address *').fill(S.email('mgr-one'))
        admin.get_by_role('button', name='Send Invitation').click()
        expect(admin.get_by_text(S.email('mgr-one')).first).to_be_visible(timeout=T)
        expect(admin.get_by_text('Pending invitations · 1')).to_be_visible()
        expect(admin.get_by_text('1 of 5 manager slots used')).to_be_visible()
        S.shot(admin, '04-administrators')

    def manager_limit():
        for tag in ('mgr-two', 'mgr-three', 'mgr-four', 'mgr-five'):
            S.ok(S.call('POST', '/schools/administrators/invitations',
                        {'firstName': 'Mgr', 'lastName': tag.split('-')[1].title(), 'email': S.email(tag)}, ctx['token']))
        status, body = S.call('POST', '/schools/administrators/invitations',
                              {'firstName': 'Mgr', 'lastName': 'Six', 'email': S.email('mgr-six')}, ctx['token'])
        assert status == 409, f'6th manager invitation should be 409, got {status} {body}'
        admin.goto(S.web + '/school/administrators')
        expect(admin.get_by_text('5 of 5 manager slots used')).to_be_visible(timeout=T)
        expect(admin.get_by_text('Slot limit reached')).to_be_visible()
        expect(admin.get_by_role('button', name='Invite Manager')).to_have_count(0)

    def audit_logs():
        admin.goto(S.web + '/school/audit-logs')
        expect(admin.get_by_role('heading', name='Audit Logs')).to_be_visible(timeout=T)
        expect(admin.get_by_text(re.compile(r'^\d+ events · last 200 shown$'))).to_be_visible(timeout=T)
        for label in ('School registered', 'Onboarding completed', 'School rejected', 'School approved', 'Manager invited'):
            expect(admin.get_by_text(label, exact=True).first, f'audit log should show {label!r}').to_be_visible()
        admin.get_by_role('button', name='Managers', exact=True).click()
        expect(admin.get_by_text('School approved', exact=True)).to_have_count(0)
        expect(admin.get_by_text('Manager invited', exact=True)).to_have_count(5)

    def phone_width():
        phone = b.page(ctx['token'], 'MAIN_ADMIN', mobile=True, name='phone')
        for path, ready in (('/school/dashboard', 'Getting started'), ('/school/administrators', 'Active team'),
                            ('/school/audit-logs', 'School approved')):
            phone.goto(S.web + path)
            expect(phone.get_by_text(ready).first).to_be_visible(timeout=T)
            no_sideways_scroll(phone, path)
        expect(phone.get_by_role('link', name='Students')).to_be_visible()

    S.check('Pending dashboard shows the approval status and locked modules', pending_dashboard)
    S.check('Opening Students/Drivers while pending shows the lock screen', locked_pages)
    S.check('Super Admin tower lists the pending school with its details', tower_lists_pending)
    S.check('Rejecting requires a reason (API 400; UI Send disabled) and stores it', reject_needs_reason)
    S.check('Rejected school sees the reason, fixes its details and resubmits', fix_and_resubmit)
    S.check('Super Admin approves the school from the queue', approve)
    S.check('After approval the dashboard and sidebar unlock modules', unlocked)
    S.check('Sidebar lists exactly the built modules; Fuel Audit is "Coming soon"', sidebar_modules)
    S.check('Control Tower page opens with its heading', control_tower)
    S.check('Administrators: invite a manager from the UI', invite_manager)
    S.check('Administrators: 5-manager limit (6th invite 409, UI shows limit)', manager_limit)
    S.check('Audit Logs page shows the school history and filters', audit_logs)
    S.check('Phone width (390px): school pages do not scroll sideways', phone_width)
    b.check_no_errors()

S.finish()
