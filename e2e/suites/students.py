"""Students: the roster module of an approved school.

Add (modal) with validation, generated student IDs, list/search/filter, edit,
status changes, transfer out, the two-step CSV import (preview → confirm),
tenant isolation and phone width.

    python e2e/suites/students.py [--target local|live] [--video]
"""
import csv
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ajo import Suite  # noqa: E402
from playwright.sync_api import expect  # noqa: E402

S = Suite('students')
T = 25_000  # UI timeout (ms)

# ── Setup ──────────────────────────────────────────────────────────────────
A = S.school('roster')   # the school under test
B = S.school('rival')    # another approved school (tenant isolation)

seed = {}
for first, last, grade in (('Amara', 'Bello', 'PRIMARY_4'), ('Chidi', 'Bello', 'JSS_1'),
                           ('Tunde', 'Adeyemi', 'JSS_1'), ('Ngozi', 'Eze', 'SS_2')):
    seed[first] = S.student(A['token'], first, last, grade=grade)
S.ok(S.call('PATCH', f"/students/{seed['Ngozi']['id']}", {'status': 'GRADUATED'}, A['token']))
rival_student = S.student(B['token'], 'Rival', 'Kid')

# CSV for the import flow: 3 valid rows, 2 invalid (bad gender; impossible date + missing first name).
CSV_PATH = os.path.join(S.out, f'roster-{S.stamp}.csv')
CSV_VALID = [('Ife', 'Okafor', '14/02/2016', 'F', 'Primary 3', '4 Herbert Macaulay Way', 'Mrs Okafor', '08031112222'),
             ('Bayo', 'Lawal', '2014-09-30', 'M', 'JSS1', '9 Murtala Muhammed Way', 'Mr Lawal', '08031113333'),
             ('Kemi', 'Afolabi', '01.05.2015', 'Female', 'Primary 4', '22 Ojuelegba Rd', 'Mrs Afolabi', '+2348031114444')]
CSV_INVALID = [('Dayo', 'Ojo', '03/03/2015', 'X', 'Primary 2', '1 Broad St', 'Mr Ojo', '08031115555'),
               ('', 'Nameless', '31/02/2015', 'M', 'Primary 2', '2 Broad St', 'Mr Nameless', '08031116666')]
with open(CSV_PATH, 'w', newline='', encoding='utf-8') as f:
    w = csv.writer(f)
    w.writerow(['First Name', 'Last Name', 'Date of Birth', 'Gender', 'Class', 'Address', 'Guardian Name', 'Guardian Phone'])
    w.writerows(CSV_VALID[:2] + CSV_INVALID[:1] + CSV_VALID[2:] + CSV_INVALID[1:])


def find(search, token=None):
    return S.ok(S.call('GET', f'/students?search={search.replace(" ", "+")}&limit=100', None, token or A['token']))['data']


# ── API checks ─────────────────────────────────────────────────────────────

def generated_ids():
    ids = [seed[n]['studentId'] for n in ('Amara', 'Chidi', 'Tunde', 'Ngozi')]
    assert all(re.fullmatch(r'AJO-\d{6}', i) for i in ids), f'IDs should look like AJO-000001: {ids}'
    nums = [int(i[4:]) for i in ids]
    assert nums == list(range(nums[0], nums[0] + 4)), f'IDs should be sequential per school: {ids}'
    assert rival_student['studentId'] == 'AJO-000001', \
        f"each school has its own counter; rival's first student is {rival_student['studentId']}"
    status, _ = S.call('PATCH', f"/students/{seed['Amara']['id']}", {'studentId': 'HACK-1'}, A['token'])
    assert status == 400, f'studentId must be immutable (400), got {status}'


def tenant_isolation():
    sid = seed['Amara']['id']
    for method, body in (('GET', None), ('PATCH', {'address': 'Hijacked'}), ('DELETE', None)):
        status, _ = S.call(method, f'/students/{sid}', body, B['token'])
        assert status == 404, f"{method} another school's student should be 404, got {status}"
    assert not find('Bello', B['token']), "rival's search must not return this school's students"
    leaked = [s for s in find(seed['Amara']['studentId'], B['token']) if s['id'] == sid]
    assert not leaked, 'searching by student ID must stay within the caller\'s school'
    status, _ = S.call('GET', f"/students/{rival_student['id']}", None, A['token'])
    assert status == 404, f'and the other way round: got {status}'
    assert S.ok(S.call('GET', f'/students/{sid}', None, A['token']))['address'] != 'Hijacked'


S.check('Student IDs are generated per school (AJO-000001…, sequential, immutable)', generated_ids)
S.check("Tenant isolation: another school's admin gets 404 on this school's students", tenant_isolation)


# ── Browser ────────────────────────────────────────────────────────────────

def no_sideways_scroll(page, where):
    w = page.evaluate('() => [document.documentElement.scrollWidth, document.body.scrollWidth, window.innerWidth]')
    assert max(w[0], w[1]) <= w[2] + 1, f'{where} scrolls sideways at 390px: scrollWidth {max(w[0], w[1])} > {w[2]}'


with S.browser() as b:
    page = b.page(A['token'], 'MAIN_ADMIN', name='admin')
    rows = page.locator('tbody tr')

    def open_roster():
        page.goto(S.web + '/school/students')
        expect(page.get_by_role('heading', name='Student Roster')).to_be_visible(timeout=T)
        expect(rows.first).to_be_visible(timeout=T)

    def row(name):
        return rows.filter(has_text=name)

    def fill_student(dlg, first, last, dob='2016-03-09', gender='Female', grade='Primary 2',
                     address='5 Akoka Rd, Yaba', guardian='Mrs Ade', phone='08035550000'):
        dlg.get_by_label('First name').fill(first)
        dlg.get_by_label('Last name').fill(last)
        dlg.get_by_label('Date of birth').fill(dob)
        dlg.get_by_label('Gender').select_option(label=gender)
        dlg.get_by_label('Class', exact=False).first.select_option(label=grade)
        dlg.get_by_label('Home address').fill(address)
        dlg.get_by_label('Parent / guardian name').fill(guardian)
        dlg.get_by_label('Parent / guardian phone').fill(phone)

    def add_via_modal():
        open_roster()
        page.get_by_role('button', name='Add Student').first.click()
        dlg = page.get_by_role('dialog')
        expect(dlg.get_by_text('A Student ID (e.g. AJO-000001) is generated automatically.')).to_be_visible(timeout=T)
        fill_student(dlg, 'Femi', 'Adebayo')
        dlg.get_by_role('button', name='Add Student').click()
        toast = page.get_by_text(re.compile(r'Femi Adebayo added as AJO-\d{6}\.'))
        expect(toast).to_be_visible(timeout=T)
        expect(dlg).to_have_count(0)
        expect(row('Femi Adebayo')).to_have_count(1, timeout=T)
        got = find('Femi Adebayo')
        assert len(got) == 1, f'expected 1 Femi Adebayo, got {len(got)}'
        s = got[0]
        assert s['classGrade'] == 'PRIMARY_2' and s['gender'] == 'FEMALE' and s['dateOfBirth'][:10] == '2016-03-09', s
        assert s['studentId'] in toast.inner_text(), 'toast should name the generated ID'
        expect(row('Femi Adebayo').get_by_text(s['studentId'])).to_be_visible()
        S.shot(page, '01-added-student')

    def validation_errors():
        open_roster()
        page.get_by_role('button', name='Add Student').first.click()
        dlg = page.get_by_role('dialog')
        dlg.get_by_role('button', name='Add Student').click()
        first = dlg.get_by_label('First name')
        assert first.evaluate('el => el.validity.valueMissing'), 'empty First name should be flagged required'
        expect(dlg, 'an empty form must not submit').to_be_visible()
        fill_student(dlg, 'Bad', 'Phone', phone='call me')
        assert dlg.get_by_label('Parent / guardian phone').evaluate('el => el.validity.patternMismatch'), \
            'a non-numeric phone should fail the pattern'
        dlg.get_by_role('button', name='Add Student').click()
        expect(dlg).to_be_visible()
        # Whitespace passes the browser's "required" but the server rejects it: its message is shown.
        fill_student(dlg, '   ', 'Spaces')
        dlg.get_by_role('button', name='Add Student').click()
        alert = dlg.get_by_role('alert')
        expect(alert).to_be_visible(timeout=T)
        expect(alert).to_contain_text(re.compile('firstName', re.I))
        S.shot(page, '02-validation-error')
        dlg.get_by_role('button', name='Cancel').click()
        expect(dlg).to_have_count(0)
        assert not find('Spaces') and not find('Phone'), 'invalid students must not be created'

    def search():
        open_roster()
        box = page.get_by_label('Search students')
        box.fill('Bello')
        expect(rows).to_have_count(2, timeout=T)
        expect(row('Amara Bello')).to_have_count(1)
        expect(row('Chidi Bello')).to_have_count(1)
        box.fill('chidi bello')
        expect(rows).to_have_count(1, timeout=T)
        box.fill(seed['Tunde']['studentId'])
        expect(rows).to_have_count(1, timeout=T)
        expect(row('Tunde Adeyemi')).to_have_count(1)
        box.fill('Nobody Here')
        expect(page.get_by_text('No students match these filters')).to_be_visible(timeout=T)
        page.get_by_role('button', name='Clear filters').click()
        expect(rows).to_have_count(5, timeout=T)

    def filters():
        open_roster()
        page.get_by_label('Filter by class').select_option(label='JSS 1')
        expect(rows).to_have_count(2, timeout=T)
        expect(row('Chidi Bello')).to_have_count(1)
        expect(row('Tunde Adeyemi')).to_have_count(1)
        page.get_by_label('Filter by class').select_option(label='All classes')
        page.get_by_label('Filter by status').select_option(label='Graduated')
        expect(rows).to_have_count(1, timeout=T)
        expect(row('Ngozi Eze').get_by_text('Graduated')).to_be_visible()
        page.get_by_label('Filter by class').select_option(label='JSS 1')
        expect(page.get_by_text('No students match these filters')).to_be_visible(timeout=T)
        page.get_by_label('Filter by status').select_option(label='All statuses')
        page.get_by_label('Filter by class').select_option(label='All classes')
        page.get_by_label('Filter by transport').select_option(label='No transport yet')
        want = S.ok(S.call('GET', '/students?transport=UNASSIGNED&limit=100', None, A['token']))['meta']['total']
        expect(rows).to_have_count(want, timeout=T)
        assert want >= 4, f'all seeded students are without transport, API says {want}'
        s = S.ok(S.call('GET', '/students/summary', None, A['token']))
        assert s['total'] == 5 and s['byStatus']['GRADUATED'] == 1, f'summary off: {s}'

    def edit():
        open_roster()
        row('Chidi Bello').get_by_role('button', name='Edit').click()
        dlg = page.get_by_role('dialog')
        expect(dlg.get_by_text(f"Student ID {seed['Chidi']['studentId']} cannot be changed.")).to_be_visible(timeout=T)
        expect(dlg.get_by_label('First name')).to_have_value('Chidi')
        dlg.get_by_label('Home address').fill('77 Herbert Macaulay Way, Yaba')
        dlg.get_by_label('Class', exact=False).first.select_option(label='JSS 2')
        dlg.get_by_role('button', name='Save Changes').click()
        expect(page.get_by_text('Changes saved.')).to_be_visible(timeout=T)
        expect(row('Chidi Bello').get_by_text('JSS 2')).to_be_visible(timeout=T)
        s = S.ok(S.call('GET', f"/students/{seed['Chidi']['id']}", None, A['token']))
        assert s['address'] == '77 Herbert Macaulay Way, Yaba' and s['classGrade'] == 'JSS_2', s
        assert s['studentId'] == seed['Chidi']['studentId']

    def status_change():
        open_roster()
        row('Amara Bello').get_by_role('button', name='Edit').click()
        dlg = page.get_by_role('dialog')
        dlg.get_by_label('Status').select_option(label='Inactive')
        dlg.get_by_role('button', name='Save Changes').click()
        expect(page.get_by_text('Changes saved.')).to_be_visible(timeout=T)
        expect(row('Amara Bello').get_by_text('Inactive')).to_be_visible(timeout=T)
        s = S.ok(S.call('GET', f"/students/{seed['Amara']['id']}", None, A['token']))
        assert s['status'] == 'INACTIVE', s['status']
        logs = S.ok(S.call('GET', '/audit-logs', None, A['token']))
        hit = [l for l in logs if l['action'] == 'student_status_changed' and l.get('targetId') == seed['Amara']['id']]
        assert hit, 'no student_status_changed audit entry'
        md = hit[0].get('metadata') or {}
        assert 'ACTIVE' in str(md) and 'INACTIVE' in str(md), f'audit metadata should have from/to: {md}'

    def transfer_out():
        open_roster()
        row('Tunde Adeyemi').click()
        dlg = page.get_by_role('dialog')
        expect(dlg.get_by_role('heading', name='Tunde Adeyemi')).to_be_visible(timeout=T)
        dlg.get_by_role('button', name='Transfer Out').click()
        dlg.get_by_role('button', name='Mark Transferred Out').click()
        expect(page.get_by_text('Tunde Adeyemi marked as transferred out.')).to_be_visible(timeout=T)
        expect(dlg.get_by_text('Transferred out')).to_be_visible()
        s = S.ok(S.call('GET', f"/students/{seed['Tunde']['id']}", None, A['token']))
        assert s['status'] == 'TRANSFERRED_OUT', f'soft delete should keep the record as TRANSFERRED_OUT: {s["status"]}'
        dlg.get_by_role('button', name='Close', exact=True).click()

    def import_preview():
        open_roster()
        page.get_by_role('button', name='Import', exact=True).click()
        dlg = page.get_by_role('dialog')
        expect(dlg.get_by_text('Click to upload or drag and drop')).to_be_visible(timeout=T)
        expect(dlg.get_by_role('button', name='Check File →')).to_be_disabled()
        dlg.locator('input[type=file]').set_input_files(CSV_PATH)
        expect(dlg.get_by_text(os.path.basename(CSV_PATH))).to_be_visible()
        dlg.get_by_role('button', name='Check File →').click()
        tile = lambda label: dlg.get_by_text(label, exact=True).locator('xpath=preceding-sibling::p')
        expect(dlg.get_by_text('Rows in file', exact=True)).to_be_visible(timeout=T)
        expect(tile('Rows in file')).to_have_text('5')
        expect(tile('Ready to import')).to_have_text('3')
        expect(tile('Rows with errors')).to_have_text('2')
        expect(tile('Possible duplicates')).to_have_text('0')
        expect(dlg.get_by_text(re.compile(r'Gender: "X" is not valid'))).to_be_visible()
        expect(dlg.get_by_text(re.compile(r'^Date of birth: "2015-02-31" is not a valid date'))).to_be_visible()
        expect(dlg.get_by_text('First name: is missing')).to_be_visible()
        for first, last, *_ in CSV_VALID:
            expect(dlg.locator('table').get_by_text(f'{first} {last}')).to_be_visible()
        assert not find('Okafor'), 'nothing may be saved before confirming'
        S.shot(page, '03-import-preview')

    def import_commit():
        dlg = page.get_by_role('dialog')
        dlg.get_by_role('button', name='Import 3 students').click()
        expect(dlg.get_by_text('Import complete')).to_be_visible(timeout=T)
        expect(dlg.get_by_text('3 students added to your roster.')).to_be_visible()
        expect(dlg.get_by_text('2 rows with errors not imported')).to_be_visible()
        dlg.get_by_role('button', name='Back to Roster').click()
        expect(page.get_by_text('3 students imported.')).to_be_visible(timeout=T)
        for first, last, *_ in CSV_VALID:
            got = find(f'{first} {last}')
            assert len(got) == 1, f'{first} {last} should be imported once, found {len(got)}'
            assert re.fullmatch(r'AJO-\d{6}', got[0]['studentId']), got[0]['studentId']
            expect(row(f'{first} {last}')).to_have_count(1, timeout=T)
        bayo = find('Bayo Lawal')[0]
        assert bayo['guardianPhone'] == '08031113333', f"guardian phone kept as written: {bayo['guardianPhone']}"
        assert bayo['classGrade'] == 'JSS_1' and bayo['gender'] == 'MALE', bayo
        assert find('Kemi Afolabi')[0]['dateOfBirth'][:10] == '2015-05-01', 'DD.MM.YYYY should parse day-first'
        assert not find('Dayo Ojo') and not find('Nameless'), 'invalid rows must not be imported'
        imports = S.ok(S.call('GET', '/students/imports', None, A['token']))
        latest = imports[0] if isinstance(imports, list) else imports['data'][0]
        assert latest['status'] == 'CONFIRMED', latest

    def phone_width():
        phone = b.page(A['token'], 'MAIN_ADMIN', mobile=True, name='phone')
        phone.goto(S.web + '/school/students')
        expect(phone.get_by_role('heading', name='Student Roster')).to_be_visible(timeout=T)
        expect(phone.locator('tbody tr').first).to_be_visible(timeout=T)
        no_sideways_scroll(phone, 'Students page')
        phone.get_by_role('button', name='Add Student').first.click()
        expect(phone.get_by_role('dialog')).to_be_visible(timeout=T)
        no_sideways_scroll(phone, 'Add Student modal')
        S.shot(phone, '04-phone-add-student')

    S.check('Add a student through the Add Student modal', add_via_modal)
    S.check('Form validation errors are shown and nothing invalid is saved', validation_errors)
    S.check('Search by name (multi-word) and by student ID', search)
    S.check('Filter by class, status and transport', filters)
    S.check('Edit a student (Student ID stays fixed)', edit)
    S.check('Status change Active → Inactive is saved and audited', status_change)
    S.check('Transfer Out from the detail view (soft delete)', transfer_out)
    S.check('CSV import: preview shows valid and invalid rows, nothing saved yet', import_preview)
    S.check('CSV import: confirming imports only the valid rows', import_commit)
    S.check('Phone width (390px): Students page and modal do not scroll sideways', phone_width)
    b.check_no_errors()

S.finish()
