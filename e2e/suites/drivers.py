"""Drivers: add/validate/search/edit, status changes, invitations and invite links,
driver activation on a phone, the Driver Portal, Assign a Bus, tenant isolation.

python e2e/suites/drivers.py [--target local]
"""
import os
import re
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ajo import Suite  # noqa: E402

from playwright.sync_api import expect  # noqa: E402

S = Suite('drivers')
T = 30_000

# ── Setup (API) ───────────────────────────────────────────────────────────
A = S.school('drv')
B = S.school('drvother')
admin = A['token']

today = date.today()
femi, _ = S.driver(admin, 'Femi', 1, activate=False, licenseExpiry=(today - timedelta(days=5)).isoformat())
gbenga, _ = S.driver(admin, 'Gbenga', 2, activate=False, licenseExpiry=(today + timedelta(days=10)).isoformat())
kemi, kemi_token = S.driver(admin, 'Kemi', 3, activate=True)

bus_free = S.ok(S.call('POST', '/buses', {'code': 'DRV-B1', 'plateNumber': f'LAG{S.k:03d}AA', 'capacity': 14}, admin))
bus_kemi = S.ok(S.call('POST', '/buses', {'code': 'DRV-B2', 'plateNumber': f'LAG{S.k:03d}BB', 'capacity': 18,
                                          'driverId': kemi['id']}, admin))

TUNDE = {'first': 'Tunde', 'last': 'Adeyemi', 'email': S.email('tunde'), 'phone': '08051112222',
         'licence': f'TUN{S.stamp % 100000:05d}', 'expiry': '2031-03-15'}
TUNDE_NAME = f"{TUNDE['first']} {TUNDE['last']}"
state = {}


def audits(action, target_id=None):
    logs = S.ok(S.call('GET', '/audit-logs', None, admin))
    return [l for l in logs if l['action'] == action and (target_id is None or l['targetId'] == target_id)]


def tunde():
    return S.ok(S.call('GET', f"/drivers/{state['tunde_id']}", None, admin))


# ── API checks ────────────────────────────────────────────────────────────

def dup_licence_api():
    st, body = S.call('POST', '/drivers', {
        'firstName': 'Dup', 'lastName': 'Licence', 'email': S.email('duplic'), 'phone': '08070009999',
        'licenseNumber': gbenga['licenseNumber'].lower(), 'licenseExpiry': '2030-01-01'}, admin)
    assert st == 409, f'duplicate licence (different case) should be 409, got {st} {body}'
    assert 'licence' in str(body).lower(), f'message should mention the licence: {body}'


def expired_licence_flagged():
    assert femi['licenseState'] == 'EXPIRED', f"expired licence should be accepted and flagged EXPIRED, got {femi['licenseState']}"
    assert gbenga['licenseState'] == 'EXPIRING_SOON', f"licence in 10 days should be EXPIRING_SOON, got {gbenga['licenseState']}"
    s = S.ok(S.call('GET', '/drivers/summary', None, admin))
    assert s['licenseExpired'] == 1 and s['licenseExpiringSoon'] == 1, f'summary licence counts wrong: {s}'


S.check('API: duplicate licence number (any case) is rejected with 409', dup_licence_api)
S.check('API: expired licence is accepted but flagged; summary counts expired / expiring soon', expired_licence_flagged)


# ── Browser ───────────────────────────────────────────────────────────────

with S.browser() as b:
    page = b.page(admin, 'MAIN_ADMIN', permissions=['clipboard-read', 'clipboard-write'])
    dialog = page.get_by_role('dialog')
    toast = page.get_by_role('status')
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

    def open_drivers():
        page.goto(S.web + '/school/drivers')
        expect(page.get_by_role('heading', name='Drivers', exact=True)).to_be_visible(timeout=60_000)
        expect(rows.first).to_be_visible(timeout=T)

    def open_details(name):
        if dialog.count():  # a previous check left a modal open
            dialog.get_by_label('Close modal').click()
        page.get_by_label('Search drivers').fill(name)
        row = rows.filter(has_text=name)
        expect(rows).to_have_count(1, timeout=T)
        row.click()
        expect(dialog.get_by_role('heading', name=name)).to_be_visible(timeout=T)

    def licence_banner():
        open_drivers()
        banner = page.get_by_role('button', name=re.compile(r'1 licence has expired and 1 expires within 30 days'))
        expect(banner).to_be_visible(timeout=T)
        banner.click()
        expect(page.get_by_label('Filter by licence')).to_have_value('EXPIRED')
        expect(rows).to_have_count(1, timeout=T)
        expect(rows.first).to_contain_text('Femi')
        expect(rows.first).to_contain_text(re.compile(r'Expired \d+ days? ago'))
        S.shot(page, 'licence-warnings')

    def add_driver_ui():
        open_drivers()
        page.get_by_role('button', name='Add Driver').first.click()
        expect(dialog.get_by_role('heading', name='Add Driver')).to_be_visible()
        dialog.get_by_label('First name').fill(TUNDE['first'])
        dialog.get_by_label('Last name').fill(TUNDE['last'])
        dialog.get_by_label('Email *').fill(TUNDE['email'])
        dialog.get_by_label('Phone *', exact=True).fill(TUNDE['phone'])
        dialog.get_by_label('Licence number').fill(TUNDE['licence'].lower())
        dialog.get_by_label('Expiry date').fill(TUNDE['expiry'])
        dialog.get_by_label('Class', exact=True).fill('E')
        dialog.get_by_role('button', name='Add & Send Invite').click()
        expect(toast).to_contain_text(re.compile(rf"{TUNDE_NAME} added as DRV-\d+\. Invitation sent to {re.escape(TUNDE['email'])}"), timeout=T)
        expect(dialog).to_have_count(0)
        found = S.ok(S.call('GET', f"/drivers?search={TUNDE['licence']}", None, admin))['data']
        assert len(found) == 1, f'expected the new driver via API search, got {found}'
        d = found[0]
        assert d['status'] == 'INVITED' and d['licenseNumber'] == TUNDE['licence'], \
            f"new driver should be INVITED with licence stored upper-case: {d['status']} {d['licenseNumber']}"
        state['tunde_id'] = d['id']
        assert audits('driver_created', d['id']), 'driver_created audit missing'

    def duplicate_email_ui():
        page.get_by_role('button', name='Add Driver').first.click()
        dialog.get_by_label('First name').fill('Second')
        dialog.get_by_label('Last name').fill('Copy')
        dialog.get_by_label('Email *').fill(TUNDE['email'].upper())
        dialog.get_by_label('Phone *', exact=True).fill('08051113333')
        dialog.get_by_label('Licence number').fill(f'DUP{S.stamp % 100000:05d}')
        dialog.get_by_label('Expiry date').fill('2030-01-01')
        dialog.get_by_role('button', name='Add & Send Invite').click()
        expect(dialog.get_by_role('alert')).to_contain_text(re.compile(r'already uses this email'), timeout=T)
        dialog.get_by_role('button', name='Cancel').click()
        expect(dialog).to_have_count(0)
        assert S.ok(S.call('GET', '/drivers/summary', None, admin))['total'] == 4, 'duplicate should not have been created'

    def list_and_search():
        open_drivers()
        expect(rows).to_have_count(4, timeout=T)
        page.get_by_label('Search drivers').fill('adeyemi')
        expect(rows).to_have_count(1, timeout=T)
        expect(rows.first).to_contain_text(TUNDE['email'])
        page.get_by_label('Search drivers').fill(TUNDE['phone'])
        expect(rows).to_have_count(1, timeout=T)
        page.get_by_label('Search drivers').fill('nobody-matches-this')
        expect(page.get_by_text('No drivers match these filters')).to_be_visible(timeout=T)
        page.get_by_label('Search drivers').fill('')
        page.get_by_label('Filter by status').select_option('ACTIVE')
        expect(rows).to_have_count(1, timeout=T)
        expect(rows.first).to_contain_text('Kemi')
        page.get_by_label('Filter by status').select_option('')
        expect(rows).to_have_count(4, timeout=T)

    def details_modal():
        open_details(TUNDE_NAME)
        expect(dialog.get_by_text('Invited', exact=True)).to_be_visible()
        expect(dialog).to_contain_text(TUNDE['email'])
        expect(dialog).to_contain_text(TUNDE['licence'])
        expect(dialog).to_contain_text(re.compile(r'Invitation sent to .* It expires on'))
        expect(dialog).to_contain_text('Valid until 15 Mar 2031')
        expect(dialog.get_by_role('link', name='Assign a Bus →')).to_be_visible()
        S.shot(page, 'driver-details')

    def edit_driver():
        dialog.get_by_role('button', name='Edit', exact=True).click()
        expect(dialog.get_by_role('heading', name='Edit Driver')).to_be_visible(timeout=T)
        dialog.get_by_label('Phone *', exact=True).fill('08059998888')
        dialog.get_by_label('Years of driving experience').fill('7')
        dialog.get_by_role('button', name='Save Changes').click()
        expect(toast).to_contain_text('Changes saved.', timeout=T)
        d = tunde()
        assert d['phone'] == '08059998888' and d['yearsOfExperience'] == 7, f"edit not saved: {d['phone']} {d['yearsOfExperience']}"
        logs = audits('driver_updated', d['id'])
        assert logs, 'driver_updated audit missing'

    def resend_invitation():
        open_details(TUNDE_NAME)
        dialog.get_by_role('button', name='Resend Invitation').click()
        expect(toast).to_contain_text(f"New invitation sent to {TUNDE['email']}.", timeout=T)
        assert audits('driver_invitation_resent', state['tunde_id']), 'driver_invitation_resent audit missing'

    def invite_link_panel():
        dialog.get_by_role('button', name='Get Invite Link').click()
        panel = dialog.get_by_role('region', name='Invite link')
        expect(panel).to_be_visible(timeout=T)
        expect(panel).to_contain_text(f"Invite link for {TUNDE['first']}")
        url = panel.get_by_label('Driver invite link').input_value()
        assert re.match(rf'^{re.escape(S.web)}/driver-invitations/[\w-]+$', url), f'unexpected invite link {url}'
        state['link1'] = url
        panel.get_by_role('button', name='Copy Link').click()
        expect(panel.get_by_role('button', name='Copied ✓')).to_be_visible()
        clip = page.evaluate('navigator.clipboard.readText()')
        assert clip == url, f'clipboard {clip!r} != link {url!r}'
        href = panel.get_by_role('link', name='Share on WhatsApp').get_attribute('href')
        assert href.startswith('https://wa.me/?text='), f'WhatsApp href {href}'
        assert url.replace(':', '%3A').replace('/', '%2F') in href, 'WhatsApp message should contain the link'
        expect(toast).to_contain_text(f"New invite link created for {TUNDE['first']}")
        S.shot(page, 'invite-link')

    def newer_link_revokes():
        dialog.get_by_role('button', name='New Invite Link').click()
        field = dialog.get_by_label('Driver invite link')
        expect(field).not_to_have_value(state['link1'], timeout=T)
        state['link2'] = field.input_value()
        old_tok = state['link1'].rsplit('/', 1)[1]
        new_tok = state['link2'].rsplit('/', 1)[1]
        st_old, _ = S.call('GET', f'/driver-invitations/{old_tok}')
        st_new, ctx = S.call('GET', f'/driver-invitations/{new_tok}')
        assert st_old == 404, f'older link should be revoked (404), got {st_old}'
        assert st_new == 200 and ctx['email'] == TUNDE['email'], f'newer link should work: {st_new} {ctx}'
        logs = audits('driver_invite_link_created', state['tunde_id'])
        assert len(logs) >= 2, f'expected 2 driver_invite_link_created audits, got {len(logs)}'
        dialog.get_by_role('button', name='Close', exact=True).click()

    def driver_accepts_on_phone():
        phone = b.page(None, mobile=True, name='driver-invite')
        phone.goto(state['link2'])
        expect(phone.get_by_role('heading', name=f"Welcome, {TUNDE['first']}")).to_be_visible(timeout=60_000)
        expect(phone.get_by_text(A['name'])).to_be_visible()
        phone.get_by_placeholder('At least 8 characters').fill('short')
        phone.get_by_placeholder('Re-enter password').fill('short')
        phone.get_by_role('button', name='Set up my account →').click()
        expect(phone.get_by_text('Password must be at least 8 characters.')).to_be_visible()
        phone.get_by_placeholder('At least 8 characters').fill('TundePass1!')
        phone.get_by_placeholder('Re-enter password').fill('TundePass1!')
        phone.get_by_role('button', name='Set up my account →').click()
        expect(phone.get_by_text("You're all set!")).to_be_visible(timeout=T)
        S.shot(phone, 'driver-activated-phone')
        d = tunde()
        assert d['status'] == 'ACTIVE' and d['hasAccount'], f"driver should be ACTIVE with an account: {d['status']}"
        login = S.ok(S.call('POST', '/auth/login', {'email': TUNDE['email'], 'password': 'TundePass1!'}))
        state['tunde_token'] = login['accessToken']
        st, _ = S.call('GET', f"/driver-invitations/{state['link2'].rsplit('/', 1)[1]}")
        assert st == 404, f'used link should no longer work, got {st}'

    def driver_portal():
        portal = b.page(state['tunde_token'], 'DRIVER', mobile=True, name='driver-portal')
        state['portal'] = portal
        portal.goto(S.web + '/driver')
        expect(portal.get_by_role('heading', name=f"Hello, {TUNDE['first']}")).to_be_visible(timeout=60_000)
        expect(portal.get_by_text(A['name'])).to_be_visible()
        expect(portal.get_by_text('No bus assigned yet')).to_be_visible()
        expect(portal.get_by_text(TUNDE['licence'])).to_be_visible()
        expect(portal.get_by_text('08059998888')).to_be_visible()
        S.shot(portal, 'driver-portal')

    def assign_bus():
        open_drivers()
        open_details(TUNDE_NAME)
        expect(dialog.get_by_text('Active', exact=True)).to_be_visible()
        expect(dialog.get_by_role('button', name='Get Invite Link')).to_have_count(0)
        dialog.get_by_role('link', name='Assign a Bus →').click()
        expect(page).to_have_url(re.compile(r'/school/routes\?tab=buses&assignDriver='), timeout=T)
        banner = page.get_by_role('region', name='Assign a bus')
        expect(banner).to_contain_text(f'Choose a bus for {TUNDE_NAME}.', timeout=60_000)
        bus_rows = page.locator('tbody tr')
        # A bus that already has a driver: preset + "replaces" warning.
        bus_rows.filter(has_text='DRV-B2').click()
        expect(dialog.get_by_role('heading', name='Edit DRV-B2')).to_be_visible(timeout=T)
        drv = dialog.get_by_label('Driver', exact=False).first
        expect(drv).to_have_value(state['tunde_id'], timeout=T)
        expect(dialog).to_contain_text(f"This replaces Kemi Driver as the driver of DRV-B2.")
        dialog.get_by_role('button', name='Cancel').click()
        expect(dialog).to_have_count(0)
        # A free bus: save assigns and ends assign mode.
        bus_rows.filter(has_text='DRV-B1').click()
        expect(dialog.get_by_role('heading', name='Edit DRV-B1')).to_be_visible(timeout=T)
        expect(dialog.get_by_label('Driver', exact=False).first).to_have_value(state['tunde_id'], timeout=T)
        dialog.get_by_role('button', name='Save Changes').click()
        expect(toast).to_contain_text(f'{TUNDE_NAME} is now the driver of DRV-B1.', timeout=T)
        expect(banner).to_have_count(0)
        expect(page).not_to_have_url(re.compile(r'assignDriver'))
        expect(bus_rows.filter(has_text='DRV-B1')).to_contain_text(TUNDE_NAME)
        bus = S.ok(S.call('GET', f"/buses/{bus_free['id']}", None, admin))
        assert bus['driverId'] == state['tunde_id'], f"DRV-B1 driver should be Tunde, got {bus['driverId']}"
        assert S.ok(S.call('GET', f"/buses/{bus_kemi['id']}", None, admin))['driverId'] == kemi['id'], 'DRV-B2 should still be Kemi’s'
        portal = state['portal']
        portal.reload()
        expect(portal.get_by_text('DRV-B1', exact=True)).to_be_visible(timeout=T)

    def suspend_reactivate():
        open_drivers()
        open_details(TUNDE_NAME)
        dialog.get_by_role('button', name='Suspend').click()
        expect(dialog).to_contain_text(f'Suspend {TUNDE_NAME}? They are signed out')
        dialog.get_by_placeholder('Reason (optional, saved in the audit log)').fill('Late twice')
        dialog.get_by_role('button', name='Suspend').click()
        expect(toast).to_contain_text(f'{TUNDE_NAME} suspended.', timeout=T)
        expect(dialog.get_by_text('Suspended', exact=True)).to_be_visible()
        st, _ = S.call('GET', '/driver-portal/me', None, state['tunde_token'])
        assert st in (401, 403), f'suspended driver should be locked out, got {st}'
        log = [l for l in audits('driver_status_changed', state['tunde_id']) if (l.get('metadata') or {}).get('to') == 'SUSPENDED']
        assert log and log[0]['metadata'].get('reason') == 'Late twice', f'suspend audit with reason missing: {log}'
        dialog.get_by_role('button', name='Reactivate').click()
        expect(toast).to_contain_text(f'{TUNDE_NAME} is active again.', timeout=T)
        expect(dialog.get_by_text('Active', exact=True)).to_be_visible()
        st, _ = S.call('GET', '/driver-portal/me', None, state['tunde_token'])
        assert st == 200, f'reactivated driver should get their portal back, got {st}'
        dialog.get_by_role('button', name='Close', exact=True).click()

    def deactivate():
        open_details('Kemi')
        dialog.get_by_role('button', name='Deactivate').click()
        expect(dialog).to_contain_text('Use this when a driver leaves your school')
        dialog.get_by_role('button', name='Deactivate').click()
        expect(toast).to_contain_text('Kemi Driver deactivated.', timeout=T)
        expect(dialog.get_by_text('Inactive', exact=True)).to_be_visible()
        expect(dialog).to_contain_text('Not on a bus. Reactivate the driver to assign one.')
        d = S.ok(S.call('GET', f"/drivers/{kemi['id']}", None, admin))
        assert d['status'] == 'INACTIVE', f"Kemi should be INACTIVE, got {d['status']}"
        bus = S.ok(S.call('GET', f"/buses/{bus_kemi['id']}", None, admin))
        assert bus['driverId'] is None, 'deactivating should remove Kemi from DRV-B2'
        st, _ = S.call('GET', '/driver-portal/me', None, kemi_token)
        assert st in (401, 403), f'deactivated driver should be locked out, got {st}'
        dialog.get_by_role('button', name='Close', exact=True).click()

    def expiring_warning():
        open_details('Gbenga')
        expect(dialog.get_by_role('alert')).to_contain_text(re.compile(r'Driver’s licence: Expires in \d+ days'), timeout=T)
        dialog.get_by_role('button', name='Close', exact=True).click()
        page.get_by_label('Search drivers').fill('')
        page.get_by_label('Filter by licence').select_option('EXPIRING_SOON')
        expect(rows).to_have_count(1, timeout=T)
        expect(rows.first).to_contain_text('Gbenga')

    chk('Licence banner counts expired / expiring licences and "Show them" filters to expired', licence_banner)
    chk('Add a driver through the modal: toast with DRV id, INVITED, licence upper-cased, audited', add_driver_ui)
    chk('Adding a driver with an email already in use shows an error and creates nothing', duplicate_email_ui)
    chk('Driver list: 4 drivers; search by name / phone; status filter; empty state', list_and_search)
    chk('Driver Details modal shows status, email, licence, invitation and Assign a Bus', details_modal)
    chk('Edit driver from the details modal saves phone + experience (audited)', edit_driver)
    chk('Resend Invitation sends a new invite (toast + audit)', resend_invitation)
    chk('Get Invite Link: panel with link, Copy Link → clipboard, WhatsApp share href', invite_link_panel)
    chk('A newer invite link revokes the older one; audited driver_invite_link_created', newer_link_revokes)
    chk('Driver opens the invite link on a phone, sets a password and becomes ACTIVE', driver_accepts_on_phone)
    chk('Driver Portal shows the driver’s profile (school, licence, phone, no bus)', driver_portal)
    chk('Assign a Bus: banner, preset driver, "This replaces …" warning, Save assigns and ends assign mode', assign_bus)
    chk('Suspend (with reason) locks the driver out; Reactivate restores access', suspend_reactivate)
    chk('Deactivate a driver: INACTIVE, removed from their bus, locked out', deactivate)
    chk('Licence expiring soon: warning in details modal and licence filter', expiring_warning)
    b.check_no_errors()


# ── Tenant isolation ──────────────────────────────────────────────────────

def tenant_isolation():
    other = B['token']
    did = state.get('tunde_id') or femi['id']
    for method, path, body in [('GET', f'/drivers/{did}', None), ('PATCH', f'/drivers/{did}', {'phone': '08000000000'}),
                               ('PATCH', f'/drivers/{did}/status', {'status': 'SUSPENDED'}),
                               ('POST', f'/drivers/{did}/invite-link', {}), ('POST', f"/drivers/{femi['id']}/resend-invitation", {})]:
        st, _ = S.call(method, path, body, other)
        assert st == 404, f'{method} {path} as another school should be 404, got {st}'
    lst = S.ok(S.call('GET', '/drivers', None, other))
    assert lst['meta']['total'] == 0, f"other school should see no drivers, sees {lst['meta']['total']}"
    st, _ = S.call('POST', '/buses', {'code': 'X1', 'plateNumber': f'OTH{S.k:03d}XX', 'capacity': 10, 'driverId': did}, other)
    assert st in (400, 404), f'other school assigning our driver to its bus should fail, got {st}'


S.check("Tenant isolation: another school's admin gets 404 on our drivers", tenant_isolation)
S.finish()
