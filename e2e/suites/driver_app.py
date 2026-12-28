"""Driver phone app: route map, next-stop card, Navigate, moving through stops."""
import re

from playwright.sync_api import expect

from ajo import AKOKA, SABO, YABA, Suite

S = Suite('driver_app')
X = {}
NEAR_SABO = (6.5120, 3.3712)


def setup():
    X['A'] = S.school('driveapp')['token']
    X['d'], X['D'] = S.driver(X['A'], 'Tunde', 5)
    _, X['route'] = S.bus_route(X['A'], 'AJO-31', X['d']['id'], [('Sabo', SABO), ('Yaba Bus Stop', YABA), ('Akoka', AKOKA)],
                                name='Yaba Run', morning='07:00')
    for k in ('ada', 'bayo', 'chi'):
        X[k] = S.student(X['A'], k.title())
    S.assign(X['A'], X['route'], [(X['ada'], 0), (X['bayo'], 0), (X['chi'], 2)])
S.setup('Setup: driver with a 3-stop pinned route; two children at Sabo, one at Akoka', setup)

with S.browser() as b:
    pd = b.page(X['D'], 'DRIVER', mobile=True, geo=NEAR_SABO, name='driver')
    runner = pd.get_by_role('region', name='Trip in progress')

    def home_map():
        pd.goto(S.web + '/driver')
        expect(pd.get_by_role('button', name=re.compile('Start morning trip'))).to_be_visible(timeout=30000)
        expect(pd.locator('.leaflet-container').first).to_be_visible(timeout=30000)
        S.shot(pd, 'home')
    S.check('Home: the route card shows the route map', home_map)

    def next_stop():
        pd.get_by_role('button', name=re.compile('Start morning trip')).click()
        expect(runner).to_contain_text('Yaba Run · Morning', timeout=30000)
        expect(runner).to_contain_text('Next stop · 1 of 2')
        expect(runner.get_by_role('heading', name='Sabo')).to_be_visible()
        href = runner.get_by_role('link', name='Navigate').get_attribute('href')
        assert href.startswith('https://www.google.com/maps/dir/') and f'{SABO[0]},{SABO[1]}' in href, href
        expect(runner).to_contain_text(re.compile('away'), timeout=40000)
        expect(runner.locator('.ajo-me')).to_be_visible(timeout=30000)
        pd.wait_for_timeout(2000)
        runner.screenshot(path=f'{S.out}/next-stop.png')
    S.check('Trip: map + “Next stop · 1 of 2: Sabo”, distance away, Navigate opens Google Maps to the stop', next_stop)

    def advance():
        pd.get_by_role('button', name=f"Boarded: Ada Kid{S.k}").click()
        expect(runner).to_contain_text('1 on the bus', timeout=20000)
        expect(runner.get_by_role('heading', name='Sabo')).to_be_visible()
        pd.get_by_role('button', name=f"Absent: Bayo Kid{S.k}").click()
        expect(runner.get_by_role('heading', name='Akoka')).to_be_visible(timeout=20000)
        expect(runner).to_contain_text('Next stop · 2 of 2')
        expect(runner).to_contain_text('Done (1 stop)')
        href = runner.get_by_role('link', name='Navigate').get_attribute('href')
        assert f'{AKOKA[0]},{AKOKA[1]}' in href, href
    S.check('Finishing Sabo moves the card to Akoka; Sabo goes to “Done”', advance)

    def finish():
        pd.get_by_role('button', name=f"Boarded: Chi Kid{S.k}").click()
        expect(runner).to_contain_text('Everyone’s picked up', timeout=20000)
        assert pd.evaluate('document.documentElement.scrollWidth') <= 390, 'scrolls sideways'
        runner.screenshot(path=f'{S.out}/all-picked-up.png')
        pd.get_by_role('button', name='End Trip').click()
        expect(pd.get_by_text(re.compile(r'Done at .* · 2 dropped off, 1 absent'))).to_be_visible(timeout=30000)
    S.check('All picked up → “Everyone’s picked up”; End Trip finishes the run', finish)

    b.check_no_errors()

S.finish()
