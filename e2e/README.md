# Àjò end-to-end tests

Browser + API tests that drive the real app (this backend and the `../School-Guard` frontend) the way schools, drivers and parents use it.

## Run

```bash
# Everything, on a throwaway local database (built, started and cleaned up for you)
bash e2e/run.sh local

# Only some suites, recording a video of every browser window
bash e2e/run.sh local trips notifications --video

# Against the deployed site (Render + Vercel). Test data is deleted afterwards.
bash e2e/run.sh live

# Keep a local stack running while you work on a suite
bash e2e/run.sh up          # in one terminal (stays running)
python e2e/suites/trips.py  # in another, as often as you like
bash e2e/run.sh down        # stop servers, drop the throwaway database
```

Results print as `PASS` / `FAIL` lines with a total per suite. Screenshots and videos go to `e2e/out/<suite>/`, which git ignores.

**Needs:** Node, Python 3 with `pip install playwright` and Google Chrome, the frontend repo at `../School-Guard`, and this repo's `.env`. Super Admin credentials come from `.env`, and nothing secret is written to disk or printed.

## Suites

| Suite | Covers |
|---|---|
| `access` | Registration, onboarding, approval gate (UI + API), Super Admin review, admins, audit log |
| `students` | Students module, spreadsheet import, isolation |
| `drivers` | Drivers, invitations, shareable invite link, driver activation, Assign a Bus |
| `transport` | Buses & routes, stop editor (search suggestions, map, suggested times), assigning students |
| `parents` | Parent link, self-registration, link requests, approval, parent home, suspension, isolation |
| `trips` | Starting runs, manifest, marking children, ending, cancelling, Control Tower, parent "Today" |
| `live` | GPS ingest, school live map and path, parent ETA, stale signal, location-sharing UI |
| `driver_app` | Driver phone app: route map, next-stop card, Navigate, finishing a run |
| `notifications` | Bell, trip alerts, deduplication, urgent "still on the bus", real web push to Chrome |

## Writing a suite

Copy an existing one and use the helpers in `e2e/suites/ajo.py`:

- **API:** `S.call(method, path, body, token)` returns `(status, json)`, and `S.ok(...)` asserts a success status.
- **Setup:** `S.school(tag)`, `S.driver(admin, first)` (activated through the invite link), `S.student`, `S.parent`, `S.bus_route`, `S.assign`, `S.approve_parent_requests`.
- **Checks:** register them with `S.check('what is being proven', fn)`. Use `S.setup(...)` for steps everything else depends on, and end with `S.finish()`.
- **Browser:** `with S.browser() as b:` then `page = b.page(token, 'PARENT', mobile=True, geo=(lat, lng), push=True)`.

Every account a suite creates must use `S.email(tag)`, which gives `<letters>-<digits>@example.com`. `e2e/tools/cleanup.js` only ever deletes accounts matching that pattern, created after the run started, so real accounts can never be touched.

## Notes

- Live runs are paced to stay under the API rate limits, so they're slower.
- Run suites one at a time against the local stack. The test database is remote, and parallel suites can push transactions past their 20 s timeout.
- Stop search, road routes and map tiles use public OpenStreetMap services from the browser, so a slow day there makes map checks slower.
