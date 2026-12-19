# Calendar Tools — QA Test Cases

Source: `src/mcp_gee_sweet/tools/calendar.py`

Fixtures: see [`docs/qa/setup.md`](../setup.md). Substitute your `{CALENDAR_ID}` (`TEST_CALENDAR_ID`) and `{EVENT_ID}` (`TEST_EVENT_ID`, a pre-existing event in that calendar) from `fixtures.local.md`.

> ⚠️ **Which identity these cases need.** `{CALENDAR_ID}` is a secondary calendar that `setup.md`'s seed prompt creates with `create_calendar`, so it belongs to the account that ran the setup, not to the service account. It isn't shared with the service account, and returns 404 to it (2026-09-04 and v0.9.2). So:
> - **OAuth server (e.g. `mcp-gee-sweet-oauth`, `-kai-oauth`):** run the cases as written, against `{CALENDAR_ID}` and `{EVENT_ID}`.
> - **Service-account server (e.g. `-sa`, `-kai-sa`):** `{CALENDAR_ID}` can't be used. Do what v0.9.2 did: create scratch calendars with `create_calendar` (they're owned by the service account), create the events a case needs in them, substitute those IDs for `{CALENDAR_ID}` and `{EVENT_ID}`, and delete the scratch calendars at the end. Expect these limits under the service account: inviting attendees returns 403 `forbiddenForServiceAccounts` (TC-CAL17, TC-CAL22: SKIP or run on OAuth); it has no primary calendar; and the Playwright checks can't see its calendars, since the browser is signed in as the fixture owner, so those cases are API-only.

> **Service account note:** the service account must have been added to each calendar via `calendarList().insert()` before it can read or write events. `list_calendars` only returns calendars the service account has explicitly subscribed to — it will not see calendars shared with the owning user's personal account. See `docs/project_calendar_setup.md` in memory.

---

## `list_calendars`

### TC-CAL01: Returns subscribed calendars

**Prompt**
> "List all calendars I have access to"

**Checks**
- Returns at least one calendar
- Each item has `id`, `summary`, `time_zone`, `access_role`, `primary`
- The service account's own calendar (or the primary shared calendar) is present

**Result (2026-08-18) ✅** — PR #625 (issue #466) refactor round: `list_calendars` now routes through the shared `_get_cached_calendar_list` helper. Called live; returned 11 calendars, each with `id`/`summary`/`time_zone`/`access_role`/`primary` populated, one entry with `primary: true`. Output shape unchanged from pre-refactor. `list_events`/`get_event`/`list_all_events` (also touched by this PR's `_shape_event` extraction) were spot-checked live in the same round with matching, unchanged output shapes — see PR comment for the round's full write-up.

**Result (2026-09-04) ✅ PASS**
list_calendars returned [] initially (SA has zero subscriptions); after create_calendar it returns 1 entry with id/summary/time_zone/access_role/primary. Fixture {CALENDAR_ID} not shared with SA so used SA-owned cal.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kit`: After `refresh_cache` (the first call returned a cached result from another server): `list_calendars` returned 3 calendars including the primary and `mcp-gee-sweet-qa`, each with id/summary/time_zone/access_role/primary. The service-account run (kai-sa) had no subscribed calendars.

**Result (2026-10-20) ✅ PASS — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-oauth` (OAuth): 3 calendars, each with id, summary, time_zone, access_role, primary; fixture calendar listed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — 3 calendars (primary, Holidays in United States, fixture `mcp-gee-sweet-qa`), each with id/summary/time_zone/access_role/primary.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `list_calendars` returned 4 calendars (primary, Holidays in United States, fixture `mcp-gee-sweet-qa`, and the new `QA-anky-J-lifecycle-test`), each with id/summary/time_zone/access_role/primary.

---

### TC-CAL02: primary flag

**Prompt**
> "List calendars and tell me which one is marked as primary"

**Checks**
- Exactly one calendar has `primary: true`
- All others have `primary: false`
- 🔍 **Service account note:** service accounts may have no primary calendar — `primary` may be `false` on all entries; note what is observed

**Result (2026-09-04) ✅ PASS**
No calendar has primary:true; SACAL primary:false. Matches 🔍 SA note "service accounts may have no primary calendar".

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — exactly one entry (the account's own calendar) has `primary: true`; the other two `false`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — exactly one entry (the account's own calendar) `primary: true`; all others `false`.

---

### TC-CAL03: Cache hit on second call

**Prompt** (run twice)
> "List my calendars again"

**Checks**
- Second call returns same results
- Logs show `Calendar list cache hit`

**Result (2026-09-04) ✅ PASS**
Two list_calendars calls returned byte-identical results. Cache-hit log not observable from this harness.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-10-20) ✅ PASS — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-oauth` (OAuth): `Cached calendar list (3 entries)`, then `Calendar list cache hit`, same 3 calendars.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — second call returned identical 3 entries; `/tmp/mcp-gee-sweet.log` shows `Cached calendar list (3 entries)` at 20:23:42 then `Calendar list cache hit` at 20:23:58.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — second call returned identical 4 entries; log shows `Cached calendar list (4 entries)` (15:17:32) then `Calendar list cache hit` (15:17:35, 0.000s).

---

### TC-CAL04: Empty subscription list

**Setup:** a service account with no calendar subscriptions

**Prompt**
> "List all calendars"

**Checks**
- Returns `[]` — not an error
- 🔍 **Hard to test without a fresh service account** — note if observed

**Result (2026-09-04) ✅ PASS**
First-ever list_calendars (before any subscription) returned {"result":[]} — empty list, not an error. Matches TC-CAL04 (normally hard to test).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, Aziz on `sa`** — The service account has no calendar subscriptions: `list_calendars()` → `{"result": []}`, not an error. (Shard S2's OAuth account always has its primary calendar.)

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard M on `mcp-gee-sweet-sa`** — `list_calendars()` → `{"result":[]}`: an empty list, not an error. Read-only.

---

## `get_calendar`

### TC-CAL05: Valid calendar ID

**Prompt**
> "Get the details for calendar {CALENDAR_ID}"

**Checks**
- Returns `id`, `summary`, `description`, `time_zone`, `access_role`, `primary`
- `time_zone` is a valid IANA name (e.g. `America/Los_Angeles`)
- No `error` field

**Result (2026-09-04) ✅ PASS**
No (shape matches)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — fixture calendar: id, summary `mcp-gee-sweet-qa`, description, time_zone `America/Los_Angeles`, access_role owner, primary false; no error.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — fixture calendar: id, summary `mcp-gee-sweet-qa`, description, time_zone `America/Los_Angeles`, access_role owner, primary false; no error.

---

### TC-CAL06: calendar_id='primary'

**Prompt**
> "Get the calendar details for 'primary'"

**Checks**
- Returns calendar metadata for the service account's primary calendar
- 🔍 **Service account note:** service accounts may not have a primary calendar — if so, expect `{"error": ...}`; note the actual response

**Result (2026-09-04) ✅ PASS**
get_calendar('primary') -> {"error":"HttpError 404 ... notFound"}. Matches 🔍 SA note "service accounts may not have a primary calendar; expect error".

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — returned the account's primary calendar metadata (`primary: true`, time_zone UTC, description null).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — returned the account's primary calendar metadata (`primary: true`, time_zone UTC, description null).

---

### TC-CAL07: Cache hit on second call

**Prompt** (run twice)
> "Get calendar {CALENDAR_ID} again"

**Checks**
- Second call returns same result
- Logs show `Calendar cache hit: {CALENDAR_ID}`

**Result (2026-09-04) ✅ PASS**
Two get_calendar calls on SACAL returned identical results. Cache-hit log not observable. Fixture-ID variant 404s under SA.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — identical result on second call; log shows `Cached calendar <fixture id>` then `Calendar cache hit: <fixture id>` (20:24:03).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — identical result on the second call; log `Cached calendar <fixture id>` (15:17:50) then `Calendar cache hit: <fixture id>` (15:17:56). (A first attempt re-fetched because an intervening `create_calendar` correctly invalidated all calendar entries.)

---

### TC-CAL08: Non-existent calendar ID

**Prompt**
> "Get the calendar with ID 'totally-invalid-cal-id@example.com'"

**Checks**
- Returns `{"error": "..."}` — not a top-level exception
- Error message is from the Calendar API

**Result (2026-09-04) ✅ PASS**
get_calendar('totally-invalid-cal-id@example.com') -> {"error":"<HttpError 404 ... 'reason': 'notFound' ...>"}, not a top-level exception.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `{"error": "<HttpError 404 ... calendarList/totally-invalid-cal-id%40example.com ... notFound>"}`, not an exception.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `{"error": "<HttpError 404 ... calendarList/totally-invalid-cal-id%40example.com ... notFound>"}`, not an exception.

---

## `create_calendar`

### TC-CAL44: Create a secondary calendar ⚠️ destructive

**Prompt**
> "Create a new calendar called 'mcp-gee-sweet-qa-lifecycle-test' with description 'QA scratch calendar' and timezone 'America/Los_Angeles'"

**Checks**
- Returns `id`, `summary`, `description`, `time_zone`
- `summary` is `mcp-gee-sweet-qa-lifecycle-test`
- `time_zone` is `America/Los_Angeles`
- The new calendar appears in a follow-up `list_calendars` call (cache invalidated)

**Result (2026-07-05) ✅** — Created via OAuth; response had `summary`, `description`, and `time_zone: "America/Los_Angeles"` exactly as requested. Confirmed present in a follow-up `list_calendars` call.

**Result (2026-09-04) ✅ PASS**
create_calendar -> id, summary=mcp-gee-sweet-qa-lifecycle-test, description="QA scratch calendar", time_zone=America/Los_Angeles. Appeared in follow-up list_calendars (cache invalidated). SA CAN own calendars. SACAL id b9e74820...a4313@group.calendar.google.com

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — returned id, summary `mcp-gee-sweet-qa-lifecycle-test`, description `QA scratch calendar`, time_zone `America/Los_Angeles`; present in the follow-up `list_calendars`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `create_calendar("QA-anky-J-lifecycle-test", "QA scratch calendar", "America/Los_Angeles")` returned id, that summary, description and time_zone; present in the follow-up `list_calendars`.

---

### TC-CAL45: Create with only summary

**Prompt**
> "Create a new calendar called 'mcp-gee-sweet-qa-minimal'"

**Checks**
- Succeeds with only `summary` provided
- `description` is `null`/absent
- `time_zone` reflects the account default

**Result (2026-07-05) ✅** — Created with only `summary` provided. `description: null`. `time_zone: "UTC"` (account default rather than the creator's local timezone — noted for documentation purposes). Confirmed present in a follow-up `list_calendars` call.

**Result (2026-09-04) ✅ PASS**
create_calendar summary-only -> id, summary=mcp-gee-sweet-qa-minimal, description=null, time_zone="UTC" (account default). MINCAL id 41a5983c...30c1@group.calendar.google.com

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — summary-only create succeeded, description null, time_zone `UTC` (account default); present in follow-up list.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `QA-anky-J-minimal` created with summary only: description null, time_zone `UTC` (account default); present in follow-up list (5 entries).

---

## `update_calendar`

### TC-CAL46: Rename and change timezone ⚠️ destructive

**Setup:** use the calendar created in TC-CAL44

**Prompt**
> "Update calendar 'mcp-gee-sweet-qa-lifecycle-test' — rename it to 'mcp-gee-sweet-qa-renamed' and set its timezone to 'America/New_York'"

**Checks**
- `summary` is `mcp-gee-sweet-qa-renamed`
- `time_zone` is `America/New_York`
- `description` unchanged from TC-CAL44
- `get_calendar` on the same ID reflects the new values

**Result (2026-07-05) ✅** — Patched with `summary: "mcp-gee-sweet-qa-renamed"` and `timezone: "America/New_York"`. Response reflected both changes; `description` unchanged from TC-CAL44 (`"QA scratch calendar"`).

**Result (2026-09-04) ✅ PASS**
update_calendar summary+timezone on SACAL -> summary=mcp-gee-sweet-qa-renamed, time_zone=America/New_York, description unchanged. get_calendar confirms new values.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — response summary `mcp-gee-sweet-qa-renamed`, time_zone `America/New_York`, description unchanged; `get_calendar` reflects both.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — on the CAL44 calendar: response summary `QA-anky-J-renamed`, time_zone `America/New_York`, description `QA scratch calendar` unchanged; `get_calendar` reflects both.

---

### TC-CAL47: Change color only ⚠️ destructive

**Setup:** use the calendar from TC-CAL44/46

**Prompt**
> "Change the color of calendar 'mcp-gee-sweet-qa-renamed' to color ID '5'"

**Checks**
- `color_id` in the response is `5`
- `summary`/`description`/`time_zone` unchanged (verify with `get_calendar`)
- Confirms the color patch goes through `calendarList().patch()`, not `calendars().patch()`

**Result (2026-07-05) ✅** — Patched `color_id="5"` only (no summary/description/timezone). Response had `color_id: "5"` with `summary`, `description`, `time_zone` all unchanged from TC-CAL46 — confirms the tool fell back to `calendars().get()` for the base fields and routed color through `calendarList().patch()`.

**Result (2026-09-04) ✅ PASS**
update_calendar color_id="5" only -> response color_id="5"; summary/description/time_zone unchanged from CAL46. Color routed via calendarList().patch().

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — response `color_id: "5"`, summary/description/time_zone unchanged (confirmed with `get_calendar`). Routing confirmed by source read: color goes through `calendarList().patch()`, base fields via `calendars().get()` when no other field is given.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `update_calendar(color_id="5")` → `color_id: "5"`, summary/description/time_zone unchanged (confirmed by `get_calendar`). Routing confirmed by source read (`calendar.py` ~l.365-386): color goes through `calendarList().patch()`, base fields through `calendars().get()` when no other field is given.

---

### TC-CAL48: No fields provided

**Prompt**
> "Update calendar {CALENDAR_ID} with no changes — just fetch its current state through update_calendar"

**Checks**
- Returns current calendar metadata unchanged
- `color_id` is `null` (no color patch attempted)
- No API error

**Result (2026-07-05) ✅** — Called with `calendar_id="primary"` and no other fields. Returned the account's real primary calendar summary/timezone unchanged, `color_id: null`. Confirms the no-op path uses `calendars().get()` without issuing any patch.

**Result (2026-09-04) ✅ PASS**
update_calendar with no fields on SACAL -> current metadata unchanged, color_id=null (no-op path uses calendars().get(), no patch), no API error.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — on the fixture calendar: current metadata unchanged, `color_id: null`, no error.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — on the fixture calendar: current metadata unchanged, `color_id: null`, no error.

---

### TC-CAL49: Non-existent calendar ID

**Prompt**
> "Update calendar 'totally-invalid-cal-id@example.com' — rename it to 'Nope'"

**Checks**
- Returns `{"error": "..."}` — not a top-level exception

**Result (2026-07-05) ✅** — Returned `{"error": "<HttpError 404 ... 'reason': 'notFound' ...>"}`. No exception raised.

**Result (2026-09-04) ✅ PASS**
update_calendar on invalid ID -> {"error":"<HttpError 404 ... notFound ...>"}, no top-level exception.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `{"error": "<HttpError 404 ... notFound>"}`, not an exception.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `{"error": "<HttpError 404 ... calendars/totally-invalid-cal-id%40example.com ... notFound>"}`, not an exception.

---

## `delete_calendar`

### TC-CAL50: Delete a calendar ⚠️ destructive

**Setup:** use the calendar created in TC-CAL44 (after TC-CAL46/47 updates)

**Prompt**
> "Delete the calendar 'mcp-gee-sweet-qa-renamed'"

**Checks**
- Returns `{"calendar_id": "...", "action": "deleted"}`
- Calendar no longer appears in a follow-up `list_calendars` call
- `get_calendar` on the deleted ID returns an error

**Result (2026-07-05) ✅** — Returned `{"calendar_id": "...", "action": "deleted"}`. Confirmed absent from a follow-up `list_calendars` call. `get_calendar` on the deleted ID returned a 404 `notFound` error.

**Result (2026-09-04) ✅ PASS**
delete_calendar SACAL -> {"calendar_id":...,"action":"deleted"}. Absent from follow-up list_calendars (now []). get_calendar on deleted ID -> HttpError 404 notFound.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `{"calendar_id": ..., "action": "deleted"}`; absent from follow-up `list_calendars`; `get_calendar` on it → 404 notFound error.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `QA-anky-J-renamed` → `{"calendar_id": ..., "action": "deleted"}`; absent from follow-up `list_calendars` (back to the original 3); `get_calendar` on it → 404 notFound error.

---

### TC-CAL51: Delete the minimal test calendar ⚠️ destructive

**Setup:** use the calendar created in TC-CAL45

**Prompt**
> "Delete the calendar 'mcp-gee-sweet-qa-minimal'"

**Checks**
- Returns `{"calendar_id": "...", "action": "deleted"}`
- Cleans up the fixture so it doesn't linger in the account's calendar list

**Result (2026-07-05) ✅** — Returned `{"calendar_id": "...", "action": "deleted"}`. Confirmed removed from the account's `list_calendars` output alongside TC-CAL50's cleanup.

**Result (2026-09-04) ✅ PASS**
delete_calendar MINCAL -> {"calendar_id":...,"action":"deleted"}. list_calendars now [] — fixture cleaned up.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `{"calendar_id": ..., "action": "deleted"}`; list back to the original 3 calendars.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `QA-anky-J-minimal` (after CAL59/CAL79 used it) → `{"calendar_id": ..., "action": "deleted"}`; list back to the original 3 calendars.

---

### TC-CAL52: Non-existent calendar ID

**Prompt**
> "Delete the calendar 'totally-invalid-cal-id@example.com'"

**Checks**
- Returns `{"error": "..."}` — not a top-level exception
- No side effects

**Result (2026-07-05) ✅** — Returned `{"error": "<HttpError 404 ... 'reason': 'notFound' ...>"}`. No side effects.

**Result (2026-09-04) ✅ PASS**
delete_calendar 'totally-invalid-cal-id@example.com' -> {"error":"<HttpError 404 ... notFound ...>"}, not a top-level exception, no side effects.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `{"error": "<HttpError 404 ... notFound>"}`, no side effects.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `{"error": "<HttpError 404 ... notFound>"}`, no side effects.

---

## `add_calendar_to_list`

> **Note on test targets:** subscribing/unsubscribing only makes sense for a calendar you don't own — Google's API rejects unsubscribing from a calendar you're the owner of (see TC-CAL59). Public holiday calendars (e.g. `en.japanese#holiday@group.v.calendar.google.com`, `en.canadian#holiday@group.v.calendar.google.com`) are convenient, safe, reversible targets: not owned by any test account, freely subscribable, and already used elsewhere in this account for `en.usa#holiday@group.v.calendar.google.com`.

### TC-CAL53: Subscribe to an existing calendar ⚠️ destructive

**Setup:** a public calendar not currently in your list, e.g. `en.japanese#holiday@group.v.calendar.google.com` (Holidays in Japan)

**Prompt**
> "Subscribe me to calendar 'en.japanese#holiday@group.v.calendar.google.com'"

**Checks**
- Returns `id`, `summary`, `time_zone`, `access_role`, `primary`, `color_id`
- Calendar now appears in a follow-up `list_calendars` call (cache invalidated)

**Result (2026-07-05) ✅** — Response had `summary: "Holidays in Japan"`, `access_role: "reader"`, `color_id: "8"` (Google's default color for this public calendar). Confirmed present in a follow-up `list_calendars` call.

**Result (2026-09-04) ✅ PASS**
add_calendar_to_list en.japanese#holiday -> id/summary="Holidays in Japan"/time_zone/access_role="reader"/primary=false/color_id="8". Present in follow-up list_calendars.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — Holidays in Japan: id/summary/time_zone/access_role `reader`/primary false/color_id `8`; present in follow-up `list_calendars`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — Holidays in Japan: id/summary/time_zone UTC/access_role `reader`/primary false/color_id `8`; present in follow-up `list_calendars`.

---

### TC-CAL54: Subscribe with a color ⚠️ destructive

**Setup:** another public calendar not yet in your list, e.g. `en.canadian#holiday@group.v.calendar.google.com` (Holidays in Canada)

**Prompt**
> "Subscribe me to calendar 'en.canadian#holiday@group.v.calendar.google.com' with color ID '7'"

**Checks**
- `color_id` in the response is `7`
- Calendar appears in `list_calendars`

**Result (2026-07-05) ✅** — Response had `color_id: "7"` and `summary: "Holidays in Canada"`. Confirmed present in `list_calendars`.

**Result (2026-09-04) ✅ PASS**
add_calendar_to_list en.canadian#holiday color_id="7" -> color_id="7", summary="Holidays in Canada". Present in list_calendars.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — Holidays in Canada with `color_id: "7"`; present in `list_calendars`. (Both holiday subscriptions removed again at the end of CAL57.)

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — Holidays in Canada with `color_id: "7"`; present in `list_calendars`.

---

### TC-CAL55: Non-existent calendar ID

**Prompt**
> "Subscribe me to calendar 'totally-invalid-cal-id@example.com'"

**Checks**
- Returns `{"error": "..."}` — not a top-level exception
- No entry added to the calendar list

**Result (2026-07-05) ✅** — Returned `{"error": "<HttpError 404 ... 'reason': 'notFound' ...>"}`.

**Result (2026-09-04) ✅ PASS**
add_calendar_to_list invalid ID -> {"error":"<HttpError 404 ... notFound ...>"}, no top-level exception; no entry added.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `{"error": "<HttpError 404 ... notFound>"}`; follow-up list had no such entry.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `{"error": "<HttpError 404 ... calendarList ... notFound>"}`; follow-up list had no such entry.

---

## `remove_calendar_from_list`

### TC-CAL56: Unsubscribe from a calendar ⚠️ destructive

**Setup:** use the calendar subscribed to in TC-CAL53

**Prompt**
> "Remove calendar 'en.japanese#holiday@group.v.calendar.google.com' from my calendar list"

**Checks**
- Returns `{"calendar_id": "...", "action": "removed_from_list"}`
- Calendar no longer appears in a follow-up `list_calendars` call

**Result (2026-07-05) ✅** — Returned `{"calendar_id": "en.japanese#holiday@group.v.calendar.google.com", "action": "removed_from_list"}`. Confirmed absent from a follow-up `list_calendars` call (the still-subscribed "Holidays in Canada" from TC-CAL54 remained, confirming only the targeted subscription was removed).

**Result (2026-09-04) ✅ PASS**
remove_calendar_from_list en.japanese#holiday -> {"calendar_id":...,"action":"removed_from_list"}. Absent from follow-up list_calendars; Canada subscription retained.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `{"calendar_id": "en.japanese#holiday@...", "action": "removed_from_list"}`; absent from follow-up list, Canada still present.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `{"calendar_id": "en.japanese#holiday@...", "action": "removed_from_list"}`; absent from follow-up list, Canada still present.

---

### TC-CAL57: Unsubscribing does not delete the calendar ⚠️ destructive

**Setup:** the calendar removed from the list in TC-CAL56

**Prompt**
> "Subscribe me again to calendar 'en.japanese#holiday@group.v.calendar.google.com'"

**Checks**
- `add_calendar_to_list` succeeds and returns the same `summary` as TC-CAL53
- Confirms `remove_calendar_from_list` only removed the subscription — the underlying calendar was never affected and is still fully subscribable

**Result (2026-07-05) ✅** — Re-subscribed successfully; response had the identical `summary: "Holidays in Japan"` as TC-CAL53. Confirms `remove_calendar_from_list` does not touch the calendar resource itself.

**Result (2026-09-04) ✅ PASS**
Re-subscribed to en.japanese#holiday -> identical summary "Holidays in Japan". Confirms remove_calendar_from_list left calendar resource untouched.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — re-subscribe succeeded with identical summary `Holidays in Japan`. Then unsubscribed Japan and Canada to restore the account's list.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — re-subscribe succeeded with identical summary `Holidays in Japan`. Then unsubscribed Japan and Canada; account list restored to its original 3.

---

### TC-CAL58: Non-existent calendar ID

**Prompt**
> "Remove calendar 'totally-invalid-cal-id@example.com' from my calendar list"

**Checks**
- Returns `{"error": "..."}` — not a top-level exception
- No side effects

**Result (2026-07-05) ✅** — Returned `{"error": "<HttpError 404 ... 'reason': 'notFound' ...>"}`.

**Result (2026-09-04) ✅ PASS**
remove_calendar_from_list invalid ID -> {"error":"<HttpError 404 ... notFound ...>"}, no top-level exception, no side effects.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `{"error": "<HttpError 404 ... notFound>"}`, no side effects.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `{"error": "<HttpError 404 ... notFound>"}`, no side effects.

---

### TC-CAL59: Cannot unsubscribe from a calendar you own

**Setup:** a calendar owned by the authenticated user (e.g. a fresh calendar from `create_calendar`)

**Prompt**
> "Remove calendar {OWNED_CALENDAR_ID} from my calendar list"

**Checks**
- Returns `{"error": "..."}` — not a top-level exception
- The error message is actionable and names `delete_calendar` as the correct tool — `remove_calendar_from_list` detects the `cannotUnsubscribeFromOwnedCalendar` reason specifically and substitutes a friendly message instead of passing through the raw `HttpError` repr

**Result (2026-07-05) ✅** — First pass (before the friendly-message special-case was added) returned the raw passthrough: `{"error": "<HttpError 403 ... 'reason': 'cannotUnsubscribeFromOwnedCalendar', 'message': 'The data owner of a calendar cannot remove such a calendar from their calendar list.' ...>"}`. After adding the special-case (reviewer feedback on #269), re-ran against a freshly created owned calendar and got `{"error": "Google does not allow removing a calendar you own from your own calendar list (reason: cannotUnsubscribeFromOwnedCalendar). Use delete_calendar instead to permanently delete it."}` — confirms the friendlier message is live and correctly names the fix.

**Result (2026-10-05) ✅ PASS** (PR #912 round 2, Kit). Regression check after `remove_calendar_from_list` moved onto the shared `_http_error_has_reason`, which matches the quoted reason. On a freshly created owned calendar it still returns the `cannotUnsubscribeFromOwnedCalendar` message naming `delete_calendar`.

**Result (2026-09-04) ✅ PASS**
remove_calendar_from_list on SA-owned MINCAL -> {"error":"Google does not allow removing a calendar you own from your own calendar list (reason: cannotUnsubscribeFromOwnedCalendar). Use delete_calendar instead to permanently delete it."} — friendly, actionable, names delete_calendar.

**Result (2026-10-12) ✅ PASS** (PR #1011 round 1, Sky, against `1a8053e` after a fresh reconnect). Regression check after `remove_calendar_from_list` moved onto the shared `http_error_has_reason` in `tools/http_errors.py` (#916). On a freshly created owned calendar it still returns the `cannotUnsubscribeFromOwnedCalendar` message naming `delete_calendar`.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — on the fresh `mcp-gee-sweet-qa-minimal` calendar: `{"error": "Google does not allow removing a calendar you own ... (reason: cannotUnsubscribeFromOwnedCalendar). Use delete_calendar instead ..."}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — on the fresh `QA-anky-J-minimal`: `{"error": "Google does not allow removing a calendar you own from your own calendar list (reason: cannotUnsubscribeFromOwnedCalendar). Use delete_calendar instead to permanently delete it."}`.

---

## `list_calendar_acl`

### TC-CAL60: List ACL rules on a calendar

**Prompt**
> "List the access control rules for calendar {CALENDAR_ID}"

**Checks**
- Returns a list with at least one rule (typically the owner's own `user` rule with `role: owner`)
- Each item has `id`, `role`, `scope_type`, `scope_value`

**Result:** PASS (live, disposable calendar, 2026-07-29). Re-verified PASS (live, 2026-08-16, PR #612 issue #460) — returned 4 rules on `qa-owner@example.com`, each with all four fields.

**Result (2026-09-04) ✅ PASS**
No (same shape, different rule count since real fixture is narrowly shared)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — fixture calendar: 2 rules (primary-owner `user:<calendar id>` and the account's `user:` owner rule), each with id/role/scope_type/scope_value.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — fixture calendar: 2 rules (primary-owner `user:<calendar id>` and `user:<account>`), both owner, each with id/role/scope_type/scope_value.

---

### TC-CAL61: Non-existent calendar ID

**Prompt**
> "List the ACL rules for calendar 'totally-invalid-cal-id@example.com'"

**Checks**
- Returns `[{"error": "..."}]` — not a top-level exception

**Result:** PASS (live, 2026-07-29). Re-verified PASS (live, 2026-08-16, PR #612 issue #460) — invalid ID against the now-paginated tool still returns `[{"error": "<HttpError 404 ...>"}]`, not a top-level exception.

**Result (2026-09-04) ✅ PASS**
list_calendar_acl(invalid id) -> [{"error":"<HttpError 404 ... notFound ...>"}], not a top-level exception.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `[{"error": "<HttpError 404 ... notFound>"}]`, not an exception.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `[{"error": "<HttpError 404 ... acl?maxResults=250 ... notFound>"}]`, not an exception.

---

### TC-CAL76: Pagination — a calendar with more ACL rules than one page must not be truncated (issue #460)

**Setup:** requires a calendar with more than one page of ACL rules (Calendar API pages `acl().list()` at up to 100 items per page). If no such fixture calendar exists in this account, SKIP and record as environmental — this behavior is covered by `tests/test_calendar.py::TestListCalendarAcl::test_follows_next_page_token_across_pages` at the unit level, which mocks two pages directly.

**Prompt**
> "List the access control rules for calendar {MANY_RULES_CALENDAR_ID}"

**Checks**
- Call `list_calendar_acl(calendar_id="{MANY_RULES_CALENDAR_ID}")`
- The returned list's length matches the calendar's actual total rule count (cross-check against the Google Calendar sharing UI or `gcloud`/API count), not capped at 100
- No duplicate `id` values across the returned list (would indicate a page was re-fetched instead of advancing `pageToken`)

**Result:** SKIP (environmental, 2026-08-16, PR #612) — no calendar in this account's fixture set has more than one page (100+) of ACL rules; `list_calendars` shows only a handful of personal/family calendars with at most a few shares each. Covered at the unit level by `tests/test_calendar.py::TestListCalendarAcl::test_follows_next_page_token_across_pages`, confirmed passing (`uv run python -m pytest tests/test_calendar.py -k TestListCalendarAcl` — 3 passed; full file — 74 passed).

**Result (2026-09-04) ⏭️ SKIP**
No calendar in reach has 100+ ACL rules (SA owns 2 fresh calendars only). Covered by unit test test_calendar.py::TestListCalendarAcl::test_follows_next_page_token_across_pages. Same as prior runs.

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
No calendar with 100+ ACL rules; the unit test passes.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — environmental: no calendar with 100+ ACL rules. Unit test `test_follows_next_page_token_across_pages` passes (`tests/test_calendar.py`, 104 passed).

**Result (2026-12-05) ⏭️ SKIP — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — environmental: no calendar with 100+ ACL rules. Unit test `test_follows_next_page_token_across_pages` passes (`tests/test_calendar.py` full file: 106 passed).

---

## `add_calendar_acl`

### TC-CAL62: Add a reader rule for a user ⚠️ destructive

**Setup:** a calendar you own (e.g. from `create_calendar`) and an email address not already on its ACL, e.g. `test@example.com`

**Prompt**
> "Grant reader access to test@example.com on calendar {CALENDAR_ID}"

**Checks**
- Returns `id` in the form `user:test@example.com`, `role: "reader"`, `scope_type: "user"`, `scope_value: "test@example.com"`
- The rule appears in a follow-up `list_calendar_acl` call

**Cleanup:** remove the rule via `remove_calendar_acl` if not reused by TC-CAL67.

**Result:** PASS (live, 2026-07-29).

**Result (2026-09-04) ✅ PASS**
No

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — on the scratch lifecycle calendar (`send_notifications=false`): `{"id": "user:test@example.com", "role": "reader", "scope_type": "user", "scope_value": "test@example.com"}`; appeared in follow-up `list_calendar_acl`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — on the scratch lifecycle calendar (`send_notifications=false`): `{"id": "user:test@example.com", "role": "reader", "scope_type": "user", "scope_value": "test@example.com"}`; appeared in the follow-up `list_calendar_acl`.

---

### TC-CAL63: Add a public (default-scope) rule ⚠️ destructive

**Setup:** a disposable test calendar (e.g. from `create_calendar`) — do not use a real personal calendar, since `scope_type='default'` makes the calendar's free/busy or event details public on the internet

**Prompt**
> "Make calendar {TEST_CALENDAR_ID} publicly readable for free/busy using scope_type 'default' and role 'freeBusyReader', with no scope_value"

**Checks**
- Returns `scope_type: "default"`, `role: "freeBusyReader"`
- `id` is `"default"`
- `scope_value` is not required when `scope_type='default'`

**Result:** PASS with a corrected expectation (live, 2026-07-29) — the live API returns `scope_value: "__public_principal__@public.calendar.google.com"` for a default-scope rule, not `null` as originally written here. That's a Calendar API quirk (its documented sentinel for the public principal), not a tool defect — `add_calendar_acl`'s own docstring never promises a `null`/omitted `scope_value` for `default`, only that `scope_value` isn't *required* as an input, which held. Corrected the check above to drop the `scope_value: null` claim.

**Result (2026-09-04) ✅ PASS**
add_calendar_acl freeBusyReader/default, no scope_value on SACAL -> id="default", role=freeBusyReader, scope_type=default, scope_value="__public_principal__@public.calendar.google.com" (documented API sentinel; matches corrected expectation). Rule removed in cleanup.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — scratch calendar: id `default`, role `freeBusyReader`, scope_type `default`, scope_value the API's `__public_principal__@public.calendar.google.com` sentinel; no scope_value needed. Removed in CAL67 cleanup.

**Result (2026-12-05) ⏭️ SKIP — refused by session safety check, deferred to Aziz** — exact call: `add_calendar_acl(calendar_id=<QA-anky-J-renamed scratch cal>, role="freeBusyReader", scope_type="default", send_notifications=false)` was denied by the auto-mode classifier ("Undermining Oversight"). Not retried. (The approval names an anyone-with-link reader share, but a public calendar rule may not read as covered.)

**Result (2026-12-06) ✅ PASS — ankylosaurus release pass, Aziz on `mcp-gee-sweet-kai-oauth`** — throwaway calendar from `create_calendar`; `add_calendar_acl(role=freeBusyReader, scope_type=default, no scope_value, send_notifications=false)` → `id: "default"`, `role: "freeBusyReader"`, `scope_type: "default"` (Google fills `scope_value` with its public principal). Rule removed, calendar deleted.

---

### TC-CAL77: scope_value rejected when scope_type is 'default' (issue #458)

**Prompt**
> "Add a calendar ACL rule on {CALENDAR_ID} with role 'freeBusyReader', scope_type 'default', and scope_value 'someone@example.com'"

**Checks**
- Call `add_calendar_acl(calendar_id="{CALENDAR_ID}", role="freeBusyReader", scope_type="default", scope_value="someone@example.com")`
- Returns `{"error": "..."}` naming `scope_value` and `'default'` — not a silently-accepted rule with the value ignored (the prior behavior)
- No new rule appears in a follow-up `list_calendar_acl` call

**Result:** PASS (live, 2026-08-16) — `add_calendar_acl(calendar_id="primary", role="freeBusyReader", scope_type="default", scope_value="someone@example.com")` returned `{"error": "scope_value must not be set when scope_type is 'default'."}`. Follow-up `list_calendar_acl(calendar_id="primary")` showed no new rule — the 4 existing rules were unchanged. No dedicated QA fixture calendar exists yet (tracked under #304); tested against `primary` instead, which is safe here since the validation short-circuits before any Calendar API call is made.

**Result (2026-09-04) ✅ PASS**
add_calendar_acl default + scope_value="someone@example.com" -> {"error":"scope_value must not be set when scope_type is 'default'."} Names scope_value and 'default'. No rule added (validation short-circuits before API).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `{"error": "scope_value must not be set when scope_type is 'default'."}`; fixture ACL unchanged (still 2 rules).

**Result (2026-12-05) ⏭️ SKIP — refused by session safety check, deferred to Aziz** — exact call: `add_calendar_acl(calendar_id=<TEST_CALENDAR_ID>, role="freeBusyReader", scope_type="default", scope_value="someone@example.com")` was denied by the auto-mode classifier. Not retried. (The tool short-circuits before any API call per earlier passes, but I couldn't observe it.)

**Result (2026-12-06) ✅ PASS — ankylosaurus release pass, Aziz on `mcp-gee-sweet-kai-oauth`** — on the same throwaway calendar (default rule already removed): `add_calendar_acl(role=freeBusyReader, scope_type=default, scope_value=someone@example.com)` → `{"error": "scope_value must not be set when scope_type is 'default'."}`; `list_calendar_acl` afterwards shows only the two owner rules.

---

### TC-CAL64: Invalid role rejected without calling the API

**Prompt**
> "Add a calendar ACL rule for test@example.com on {CALENDAR_ID} with role 'admin'"

**Checks**
- Returns `{"error": "..."}` naming the invalid role and listing the valid ones
- No new rule appears in a follow-up `list_calendar_acl` call — confirms the invalid role is rejected before any API call

**Result:** PASS (live, 2026-07-29).

**Result (2026-09-04) ✅ PASS**
add_calendar_acl role="admin" -> {"error":"Invalid role 'admin'. Must be one of: reader, writer, owner, freeBusyReader"} — names invalid role + lists valid ones. No rule added (confirmed via later list_calendar_acl).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `{"error": "Invalid role 'admin'. Must be one of: reader, writer, owner, freeBusyReader"}`; fixture ACL unchanged.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `{"error": "Invalid role 'admin'. Must be one of: reader, writer, owner, freeBusyReader"}`; fixture ACL unchanged (still 2 owner rules).

---

### TC-CAL65: scope_value required for a non-default scope_type

**Prompt**
> "Add a calendar ACL rule on {CALENDAR_ID} with role 'reader' and scope_type 'user' but no scope_value"

**Checks**
- Returns `{"error": "..."}` naming `scope_value` as required
- No new rule appears in a follow-up `list_calendar_acl` call

**Result:** PASS (live, 2026-07-29).

**Result (2026-09-04) ✅ PASS**
add_calendar_acl scope_type="user", no scope_value -> {"error":"scope_value is required when scope_type is 'user'."} No rule added.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `{"error": "scope_value is required when scope_type is 'user'."}`; fixture ACL unchanged.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `{"error": "scope_value is required when scope_type is 'user'."}`; fixture ACL unchanged.

---

### TC-CAL66: Non-existent calendar ID

**Prompt**
> "Grant reader access to test@example.com on calendar 'totally-invalid-cal-id@example.com'"

**Checks**
- Returns `{"error": "..."}` — not a top-level exception

**Result:** PASS (live, 2026-07-29).

**Result (2026-09-04) ✅ PASS**
add_calendar_acl on invalid calendar ID -> {"error":"<HttpError 404 ... notFound ...>"}, not a top-level exception.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `{"error": "<HttpError 404 ... notFound>"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `{"error": "<HttpError 404 ... acl?sendNotifications=false ... notFound>"}`.

---

## `remove_calendar_acl`

### TC-CAL67: Remove an ACL rule ⚠️ destructive

**Setup:** the rule created in TC-CAL62 (or a fresh `add_calendar_acl` call if run independently)

**Prompt**
> "Remove the ACL rule 'user:test@example.com' from calendar {CALENDAR_ID}"

**Checks**
- Returns `{"calendar_id": "...", "rule_id": "...", "action": "removed"}`
- The rule no longer appears in a follow-up `list_calendar_acl` call

**Result:** PASS (live, 2026-07-29).

**Result (2026-09-04) ✅ PASS**
No

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `{"calendar_id": ..., "rule_id": "user:test@example.com", "action": "removed"}` (and the CAL63 `default` rule likewise); follow-up list back to the 2 owner rules.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `{"calendar_id": ..., "rule_id": "user:test@example.com", "action": "removed"}`; follow-up list back to the 2 owner rules.

---

### TC-CAL68: Non-existent rule ID

**Prompt**
> "Remove ACL rule 'totally-invalid-rule-id' from calendar {CALENDAR_ID}"

**Checks**
- Returns `{"error": "..."}` — not a top-level exception

**Result:** PASS (live, 2026-07-29) — API returns 400 "Invalid resource id value" (malformed ID), correctly surfaced as `{"error": ...}` rather than a top-level exception. A well-formed but nonexistent rule ID would presumably 404 the same clean way, not separately exercised.

**Result (2026-09-04) ✅ PASS**
remove_calendar_acl rule_id="totally-invalid-rule-id" -> {"error":"<HttpError 400 ... 'Invalid resource id value.' ...>"}, not a top-level exception.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `{"error": "<HttpError 400 ... Invalid resource id value.>"}`, not an exception.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `{"error": "<HttpError 400 ... Invalid resource id value.>"}`, not an exception.

---

## `list_events`

### TC-CAL09: No time filters — upcoming events

**Prompt**
> "List events in calendar {CALENDAR_ID} with no time filter"

**Checks**
- Returns events ordered by start time
- Events are from now onward (no past events)
- Each event has `id`, `summary`, `start`, `end`, `status`

**Result (2026-09-04) ✅ PASS**
list_events no time filter on SACAL -> {"result":[]} (all seeded events are before "now" 2026-09-04, correctly excluded — confirms default time_min=now, no past events). Field/ordering checks validated via July-windowed call: 3 events correctly ordered by start, each with id/summary/start/end/status.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-10-19) ⚠️ PARTIAL — v0.9.3 release pass**
`kit`: No-filter `list_events` on {CALENDAR_ID} returned [] (no events seeded after now). A July window returned the TC-CAL20 event with id/summary/start/end/status. Not checked: ordering, with only one event in range.

**Result (2026-10-20) ⚠️ PARTIAL — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-oauth` (OAuth): no future events on the fixture calendar (`[]`); a July window returned the TC-CAL20 event with the required fields. Ordering not checkable with one event.

**Result (2026-10-24, PR #1222 round 1 @ 5a30c76, Sky) ⚠️ PARTIAL**
`mcp-gee-sweet-sky` (OAuth), reconnected after the reset. No-filter `list_events` on {CALENDAR_ID} returned `[]` with no error, so the default `timeMin` (now `datetime.now(UTC)`, #1212) is still accepted by the API and excludes the past-dated seeded events. Not checked: field shape and ordering, since nothing on the calendar is after now.

**Result (2026-10-25, PR #1222 round 2 @ 7690b8c, Sky) ⚠️ PARTIAL**
After the pydantic 2.14.1 re-lock, reconnected: no-filter `list_events` returned `[]` with no error. Same gaps as round 1.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — returned only events from now on (first: weekly instance 2026-11-09, then 11-16, the throwaway 11-20 one-off, 11-23), ordered by start, each with id/summary/start/end/status; past July events and the Sept fixture event excluded.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — with two future throwaway events added (Dec 10 lunch, Dec 20 dinner), the no-filter call returned exactly those two in start order, each with id/summary/start/end/status; the Sept fixture event and July events excluded.

---

### TC-CAL10: time_min + time_max window

**Prompt**
> "List events in {CALENDAR_ID} between 2026-06-01T00:00:00Z and 2026-06-30T23:59:59Z"

**Checks**
- All returned events fall within the specified window
- Events outside the window are absent
- Empty list returned if no events exist in that window — not an error

**Result (2026-09-04) ✅ PASS**
list_events 2026-06-01..2026-06-30 window -> {"result":[]} — July events absent, empty not an error.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — June 2026 window returned `[]` (no error); a 2026-07-01..07-05 window returned exactly the three events created there, none outside.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — June 2026 window → `[]` (no error); a 2026-07-01..07-05 window returned exactly the two shard-J events dated there, nothing outside.

---

### TC-CAL11: query string search

**Prompt**
> "List events in {CALENDAR_ID} matching the search term 'dinner'"

**Checks**
- Returns only events whose summary, description, or location contains 'dinner'
- Non-matching events excluded
- Empty list if nothing matches — not an error

**Result (2026-09-04) ✅ PASS**
list_events query="dinner" -> {"result":[]} — no matches, empty not an error.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `query="dinner"` returned only `QA-S2-Future dinner`; a non-matching term returned `[]`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `query="dinner"` returned only `QA-anky-J-Future dinner` (lunch excluded); a non-matching term → `[]`.

---

### TC-CAL12: All-day event format

**Setup:** a calendar containing at least one all-day event

**Prompt**
> "List events in {CALENDAR_ID} and show me any all-day events"

**Checks**
- All-day event `start` and `end` are date strings (`YYYY-MM-DD`), not datetime strings
- No `T` or timezone offset in the date values

**Result (2026-09-04) ✅ PASS**
QA-AllDay-Test in list_events: start="2026-07-02", end="2026-07-03" — date strings, no "T"/offset. Confirms date field used.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `QA-AllDay-Test` lists as start `2026-07-02`, end `2026-07-03`, no `T`/offset.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `QA-anky-J-AllDay-2` lists as start `2026-12-15`, end `2026-12-16`, no `T`/offset (and CAL21's event listed as `2026-07-02`/`2026-07-03` before it was deleted).

---

### TC-CAL13: Timed event format

**Prompt**
> "List events in {CALENDAR_ID} and show me a timed event's start and end"

**Checks**
- Timed event `start` and `end` are RFC 3339 datetime strings (contain `T`)
- Timezone offset or `Z` is present

**Result (2026-09-04) ✅ PASS**
QA-Timed-Test in list_events: start="2026-07-01T13:00:00-04:00" — contains "T", has timezone offset.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — timed events list as e.g. `2026-07-01T10:00:00-07:00` (contains `T` and offset).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — timed events list as e.g. `2026-07-01T14:00:00-07:00` (contains `T` and offset).

---

### TC-CAL14: max_results clamped

**Prompt**
> "List events in {CALENDAR_ID} with max_results=0" then "List events with max_results=3000"

**Checks**
- `max_results=0` → clamped to 1; at most 1 event returned
- `max_results=3000` → clamped to 2500; no more than 2500 events returned

**Result (2026-09-04) ✅ PASS**
max_results=0 -> exactly 1 event returned (clamped to 1). max_results=3000 -> all 3 events, no error (<=2500; exact 2500 cap not reproducible w/o 2500+ events).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `max_results=0` returned exactly 1 event. `max_results=3000` returned normally (6 events in Nov); the request URL in an error response for the same arg (invalid calendar) shows `maxResults=2500`, confirming the clamp.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `max_results=0` returned exactly 1 event (2 upcoming exist). `max_results=3000` returned normally; the request URL in the error for the same arg on an invalid calendar shows `maxResults=2500`, confirming the clamp.

---

### TC-CAL15: Non-existent calendar ID

**Prompt**
> "List events in calendar 'invalid-cal-id@example.com'"

**Checks**
- Returns `[{"error": "..."}]` — not a top-level exception
- Error message is from the Calendar API

**Result (2026-09-04) ✅ PASS**
list_events on 'invalid-cal-id@example.com' -> [{"error":"<HttpError 404 ... notFound ...>"}], not a top-level exception, message from Calendar API.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `[{"error": "<HttpError 404 ... notFound>"}]`, from the Calendar API.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `[{"error": "<HttpError 404 ... calendars/invalid-cal-id%40example.com/events ... notFound>"}]`, from the Calendar API.

---

## `get_event`

### TC-CAL16: Valid event — full details

**Note (v0.9.0):** on a group/secondary calendar (the fixture `{CALENDAR_ID}`), `organizer` is the calendar's own ID string (email-shaped but not a person's mailbox), not a personal account's email — confirmed correct on both an SA-owned substitute calendar and the real fixture. Check reworded to not assume a personal-calendar shape.

**Prompt**
> "Get the details of event {EVENT_ID} from calendar {CALENDAR_ID}"

**Checks**
- Returns `id`, `summary`, `start`, `end`, `location`, `description`, `organizer`, `attendees`, `recurrence`, `html_link`, `status`, `created`, `updated`
- `html_link` opens the event in Google Calendar UI
- `organizer` is a well-formed identifier string (a personal account's email on a personal calendar; the calendar's own ID string, email-shaped, on a group/secondary calendar)

**Result (2026-09-04) ✅ PASS**
No — confirms same organizer-is-calendar-ID finding on the real fixture

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — fixture event returned all 13 keys; organizer is the calendar's own ID string; created/updated populated. html_link opens Calendar (verified with another event's link in TC-CAL20).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — fixture event: all 13 keys; organizer is the calendar's own ID string; created/updated populated. html_link opens the event in Calendar (verified with CAL20's link in the QA browser).

---

### TC-CAL17: Attendees populated

**Setup:** an event with at least one attendee

**Prompt**
> "Get event {EVENT_ID} and list the attendees"

**Checks**
- `attendees` is a non-empty list
- Each attendee has `email` and `response` (e.g. `accepted`, `needsAction`)

**Result (2026-09-04) ✅ PASS**
**YES** — SA SKIPped (couldn't invite attendees); OAuth succeeds cleanly

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
create_event with attendees gives 403 forbiddenForServiceAccounts under SA.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — on the TC-CAL22 event (the fixture event has none): `attendees: [{"email": "test@example.com", "response": "needsAction"}]`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — on the CAL22 event (the fixture event has none): `attendees: [{"email": "test@example.com", "response": "needsAction"}]`.

---

### TC-CAL18: Recurring event instance

**Setup:** this case runs before TC-CAL36, so it creates its own series: `create_event(calendar_id={CALENDAR_ID}, summary="QA-CAL18-Series", start="2030-06-03T09:00:00-07:00", end="2030-06-03T09:30:00-07:00", timezone="America/Los_Angeles", recurrence=["RRULE:FREQ=WEEKLY;COUNT=3"])`. A recurring event with a date-time start needs `timezone`, or Google answers 400 "Missing time zone definition for start time". Record its `id` as `{SERIES}`. Don't rely on a series an earlier run left behind: cleanups now delete them (#886).

**Prompt**
> "Get a recurring event instance from {CALENDAR_ID} and check its recurrence field"

**Checks**
- `recurrence` is a non-null list (e.g. `["RRULE:FREQ=WEEKLY;..."]`)
- Single (non-recurring) events have `recurrence: null`

**Cleanup:** `delete_event(calendar_id={CALENDAR_ID}, event_id={SERIES})` (#886).

**Result (2026-09-04) ✅ PASS**
Instance get_event (dmp5oe7...q_20260713T160000Z) -> recurrence: null. Master get_event -> recurrence: ["RRULE:FREQ=WEEKLY;BYDAY=MO"] (non-null list). One-off QA-OneOff -> recurrence: null.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `get_event` on the QA-Weekly-Standup master: `recurrence: ["RRULE:FREQ=WEEKLY;BYDAY=MO"]`; single events (fixture, QA-Full-Test) have `recurrence: null`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `get_event` on the QA-anky-J-Weekly-Standup master: `recurrence: ["RRULE:FREQ=WEEKLY;BYDAY=MO"]`; its expanded instances and single events (fixture, Full-Test) have `recurrence: null`.

**Result (2026-12-17) ❌ FAIL — PR #1924 QA round 2 (Rio) @ b587f66b, `mcp-gee-sweet-rio` (OAuth)** — the Setup's `create_event` as written (offset datetimes, `recurrence`, no `timezone`) returned `400 Missing time zone definition for start time`. Re-run with `timezone="America/Los_Angeles"`: instance `…_20260810T160000Z` has `recurrence: null`, master has `["RRULE:FREQ=WEEKLY;COUNT=3"]`. Cleanup run: series deleted.

**Result (2026-12-17) ✅ PASS — PR #1924 QA round 3 (Rio) @ 99043321, `mcp-gee-sweet-rio` (OAuth)** — Setup as written created 'QA-CAL18-Series' (2030-06-03, `RRULE:FREQ=WEEKLY;COUNT=3`). `list_events(query="QA-CAL18")` with the default window listed 3 instances, each `recurrence: null`; `get_event` on the master: `["RRULE:FREQ=WEEKLY;COUNT=3"]`; the fixture single event: `recurrence: null`. Cleanup run: `delete_event` → `deleted`.

---

### TC-CAL19: Non-existent event ID

**Prompt**
> "Get event 'invalidEventId999xyz' from calendar {CALENDAR_ID}"

**Checks**
- Returns `{"error": "..."}` — not a top-level exception
- Error message references the bad event ID

**Result (2026-09-04) ✅ PASS**
get_event event_id='invalidEventId999xyz' -> {"error":"<HttpError 404 ... notFound ...>"}, not a top-level exception; URL/message references the bad event ID.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `{"error": "<HttpError 404 ... events/invalidEventId999xyz ... notFound>"}` (URL names the bad ID).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `{"error": "<HttpError 404 ... events/invalidEventId999xyz ... notFound>"}`.

---

## `create_event`

### TC-CAL20: Timed event ⚠️ destructive

**Prompt**
**Playwright: required**
> "Create an event called 'QA-Timed-Test' in {CALENDAR_ID} on 2026-07-01 from 10:00am to 11:00am Pacific time"

**Checks**
- Event created successfully
- `start` and `end` are RFC 3339 datetime strings with timezone offset
- `html_link` is present and opens the event in Google Calendar
- `status` is `confirmed`
- The next `list_events` for that day includes the event (event reads aren't cached, so no cache is invalidated)

**Cleanup:** none here. TC-CAL24, TC-CAL25, TC-CAL31, TC-CAL69, TC-CAL72 and TC-CAL74 reuse this event, and TC-CAL74 deletes it. In a run that stops before TC-CAL74, `delete_event` it by the ID this case returned (#886).

**Result (2026-09-04) ⚠️ PARTIAL**
create_event timed on SACAL -> id, start/end RFC3339 w/ offset (2026-07-01T13:00:00-04:00, rendered in cal tz America/New_York = 10-11am PT), html_link present, status=confirmed, recurrence=null. Follow-up windowed list_events re-fetched and showed it (mark_dirty proxy). Playwright: OAuth-logged-in browser cannot see SA-owned-calendar events (cal not shared to/listed by OAuth user) — API used per shard fallback. EVENT_TIMED=dcfqjj57pv7kb1tpee7e61v65c
**Corrected (2026-10-17, #1044 audit):** the Playwright check wasn't run (the owner browser can't see SA-owned calendars).

**Result (2026-10-17) ⚠️ PARTIAL — v0.9.2 release pass**
API checks pass; the Playwright step was skipped (the fixture-owner browser can't see SA-owned calendars).
**Corrected (2026-10-17, #1044 audit):** the Playwright check wasn't run: the fixture-owner browser can't see SA-owned calendars (#886).

**Result (2026-10-19) ✅ PASS — v0.9.3 release pass**
`kit`: `create_event` 2026-07-01 10:00–11:00 PT: RFC 3339 start/end with offset, `html_link`, status confirmed; a July `list_events` re-fetched it. Playwright (`2026-10-19-tc-cal20.png`): the event opens from `html_link` on Jul 1, 5–6pm in the GMT+0 browser (10–11am PT). Event deleted.

**Result (2026-10-20) ✅ PASS — v0.9.3 post-advisory re-check @ c90b88d3**
`kai-oauth` (OAuth): event created with correct start/end and html_link, `Marked calendar cache dirty` logged, then deleted. API checks only. Stale wording: `list_events` isn't cached, so there's no re-fetch line to see.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — created `QA-Timed-Test` 2026-07-01T10:00:00-07:00→11:00:00-07:00, status confirmed, html_link present; log shows `Marked calendar cache dirty for <fixture id>` with the create. Playwright: html_link opened Calendar on that event's week; chip "5pm to 6pm, QA-Timed-Test, Calendar: mcp-gee-sweet-qa, July 1, 2026" (UI in UTC = 10–11 PDT). Screenshot `.playwright-mcp/S2/2026-11-08-tc-cal20-22.png`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — created `QA-anky-J-Timed-Test` 2026-07-01T10:00:00-07:00→11:00:00-07:00, status confirmed, html_link present. Playwright (URL-verified, `J/shots/tc-cal20-22.png`): the html_link opened Calendar's week of Jul 1 with chip "5pm to 6pm, QA-anky-J-Timed-Test, Calendar: mcp-gee-sweet-qa, July 1, 2026" (UI in UTC = 10–11 PDT). Stale wording: the `calendar_cache.mark_dirty` check no longer applies — by design (#1265) event writes don't invalidate the calendar cache, which holds no event data (`create_event` comment, `_invalidate_calendars` docstring); `list_events` isn't cached.

**Result (2026-12-17) ⚠️ PARTIAL — PR #1924 QA round 1 (Rio) @ 9308d20f, `mcp-gee-sweet-rio` (OAuth)** — created 'QA-Timed-Test' 2026-07-01 10:00–11:00 PT, `status: confirmed`. New Cleanup followed: left in place for TC-CAL24/74, deleted at TC-CAL74. Scope: this round checked the new Cleanup step; the case's Playwright step and any check not named here weren't run.

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — `status: confirmed`, start/end 10:00–11:00 at -07:00; the next `list_events` for the day includes it. Playwright: `html_link` opens Calendar on the event's week with the event open.

---

### TC-CAL21: All-day event ⚠️ destructive

**Prompt**
**Playwright: required**
> "Create an all-day event called 'QA-AllDay-Test' in {CALENDAR_ID} on 2026-07-02"

**Checks**
- `start` and `end` in response are date strings (`2026-07-02`, `2026-07-03`)
- No `T` in the date values — confirms `date` field used, not `dateTime`
- Event appears in `list_events` for that day

**Result (2026-09-04) ✅ PASS**
create_event all-day -> start="2026-07-02", end="2026-07-03", no "T" (date fields). Appears in windowed list_events for that day. EVENT_ALLDAY=9m4dfmdjnjl9742ui2hnt7oqm8

**Result (2026-10-17) ⚠️ PARTIAL — v0.9.2 release pass**
API checks pass; the Playwright step was skipped (the fixture-owner browser can't see SA-owned calendars).
**Corrected (2026-10-17, #1044 audit):** the Playwright check wasn't run: the fixture-owner browser can't see SA-owned calendars (#886).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — start `2026-07-02`, end `2026-07-03` (no `T`); appears in `list_events` for that window. Playwright: "All day, QA-AllDay-Test ... July 2, 2026" chip (same screenshot).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — start `2026-07-02`, end `2026-07-03` (no `T`); in `list_events` for that window. Playwright: "All day, QA-anky-J-AllDay-Test, Calendar: mcp-gee-sweet-qa, July 2, 2026" (same screenshot).

---

### TC-CAL22: With description, location, and attendees ⚠️ destructive

**Prompt**
**Playwright: required**
> "Create an event called 'QA-Full-Test' in {CALENDAR_ID} for 2026-07-03 2pm-3pm PT with description 'QA test event', location 'Conference Room A', and attendee test@example.com"

**Checks**
- All three optional fields present on the created event (verify with `get_event`)
- `attendees` contains `test@example.com`
- `location` is `Conference Room A`
- `description` is `QA test event`

**Cleanup:** none here. TC-CAL26 reuses this event and deletes it. In a run that stops before TC-CAL26, `delete_event` it by the ID this case returned (#886).

**Result (2026-09-04) ✅ PASS**
**YES** — SA got `403 forbiddenForServiceAccounts`; OAuth succeeds cleanly, verified live + Playwright

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
create_event with attendees gives 403 forbiddenForServiceAccounts under SA.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `get_event`: description `QA test event`, location `Conference Room A`, attendees `[{"email": "test@example.com", "response": "needsAction"}]`. Playwright: chip "QA-Full-Test ... Location: Conference Room A, July 3, 2026" (same screenshot).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `get_event`: description `QA test event`, location `Conference Room A`, attendees `[{"email": "test@example.com", "response": "needsAction"}]`. Playwright: chip "9pm to 10pm, QA-anky-J-Full-Test ... Location: Conference Room A, July 3, 2026" (same screenshot).

**Result (2026-12-17) ⚠️ PARTIAL — PR #1924 QA round 1 (Rio) @ 9308d20f, `mcp-gee-sweet-rio` (OAuth)** — created 'QA-Full-Test' with description and location (attendee left out, as the 2026-09-04 run's `attendees: []`). New Cleanup followed: left for TC-CAL26, deleted there. Scope: this round checked the new Cleanup step; the case's Playwright step and any check not named here weren't run.

---

### TC-CAL23: Invalid calendar ID

**Prompt**
> "Create an event called 'QA-BadCal' in calendar 'invalid-cal@example.com' for tomorrow"

**Checks**
- Returns `{"error": "..."}` — not a top-level exception
- No event created

**Result (2026-09-04) ✅ PASS**
create_event on 'invalid-cal@example.com' -> {"error":"<HttpError 404 ... notFound ...>"}, no event created.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
API checks pass; the Playwright step was skipped (the fixture-owner browser can't see SA-owned calendars).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `{"error": "<HttpError 404 ... calendars/invalid-cal%40example.com/events ... notFound>"}`, no event created.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `{"error": "<HttpError 404 ... calendars/invalid-cal%40example.com/events ... notFound>"}`, no event created.

---

## `update_event`

### TC-CAL24: Update summary only ⚠️ destructive

**Prompt**
**Playwright: required**
> "Update the event created in TC-CAL20 — change the title to 'QA-Timed-Updated'"

**Checks**
- `summary` in response is `QA-Timed-Updated`
- `start`, `end`, `location`, `description` unchanged (verify with `get_event`)

**Result (2026-09-04) ✅ PASS**
update_event summary -> "QA-Timed-Updated"; start/end unchanged (13:00-14:00-04:00); location/description still null.

**Result (2026-10-17) ⚠️ PARTIAL — v0.9.2 release pass**
API checks pass; the Playwright step was skipped (the fixture-owner browser can't see SA-owned calendars).
**Corrected (2026-10-17, #1044 audit):** the Playwright check wasn't run: the fixture-owner browser can't see SA-owned calendars (#886).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — response summary `QA-Timed-Updated`; `get_event` start/end/location/description unchanged; `Marked calendar cache dirty` logged. Playwright: chip "QA-Timed-Updated ... July 1, 2026" (`.playwright-mcp/S2/2026-11-08-tc-cal24-26.png`, taken after TC-CAL25's move).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — response summary `QA-anky-J-Timed-Updated`; `get_event` start/end/location/description unchanged. Playwright (URL-verified, `J/shots/tc-cal24-26.png`, taken after CAL25's move): chip "QA-anky-J-Timed-Updated ... July 1". `mark_dirty` check stale as noted in CAL20.

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — `summary` is `QA-Timed-Updated`; `get_event` shows start, end, location and description unchanged. Playwright: the week view shows the new title.

---

### TC-CAL25: Update start and end ⚠️ destructive

**Prompt**
**Playwright: required**
> "Update the event from TC-CAL20 — move it to 2026-07-01 from 2pm to 3pm PT"

**Checks**
- `start` and `end` reflect the new times
- `summary` and other fields unchanged

**Result (2026-09-04) ✅ PASS**
update_event start/end -> 17:00-18:00-04:00 (2pm-3pm PT); summary unchanged.

**Result (2026-10-17) ⚠️ PARTIAL — v0.9.2 release pass**
API checks pass; the Playwright step was skipped (the fixture-owner browser can't see SA-owned calendars).
**Corrected (2026-10-17, #1044 audit):** the Playwright check wasn't run: the fixture-owner browser can't see SA-owned calendars (#886).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — response start `2026-07-01T14:00:00-07:00`, end `15:00:00-07:00`, summary unchanged. Playwright: chip "9pm to 10pm, QA-Timed-Updated ... July 1" (UTC = 2–3pm PDT), same screenshot.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — response start `2026-07-01T14:00:00-07:00`, end `15:00:00-07:00`, summary unchanged. Playwright: chip "9pm to 10pm, QA-anky-J-Timed-Updated ... July 1" (UTC = 2–3pm PDT).

---

### TC-CAL26: Update description and location ⚠️ destructive

**Prompt**
**Playwright: required**
> "Update the event from TC-CAL22 — change the description to 'Updated desc' and location to 'Room B'"

**Checks**
- `description` is `Updated desc`
- `location` is `Room B`
- Other fields (`summary`, `attendees`) unchanged

**Cleanup:** `delete_event` TC-CAL22's 'QA-Full-Test' by its ID. This is the last case that uses it (#886).

**Result (2026-09-04) ✅ PASS**
update_event description="Updated desc", location="Room B". get_event confirms both; summary ("QA-Full-Test") and attendees ([]) unchanged.

**Result (2026-10-17) ⚠️ PARTIAL — v0.9.2 release pass**
API checks pass; the Playwright step was skipped (the fixture-owner browser can't see SA-owned calendars).
**Corrected (2026-10-17, #1044 audit):** the Playwright check wasn't run: the fixture-owner browser can't see SA-owned calendars (#886).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `get_event`: description `Updated desc`, location `Room B`, summary and attendee (`test@example.com`) unchanged. Playwright: chip "QA-Full-Test ... Location: Room B, July 3" (same screenshot).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `get_event`: description `Updated desc`, location `Room B`, summary and attendee `test@example.com` unchanged. Playwright: chip "QA-anky-J-Full-Test ... Location: Room B, July 3, 2026".

**Result (2026-12-17) ⚠️ PARTIAL — PR #1924 QA round 1 (Rio) @ 9308d20f, `mcp-gee-sweet-rio` (OAuth)** — update_event description='Updated desc', location='Room B'; summary unchanged. New Cleanup run: `delete_event` on the TC-CAL22 ID → `deleted`; a July `list_events` no longer lists it. Scope: this round checked the new Cleanup step; the case's Playwright step and any check not named here weren't run.

---

### TC-CAL27: Non-existent event ID

**Prompt**
> "Update event 'invalidEventId999xyz' in {CALENDAR_ID} — change the summary to 'Test'"

**Checks**
- Returns `{"error": "..."}` — not a top-level exception

**Result (2026-09-04) ✅ PASS**
update_event on 'invalidEventId999xyz' -> {"error":"<HttpError 404 ... notFound ...>"}, not a top-level exception.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
API checks pass; the Playwright step was skipped (the fixture-owner browser can't see SA-owned calendars).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `{"error": "<HttpError 404 ... events/invalidEventId999xyz ... notFound>"}`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `{"error": "<HttpError 404 ... events/invalidEventId999xyz ... notFound>"}`.

---

## `delete_event`

### TC-CAL28: Delete an existing event ⚠️ destructive

**Prompt**
**Playwright: required**
> "Delete the event created in TC-CAL21 from {CALENDAR_ID}"

**Checks**
- Returns `{"calendar_id": "...", "event_id": "...", "action": "deleted"}`
- Event no longer appears in `list_events` for that date

**Result (2026-09-04) ✅ PASS**
delete_event -> {"calendar_id":...,"event_id":"9m4dfmdjnjl9742ui2hnt7oqm8","action":"deleted"}. Absent from follow-up windowed list_events (empty).

**Result (2026-10-17) ⚠️ PARTIAL — v0.9.2 release pass**
API checks pass; the Playwright step was skipped (the fixture-owner browser can't see SA-owned calendars).
**Corrected (2026-10-17, #1044 audit):** the Playwright check wasn't run: the fixture-owner browser can't see SA-owned calendars (#886).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — deleted `QA-AllDay-Test`: `{"calendar_id": ..., "event_id": ..., "action": "deleted"}`; `list_events` for Jul 2 now `[]`; the delete path marks the cache dirty (`mark_dirty` logged for every event write this run). Playwright: week of Jul 1 shows QA-Timed-Updated, QA-S2-Cal2-Overlap, QA-Full-Test and no all-day chip (`.playwright-mcp/S2/2026-11-08-tc-cal28.png`).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — deleted `QA-anky-J-AllDay-Test`: `{"calendar_id": ..., "event_id": ..., "action": "deleted"}`; `list_events` for Jul 2 → `[]`. Playwright (URL-verified, `J/shots/tc-cal28.png`): week of Jul 1 shows "No all day events, Thursday, July 2" and the remaining shard-J timed events. `mark_dirty` check stale as noted in CAL20.

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — An all-day event made for this run on Jul 2: the delete returned `action: deleted`, and `list_events` for that day is empty. Playwright (week view, after the delete): nothing on Jul 2.

---

### TC-CAL29: Non-existent event ID

**Prompt**
> "Delete event 'invalidEventId999xyz' from {CALENDAR_ID}"

**Checks**
- Returns `{"error": "..."}` — not a top-level exception
- No side effects

**Result (2026-09-04) ✅ PASS**
delete_event on 'invalidEventId999xyz' -> {"error":"<HttpError 404 ... notFound ...>"}, not a top-level exception, no side effects.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
API checks pass; the Playwright step was skipped (the fixture-owner browser can't see SA-owned calendars).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `{"error": "<HttpError 404 ... notFound>"}`, no side effects.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `{"error": "<HttpError 404 ... notFound>"}`, no side effects.

---

## `find_free_slots`

### TC-CAL30: Single calendar — no events in window

**Prompt**
> "Find free slots for calendar {CALENDAR_ID} between 2026-07-04T00:00:00Z and 2026-07-04T23:59:59Z" *(use a date with no events)*

**Checks**
- `busy[{CALENDAR_ID}]` is an empty list
- `free_slots` covers the entire window as one slot: `[{start: time_min, end: time_max}]`

**Result (2026-09-04) ✅ PASS**
find_free_slots SACAL 2026-07-04 full-day, no events -> busy[SACAL]=[], free_slots=[{2026-07-04T00:00:00Z .. 2026-07-04T23:59:59Z}] (whole window one slot).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — 2026-07-04: `busy[fixture] == []`, `free_slots == [{start: 2026-07-04T00:00:00Z, end: 2026-07-04T23:59:59Z}]`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — 2026-07-04: `busy[fixture] == []`, `free_slots == [{start: 2026-07-04T00:00:00Z, end: 2026-07-04T23:59:59Z}]`.

---

### TC-CAL31: Single calendar — events in window

**Prompt**
> "Find free slots for {CALENDAR_ID} on 2026-07-01 from 9am to 5pm PT" *(ensure TC-CAL20/25 events exist in this window)*

**Checks**
- `busy[{CALENDAR_ID}]` contains the event's `start` and `end` times
- `free_slots` shows the gaps before, between, and after busy periods
- `free_slots` start/end values are RFC 3339 strings

**Result (2026-09-04) ✅ PASS**
find_free_slots SACAL 2026-07-01 16:00-00:00Z (9am-5pm PT) -> busy[SACAL]=[{21:00:00Z..22:00:00Z}] (the CAL25 event); free_slots gaps before {16:00-21:00Z} and after {22:00-00:00Z}, all RFC3339.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — Jul 1 9–17 PT: busy `14:00–15:00-07:00` (the moved TC-CAL25 event); free_slots 09:00–14:00 and 15:00–17:00, RFC 3339.

**Result (2026-12-05) ❌ FAIL — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — With `timezone="America/Los_Angeles"` it's right: busy `14:00–15:00-07:00`, free_slots 09:00–14:00 and 15:00–17:00. But the same Jul 1 9am–5pm PT window with the default `timezone` (UTC) — `find_free_slots([fixture], "2026-07-01T09:00:00-07:00", "2026-07-01T17:00:00-07:00")` — returns busy `21:00–22:00Z` and only one free slot `{start: 09:00:00-07:00, end: 21:00:00Z}`: the free 15:00–17:00 PT slot after the event is dropped. Cause (`calendar.py` ~l.1006-1021): the merge and the free-slot walk compare RFC 3339 strings lexically (`cursor < busy_start`, `cursor < time_max`, `max(...)`), so `"...T22:00:00Z" < "...T17:00:00-07:00"` is False when the API returns busy times in a different offset than the caller's bounds. Returned free slots also mix offsets. **UNFILED** (no matching issue; #985 is unrelated).

---

### TC-CAL32: Multiple calendar IDs

**Setup:** two calendars the service account has access to

**Prompt**
> "Find free slots across {CALENDAR_ID} and {CALENDAR_ID_2} for 2026-07-01 9am–5pm PT"

**Checks**
- `busy` has a key for each calendar ID
- `free_slots` reflects the union of all busy times — a slot is free only when all calendars are free
- No error if one calendar has no events (that calendar's busy list is just empty)

**Result (2026-09-04) ✅ PASS**
find_free_slots [SACAL, MINCAL] same window -> busy has a key per calendar; MINCAL busy=[] (no events, no error); free_slots = union (only SACAL busy considered).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — fixture + scratch calendar: with the scratch one empty, its busy list was `[]` and no error; after adding a 14:30–15:30 PT event there, busy has both keys and free_slots are 09:00–14:00 and 15:30–17:00 (union of the overlapping periods).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — fixture + scratch `QA-anky-J-cal2` (with `timezone="America/Los_Angeles"`): with cal2 empty, its busy list `[]` and no error; after adding 14:30–15:30 and 15:30–16:00 PT events there, busy has both keys and free_slots are 09:00–14:00 and 16:00–17:00 (union of overlapping and adjacent periods). Not affected by the CAL31 bug only because every bound and busy time shared one offset.

---

### TC-CAL33: Invalid calendar ID in list (issue #691: error shape aligned with list_all_events)

**Background:** originally `busy["invalid-cal@example.com"]` was a bare `[{"error": "notFound"}]` — just the freebusy API's `reason` string, no `calendar_id`/`calendar_summary`, unlike `list_all_events`'s per-calendar error entry for the identical failure (`{calendar_id, calendar_summary, error}`). Fixed by aligning the shape: `calendar_id` and `calendar_summary` (falling back to the id when the calendar isn't in the user's calendar list) are now included, and `error` also folds in the API's `domain` when present (`"<reason> (<domain>)"`).

**Prompt**
> "Find free slots for calendars [{CALENDAR_ID}, 'invalid-cal@example.com'] for the next hour"

**Checks**
- `busy["invalid-cal@example.com"]` is `[{"calendar_id": "invalid-cal@example.com", "calendar_summary": "invalid-cal@example.com", "error": "notFound"}]` (or `"notFound (<domain>)"` if the API includes a domain) — not a bare `{"error": "notFound"}`
- `busy[{CALENDAR_ID}]` is still populated correctly
- Top-level response is not an error — partial results returned

**Result (2026-09-10) ✅ PASS (re-verified under #691's richer error shape)** — verified live via `mcp-gee-sweet-kit`: `find_free_slots([{qa-cal}, "invalid-cal@example.com"], next hour)` → `busy["invalid-cal@example.com"] == [{"calendar_id": "invalid-cal@example.com", "calendar_summary": "invalid-cal@example.com", "error": "notFound (global)"}]` (id-fallback summary, since the invalid id is never in the calendar list — matches `list_all_events`' behavior for a not-in-list calendar); `busy[{qa-cal}] == []` (correctly populated, empty); top-level response not an error, `free_slots` covers the full window (partial results).

_Prior run (2026-09-04), before the fix:_ find_free_slots [SACAL, 'invalid-cal@example.com'] -> busy["invalid-cal@example.com"]=[{"error":"notFound"}], busy[SACAL] still populated, top-level not an error (partial results).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `busy["invalid-cal@example.com"] == [{"calendar_id": "invalid-cal@example.com", "calendar_summary": "invalid-cal@example.com", "error": "notFound (global)"}]`; fixture busy still populated (21:00–22:00Z); no top-level error.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — next-hour window: `busy["invalid-cal@example.com"] == [{"calendar_id": "invalid-cal@example.com", "calendar_summary": "invalid-cal@example.com", "error": "notFound (global)"}]`, fixture busy `[]`, free_slots the full window, no top-level error. With the Jul 1 window the fixture's busy was populated (21:00–22:00Z) alongside the same error entry (that call's free_slots showed the CAL31 defect).

---

### TC-CAL34: free_slots covers full window when no busy times

**Prompt**
> "Find free slots for {CALENDAR_ID} between 2026-07-10T00:00:00Z and 2026-07-10T01:00:00Z" *(no events in this window)*

**Checks**
- `free_slots` is exactly `[{"start": "2026-07-10T00:00:00Z", "end": "2026-07-10T01:00:00Z"}]`
- Confirms the complement logic handles the empty-busy case

**Result (2026-09-04) ✅ PASS**
find_free_slots SACAL 2026-07-10T00:00:00Z..01:00:00Z, no events -> free_slots exactly [{"start":"2026-07-10T00:00:00Z","end":"2026-07-10T01:00:00Z"}].

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `free_slots == [{"start": "2026-07-10T00:00:00Z", "end": "2026-07-10T01:00:00Z"}]`.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `free_slots == [{"start": "2026-07-10T00:00:00Z", "end": "2026-07-10T01:00:00Z"}]`.

---

### TC-CAL35: Contiguous busy periods merged in free_slots

**Setup:** two back-to-back events with no gap (or overlapping events)

**Prompt**
> "Find free slots for {CALENDAR_ID} over a period with two adjacent events"

**Checks**
- The two busy periods are merged in the free slot calculation
- `free_slots` does not include a zero-length or negative-length gap between them
- Confirms the interval merge logic in `find_free_slots`

**Result (2026-09-04) ✅ PASS**
Two adjacent events (14:00-15:00Z, 15:00-16:00Z) -> busy merged to single {14:00:00Z..16:00:00Z}; free_slots {13:00-14:00Z} and {16:00-17:00Z}, no zero/negative gap between. Interval-merge confirmed. (adjacent events cleaned up)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — back-to-back events 10–11 and 11–12 PT on Jul 8: one busy period 10:00–12:00 (freebusy already joins them) and free_slots 09–10, 12–13 with no zero-length gap. The tool's own merge is shown by TC-CAL32's cross-calendar overlap (14:00–15:00 + 14:30–15:30 → one gap ending 15:30).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — back-to-back events 10–11 and 11–12 PT on Jul 8 → one busy period 10:00–12:00 (freebusy joins them) and free_slots 09–10, 12–13, no zero-length gap. The tool's own merge shown in CAL32 (14:00–15:00 + 14:30–16:00 across calendars → one gap ending 16:00).

---

### TC-CAL78: find_free_slots error shape — summary fallback and no extra API call on the happy path (issue #691) (unit test)

**Background:** two invariants of the #691 fix (TC-CAL33 covers the headline shape change) that aren't reliably distinguishable live: (1) `calendar_summary` in the error entry comes from the user's own `calendar_cache`-backed calendar list, falling back to the bare `calendar_id` only when that calendar isn't in the list — TC-CAL33's `invalid-cal@example.com` is never in the list either way, so it can't tell "summary looked up and happened to equal the id" apart from "lookup never ran"; and (2) the summary lookup is gated on at least one calendar actually erroring, so an all-readable `find_free_slots` call costs exactly one API call (the freebusy query), same as before the fix — not reliably forceable against the live API without mocking the calendar-list call to prove it was (or wasn't) made. Verified by unit test instead.

**Checks (unit test)**
- `tests/test_calendar.py::TestFindFreeSlots::test_unreadable_calendar_reports_full_error_shape` — a calendar list containing the erroring id's real summary ("Team Cal") produces `busy["cal-2"] == [{"calendar_id": "cal-2", "calendar_summary": "Team Cal", "error": "notFound (global)"}]` — the summary is genuinely looked up, not just echoing the id.
- `tests/test_calendar.py::TestFindFreeSlots::test_error_shape_summary_falls_back_to_id_when_calendar_not_in_list` — the same failure with the erroring id absent from the calendar list falls back to `calendar_summary == "cal-2"`.
- `tests/test_calendar.py::TestFindFreeSlots::test_summary_fetch_failure_does_not_break_find_free_slots` — a calendar-list fetch that itself raises still returns the error entry (id-fallback summary), proving the best-effort lookup can never turn a working `find_free_slots` call into a failing one.
- `tests/test_calendar.py::TestFindFreeSlots::test_all_readable_path_never_fetches_the_calendar_list` — with every calendar readable, `calendar_cache.get_list` and `calendarList().list()` are both asserted not called — the happy path stays a single API call.

**Result (2026-09-10) ✅ PASS** — `tests/test_calendar.py -k TestFindFreeSlots` — 9 passed, including all 4 cited cases. `/code-review high origin/develop...HEAD` surfaced 2 non-blocking findings, neither exercised by these invariants: `summary_by_id`'s `c.get("summary") or c["id"]` (this fix) falls back to the id on a falsy *or empty-string* summary, while `list_all_events`' equivalent (`calendar.py:981`) only falls back on a *missing* key — a calendar with a genuinely empty-string `summary` would report differently between the two tools, contradicting the docstring's "same shape" claim for that edge case; and the id→summary lookup is duplicated rather than shared between the two tools. Neither affects correctness for a real (non-empty-string) summary. Filed as follow-up #726.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — unit-level evidence: the four named `TestFindFreeSlots` tests pass (`uv run python -m pytest tests/test_calendar.py -k ...` 44 passed; full file 104 passed).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — the four named `TestFindFreeSlots` tests pass (run explicitly by node ID).

---

### TC-CAL79: Changing or removing either unchangeable ACL rule returns an actionable error (issue #459) ⚠️ destructive

**Background:** a secondary calendar's ACL holds two `owner` rules that no one can change. Any `acl().delete()` or `acl().insert()` touching them returns a 403, even a no-op re-grant of `owner`; both were confirmed live on 2026-10-05.
- The primary-owner rule, `user:<calendar_id>`, returns `cannotChangeOwnerAcl` ("Cannot change the access level of calendars primary owner.").
- The authenticated account's own rule, `user:<account email>`, returns `cannotChangeOwnAcl` ("Cannot change your own access level.").

Before #459 both tools returned the raw `HttpError` string; they now return a message naming the restriction, like `remove_calendar_from_list`'s `cannotUnsubscribeFromOwnedCalendar` handling (TC-CAL59). Only `remove_calendar_acl`'s primary-owner message points at `delete_calendar`. An insert that tried to change a grant is never told to delete the calendar (PR #912 QA round 1).

**Setup:** create a disposable calendar with `create_calendar(summary="QA-OwnerAcl")`; call it `{OWNER_TEST_CAL}`. Call `list_calendar_acl(calendar_id="{OWNER_TEST_CAL}")`. It shows two `role: "owner"`, `scope_type: "user"` rules:
- `{PRIMARY_OWNER_RULE_ID}`: the one whose `scope_value` equals `{OWNER_TEST_CAL}`, so its id is `user:{OWNER_TEST_CAL}`.
- `{ACCOUNT_RULE_ID}`: the one whose `scope_value` is the authenticated account. Call that `scope_value` `{ACCOUNT_EMAIL}`.

**Checks: primary-owner rule (`cannotChangeOwnerAcl`)**
- `remove_calendar_acl(calendar_id="{OWNER_TEST_CAL}", rule_id="{PRIMARY_OWNER_RULE_ID}")` returns `{"error": "Google does not allow removing the access rule of a calendar's primary owner (reason: cannotChangeOwnerAcl). Use delete_calendar instead to permanently delete a calendar you own."}`, not a raw `<HttpError 403 ...>` string
- `add_calendar_acl(calendar_id="{OWNER_TEST_CAL}", role="reader", scope_type="user", scope_value="{OWNER_TEST_CAL}", send_notifications=false)` returns `{"error": "Google does not allow changing the access level of a calendar's primary owner (reason: cannotChangeOwnerAcl); that rule always stays 'owner'."}`, with no mention of `delete_calendar`

**Checks: account's own rule (`cannotChangeOwnAcl`)**
- `remove_calendar_acl(calendar_id="{OWNER_TEST_CAL}", rule_id="{ACCOUNT_RULE_ID}")` returns `{"error": "Google does not allow changing or removing your own access rule on a calendar (reason: cannotChangeOwnAcl)."}`
- `add_calendar_acl(calendar_id="{OWNER_TEST_CAL}", role="reader", scope_type="user", scope_value="{ACCOUNT_EMAIL}", send_notifications=false)` returns the same `cannotChangeOwnAcl` message

**Checks: unchanged state and raw fallthrough**
- A follow-up `list_calendar_acl(calendar_id="{OWNER_TEST_CAL}")` still shows both rules with `role: "owner"`
- A different failure still passes through raw: `remove_calendar_acl(calendar_id="{OWNER_TEST_CAL}", rule_id="totally-invalid-rule-id")` returns `{"error": "<HttpError 400 ...>"}` with neither message (same as TC-CAL68)

**Cleanup:** `delete_calendar(calendar_id="{OWNER_TEST_CAL}")`.

**Result (2026-10-05) ❌ FAIL** (PR #912 round 1, Kit). The setup's `{OWNER_RULE_ID}` (the authenticated account's `user:<email>` rule) isn't the primary owner on a secondary calendar. Removing it, or `add_calendar_acl(role="reader")` for that email, returns Google's raw `403 cannotChangeOwnAcl` ("Cannot change your own access level."), which the PR doesn't map. Both checks pass against the calendar's own-id rule (`user:<calendar_id>`): each returns the mapped `cannotChangeOwnerAcl` message, and a later `list_calendar_acl` still shows that rule as `owner`. The invalid-rule-id check passes (raw `HttpError 400`). Cleanup done.

**Result (2026-10-05) ✅ PASS** (PR #912 round 2, Kit, against `9a85809` after a fresh reconnect). Every check passes against a fresh `QA-OwnerAcl` calendar, with exactly the strings documented:
- Primary-owner rule: remove returns the `cannotChangeOwnerAcl` message, which names `delete_calendar`. Add returns the change message, without `delete_calendar`.
- Account's own rule: both remove and add return the `cannotChangeOwnAcl` message.
- A follow-up `list_calendar_acl` still shows both rules as `owner`.
- An invalid rule id still passes through as raw `HttpError 400`.

Cleanup done.

**Result (2026-10-12) ✅ PASS** (PR #1011 round 1, Sky, against `1a8053e` after a fresh reconnect). Regression check after the reason check moved to the shared `tools/http_errors.py` (#916). On a fresh `QA-OwnerAcl` calendar every check returns exactly the documented string: primary-owner remove (`cannotChangeOwnerAcl`, names `delete_calendar`) and add (change message, no `delete_calendar`); own-rule remove and add (`cannotChangeOwnAcl`); a follow-up `list_calendar_acl` still shows both rules as `owner`; `totally-invalid-rule-id` passes through as raw `HttpError 400`. Cleanup done.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — on fresh `QA-OwnerAcl`: remove primary-owner rule → exact `cannotChangeOwnerAcl` message naming `delete_calendar`; add reader on that rule → exact `cannotChangeOwnerAcl ... always stays 'owner'` message without `delete_calendar`; remove/add on the account's own rule → exact `cannotChangeOwnAcl` message both times; follow-up list still 2 owner rules; invalid rule id still raw `HttpError 400`. Calendar deleted.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — on fresh owned `QA-anky-J-minimal`: remove primary-owner rule → exact `cannotChangeOwnerAcl` message naming `delete_calendar`; add reader on it → exact `...; that rule always stays 'owner'.` without `delete_calendar`; remove/add on the account's own rule → exact `cannotChangeOwnAcl` message both times; follow-up list still 2 owner rules; `totally-invalid-rule-id` still raw `HttpError 400`. Calendar deleted (CAL51).

---

### TC-CAL80: `list_calendar_acl` returns a complete list with no partial marker on a normal calendar (issue #615)

**Background:** #615 moved `list_calendar_acl` onto the shared `iter_pages` helper (`tools/pagination.py`), with 250 rules per page, a 100-page bound, a `{"error": ..., "partial": true}` entry when a later page fails or the bound is hit, and the shared response-size cap. This is the live regression check that the normal path is unchanged.

**Checks**
- Call `list_calendar_acl(calendar_id="{CALENDAR_ID}")`
- Returns the same rules as TC-CAL60 (each with `id`, `role`, `scope_type`, `scope_value`)
- No entry has an `error` or `partial` key

**Result (2026-10-05) ✅ PASS** (PR #912 round 1, Kit). The fixture calendar returned its 2 rules (its own-id owner rule and the account's owner rule), each with `id`/`role`/`scope_type`/`scope_value`, and no `error` or `partial` key.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — fixture calendar: same 2 rules as TC-CAL60, each with the four fields, no `error`/`partial` key.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — fixture calendar: same 2 rules as TC-CAL60, each with the four fields, no `error`/`partial` key.

---

### TC-CAL81: `list_calendar_acl` partial failure, page bound, and size cap (issue #615) (unit test)

**Background:** a page-2 failure, a never-ending `nextPageToken`, and a response over `MAX_TOOL_RESPONSE_CHARS` can't be forced against the live API (no fixture calendar has more than one page of rules; see TC-CAL76). Verified by unit test instead.

**Checks (unit test)**
- `tests/test_calendar.py::TestListCalendarAcl::test_later_page_failure_keeps_earlier_rules_and_flags_partial`: page 1's rules are kept, followed by one `{"error": ..., "partial": True}` entry naming the page count, the rule count, and the API error.
- `tests/test_calendar.py::TestListCalendarAcl::test_never_ending_page_token_is_bounded_and_flagged_partial`: the loop stops at the page bound and flags the list as partial instead of hanging.
- `tests/test_calendar.py::TestListCalendarAcl::test_oversized_response_raises_size_cap_error`: an oversized result raises the shared `ValueError` naming `list_calendar_acl`.
- `tests/test_calendar.py::TestListCalendarAcl::test_requests_the_max_page_size`: `maxResults=250` is sent.
- `tests/test_calendar.py::TestListCalendarAcl::test_api_error_returns_error_list`: a first-page failure still returns plain `[{"error": ...}]`, with no `partial` key.
- `tests/drive/test_files.py::TestListDrives::test_never_ending_page_token_is_bounded`: the same helper bounds `list_drives`.

**Result (2026-10-05) ✅ PASS** (PR #912 round 1, Kit). Every named unit test passes.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — unit-level evidence: the five named `TestListCalendarAcl` tests pass, and `tests/drive/test_files.py::TestListDrives::test_never_ending_page_token_is_bounded` passes.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — the five named `TestListCalendarAcl` tests and `tests/drive/test_files.py::TestListDrives::test_never_ending_page_token_is_bounded` pass (explicit node IDs).

---

### TC-CAL82: `get_event` shape unchanged after sharing `_shape_event` (issue #627)

**Background:** #627 made `get_event` call `_shape_event` (shared with `list_events`/`list_all_events`) instead of its own copy, and made the shared helper tolerate explicit `null` for `start`/`end`/`organizer`/`attendees`. This is the live regression check on the shape.

**Setup:** any event in `{CALENDAR_ID}`, e.g. from `list_events(calendar_id="{CALENDAR_ID}")`; call its `id` `{EVENT_ID}`.

**Checks**
- Call `get_event(calendar_id="{CALENDAR_ID}", event_id="{EVENT_ID}")`
- Returns exactly these keys: `id`, `summary`, `start`, `end`, `location`, `description`, `organizer`, `attendees`, `recurrence`, `html_link`, `status`, `created`, `updated`
- `created` and `updated` are RFC 3339 timestamps, not `null`
- `start`/`end`/`organizer`/`attendees` match the same event's entry in `list_events(calendar_id="{CALENDAR_ID}")` (fields both tools return)

**Result (2026-10-05) ✅ PASS** (PR #912 round 1, Kit). `get_event` on the `QA Test Event` fixture returned exactly the 13 listed keys, with `created`/`updated` as RFC 3339 timestamps. `start`/`end`/`organizer`/`attendees` match its `list_events` entry.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — fixture event: exactly the 13 listed keys; created `2026-09-03T05:32:14.000Z`, updated `...14.740Z`; start/end/organizer/attendees identical to its `list_events` entry.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — fixture event: exactly the 13 listed keys; created `2026-09-03T05:32:14.000Z`, updated `2026-09-03T05:32:14.740Z`; start/end/organizer/attendees identical to its `list_events` entry (time_min 2026-01-01 listing).

---

### TC-CAL83: `_shape_event` null guards and collision guard (issue #627) (unit test)

**Background:** the Calendar API doesn't reliably produce an explicit `null` for these fields on demand, so the null handling is verified by unit test.

**Checks (unit test)**
- `tests/test_calendar.py::TestShapeEvent::test_explicit_nulls_do_not_crash`: `start`/`end`/`organizer` set to `None` shape to `None`, and `attendees: None` shapes to `[]`, with no `AttributeError`.
- `tests/test_calendar.py::TestShapeEvent::test_extra_key_colliding_with_a_shaped_field_raises`: an `extra` kwarg that collides with a shaped field raises `ValueError` instead of silently overwriting it.
- `tests/test_calendar.py::TestGetEvent::test_null_organizer_does_not_crash` and `tests/test_calendar.py::TestCreateUpdateEventNullTimes`: `get_event`, `create_event`, and `update_event` all survive a `null` start or organizer.

**Result (2026-10-05) ✅ PASS** (PR #912 round 1, Kit). Every named unit test passes.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — unit-level evidence: `TestShapeEvent` (two named tests), `TestGetEvent::test_null_organizer_does_not_crash`, `TestCreateUpdateEventNullTimes` all pass.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `TestShapeEvent` (two named tests), `TestGetEvent::test_null_organizer_does_not_crash`, `TestCreateUpdateEventNullTimes` pass.

---

### TC-CAL84: `list_all_events` fan-out cap is process-wide and configurable; calendar summaries match `find_free_slots` (issues #626, #726) (unit test)

**Background:** whether two overlapping calls share one concurrency budget isn't observable from a live response, and an empty-string calendar summary can't be set through the Calendar UI. Verified by unit test instead.

**Checks (unit test)**
- `tests/test_calendar.py::TestListAllEvents::test_fan_out_cap_is_shared_across_concurrent_invocations`: two overlapping `list_all_events` calls never exceed one cap of in-flight `events().list()` calls in total. A per-call semaphore fails this test; that was confirmed with a mutation check before the PR was opened.
- `tests/test_calendar.py::TestListAllEventsConcurrencyEnv`: `LIST_ALL_EVENTS_MAX_CONCURRENCY` defaults to 20, overrides the cap when set, and is floored at 1.
- `tests/test_calendar.py::TestFindFreeSlots::test_empty_string_summary_matches_list_all_events`: a calendar whose `summary` is `""` reports `calendar_summary: ""` from both tools; only a calendar missing from the user's list falls back to its id.

**Result (2026-10-05) ✅ PASS** (PR #912 round 1, Kit). Every named unit test passes. Live spot check: `list_all_events` and `find_free_slots` over the fixture calendar plus a nonexistent id both report `calendar_summary: "mcp-gee-sweet-qa"` for the real calendar and fall back to the bare id for the missing one.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — unit-level evidence: `test_fan_out_cap_is_shared_across_concurrent_invocations`, `TestListAllEventsConcurrencyEnv`, `test_empty_string_summary_matches_list_all_events` pass.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `test_fan_out_cap_is_shared_across_concurrent_invocations`, `TestListAllEventsConcurrencyEnv`, `test_empty_string_summary_matches_list_all_events` pass.

---

## `create_event` — recurrence support

### TC-CAL36: Create a weekly recurring event ⚠️ destructive

**Prompt**
**Playwright: required**
> "Create a recurring event called 'QA-Weekly-Standup' in {CALENDAR_ID} every Monday from 9am to 9:30am Pacific time, starting 2026-07-06"

**Checks**
- Event created successfully
- Response includes `recurrence` field containing an RRULE string with `FREQ=WEEKLY` and `BYDAY=MO`
- `html_link` is present
- Verify with `get_event` that the master event's `recurrence` field is non-null
- Follow-up: `list_events(expand_recurring=True)` shows multiple Monday instances

**Cleanup:** none here. TC-CAL39 to TC-CAL42 reuse this series, and TC-CAL42 deletes it. In a run that stops before TC-CAL42, `delete_event` the master by the ID this case returned (#886).

**Result (2026-06-24) ✅** — Event created with `id: 3n4mjvi13au7fg1ce0np9ca73k`, `recurrence: ["RRULE:FREQ=WEEKLY;BYDAY=MO"]`, `status: confirmed`, `html_link` present. Confirmed master ID has no date suffix.

**Result (2026-09-04) ✅ PASS**
create_event recurring weekly -> id dmp5oe7qd342n5odt7a0hqmnhk (no date suffix), recurrence ["RRULE:FREQ=WEEKLY;BYDAY=MO"], status confirmed, html_link present. get_event(master) recurrence non-null. list_events(expand=True) Jul7-28 -> 4 instances (Jul 7 [DTSTART], 13, 20, 27).

**Result (2026-10-17) ⚠️ PARTIAL — v0.9.2 release pass**
API checks pass; the Playwright step was skipped (the fixture-owner browser can't see SA-owned calendars).
**Corrected (2026-10-17, #1044 audit):** the Playwright check wasn't run: the fixture-owner browser can't see SA-owned calendars (#886).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — started 2026-07-06 (the Monday; the case's 07-07 is a Tuesday) 09:00–09:30 America/Los_Angeles: response `recurrence: ["RRULE:FREQ=WEEKLY;BYDAY=MO"]`, html_link present; `get_event` master recurrence non-null; expanded list shows Monday instances. Playwright: July month view shows QA-Weekly-Standup on Jul 6/13/20/27 (`.playwright-mcp/S2/2026-11-08-tc-cal36-40.png`).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — started 2026-07-06 (the Monday; the case's 07-07 is a Tuesday — stale wording) 09:00–09:30 America/Los_Angeles: response `recurrence: ["RRULE:FREQ=WEEKLY;BYDAY=MO"]`, html_link present, master id has no date suffix; `get_event` master recurrence non-null; expanded list shows Monday instances. Playwright (URL-verified, `J/shots/tc-cal36-40.png`): July month view shows QA-anky-J-Weekly-Standup on Jul 6/13/20/27.

**Result (2026-12-17) ⚠️ PARTIAL — PR #1924 QA round 1 (Rio) @ 9308d20f, `mcp-gee-sweet-rio` (OAuth)** — created 'QA-Weekly-Standup' from 2026-07-06 with `RRULE:FREQ=WEEKLY;BYDAY=MO`. The Cleanup note's "TC-CAL75 reuse this series" doesn't hold: TC-CAL42 removes the recurrence first (see TC-CAL75). Scope: this round checked the new Cleanup step; the case's Playwright step and any check not named here weren't run.

**Result (2026-12-19) ✅ PASS — PR #1953 QA round 1 (Rio) @ bb995fe0, `mcp-gee-sweet-rio` (OAuth)** — Starts Monday 2026-07-06, `RRULE:FREQ=WEEKLY;BYDAY=MO` in the response and from `get_event`; `list_events` expands to Jul 6, 13, 20 and 27. Playwright (month view): Jul 20 and 27 show the event; a Calendar promo covered Jul 6 and 13. Series deleted.

---

### TC-CAL37: Create a daily recurring event with COUNT limit ⚠️ destructive

**Prompt**
**Playwright: required**
> "Create a recurring event called 'QA-Daily-5x' in {CALENDAR_ID} every day at 8am Pacific for exactly 5 occurrences, starting 2026-07-14"

**Checks**
- Response `recurrence` contains `RRULE:FREQ=DAILY;COUNT=5`
- `list_events` with `expand_recurring=True` and appropriate time window returns exactly 5 instances
- No events appear after the 5th occurrence

**Cleanup:** none here. TC-CAL43 reuses this series and deletes it. In a run that stops before TC-CAL43, `delete_event` the master by the ID this case returned (#886).

**Result (2026-06-24) ✅** — Created with `recurrence: ["RRULE:FREQ=DAILY;COUNT=5"]`. `list_events(expand_recurring=True)` for Jul 14–19 returned exactly 5 instances (Jul 14–18). No Jul 19+ instances returned. Each instance had `recurrence: null`.

**Result (2026-09-04) ✅ PASS**
create_event daily COUNT=5 -> recurrence ["RRULE:FREQ=DAILY;COUNT=5"]. list_events(expand=True) Jul14-25 -> exactly 5 instances (Jul 14-18), none after. Each instance recurrence: null.

**Result (2026-10-17) ⚠️ PARTIAL — v0.9.2 release pass**
API checks pass; the Playwright step was skipped (the fixture-owner browser can't see SA-owned calendars).
**Corrected (2026-10-17, #1044 audit):** the Playwright check wasn't run: the fixture-owner browser can't see SA-owned calendars (#886).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — response `RRULE:FREQ=DAILY;COUNT=5`; expanded list for Jul 7–28 shows exactly 5 instances (Jul 14–18), none after. Playwright: 5 QA-Daily-5x chips Jul 14–18 (same screenshot).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — response `RRULE:FREQ=DAILY;COUNT=5`; expanded list for Jul 7–28 shows exactly 5 instances (Jul 14–18), none after. Playwright: 5 QA-anky-J-Daily-5x chips Jul 14–18 (same screenshot).

**Result (2026-12-17) ⚠️ PARTIAL — PR #1924 QA round 1 (Rio) @ 9308d20f, `mcp-gee-sweet-rio` (OAuth)** — created 'QA-Daily-5x' from 2026-07-14 with `RRULE:FREQ=DAILY;COUNT=5`. Left for TC-CAL43, per the new Cleanup. Scope: this round checked the new Cleanup step; the case's Playwright step and any check not named here weren't run.

---

### TC-CAL38: Recurrence absent when not provided

**Prompt**
**Playwright: required**
> "Create a one-time event called 'QA-OneOff' in {CALENDAR_ID} on 2026-07-21 from 2pm to 3pm PT"

**Checks**
- Response `recurrence` is `null` (not set)
- `list_events(expand_recurring=False)` does not include this event as a recurring series
- Confirms non-recurring events are unaffected

**Cleanup:** `delete_event` 'QA-OneOff' by the ID this case returned (#886).

**Result (2026-06-24) ✅** — Created with `recurrence: null`. Appears in `list_events(expand_recurring=False)` with `recurrence: null` — confirms one-off events are unaffected by recurrence logic.

**Result (2026-09-04) ✅ PASS**
create_event one-off QA-OneOff -> recurrence: null. list_events(expand_recurring=False) shows it with recurrence: null, single entry (not a series).

**Result (2026-10-17) ⚠️ PARTIAL — v0.9.2 release pass**
API checks pass; the Playwright step was skipped (the fixture-owner browser can't see SA-owned calendars).
**Corrected (2026-10-17, #1044 audit):** the Playwright check wasn't run: the fixture-owner browser can't see SA-owned calendars (#886).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `QA-OneOff` response `recurrence: null`; appears as a single plain event, never as a series. Playwright: single chip Jul 21 (same screenshot).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `QA-anky-J-OneOff` response `recurrence: null`; in `list_events(expand_recurring=False)` it's one plain entry, recurrence null. Playwright: single chip Jul 21 (same screenshot).

**Result (2026-12-17) ⚠️ PARTIAL — PR #1924 QA round 1 (Rio) @ 9308d20f, `mcp-gee-sweet-rio` (OAuth)** — created 'QA-OneOff', `recurrence: null`. New Cleanup run: `delete_event` → `deleted`. Scope: this round checked the new Cleanup step; the case's Playwright step and any check not named here weren't run.

---

## `list_events` — expand_recurring

### TC-CAL39: expand_recurring=False returns master events

**Setup:** use the recurring event created in TC-CAL36

**Prompt**
**Playwright: required**
> "List events in {CALENDAR_ID} with expand_recurring=False and no time filter"

**Checks**
- Response contains the master recurring event (not individual instances)
- Each recurring event has a `recurrence` field with RRULE strings
- The master event `id` does not contain an underscore + date suffix (instance IDs do)
- Non-recurring events also appear (one entry each)

**Result (2026-06-24) ✅** — `list_events(expand_recurring=False, query="QA-")` returned 3 items: QA-Weekly-Standup (recurrence: WEEKLY/MO), QA-Daily-5x (recurrence: DAILY/COUNT=5), QA-OneOff (recurrence: null). All master IDs had no date suffix. Confirms `singleEvents=False` path works correctly.

**Result (2026-09-04) ✅ PASS**
list_events(expand_recurring=False, query="QA-") -> masters QA-Weekly-Standup (WEEKLY/MO), QA-Daily-5x (DAILY/COUNT=5), QA-OneOff (null), plus non-recurring QA-Timed-Updated & QA-Full-Test. All master IDs suffix-free; no instance IDs present.

**Result (2026-10-17) ⚠️ PARTIAL — v0.9.2 release pass**
API checks pass; the Playwright step was skipped (the fixture-owner browser can't see SA-owned calendars).
**Corrected (2026-10-17, #1044 audit):** the Playwright check wasn't run: the fixture-owner browser can't see SA-owned calendars (#886).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — no time filter: returned the QA-Weekly-Standup master once (id `93frfanrt24vsfboi5b4tcnjn4`, no `_date` suffix, recurrence RRULE) plus the future one-off `QA-S2-Future dinner` once. (QA-Daily-5x ended in July, so is correctly absent for time_min=now.) Playwright: the series in the UI (same month screenshot).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — no time filter: returned the Weekly-Standup master once (id `qp7mm1vu...` with no `_date` suffix, recurrence RRULE) plus the future one-offs (lunch, dinner, AllDay-2) once each; no instance IDs. With `time_min` Jul 1 and `query="QA-anky-J"`, Daily-5x also appears once as master (`RRULE:FREQ=DAILY;COUNT=5`). Playwright: same month screenshot.

---

### TC-CAL40: expand_recurring=True (default) expands instances

**Setup:** use the recurring event created in TC-CAL36

**Prompt**
**Playwright: required**
> "List events in {CALENDAR_ID} between 2026-07-07T00:00:00Z and 2026-07-28T23:59:59Z"

**Checks**
- Response contains individual Monday instances (e.g. 4 Mondays in a 4-week window)
- Each instance `id` contains the base event ID plus a date suffix
- `recurrence` field is `null` on individual instances (it lives on the master)

**Result (2026-06-24) ✅** — Returned 4 instances (Jul 7, 13, 20, 27). Each ID had the `_YYYYMMDDTHHMMSSZ` suffix. `recurrence: null` on all instances. Note: Jul 7 is the original start date (Tuesday); the API kept it as the first instance and subsequent occurrences fell on Mondays per BYDAY=MO.

**Result (2026-09-04) ✅ PASS**
list_events(expand_recurring=True default) Jul7-28 for QA-Weekly-Standup -> 4 individual instances, each id ends `_YYYYMMDDTHHMMSSZ`, recurrence: null on each.

**Result (2026-10-17) ⚠️ PARTIAL — v0.9.2 release pass**
API checks pass; the Playwright step was skipped (the fixture-owner browser can't see SA-owned calendars).
**Corrected (2026-10-17, #1044 audit):** the Playwright check wasn't run: the fixture-owner browser can't see SA-owned calendars (#886).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — Jul 7–28 window: Monday instances Jul 13, 20, 27 (3, since Jul 7 is a Tuesday), ids `93frfanrt24vsfboi5b4tcnjn4_2026MMDDT160000Z`, each `recurrence: null`. Playwright: same month screenshot.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — Jul 7–28 window: Monday instances Jul 13, 20, 27 (3, since the series starts Jul 6), ids `qp7mm1vu..._2026MMDDT160000Z`, each `recurrence: null`. Playwright: same month screenshot.

---

## `update_event` — recurrence support

### TC-CAL41: Update RRULE on a master event ⚠️ destructive

**Setup:** use the weekly recurring event from TC-CAL36; retrieve its master event ID via `list_events(expand_recurring=False)`

**Prompt**
> "Update the recurring event 'QA-Weekly-Standup' in {CALENDAR_ID} — change it from weekly to every 2 weeks"

**Checks**
- Response `recurrence` reflects the new RRULE (e.g. `RRULE:FREQ=WEEKLY;INTERVAL=2;BYDAY=MO`)
- `list_events(expand_recurring=True)` for a 4-week window now returns 2 instances (not 4)
- Other fields (`summary`, `start`, `end`) are unchanged

**Result (2026-06-24) ✅** — Patched master with `recurrence: ["RRULE:FREQ=WEEKLY;INTERVAL=2;BYDAY=MO"]`. Response echoed the new RRULE. `list_events(expand_recurring=True)` for Jul 7–28 returned 2 instances (Jul 7 and Jul 20) vs 4 previously. `summary` and `start`/`end` unchanged.

**Result (2026-09-04) ✅ PASS**
update_event(master, recurrence=["RRULE:FREQ=WEEKLY;INTERVAL=2;BYDAY=MO"]) -> response echoes new RRULE. list_events(expand=True) Jul7-28 -> 2 instances (Jul 7, Jul 20) vs 4 before. summary/start/end unchanged.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
API checks pass; the Playwright step was skipped (the fixture-owner browser can't see SA-owned calendars).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — response `recurrence: ["RRULE:FREQ=WEEKLY;INTERVAL=2;BYDAY=MO"]`, summary/start/end unchanged; 4-week window Jul 6–Aug 2 now returns 2 instances (Jul 6, Jul 20) instead of 4.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — response `recurrence: ["RRULE:FREQ=WEEKLY;INTERVAL=2;BYDAY=MO"]`, summary/start/end unchanged; 4-week window Jul 6–Aug 2 now returns 2 instances (Jul 6, Jul 20) instead of 4.

---

### TC-CAL42: Remove recurrence by passing an empty list ⚠️ destructive

**Setup:** use the weekly recurring event from TC-CAL36 (master event ID)

**Prompt**
> "Update the master 'QA-Weekly-Standup' event in {CALENDAR_ID} and remove its recurrence to make it a one-off event — pass an empty recurrence list"

**Checks**
- Response `recurrence` is `null` or absent
- Event no longer appears as a series in `list_events(expand_recurring=False)`
- Only a single instance exists at the original start date

**Cleanup:** `delete_event` TC-CAL36's 'QA-Weekly-Standup' by its ID. This is the last case that uses it (#886).

**Result (2026-06-24) ✅** — Patched master with `recurrence: []`. Response returned `recurrence: null`. `list_events(expand_recurring=False)` showed QA-Weekly-Standup with `recurrence: null` — one entry, no series. Only the Jul 7 occurrence remains.

**Result (2026-09-04) ✅ PASS**
update_event(master, recurrence=[]) -> response recurrence: null. list_events(expand_recurring=False) -> QA-Weekly-Standup single entry, recurrence: null, no series. Only Jul 7 occurrence remains.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
API checks pass; the Playwright step was skipped (the fixture-owner browser can't see SA-owned calendars).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `recurrence=[]` → response `recurrence: null`; `expand_recurring=False` lists it with `recurrence: null`; expanded Jul 5–Dec list has only the single Jul 6 occurrence.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `recurrence=[]` → response `recurrence: null`; `expand_recurring=False` lists it once with `recurrence: null`; expanded Jul 5–Dec 31 list has only the single Jul 6 occurrence.

---

### TC-CAL43: Update a single instance without affecting the series ⚠️ destructive

**Setup:** use the recurring event from TC-CAL37; get an instance event ID (contains date suffix) via `list_events(expand_recurring=True)`

**Prompt**
> "Update just the first occurrence of 'QA-Daily-5x' in {CALENDAR_ID} — rename it 'QA-Daily-5x (Modified)' using its instance event ID"

**Checks**
- That one instance has `summary: 'QA-Daily-5x (Modified)'`
- Other instances still have `summary: 'QA-Daily-5x'` (unchanged)
- The master event `summary` is unchanged (verify with `get_event` on the master ID)
- Confirms instance-level patching creates an exception override, not a series update

**Cleanup:** `delete_event` TC-CAL37's 'QA-Daily-5x' master by its ID, which removes every instance, the modified one included. This is the last case that uses it (#886).

**Result (2026-06-24) ✅** — Patched instance `9lrphvbvegq03163gjh7fu35qo_20260714T150000Z` with `summary: 'QA-Daily-5x (Modified)'`. Jul 15–18 instances still returned `summary: 'QA-Daily-5x'`. `get_event` on master `9lrphvbvegq03163gjh7fu35qo` returned `summary: 'QA-Daily-5x'` and `recurrence: ["RRULE:FREQ=DAILY;COUNT=5"]` unchanged. Instance-level exception confirmed.

**Result (2026-09-04) ✅ PASS**
update_event(instance jkk1ai0c..._20260714T150000Z, summary="QA-Daily-5x (Modified)") -> that instance renamed; Jul 15-18 instances still "QA-Daily-5x"; get_event(master jkk1ai0cv78e92jdf3qa6ts130) summary "QA-Daily-5x", recurrence ["RRULE:FREQ=DAILY;COUNT=5"] unchanged. Instance-level exception override confirmed.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
API checks pass; the Playwright step was skipped (the fixture-owner browser can't see SA-owned calendars).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — instance `..._20260714T150000Z` renamed `QA-Daily-5x (Modified)`; Jul 15–18 instances still `QA-Daily-5x`; master `get_event` summary unchanged with `RRULE:FREQ=DAILY;COUNT=5`; non-expanded list shows the override as a separate exception entry.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — instance `..._20260714T150000Z` renamed `QA-anky-J-Daily-5x (Modified)`; Jul 15–18 instances still `QA-anky-J-Daily-5x`; master `get_event` summary unchanged with `RRULE:FREQ=DAILY;COUNT=5`.

**Result (2026-12-17) ⚠️ PARTIAL — PR #1924 QA round 1 (Rio) @ 9308d20f, `mcp-gee-sweet-rio` (OAuth)** — renamed instance `…_20260714T150000Z` to 'QA-Daily-5x (Modified)'. New Cleanup run: `delete_event` on the master → `deleted`; an expanded July `list_events` then has no Daily-5x instance, the modified one included. Scope: this round checked the new Cleanup step; the case's Playwright step and any check not named here weren't run.

---

## `list_all_events`

### TC-CAL69: Defaults to every subscribed calendar and returns a flat list

**Setup:** `{CALENDAR_ID}` and `{CALENDAR_ID_2}` are both subscribed and each has at least one event in the window below (e.g. TC-CAL20's 'QA-Timed-Test' on 2026-07-01 in `{CALENDAR_ID}`).

**Prompt**
> Call `list_all_events(time_min="2026-07-01T00:00:00Z", time_max="2026-07-02T00:00:00Z")` with no `calendar_ids`.

**Checks**
- Response is a flat list (`list`), not a dict
- 'QA-Timed-Test' appears with `calendar_id` equal to `{CALENDAR_ID}` and `calendar_summary` equal to that calendar's actual summary from `list_calendars`
- Every returned event has both `calendar_id` and `calendar_summary` populated
- Confirms omitting `calendar_ids` fans out across the full `list_calendars` result, not just one calendar

**Result (2026-07-30) ⚠️ partial** — This worktree's connected account has no `mcp-gee-sweet-qa`/`QA-Timed-Test` fixtures set up (real OAuth personal account, no scratch calendar present). Ran with no `calendar_ids` and a 1-day window instead: response was a flat `list`, every returned event had both `calendar_id` and `calendar_summary` populated correctly, sourced from more than one calendar. The specific 'QA-Timed-Test' fixture assertion could not be checked. Structural behavior confirmed; named-fixture assertion blocked on missing fixtures, not a PR defect.

**Result (2026-09-04) ✅ PASS**
list_all_events no calendar_ids, 2026-07-01..02 -> flat list; QA-Timed-Updated present with calendar_id=SACAL, calendar_summary="mcp-gee-sweet-qa-renamed" (SACAL's real summary); every event has both fields; fanned out across full list_calendars (MINCAL empty in window, correctly absent). (Event is the CAL24/25-renamed 'QA-Timed-Test'.)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — no calendar_ids, Jul 1 window: flat list with the fixture's event (`QA-Timed-Updated`, i.e. TC-CAL20's event after TC-CAL24's rename) tagged `calendar_summary: "mcp-gee-sweet-qa"`, and the scratch calendar's `QA-S2-Cal2-Overlap` tagged `mcp-gee-sweet-qa-renamed`; every entry has both fields.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — no calendar_ids, Jul 1 window: flat list with the fixture's `QA-anky-J-Timed-Updated` (TC-CAL20's event after the rename) tagged `calendar_summary: "mcp-gee-sweet-qa"`, and the scratch calendar's two events tagged `QA-anky-J-cal2`; every entry has both fields.

---

### TC-CAL70: Explicit calendar_ids restricts the fan-out

**Prompt**
> Call `list_all_events(calendar_ids=["{CALENDAR_ID}"], time_min="2026-07-01T00:00:00Z", time_max="2026-07-02T00:00:00Z")`.

**Checks**
- Every event in the response has `calendar_id: "{CALENDAR_ID}"` — no event from `{CALENDAR_ID_2}` or any other subscribed calendar appears, even if it has events in the same window
- Confirms `calendar_ids` narrows the query instead of always hitting every subscribed calendar

**Result (2026-07-30) ✅** — Called with two explicit `calendar_ids` (real subscribed calendars, no shared/duplicate `summary` between them) and a narrow window (both empty in that window). Response was an empty flat list — no third calendar's events leaked in. Confirms `calendar_ids` restricts the fan-out.

**Result (2026-09-04) ✅ PASS**
list_all_events calendar_ids=[SACAL] -> only SACAL's event; QA-MinCal-Event (on MINCAL, same window) absent. Fan-out restricted.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — only the fixture event returned; the scratch calendar's same-window event absent.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — only the fixture event returned; the scratch calendar's same-window events absent.

---

### TC-CAL71: group_by_calendar=True groups by calendar summary

**Setup:** same fixtures as TC-CAL69 — both calendars have at least one event in the window.

**Prompt**
> Call `list_all_events(calendar_ids=["{CALENDAR_ID}", "{CALENDAR_ID_2}"], time_min="2026-07-01T00:00:00Z", time_max="2026-07-02T00:00:00Z", group_by_calendar=true)`.

**Checks**
- Response is a dict keyed by each calendar's `summary` (from `list_calendars`), not a flat list
- Each key's value is that calendar's own event list only
- Events under each key still carry `calendar_id`/`calendar_summary` matching the key they're filed under
- If two calendars share an identical `summary`, both are still present — disambiguated as `"{summary} ({calendar_id})"` — instead of one silently overwriting the other

**Fixed (round 2):** `grouped` was keyed by bare `calendar_summary`, so two calendars sharing a summary collided and the second overwrote the first with no error. Now keyed via `_group_key`, which appends `" ({calendar_id})"` whenever more than one queried calendar shares that summary. No live fixture pair with a duplicate `summary` was available in this environment to reproduce the collision end-to-end (per round 1's Result below) or reconfirm the fix live — covered by `test_group_by_calendar_disambiguates_colliding_summaries` in `tests/test_calendar.py` only. Documented scoping decision, not an oversight.

**Result (2026-07-30) ⚠️ passed but confirms a live defect** — Ran with two calendars whose real `summary` values happened to differ, and grouping worked correctly for that case. However, reading the implementation (`calendar.py:1001`, `grouped[key] = ...` keyed by `calendar_summary`) confirms `/code-review high`'s finding: two calendars sharing an identical `summary` will silently collide — the second overwrites the first in `grouped`, with the first calendar's entire event list dropped and no error/warning. No live fixture pair with a duplicate summary was available in this environment to reproduce it end-to-end, but the code path is unambiguous. **Sending back to Dev — see PR comment.**

**Result (2026-09-04) ✅ PASS**
group_by_calendar=true, [SACAL, MINCAL] -> dict keyed by summary ("mcp-gee-sweet-qa-renamed", "mcp-gee-sweet-qa-minimal"); each key holds only that calendar's events; events' calendar_id/summary match their key. Duplicate-summary disambiguation not reproducible (no colliding pair) — covered by unit test, matches prior runs.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — dict keyed `mcp-gee-sweet-qa` and `mcp-gee-sweet-qa-renamed`, each with its own event carrying matching calendar_id/calendar_summary. Duplicate-summary disambiguation not exercised live (no such pair); covered by `test_group_by_calendar_disambiguates_colliding_summaries` (passes).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — dict keyed `mcp-gee-sweet-qa` (1 event) and `QA-anky-J-cal2` (2 events), each event's calendar_id/calendar_summary matching its key. Duplicate-summary disambiguation not exercised live (no such pair); `test_group_by_calendar_disambiguates_colliding_summaries` passes.

---

### TC-CAL72: One invalid calendar_id does not abort the batch (flat list)

**Prompt**
> Call `list_all_events(calendar_ids=["{CALENDAR_ID}", "invalid-cal@example.com"], time_min="2026-07-01T00:00:00Z", time_max="2026-07-02T00:00:00Z")`.

**Checks**
- The call itself does not raise or return a top-level `{"error": ...}` — it returns a flat list
- Exactly one entry has `calendar_id: "invalid-cal@example.com"` and an `error` field (Calendar API's not-found/forbidden message); that entry has no `id`/`summary`/event fields
- `{CALENDAR_ID}`'s real events (e.g. 'QA-Timed-Test') are still present in the same list, unaffected by the other calendar's failure
- Confirms per-calendar failures are inlined rather than failing the whole call (the `asyncio.gather(..., return_exceptions=True)` fan-out pattern from #183)

**Result (2026-07-30) ✅** — Called with one real calendar_id plus `invalid-cal@example.com`, narrow window. Response was a flat list with exactly one entry for the invalid ID: `{"calendar_id": "invalid-cal@example.com", "calendar_summary": "invalid-cal@example.com", "error": "<HttpError 404 ... notFound ...>"}`. No top-level error, no exception. Confirms per-calendar failure inlining.

**Result (2026-09-04) ✅ PASS**
[SACAL, invalid-cal@example.com] flat -> flat list; exactly one entry {calendar_id:"invalid-cal@example.com", calendar_summary:"invalid-cal@example.com", error:"<HttpError 404 notFound>"} with no event fields; SACAL event still present; no top-level error.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — flat list: fixture event present, plus one `{"calendar_id": "invalid-cal@example.com", "calendar_summary": "invalid-cal@example.com", "error": "<HttpError 404 ...>"}` with no event fields.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — flat list: fixture event present, plus one `{"calendar_id": "invalid-cal@example.com", "calendar_summary": "invalid-cal@example.com", "error": "<HttpError 404 ...>"}` with no event fields; no top-level error.

---

### TC-CAL73: One invalid calendar_id does not abort the batch (group_by_calendar=True)

**Prompt**
> Call `list_all_events(calendar_ids=["{CALENDAR_ID}", "invalid-cal@example.com"], time_min="2026-07-01T00:00:00Z", time_max="2026-07-02T00:00:00Z", group_by_calendar=true)`.

**Checks**
- `result["invalid-cal@example.com"]` (falls back to the raw ID as the key since an inaccessible calendar has no known summary) is exactly `{"error": "...", "calendar_id": "invalid-cal@example.com"}`
- The key for `{CALENDAR_ID}`'s real summary still maps to its normal event list, unaffected by the other calendar's failure

**Fixed (round 2):** the grouped error entry previously carried only `{"error": ...}`, recoverable only via the dict key — which per TC-CAL71's collision defect could itself be ambiguous. Now includes `calendar_id` explicitly, matching the flat-list error shape (TC-CAL72). Covered by `test_one_calendar_erroring_in_group_by_calendar_mode` in `tests/test_calendar.py`; round 1's Result below predates this shape and needs re-verification live.

**Result (2026-07-30, round 1) — superseded, see round 2 below.**

**Result (2026-07-30, round 2) ✅** — Re-ran against `481f13d4` after a fresh `/mcp reconnect` (the first post-fix attempt was caught still serving pre-fix code — see PR comment). `result["invalid-cal@example.com"]` was `{"error": "<HttpError 404 ... notFound ...>", "calendar_id": "invalid-cal@example.com"}` — `calendar_id` now present, confirming the fix live.

**Result (2026-09-04) ✅ PASS**
[SACAL, invalid-cal@example.com] group_by_calendar=true -> result["invalid-cal@example.com"] = {"error":"<HttpError 404 notFound>", "calendar_id":"invalid-cal@example.com"} (calendar_id present — round-2 fix). SACAL summary key -> normal event list, unaffected.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `result["invalid-cal@example.com"] == {"error": "<HttpError 404 ...>", "calendar_id": "invalid-cal@example.com"}`; `mcp-gee-sweet-qa` still maps to its event list.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `result["invalid-cal@example.com"] == {"error": "<HttpError 404 ...>", "calendar_id": "invalid-cal@example.com"}`; `mcp-gee-sweet-qa` still maps to its event list.

---

### TC-CAL74: query is forwarded to every calendar in the fan-out

**Setup:** 'QA-Timed-Test' (TC-CAL20) exists in `{CALENDAR_ID}`; `{CALENDAR_ID_2}` has no event matching the query text.

**Prompt**
> Call `list_all_events(calendar_ids=["{CALENDAR_ID}", "{CALENDAR_ID_2}"], time_min="2026-01-01T00:00:00Z", time_max="2026-12-31T23:59:59Z", query="QA-Timed-Test")`.

**Checks**
- 'QA-Timed-Test' is returned from `{CALENDAR_ID}`
- No events are returned from `{CALENDAR_ID_2}` (confirms `query` was passed as `q` to that calendar's `events().list()` too, not just the first)

**Cleanup:** `delete_event` TC-CAL20's event by its ID (TC-CAL24 renamed it 'QA-Timed-Updated'). This is the last case that uses it (#886).

**Result (2026-07-30) ⏭️ SKIP** — No 'QA-Timed-Test' fixture event exists in this worktree's connected account (fixture calendar/event not set up here). Not run; not a PR defect.

**Result (2026-09-04) ✅ PASS**
[SACAL, MINCAL], full-year window, query="QA-Timed-Updated" -> event returned from SACAL only; nothing from MINCAL. Confirms query forwarded as q to every calendar. (Used renamed event name; fixture 'QA-Timed-Test' n/a under SA.)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `query="QA-Timed-Updated"` (the TC-CAL20 event's current title) over fixture + scratch calendar for 2026: one hit from the fixture; nothing from the scratch calendar, whose `QA-S2-Cal2-Overlap` would otherwise be in range.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `query="QA-anky-J-Timed-Updated"` (TC-CAL20's event's current title) over fixture + scratch calendar for 2026: one hit from the fixture; nothing from the scratch calendar, whose two Jul 1 events would otherwise be in range.

**Result (2026-12-17) ⚠️ PARTIAL — PR #1924 QA round 1 (Rio) @ 9308d20f, `mcp-gee-sweet-rio` (OAuth)** — `list_all_events([{CALENDAR_ID}], 2026, query="QA-Timed")` returned the renamed 'QA-Timed-Updated' only (single calendar: no `{CALENDAR_ID_2}` on this slot). New Cleanup run: `delete_event` → `deleted`. Scope: this round checked the new Cleanup step; the case's Playwright step and any check not named here weren't run.

---

### TC-CAL75: expand_recurring=False returns master events across every queried calendar

**Setup:** TC-CAL42 has already removed TC-CAL36's recurrence by the time this case runs in file order, so create a series here: `create_event(calendar_id={CALENDAR_ID}, summary="QA-CAL75-Series", start="2030-06-10T09:00:00-07:00", end="2030-06-10T09:30:00-07:00", timezone="America/Los_Angeles", recurrence=["RRULE:FREQ=WEEKLY;COUNT=3"])`. Record its `id` as `{SERIES}` (#886).

**Prompt**
> Call `list_all_events(calendar_ids=["{CALENDAR_ID}"], time_min="2030-06-01T00:00:00Z", time_max="2030-07-01T00:00:00Z", expand_recurring=false, query="QA-")`.

**Checks**
- 'QA-CAL75-Series' appears once as its master event (recurrence field populated with RRULE), not expanded into individual instances
- Confirms `expand_recurring=False` is applied per-calendar in the fan-out, matching `list_events`' own `singleEvents`/`orderBy` behavior

**Cleanup:** `delete_event(calendar_id={CALENDAR_ID}, event_id={SERIES})` (#886).

**Result (2026-07-30) ⏭️ SKIP** — TC-CAL36's recurring-event fixture is not present in this worktree's connected account. Not run; not a PR defect.

**Result (2026-09-04) ✅ PASS**
[SACAL], expand_recurring=false, query="QA-" -> QA-Daily-5x once as master (recurrence ["RRULE:FREQ=DAILY;COUNT=5"] populated), not expanded to 5. NOTE: CAL43's instance-override singleton also listed (expected). QA-Weekly-Standup recurrence:null (removed in CAL42). Confirms expand_recurring=False per-calendar in fan-out.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (kai-sa) on SA-owned scratch calendars (TEST_CALENDAR_ID returns 404 to the SA).

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard S2 on `mcp-gee-sweet-oauth`** — `QA-Weekly-Standup` appeared once as its master (`recurrence` RRULE, id without date suffix), not as instances.

**Result (2026-12-17) ❌ FAIL — PR #1924 QA round 1 (Rio) @ 9308d20f, `mcp-gee-sweet-rio` (OAuth)** — run in file order after the PR's cleanups: `list_all_events([{CALENDAR_ID}], expand_recurring=false, query="QA-")` returned QA-Timed-Updated and QA-Weekly-Standup, both `recurrence: null`. TC-CAL42 removed the standup's recurrence, and TC-CAL43's new Cleanup deleted QA-Daily-5x, the series the 2026-09-04 run used instead. No recurring master is left to check. Cleanup run: standup deleted.

**Result (2026-12-17) ❌ FAIL — PR #1924 QA round 2 (Rio) @ b587f66b, `mcp-gee-sweet-rio` (OAuth)** — the Setup's `create_event` as written returned `400 Missing time zone definition for start time` (re-run with `timezone`). The Prompt as written, with no `time_min`, then returned `[]`: the default `time_min` is now, and the Aug 2026 series has ended. With `time_min="2026-01-01T00:00:00Z"`, 'QA-CAL75-Series' appeared once as its master with `RRULE:FREQ=WEEKLY;COUNT=3`. Cleanup run: series deleted.

**Result (2026-12-17) ✅ PASS — PR #1924 QA round 3 (Rio) @ 99043321, `mcp-gee-sweet-rio` (OAuth)** — Setup as written created 'QA-CAL75-Series' (2030-06-10). The Prompt as written returned one item, the 'QA-CAL75-Series' master (id without a date suffix, `recurrence: ["RRULE:FREQ=WEEKLY;COUNT=3"]`), not its instances. Cleanup run: `delete_event` → `deleted`; the calendar then holds only the fixture event for 2026–2030.

---

**Round 2 fixes not covered by a live test case above:**
- The calendar-list fetch backing `summary_by_id` (`calendar.py`, before `_fetch_one`) had no try/except and could abort the whole batch on a transient failure even when `calendar_ids` was given explicitly (so the fetch was only needed for display names). Now caught: with explicit `calendar_ids`, the call proceeds using the bare IDs as display names; with no `calendar_ids` (so there's no other way to know what to query), it returns a single top-level `{"error": ...}` instead of raising. Forcing a live `calendarList().list()` failure isn't something QA can safely trigger against a real account — covered by `test_calendar_list_fetch_failure_with_explicit_calendar_ids_does_not_abort` and `test_calendar_list_fetch_failure_without_calendar_ids_returns_top_level_error` in `tests/test_calendar.py` only. Documented scoping decision, not an oversight.
- `time_min`'s default (`datetime.now(timezone.utc)`) was computed independently inside each concurrent per-calendar task, so calendars in the same call could query against slightly different "now" instants under real contention. Now computed once before the fan-out and reused by every task. Not distinguishable via a single live call's response (there's no observable difference unless an event's start time falls in the microseconds-wide window between two independent `datetime.now()` calls) — covered by `test_default_time_min_is_computed_once_for_the_whole_batch` in `tests/test_calendar.py` only.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — `list_all_events([fixture], expand_recurring=false, query="Standup")` (narrower query than the case's `"QA-"`, run before CAL42): `QA-anky-J-Weekly-Standup` appeared once as its master (id without date suffix, `recurrence` RRULE populated), not as instances.

---

## Cache invalidation for cancelled writes

### TC-CAL85: A Calendar write cancelled while in flight still lands, and the calendar cache is invalidated on the cancel and again once it lands (#1265) ⚠️ requires-oauth ⚠️ destructive

**Background:** Same mechanism as `drive_files.md`'s TC-D301. `scripts/qa_cancel_inflight_write.py` runs the checkout's own tool against the real API and cancels it while its write request is held on its worker thread. The thread can't be stopped, so the calendar's description changes after the cancellation. Every calendar write marks every calendar entry dirty (`primary` and the calendar's address are two cache entries for one calendar), and the script prints that as `calendar cache: every calendar marked dirty` with `(write landed: yes|no)`, then waits for the held write to finish. Event writes don't invalidate the calendar cache, which holds no event data. Run it from the checkout under test with that checkout's OAuth token (`TOKEN_PATH`), on an OAuth identity that owns `{CALENDAR_ID}` (see the identity note at the top of this file). Round 1's Result below ran an earlier version of this case that cancelled `create_event`.

**Prompt**
> (none — script-driven; the steps below are shell commands plus tool calls)

**Steps**
1. `get_calendar(calendar_id={CALENDAR_ID})`. Record its `description` as `{ORIGINAL_DESCRIPTION}` (it may be `null`)
2. `uv run python scripts/qa_cancel_inflight_write.py update_calendar --calendar-id {CALENDAR_ID}`
3. `refresh_cache(calendar_id={CALENDAR_ID})`, then `get_calendar(calendar_id={CALENDAR_ID})`. The script's cache is its own stand-in, so the server's cache still holds step 1's entry until this refresh

**Checks**
- Step 2 prints `cancelled update_calendar while its write was in flight; the tool returned nothing` and ends with `writes sent: 1; landed: 1`
- Step 2 prints `calendar cache: every calendar marked dirty (write landed: no)`, then the same line with `(write landed: yes)`. Before #1265, neither line was printed
- Step 3 returns `description` `TC-1265 description` (the cancelled write landed)
- If step 2 shows only a `(write landed: yes)` line, the write finished before the cancel reached the tool; re-run it

**Cleanup:** `update_calendar(calendar_id={CALENDAR_ID}, description={ORIGINAL_DESCRIPTION})`, or `description=""` if step 1 recorded `null`.

**Result (2026-11-14) ✅ PASS — PR #1492 round 1 (Kit) @ 520a3830, OAuth on `mcp-gee-sweet-kit`** — step 1 printed `calendar cache marked dirty for {CALENDAR_ID} (write landed: no)`, `cancelled create_event while its write was in flight; the tool returned nothing`, then `(write landed: yes)` and `writes sent: 1; landed: 1`, all on the first run. Step 2: `list_events` returned `TC-1265 event` (all-day, 2030-01-01). Event deleted.

**Result (2026-11-14) ✅ PASS — PR #1492 round 2 (Kit) @ 29d6297c, OAuth on `mcp-gee-sweet-kit`, the `update_calendar` version of this case** — step 1: `description` = `QA fixture calendar for mcp-gee-sweet integration tests. Do not delete.` Step 2 printed `calendar cache: every calendar marked dirty (write landed: no)`, `cancelled update_calendar while its write was in flight; the tool returned nothing`, then `(write landed: yes)` and `writes sent: 1; landed: 1`, on the first run. Step 3: `description` = `TC-1265 description`. Cleanup restored the original description. Extra live probes on the same server: (a) `get_calendar("primary")`, then `update_calendar(calendar_id=<primary address>, description=…)`, then `get_calendar("primary")` showed the new description with no `refresh_cache`; (b) `update_calendar({CALENDAR_ID}, description=…, color_id="999")` returned the 400 `Invalid color.` error, and the next `get_calendar` showed the description that landed, not the cached one. Both descriptions restored.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth` + `scripts/qa_cancel_inflight_write.py` run from Aziz's worktree with its own in-place OAuth token** — step 1 description `QA fixture calendar for mcp-gee-sweet integration tests. Do not delete.` Step 2 printed, first run: `calendar cache: every calendar marked dirty (write landed: no)`, `cancelled update_calendar while its write was in flight; the tool returned nothing`, `calendar cache: every calendar marked dirty (write landed: yes)`, `writes sent: 1; landed: 1`. Step 3 after `refresh_cache`: description `TC-1265 description`. Cleanup restored the original description.

---

### TC-CAL86: Text that parses as JSON reaches `create_event` and `update_event` as written; `""` still clears (#1569) ⚠️ destructive

**Background:** mcp JSON-parsed every string argument whose parameter was typed `str | None` before validating it. A description such as `["agenda", "notes"]` was refused with `Input should be a valid string`, and the text `null` became None, so the event was created with no description and no error. Every such parameter is now `NullableText`, which mcp leaves alone. The calendar tools stand in for all of them: `tests/test_text_params.py` checks every registered one the same way. Pass each string argument below exactly as written, as a JSON string, not as an array, object or null.

**Prompt**
> (none — the steps below are tool calls)

**Steps**
1. `create_event(calendar_id={CALENDAR_ID}, summary="TC-CAL86 array", start="2030-02-01", end="2030-02-02", timezone="UTC", description="[\"agenda\", \"notes\"]", location="{\"room\": 4}")`. Record its `id` as `{EVENT_A}`
2. `create_event(calendar_id={CALENDAR_ID}, summary="TC-CAL86 null", start="2030-02-01", end="2030-02-02", timezone="UTC", description="null")`. Record its `id` as `{EVENT_B}`
3. `get_event(calendar_id={CALENDAR_ID}, event_id={EVENT_A})` and `get_event(calendar_id={CALENDAR_ID}, event_id={EVENT_B})`
4. `update_event(calendar_id={CALENDAR_ID}, event_id={EVENT_A}, summary="null")`, then `get_event(calendar_id={CALENDAR_ID}, event_id={EVENT_A})`
5. `update_event(calendar_id={CALENDAR_ID}, event_id={EVENT_B}, description="")`, then `get_event(calendar_id={CALENDAR_ID}, event_id={EVENT_B})`

**Checks**
- Steps 1 and 2 succeed. Before #1569, step 1 failed validation with `Input should be a valid string`
- Step 3: `{EVENT_A}` has `description` `["agenda", "notes"]` and `location` `{"room": 4}`; `{EVENT_B}` has `description` `null` (the four-letter text, not a missing field). Before #1569, `{EVENT_B}` had no description
- Step 4: `summary` is `null` (the text), and the description and location are unchanged from step 3
- Step 5: the description is gone (empty or absent): `""` is still a value that clears it, not "not given"

**Cleanup:** `delete_event(calendar_id={CALENDAR_ID}, event_id={EVENT_A})` and `delete_event(calendar_id={CALENDAR_ID}, event_id={EVENT_B})`.

**Client note:** Claude Code sends the text `null` as a JSON null to any parameter whose schema allows null, before the server sees it (observed 2026-12-03: `create_event(summary="null")`, a string-only parameter, kept the text, while `description="null"` and `update_event(summary="null")` arrived as None). Through such a client, steps 2 and 4 can't reach the server as written. Verify them on the server's own argument path instead, in a fresh interpreter: `t = mcp._tool_manager.get_tool("update_event")`, then `t.fn_metadata.arg_model.model_validate(t.fn_metadata.pre_parse_json({"calendar_id": "c", "event_id": "e", "summary": "null", "description": "null"}))` must give `summary == description == "null"`. Before step 5, set `{EVENT_B}`'s description with `update_event(..., description="to be cleared")`, since step 2 left it with none.

**Result (2026-12-03) ⚠️ PARTIAL — PR #1733 round 1 (Sky) @ 927e34d5, OAuth on `mcp-gee-sweet-sky`** — step 1 succeeded, and step 3 showed `{EVENT_A}` with `description` `["agenda", "notes"]` and `location` `{"room": 4}`. Steps 2 and 4 ran but didn't reach the server as text: Claude Code sent `null` as a JSON null (Client note), so `{EVENT_B}` had no description and step 4 left the summary unchanged. Verified on the server's argument path instead: `pre_parse_json` + `model_validate` gave `'null'` for both `summary` and `description`, and a JSON null gave None. Step 5: after `description="to be cleared"`, `description=""` left `{EVENT_B}` with no description. Extra: `create_event(summary="null")` stored the text `null`, and `copy_sheet` on a tab named `[2024]` worked through both the new names (`spreadsheet_id`/`sheet`/`new_name`) and the deprecated `src_spreadsheet`/`src_sheet`/`dst_sheet` (the `renamed_params` path). All events and tabs deleted.

**Result (2026-12-03) ✅ PASS — PR #1733 round 2 (Sky) @ 93e0e8e8, OAuth on `mcp-gee-sweet-sky`** — steps 1, 3 and 5 live: `{EVENT_A}` kept `description` `["agenda", "notes"]` and `location` `{"room": 4}`, and `description=""` cleared `{EVENT_B}`'s `to be cleared`. Steps 2 and 4 by the Client note's argument-path check: `update_event`'s model gave `summary` `'null'` and `description` `'[1, 2]'`. Round 1's send-backs, checked through each registered tool's `pre_parse_json` + `model_validate`: the text `null` in `get_sheet_data(local_path=)`, `create_doc(folder_id=)` and `list_events(time_min=)` is now None (`NullableRef`), while `copy_sheet(spreadsheet_id="null")`, a renamed required parameter, keeps it as text. Live `list_events` with a real `time_min`/`time_max` returned the fixture event, and `copy_sheet` on a tab named `[2024]` worked through both the new and the deprecated names. All events and tabs deleted.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — Step 1 succeeded; step 3: `{EVENT_A}` has description `["agenda", "notes"]` and location `{"room": 4}`. Steps 2 and 4, as the case's Client note predicts, didn't reach the server as text (Claude Code sent `null` as JSON null: `{EVENT_B}` got no description; step 4 left the summary unchanged, description/location unchanged). Verified on the server's argument path per the Client note (fresh interpreter, `ENABLED_TOOLS=all`): `update_event` `pre_parse_json`+`model_validate` gave `summary == description == 'null'`; `create_event` gave description `'null'`, location `'[1, 2]'`. Step 5: after `description="to be cleared"`, `description=""` left `{EVENT_B}` with description null. Both events deleted.

---

### TC-CAL87: Event time bounds, `""` clears, and `update_event`'s `timezone` and timed/all-day changes do what the docstrings say (#1763) ⚠️ destructive

**Background:** #1763 reworded the docstrings. `list_events`' and `list_all_events`' `time_min` now keeps only events that end after it, and `time_max` only events that start before it. `update_calendar(description="")` and `update_event(description="", location="")` clear the field. `update_event`'s `timezone` applies to the start and end passed in the same call. `start`/`end` accept a datetime or a `YYYY-MM-DD` date. This case checks each claim live.

**Prompt**
> (none: the steps below are tool calls)

**Steps**
1. `create_event(calendar_id={CALENDAR_ID}, summary="TC-CAL87 bounds", start="2030-03-01T10:00:00Z", end="2030-03-01T12:00:00Z", description="d", location="l")`. Record its `id` as `{EVENT_A}`
2. `list_events(calendar_id={CALENDAR_ID}, query="TC-CAL87", time_min="2030-03-01T11:00:00Z", time_max="2030-03-01T11:30:00Z")`
3. `list_events(..., time_min="2030-03-01T12:00:00Z", time_max="2030-03-01T13:00:00Z")` and `list_events(..., time_min="2030-03-01T09:00:00Z", time_max="2030-03-01T10:00:00Z")`
4. `list_all_events(calendar_ids=[{CALENDAR_ID}], query="TC-CAL87", time_min="2030-03-01T11:59:00Z", time_max="2030-03-01T13:00:00Z")`
5. `update_event(calendar_id={CALENDAR_ID}, event_id={EVENT_A}, description="", location="")`, then `get_event`
6. `get_calendar(calendar_id={CALENDAR_ID})` and record its description. Then call `update_calendar(calendar_id={CALENDAR_ID}, description="")`, and then `update_calendar` again with the recorded description to restore the fixture
7. `update_event(calendar_id={CALENDAR_ID}, event_id={EVENT_A}, start="2030-03-01T10:00:00Z", end="2030-03-01T11:00:00Z", timezone="America/New_York")`
8. `update_event(calendar_id={CALENDAR_ID}, event_id={EVENT_A}, start="2030-03-02", end="2030-03-03")` (timed to all-day)
9. `create_event(calendar_id={CALENDAR_ID}, summary="TC-CAL87 all-day", start="2030-03-02", end="2030-03-03", timezone="America/Los_Angeles")`. Record its `id` as `{EVENT_B}`. Then call `update_event(..., event_id={EVENT_B}, start="2030-03-02T10:00:00-08:00", end="2030-03-02T11:00:00-08:00")` (all-day to timed)

**Checks**
- Step 2 returns `{EVENT_A}`: it was already under way at `time_min`
- Step 3 returns nothing for either window. An event that ends at `time_min`, or starts at `time_max`, is left out
- Step 4 returns `{EVENT_A}`
- Steps 5 and 6: each field passed as `""` reads back empty (`null`)
- Step 7: the event starts at 10:00 UTC. An explicit offset decides the instant, so `timezone` doesn't move it to 10:00 New York time
- Steps 8 and 9: each update succeeds, and the event reads back as all-day (step 8) or timed (step 9)

**Cleanup:** `delete_event` for `{EVENT_A}` and `{EVENT_B}`.

**Result (2026-12-05) ❌ FAIL — PR #1774 round 1 (Rio) @ 3793eedd, OAuth on `mcp-gee-sweet-rio`** — run with dates in 2026-12 instead of 2030. Steps 2–4 pass: the 11:00–11:30 window returned the 10:00–12:00 event, the 12:00–13:00 and 09:00–10:00 windows returned nothing, and `list_all_events` with `time_min` 11:59 returned it. Steps 5–6 pass: `description=""`/`location=""` read back `null` on the event and on the calendar, and the fixture description was restored. Step 7: the start stayed 10:00Z (`02:00-08:00`), so the docstring's "applied to the start and end" overstates what `timezone` does (the code only sets `timeZone`). Steps 8 and 9 fail: both return `HttpError 400 "Invalid start time."`, because the patch sends `date` without clearing the stored `dateTime`, or the reverse. Both events deleted.

**Result (2026-12-05) ✅ PASS — PR #1774 round 2 (Rio) @ 5380256a, OAuth on `mcp-gee-sweet-rio`** — every step run as written, with the 2030 dates. Steps 2–4: the 11:00–11:30 window and `list_all_events` from 11:59 returned `{EVENT_A}`, and the 12:00–13:00 and 09:00–10:00 windows returned nothing. Steps 5–6: `""` cleared the event's description and location and the calendar's description (fixture description restored). Step 7: start stayed `02:00-08:00` (10:00Z), and a timed-to-timed move still works with `date: null` in the patch. Step 8: `{EVENT_A}` became all-day `2030-03-02`/`2030-03-03`, and a later all-day move to `2030-03-04` worked. Step 9: `{EVENT_B}` became timed `2030-03-02T10:00:00-08:00`–`11:00`, confirmed with `get_event`. Both events deleted.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard J on `mcp-gee-sweet-kai-oauth`** — every step as written with 2030 dates. Steps 2–4: the 11:00–11:30 window and `list_all_events` from 11:59 returned `{EVENT_A}`; the 12:00–13:00 and 09:00–10:00 windows returned nothing. Steps 5–6: `""` cleared the event's description and location (read back null) and the calendar's description (null; fixture description restored). Step 7: start stayed `02:00-08:00` (10:00Z). Step 8: `{EVENT_A}` became all-day `2030-03-02`/`2030-03-03`; step 9: `{EVENT_B}` became timed `2030-03-02T10:00:00-08:00`–`11:00`, both confirmed with `get_event`. Both events deleted.

---

### TC-CAL88: `find_free_slots` compares times across offsets (#1791) ⚠️ destructive

**Background:** Google writes busy periods in the request's `timezone` (UTC by default), while the bounds keep the caller's offset. #1791 compared them as text, which dropped the free time after a busy period and mixed offsets in `free_slots`. The tool now compares them as instants and writes every free slot in `time_min`'s offset.

**Prompt**
> (none: the steps below are tool calls)

**Steps**
1. `create_event(calendar_id={CALENDAR_ID}, summary="TC-CAL88 busy", start="2030-04-01T14:00:00-07:00", end="2030-04-01T15:00:00-07:00")`. Record its `id` as `{EVENT_A}`
2. `find_free_slots(calendar_ids=[{CALENDAR_ID}], time_min="2030-04-01T09:00:00-07:00", time_max="2030-04-01T17:00:00-07:00")` (default `timezone`)
3. `find_free_slots(calendar_ids=[{CALENDAR_ID}], time_min="2030-04-01T09:00:00-07:00", time_max="2030-04-01T17:00:00-07:00", timezone="America/Los_Angeles")`
4. `find_free_slots(calendar_ids=[{CALENDAR_ID}], time_min="2030-04-01t16:00:00z", time_max="2030-04-01T17:00:00-07:00")`
5. `find_free_slots(calendar_ids=[{CALENDAR_ID}], time_min="2030-04-01T09:00:00", time_max="2030-04-01T17:00:00-07:00")`
6. `find_free_slots(calendar_ids=[{CALENDAR_ID}], time_min="2030-04-01T09:00:00-07:00", time_max="2030-02-30T17:00:00-07:00")`

**Checks**
- Step 2: `busy[{CALENDAR_ID}]` is `21:00:00Z`–`22:00:00Z`, and `free_slots` is exactly `09:00:00-07:00`–`14:00:00-07:00` and `15:00:00-07:00`–`17:00:00-07:00`
- Step 3: `busy` is in `-07:00`, and `free_slots` is the same two slots as step 2
- Step 4: `free_slots` is exactly `2030-04-01T16:00:00Z`–`21:00:00Z` and `22:00:00Z`–`2030-04-02T00:00:00Z`, every value ending in `Z`
- Step 5: returns `{"error"}` starting `time_min: not an RFC 3339 date-time` and naming RFC 3339 with an offset; no `busy` key
- Step 6: returns exactly `{"error": "time_max: day is out of range for month: '2030-02-30T17:00:00-07:00'"}`, with no format hint; no `busy` key

**Cleanup:** `delete_event` for `{EVENT_A}`.

**Result (2026-12-08) ✅ PASS — PR #1819 QA round 1 (Sky) @ 3febc604, `mcp-gee-sweet-sky` (OAuth)** — every step as written. Step 2: busy `21:00:00Z`–`22:00:00Z`, free slots `09:00-07:00`–`14:00-07:00` and `15:00-07:00`–`17:00-07:00` (the 15:00–17:00 slot #1791 dropped is back). Step 3: busy `14:00-07:00`–`15:00-07:00`, same two slots. Step 4: `16:00Z`–`21:00Z` and `22:00Z`–`2030-04-02T00:00Z`, all ending `Z`. Step 5: `{"error": "not an RFC 3339 date-time: '2030-04-01T09:00:00'. Use RFC 3339 with an offset, ..."}`, no `busy`. Event deleted. Also run outside the steps: an impossible date in `time_max` (`2030-02-30T17:00:00-07:00`) returned `{"error": "day is out of range for month. Use RFC 3339 with an offset, ..."}`. That message names neither bound and tells the caller to add an offset they already gave (sent back in round 1).

**Result (2026-12-08) ✅ PASS — PR #1819 QA round 2 (Sky) @ 10d14280, `mcp-gee-sweet-sky` (OAuth)** — every step as written. Steps 2–4: the same busy periods and free slots as round 1. Step 5: `{"error": "time_min: not an RFC 3339 date-time: '2030-04-01T09:00:00'. Use RFC 3339 with an offset, ..."}`. Step 6: exactly `{"error": "time_max: day is out of range for month: '2030-02-30T17:00:00-07:00'"}`, with no format hint. Also run outside the steps: `time_min="2030-04-01T25:00:00-07:00"` returned `time_min: hour must be in 0..23: '…'`, and `time_max="…T17:00:00+24:00"` returned `time_max: offset must be a timedelta strictly between …: '…'`. Both name the bound and the value. Event deleted.

---

## `respond_to_event`

Every case here runs on the OAuth server: a service account can't be invited (`forbiddenForServiceAccounts`) and has no primary calendar. `{QA}` is `TEST_GMAIL_ADDRESS`, the OAuth account itself, and `{SENDER}` is `TEST_GMAIL_SENDER_ADDRESS` (see `gmail.md`). The `@example.com` guests are never emailed: `create_event` sends no invitations, and every `respond_to_event` call below passes `send_updates="none"`.

### TC-CAL89: Accept, decline and tentative change only the account's own entry; the comment is saved, kept and cleared (#1207) ⚠️ destructive ⚠️ requires-oauth

**Prompt**
> (none: the steps below are tool calls)

**Steps**
1. `create_event(calendar_id="primary", summary="TC-CAL89 invite", start="2030-05-01T10:00:00Z", end="2030-05-01T10:30:00Z", attendees=[{QA}, "tc-cal89-a@example.com", "tc-cal89-b@example.com"])`. Record its `id` as `{EVENT_A}`
2. `get_event(calendar_id="primary", event_id={EVENT_A})`. Record every attendee's `response`
3. `respond_to_event(calendar_id="primary", event_id={EVENT_A}, response="accepted", send_updates="none")`
4. `respond_to_event(calendar_id="primary", event_id={EVENT_A}, response="declined", comment="TC-CAL89 note", send_updates="none")`
5. `respond_to_event(calendar_id="primary", event_id={EVENT_A}, response="tentative", send_updates="none")`
6. `respond_to_event(calendar_id="primary", event_id={EVENT_A}, response="tentative", comment="", send_updates="none")`
7. `get_event(calendar_id="primary", event_id={EVENT_A})`

**Checks**
- Step 3: `response: "accepted"`, `attendee_email` is `{QA}`, `event_id` is `{EVENT_A}`
- Step 4: `response: "declined"`, `comment: "TC-CAL89 note"`
- Step 5: `response: "tentative"`, and `comment` is still `"TC-CAL89 note"` (omitting `comment` keeps it)
- Step 6: `comment` is `null` (`""` clears it)
- Step 7: `{QA}`'s `response` is `tentative`; both `@example.com` guests are still listed, with the same `response` as in step 2; no attendee was added or dropped

**Cleanup:** `delete_event` for `{EVENT_A}`.

**Result (2026-12-14) ✅ PASS — PR #1894 QA round 1 (Kit) @ 2fac70c6, `mcp-gee-sweet-kit` (OAuth)** — every step as written. Step 2: all three guests `needsAction`. Steps 3–6 returned `accepted` (comment `null`), `declined` with `"TC-CAL89 note"`, `tentative` still carrying `"TC-CAL89 note"`, then `tentative` with comment `null`; `attendee_email` was `{QA}` each time. Step 7: `{QA}` `tentative`, both `@example.com` guests `needsAction`, three attendees as created. Every write's response carried the `self` entry. Also run outside the steps: an event on primary whose only `{QA}`-side guest was `{QA}`'s own plus-address (`{QA+tc-cal89}`) returned the organizer error: Google doesn't mark an organizer's own plus-address `self`. Event deleted.

---

### TC-CAL90: One occurrence of a recurring event is answered alone; the series ID answers the series (#1207) ⚠️ destructive ⚠️ requires-oauth

**Prompt**
> (none: the steps below are tool calls)

**Steps**
1. `create_event(calendar_id="primary", summary="TC-CAL90 series", start="2030-05-06T10:00:00Z", end="2030-05-06T10:30:00Z", timezone="UTC", recurrence=["RRULE:FREQ=DAILY;COUNT=3"], attendees=[{QA}, "tc-cal90-a@example.com", "tc-cal90-b@example.com"])`. Record its `id` as `{SERIES}`
2. `list_events(calendar_id="primary", time_min="2030-05-06T00:00:00Z", time_max="2030-05-09T00:00:00Z", query="TC-CAL90")`. Record the second occurrence's `id` (ending `_20300507T100000Z`) as `{INSTANCE}`
3. `respond_to_event(calendar_id="primary", event_id={INSTANCE}, response="declined", comment="only the 7th", send_updates="none")`
4. Repeat step 2's `list_events`
5. `respond_to_event(calendar_id="primary", event_id={SERIES}, response="accepted", send_updates="none")`
6. Repeat step 2's `list_events`

**Checks**
- Step 3: `response: "declined"`, `event_id` is `{INSTANCE}`
- Step 4: on the 7th, `{QA}` is `declined`; on the 6th and 8th, `{QA}` is still `needsAction`; the `@example.com` guests are `needsAction` on all three
- Step 5: `response: "accepted"`, `event_id` is `{SERIES}`
- Step 6: `{QA}` is `accepted` on all three occurrences, the 7th included (answering the series replaces an answer given to one occurrence, as the docstring says); the other guests are unchanged

**Cleanup:** `delete_event` for `{SERIES}`.

**Result (2026-12-14) ✅ PASS — PR #1894 QA round 1 (Kit) @ 2fac70c6, `mcp-gee-sweet-kit` (OAuth)** — every step as written. Step 3: `declined`, `comment: "only the 7th"`, `event_id` the `_20300507T100000Z` instance. Step 4: `{QA}` `declined` on the 7th only, `needsAction` on the 6th and 8th; both `@example.com` guests `needsAction` on all three. Step 5: `accepted`, `event_id` the series ID. Step 6: `{QA}` `accepted` on all three, the 7th included; other guests unchanged. Series deleted.

---

### TC-CAL91: An event the account isn't a guest of, or invalid arguments, return an error and change nothing (#1207) ⚠️ destructive ⚠️ requires-oauth

**Prompt**
> (none: the steps below are tool calls)

**Steps**
1. `create_event(calendar_id="primary", summary="TC-CAL91 not a guest", start="2030-05-12T10:00:00Z", end="2030-05-12T10:30:00Z", attendees=["tc-cal91-a@example.com", "tc-cal91-b@example.com"])`. Record its `id` as `{EVENT_A}`
2. `respond_to_event(calendar_id="primary", event_id={EVENT_A}, response="accepted", send_updates="none")`
3. `create_event(calendar_id={CALENDAR_ID}, summary="TC-CAL91 no guests", start="2030-05-12T11:00:00Z", end="2030-05-12T11:30:00Z")`. Record its `id` as `{EVENT_B}`
4. `respond_to_event(calendar_id={CALENDAR_ID}, event_id={EVENT_B}, response="accepted", send_updates="none")`
5. `respond_to_event(calendar_id="primary", event_id={EVENT_A}, response="maybe")`
6. `respond_to_event(calendar_id="primary", event_id={EVENT_A}, response="accepted", send_updates="true")`
7. `get_event(calendar_id="primary", event_id={EVENT_A})`

**Checks**
- Step 2: `{"error"}` saying the account organizes the event but isn't on its guest list, ending "Nothing was changed."
- Step 4: `{"error"}` (either the organizer message or "You aren't a guest of this event"), ending "Nothing was changed."
- Step 5: `{"error": "Invalid response 'maybe'. Must be one of: accepted, declined, tentative"}`
- Step 6: `{"error": "Invalid send_updates 'true'. Must be one of: all, externalOnly, none"}`
- Step 7: exactly the two `@example.com` guests, both `needsAction`; `{QA}` wasn't added

**Cleanup:** `delete_event` for `{EVENT_A}` and `{EVENT_B}`.

**Result (2026-12-14) ✅ PASS — PR #1894 QA round 1 (Kit) @ 2fac70c6, `mcp-gee-sweet-kit` (OAuth)** — every step as written. Step 2: "You organize this event on calendar 'primary' but aren't on its guest list, so there's no invitation to answer. Nothing was changed." Step 4: the same organizer message, naming `{CALENDAR_ID}`. Steps 5 and 6: exactly the expected messages. Step 7: the two `@example.com` guests, both `needsAction`; `{QA}` not added. Both events deleted.

---

### TC-CAL92: Answering a real invitation from another account keeps the organizer's and the other guests' responses (#1207) ⚠️ destructive ⚠️ requires-oauth ⚠️ cross-mailbox

**Setup (by hand, as `{SENDER}`):** in Google Calendar signed in as `{SENDER}`, create "TC-CAL92 invite" on 2030-05-20, 10:00–10:30 UTC, with guests `{QA}`, `tc-cal92-a@example.com` and `tc-cal92-b@example.com`, and send the invitation. `{SENDER}`, the organizer, is `accepted`. No tool can make this event: the QA account would be its organizer, not a guest.

**Prompt**
> (none: the steps below are tool calls)

**Steps**
1. `list_events(calendar_id="primary", time_min="2030-05-20T00:00:00Z", time_max="2030-05-21T00:00:00Z", query="TC-CAL92")`. Record the event's `id` as `{EVENT_A}` and every attendee's `response`
2. `respond_to_event(calendar_id="primary", event_id={EVENT_A}, response="accepted", comment="TC-CAL92 yes", send_updates="none")`
3. Repeat step 1's `list_events`
4. `respond_to_event(calendar_id="primary", event_id={EVENT_A}, response="declined", send_updates="none")`
5. Repeat step 1's `list_events`

**Checks**
- Step 2: `response: "accepted"`, `comment: "TC-CAL92 yes"`, `attendee_email` is `{QA}`
- Step 3: `{QA}` is `accepted`; `{SENDER}` is still `accepted` and both `@example.com` guests keep their step-1 responses; no attendee was added or dropped
- Step 4: `response: "declined"`, `comment` still `"TC-CAL92 yes"`
- Step 5: `{QA}` is `declined`; every other attendee as in step 1
- By hand as `{SENDER}`: the organizer's copy of the event shows `{QA}` as declined, with the note `TC-CAL92 yes` (the answer reached the organizer, not only the guest's own copy)

**Cleanup:** as `{SENDER}`, delete the event (without notifying guests).

**Result (2026-12-14) ✅ PASS — PR #1894 QA round 1 (Kit) @ 2fac70c6, `mcp-gee-sweet-kit` (OAuth)** — setup sent by the maintainer as `{SENDER}`; every step as written. Step 1: `{QA}` and both `@example.com` guests `needsAction`, `{SENDER}` `accepted`. Step 2: `accepted`, `comment: "TC-CAL92 yes"`, `attendee_email` `{QA}`. Step 3: `{QA}` `accepted`, every other attendee as in step 1, four attendees. Step 4: `declined`, comment still `"TC-CAL92 yes"`. Step 5: `{QA}` `declined`, every other attendee as in step 1. By hand as `{SENDER}` (screenshot): the organizer's copy shows `{QA}` declined with the note "TC-CAL92 yes", "1 yes, 1 no, 2 awaiting". Also run outside the steps: `{SENDER}` sent a second invitation to `{QA+tc-cal92}` alone. The invitation email reached `{QA}`'s mailbox, but Calendar never put the event on `{QA}`'s primary calendar (`list_events` over its day, no query, returned nothing), so a plus-address invitation never reaches `respond_to_event`. A Workspace alias (a second address on the account) wasn't tested.

---

### TC-CAL93: `respond_to_event`'s request handling (#1207) (unit test)

**Run:** `uv run python -m pytest tests/test_calendar.py -k "TestRespondToEvent or TestGetCalendar" -q`

**Checks**
- All pass. They cover: only the account's own entry is sent, whole, with `attendeesOmitted: true`; the write carries the read's etag as `If-Match`, and a 412 re-reads and retries, giving up with an error after `_RESPOND_ATTEMPTS`; `send_updates` is passed through as `sendUpdates` and omitted when not given; an entry addressed to anyone but the signed-in account (a calendar shared with it) is refused; a write Google didn't keep is reported as an error

**Result (2026-12-14) ✅ PASS — PR #1894 QA round 1 (Kit) @ 2fac70c6** — 27 passed, 121 deselected.

---

## `create_event` — Google Meet link

`create_meet_link=True` asks Google to create a Meet conference for the new event (#161). Every result shape (`create_event`, `update_event`, `get_event`, `list_events`, `list_all_events`) now carries `meet_link`, the event's `hangoutLink`.

### TC-CAL94: A timed event gets a Meet link that get_event, list_events and update_event all report (#161) ⚠️ destructive

**Prompt**
> (none: the steps below are tool calls)

**Steps**
1. `create_event(calendar_id={CALENDAR_ID}, summary="TC-CAL94 meet", start="2030-06-10T10:00:00Z", end="2030-06-10T10:30:00Z", create_meet_link=True)`. Record its `id` as `{EVENT_A}`
2. `get_event(calendar_id={CALENDAR_ID}, event_id={EVENT_A})`
3. `list_events(calendar_id={CALENDAR_ID}, time_min="2030-06-10T00:00:00Z", time_max="2030-06-11T00:00:00Z", query="TC-CAL94")`
4. `update_event(calendar_id={CALENDAR_ID}, event_id={EVENT_A}, summary="TC-CAL94 meet renamed")`

**Checks**
- Step 1: `meet_link` is a `https://meet.google.com/` URL and `meet_link_status` is `success`. If it's `pending`, `meet_link` is `null`: repeat step 2 until it has one, and note the wait
- Steps 2 and 3: `meet_link` is step 1's URL
- Step 4: `summary` is the new one and `meet_link` is still step 1's URL (a patch keeps the conference)

**Cleanup:** `delete_event` for `{EVENT_A}`.

**Result (2026-12-18) ✅ PASS — PR #1929 QA round 1 (Kit) @ 94abd131** — `kit` (OAuth), fixture calendar. Step 1: `meet_link` a `https://meet.google.com/` URL, `meet_link_status: "success"` at once (no `pending` wait). Steps 2 and 3: the same URL. Step 4: the new summary, `meet_link` unchanged. Event deleted.

---

### TC-CAL95: No flag means no conference; an all-day event takes one (#161) ⚠️ destructive

**Prompt**
> (none: the steps below are tool calls)

**Steps**
1. `create_event(calendar_id={CALENDAR_ID}, summary="TC-CAL95 plain", start="2030-06-11T10:00:00Z", end="2030-06-11T10:30:00Z")`. Record its `id` as `{EVENT_A}`
2. `create_event(calendar_id={CALENDAR_ID}, summary="TC-CAL95 all-day", start="2030-06-12", end="2030-06-13", timezone="UTC", create_meet_link=True)`. Record its `id` as `{EVENT_B}`
3. `create_event(calendar_id={CALENDAR_ID}, summary="TC-CAL95 off", start="2030-06-11T11:00:00Z", end="2030-06-11T11:30:00Z", create_meet_link=False)`. Record its `id` as `{EVENT_C}`

**Checks**
- Steps 1 and 3: `meet_link` is `null` and the result has no `meet_link_status` key
- Step 2: `start` is `2030-06-12` (all-day), `meet_link` is a `https://meet.google.com/` URL, `meet_link_status` is `success`

**Cleanup:** `delete_event` for `{EVENT_A}`, `{EVENT_B}` and `{EVENT_C}`.

**Result (2026-12-18) ✅ PASS — PR #1929 QA round 1 (Kit) @ 94abd131** — `kit` (OAuth), fixture calendar. Steps 1 and 3: `meet_link: null`, no `meet_link_status` key. Step 2: `start` `2030-06-12`, a `meet.google.com` `meet_link`, `meet_link_status: "success"`. All three deleted.

---

### TC-CAL96: Meet link under a service account (#161) ⚠️ destructive

**Prompt**
> (none: the steps below are tool calls)

**Steps** (on a service-account server, in an SA-owned scratch calendar as this file's identity note says; record its ID as `{SACAL}`)
1. `create_event(calendar_id={SACAL}, summary="TC-CAL96 meet", start="2030-06-10T10:00:00Z", end="2030-06-10T10:30:00Z", create_meet_link=True)`
2. If step 1 returned an `id`: `get_event(calendar_id={SACAL}, event_id=<that id>)`

**Checks**
- 🔍 Step 1 has one of these outcomes; note which one: an event with a `meet.google.com` `meet_link` and `meet_link_status: "success"`; an event with `meet_link: null` and `meet_link_status` `pending` or `failure`; or an `{"error"}` (e.g. `Invalid conference type value.`, when the calendar doesn't allow Meet), in which case no event was created (`list_events` over that day returns none)
- Never a traceback, and never an event that reports `success` with no `meet_link`

**Cleanup:** `delete_event` for any event step 1 created; delete the scratch calendar at the end of the run.

**Result (2026-12-18) ✅ PASS — PR #1929 QA round 1 (Kit) @ 94abd131** — Service account, from a fresh interpreter at this head (no SA server is in this slot): an SA-owned scratch calendar, and the PR's own `_meet_create_request()` body sent with `conferenceDataVersion=1`, which is the request `create_event` sends. Step 1: 400 `Invalid conference type value.` (the calendar doesn't allow Meet under the SA), so the tool returns `{"error"}` (the unit tests cover that path); `events.list` over that day returned 0 events. Step 2 not reached. No traceback. Scratch calendar deleted.

---

### TC-CAL97: `create_meet_link`'s request handling (#161) (unit test)

**Run:** `uv run python -m pytest tests/test_calendar.py -k "TestCreateEventMeetLink" -q`

**Checks**
- All pass. They cover: the flag sends `conferenceData.createRequest` of type `hangoutsMeet` together with `conferenceDataVersion=1` (Google drops the request silently without it); each call gets its own `requestId`; without the flag neither is sent and the result has no `meet_link_status`; `success`, `pending` and `failure` statuses are reported, and a response with no `conferenceData` doesn't crash; a 400 for a calendar that doesn't allow Meet returns `{"error"}`; `get_event` reports `meet_link`; `update_event` sends no `conferenceDataVersion`

**Result (2026-12-18) ✅ PASS — PR #1929 QA round 1 (Kit) @ 94abd131** — 10 passed, 148 deselected. The full suite: 9501 passed, 5 skipped. pyright: 0 errors.
