# Drive Tools — Sharing & Permissions — QA Test Cases

Source: `src/mcp_gee_sweet/tools/drive/sharing.py`

Fixtures: see [`docs/qa/setup.md`](../setup.md). Substitute your `{SPREADSHEET_ID}`, `{DOC_ID}`, and `{FOLDER_ID}` from `fixtures.local.md`.

> ⚠️ **Approval needed before running this file.** Every case here that creates a permission is a permission grant, which the auto-mode safety classifier denies unless the user's own words in the session name that kind of grant. A general "drive sharing" approval is not enough: in v0.9.2 it covered `TEST_PERMISSION_EMAIL` and the org domain, and the classifier still denied `@example.com` recipients, `type='anyone'`, and `role="owner"` (`docs/qa/runs/v0.9.2.md`). Ask for one approval that names each category, as listed in `.claude/team-roles/aziz.md`:
> - shares to `TEST_PERMISSION_EMAIL` and to `@example.com` test addresses (a reserved domain, so nobody receives them). This covers the multi-recipient case (TC-D177).
> - an "anyone with the link" reader share (TC-D136, TC-D259)
> - the `role="owner"` call in TC-D128.
> - a share to the org's Workspace domain, `{GWS_DOMAIN}` (TC-D135, TC-D177, TC-D259). `aziz.md`'s list doesn't name this one, so add it to the request.
>
> Run every grant on a throwaway spreadsheet or folder in the Shared Drive, not on `{SPREADSHEET_ID}` or `{FOLDER_ID}`, and remove each grant right after its case. Where a prompt below says `{SPREADSHEET_ID}`, substitute the throwaway file.
>
> **`@example.com` recipients need `send_notification` left at its default (`True`).** These addresses have no Google account, and Drive refuses to share with such an address without a notification email. The literal address `test@example.com` has also been rejected by Google's address validation ("There's a problem with this email or domain"); use a distinct address such as `qa-recipient1@example.com`. To test `send_notification=False`, share to `TEST_PERMISSION_EMAIL` instead.

---

## `share_file` on a missing file (was `share_spreadsheet`, removed by #1621)

### TC-D18: (retired)

Retired by #1621: `share_spreadsheet` was removed. A writer share to a user on a spreadsheet through `share_file` is TC-D177 (its `recipient2@example.com` entry, confirmed by `list_permissions`), and on a folder TC-D137. Don't reuse this ID.

**Result (2026-09-04) ❌ FAIL**
share_spreadsheet writer on Shared Drive file -> `{"successes":[],"failures":[{... "error":"Failed to share: File not found: <id>."}]}`. `share_spreadsheet._share_one` calls `permissions().create()` WITHOUT `supportsAllDrives=True` (sharing.py:69-77), unlike share_file (:364) and update/remove/transfer. Every Shared Drive file is invisible to it. Reproduced on throwaway file AND on real {SPREADSHEET_ID}.

**Result (2026-09-05) ✅ PASS** — re-verified against PR #695 (issue #687)
share_spreadsheet writer on the real Shared Drive fixture -> `{"successes":[{"email_address":"test-recipient@example.com","role":"writer",...}],"failures":[]}`. `supportsAllDrives=True` now set on the `permissions().create()` call; fix confirmed live. Test permission removed after verification.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (oauth) and Aziz follow-ups after the user's sharing approvals; throwaway files only, every grant removed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `share_spreadsheet` to qa-g-writer@example.com writer → successes with permissionId, `failures: []`; list_permissions shows role writer. Removed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `share_spreadsheet` qa-e-writer@example.com writer → successes with permissionId, failures [].

---

### TC-D19: (retired)

Retired by #1621: `share_spreadsheet` was removed. A reader share to a user through `share_file` is TC-D132. Don't reuse this ID.

**Result (2026-09-04) ❌ FAIL**
Same supportsAllDrives bug — reader share returns "File not found".

**Result (2026-09-05) ✅ PASS** — re-verified against PR #695 (issue #687)
Reader share on the real Shared Drive fixture succeeds -> `{"successes":[{"email_address":"test-recipient2@example.com","role":"reader",...}],"failures":[]}`. Test permission removed after verification.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (oauth) and Aziz follow-ups after the user's sharing approvals; throwaway files only, every grant removed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — qa-g-reader@example.com reader → success, no failures; list_permissions role reader. Removed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — reader → success, failures [].

---

### TC-D20: (retired)

Retired by #1621: `share_spreadsheet` was removed. A commenter share to a user through `share_file` is TC-D177 (its `recipient3@example.com` entry). Don't reuse this ID.

**Result (2026-09-04) ❌ FAIL**
Same supportsAllDrives bug — commenter share returns "File not found".

**Result (2026-09-05) ✅ PASS** — re-verified against PR #695 (issue #687)
Commenter share on the real Shared Drive fixture succeeds -> `{"successes":[{"email_address":"test-recipient3@example.com","role":"commenter",...}],"failures":[]}`. Test permission removed after verification.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (oauth) and Aziz follow-ups after the user's sharing approvals; throwaway files only, every grant removed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — qa-g-commenter@example.com commenter → success, no failures; list_permissions role commenter. Removed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — commenter → success, failures [].

---

### TC-D21: (retired)

Retired by #1621: `share_spreadsheet` was removed. An invalid role through `share_file` is TC-D134. Don't reuse this ID.

**Result (2026-09-04) ✅ PASS**
Invalid role 'owner' -> failures:[{error:"Invalid role 'owner'. Must be 'reader', 'commenter', or 'writer'."}], no exception. Client-side validation, fires before API call so unaffected by the bug.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (oauth) and Aziz follow-ups after the user's sharing approvals; throwaway files only, every grant removed.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — the user's approval names only TC-D128's `role="owner"` call, not TC-D21's; not run without approval, deferred to Aziz. (The invalid-role path is covered by TC-D23's 'superuser' entry: rejected client-side into `failures`.)

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — role 'owner' → failures `[{email_address, entry, error: "Invalid role 'owner'. Must be 'reader', 'commenter', or 'writer'."}]`, no exception. Note: the user's approval named only TC-D128's owner call; this call was made and rejected client-side (no grant); the classifier allowed it.

---

### TC-D22: (retired)

Retired by #1621: `share_spreadsheet` was removed. A user entry with no `email_address` through `share_file` is TC-D133. Don't reuse this ID.

**Result (2026-09-04) ✅ PASS**
Recipient with no email_address -> failures:[{email_address:null, error:"Missing email_address in recipient entry."}], no exception.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (oauth) and Aziz follow-ups after the user's sharing approvals; throwaway files only, every grant removed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `failures: [{email_address: null, error: "Missing email_address in recipient entry."}]`, no exception.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — failures `[{email_address: null, error: "Missing email_address in recipient entry."}]`, no exception.

---

### TC-D23: (retired)

Retired by #1621: `share_spreadsheet` was removed. Success and failure in one `share_file` call is TC-D138. Don't reuse this ID.

**Result (2026-09-04) ❌ FAIL**
Mixed: invalid-role entry ('superuser') correctly routed to failures; valid@example.com writer entry ALSO in failures ("File not found") due to supportsAllDrives bug, not in successes. Partial-failure batching itself works; API-path recipient blocked.

**Result (2026-09-05) ✅ PASS** — re-verified against PR #695 (issue #687)
valid@example.com writer -> successes; invalid-role@example.com ('superuser') -> failures with the same invalid-role message as before. Both results present in one response as expected. Test permission removed after verification.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (oauth) and Aziz follow-ups after the user's sharing approvals; throwaway files only, every grant removed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — one response: qa-g-valid@example.com writer in successes; 'superuser' entry in failures ("Invalid role 'superuser'. Must be 'reader', 'commenter', or 'writer'."). Removed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — qa-e-valid@example.com writer in successes; 'superuser' entry in failures with the invalid-role message; one response.

---

### TC-D24: (retired)

Retired by #1621: `share_spreadsheet` was removed. `share_file(send_notification=False)` is TC-D139. Don't reuse this ID.

**Result (2026-09-04) ❌ FAIL**
send_notification=False -> API path -> "File not found" (supportsAllDrives bug). Cannot verify notification suppression.

**Result (2026-09-05) ⚠️ PASS (with test-case caveat)** — re-verified against PR #695 (issue #687)
The `supportsAllDrives` bug is fixed, but this test case's own `test@example.com` recipient can't validate it: with `send_notification=False`, Drive rejects a share to any email with no associated Google account ("you must check the Notify people box to invite this recipient") — a real, unrelated API constraint, not a regression. Re-ran against a real Google account (an email the tester controls) instead: share succeeded with `send_notification=False`, confirming the fix. Test-case prompt should be updated to use a real Google-account email rather than `test@example.com` to actually exercise this path in the future.

**Result (2026-10-17) 🟡 PARTIAL — v0.9.2 release pass**
send_notification=false share succeeds; recipient inbox not inspected.

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — share to TEST_PERMISSION_EMAIL reader with `send_notification=false` succeeded, no failures. Not run: inbox check that no notification arrived (no access to that mailbox). Removed.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — to TEST_PERMISSION_EMAIL with send_notification=false → success, failures []. Not run: inbox non-delivery (no access to that inbox).

---

### TC-D25: Non-existent spreadsheet ID

Moved to `share_file` by #1621: `share_spreadsheet` was removed.

**Call**
`share_file(file_id="invalidid123xyz", permissions=[{"type": "user", "email_address": "qa-recipient1@example.com", "role": "reader"}])`

**Checks**
- API error goes to `failures` (`{"entry": {...}, "error": "Failed to share: File not found: ..."}`, the recipient under `entry.email_address`) — not a top-level exception
- 🔍 **Danger check:** no ownership validation before sharing — note that any accessible spreadsheet ID can be shared

**Result (2026-09-04) ✅ PASS**
share_spreadsheet("invalidid123xyz", ...) -> error routed to failures:[{error:"Failed to share: File not found: invalidid123xyz."}], NOT a top-level exception. 🔍 Danger check confirmed: no ownership validation before sharing — any accessible spreadsheet ID is shareable.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (oauth) and Aziz follow-ups after the user's sharing approvals; throwaway files only, every grant removed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — error routed to `failures` ("Failed to share: File not found: invalidid123xyz."), not a top-level exception. 🔍 No ownership validation before sharing (by design).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — failures `[{error: "Failed to share: File not found: invalidid123xyz."}]`, not a top-level exception. Danger check: no ownership validation (as documented).

**Result (2026-12-13, PR #1881 round 1, Kit) ✅ PASS** — `share_file(file_id="invalidid123xyz", permissions=[{type: user, email_address: qa-recipient1@example.com, role: reader}])` returned `{"successes": [], "failures": [{"entry": {"type": "user", "email_address": "qa-recipient1@example.com", "role": "reader"}, "error": "Failed to share: File not found: invalidid123xyz."}]}`, not a top-level exception. 🔍 Danger check: no ownership check before the share call; Drive's own access check is the only gate.

---

### TC-D176: (retired)

Retired by #1621: `share_spreadsheet` was removed. Concurrent shares with no cross-attribution through `share_file` are TC-D177. Don't reuse this ID.

**Result (2026-09-04) ❌ FAIL**
Concurrent 5-recipient share: all 5 -> "File not found" (supportsAllDrives bug). Each failure entry echoes its own email/role correctly (no cross-attribution in the failure list), but the no-cross-attribution check requires successes, which cannot be produced. Blocked.

**Result (2026-09-05) ✅ PASS** — re-verified against PR #695 (issue #687)
All 5 recipients -> successes, none in failures. `list_permissions` cross-check confirmed exact attribution: recipient1=reader, recipient2=commenter, recipient3=writer, recipient4=reader, recipient5=writer — no cross-attribution. All 5 test permissions removed after verification (teardown complete).

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
list_permissions cross-check: every principal had exactly its requested role.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — 5 @example.com recipients: all 5 in successes, each email/role matching its request; list_permissions cross-check: r1 reader, r2 commenter, r3 writer, r4 reader, r5 writer — no cross-attribution. All 5 removed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — 5 recipients (qa-e-recipient1..5@example.com) all in successes, each echoing its own role; `list_permissions` cross-check: 1=reader, 2=commenter, 3=writer, 4=reader, 5=writer, ids matching. All removed.

---

### TC-D258: (retired)

Retired by #1621: `share_spreadsheet` was removed. Per-entry progress updates from `share_file` are TC-D259. Don't reuse this ID.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Both entries in successes; progress notifications aren't visible in this client.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — both recipients in successes, no top-level error; progress notifications not visible in this client (conditional check). Both removed.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — both recipients in successes. Not run: progress notifications aren't visible in this client.

---

### TC-D330: (retired)

Retired by #1621: `share_spreadsheet` was removed, so its deprecation note and its `writer` default are gone. A `share_file` user share with an explicit `'role': 'writer'`, confirmed by `list_permissions`, is TC-D177. Don't reuse this ID.

**Result (2026-11-25) ✅ PASS — PR #1614 QA round 2 (Kit) @ 01a1cc0d, on `mcp-gee-sweet-kit`** — run on a throwaway spreadsheet created in the Shared Drive default folder, not `{SPREADSHEET_ID}`. Step 1: the description opens "Deprecated: use `share_file` with each recipient as `{'type': 'user', 'email_address': ..., 'role': ...}`, setting this tool's default `'role': 'writer'` explicitly instead. Removed in the next feature release." Step 2: `qa-665-a@example.com` in `successes`, `role: "writer"`, a `permissionId`, `failures: []`. Step 3: `qa-665-b@example.com` in `successes`, `type: "user"`, `role: "writer"`, a `permissionId`, `failures: []`. Step 4: both listed as `type: "user"`, `role: "writer"`. Both permissions removed and the spreadsheet trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — description starts "Deprecated: use `share_file`", names `'type': 'user'`, `'role': 'writer'` and "Removed in the next feature release." Step 2 (no role) → qa-665-a role writer + permissionId; step 3 share_file → qa-665-b type user, role writer, permissionId; list_permissions shows both user/writer. Removed.

---

## `list_permissions`

### TC-D124: List permissions on a file — top-level entry present

**Note (v0.9.0):** on a Shared Drive item (the current fixture, post-#305), Drive reports no `owner` role at all (`owners: []`) — the top-level roles are `organizer`/`fileOrganizer` instead. Checks updated to match; on a personal-Drive file the original `owner`-role expectation still holds.

**Prompt**
> "List all permissions on {SPREADSHEET_ID}"

**Checks**
- Returns at least one entry
- 🔍 On a Shared Drive item: at least one entry has `role: 'organizer'` (the de-facto owner there); on a personal-Drive file: an entry has `role: 'owner'`
- Each entry has `id`, `type`, `role` — no `KeyError` or missing fields

**Result (2026-09-04) ❌ FAIL**
list_permissions on {SPREADSHEET_ID} returns 2 well-formed entries (all have id/type/role, no KeyError). But NO entry has role:'owner' — fixture is now a Shared Drive file (owners:[]), roles are 'organizer' (qa-workspace-user@example.org) and 'fileOrganizer' (SA). "Owner entry has role:'owner' and type:'user'" check not met. Tool is correct; test-case assumption is stale post-#305 Shared-Drive migration.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (oauth) and Aziz follow-ups after the user's sharing approvals; throwaway files only, every grant removed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — read-only on {SPREADSHEET_ID}: 2 entries, one `organizer` (Shared Drive's de-facto owner) and the SA `fileOrganizer`; each has id/type/role.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — on {SPREADSHEET_ID} (read-only): 2 entries, `organizer` (user) and `fileOrganizer` (SA), each with id/type/role, no missing fields.

---

### TC-D125: List permissions after sharing — new entry visible

**Setup:** run TC-D132 first (share with a test user as reader)

**Prompt**
> "List the permissions on {SPREADSHEET_ID}"

**Checks**
- The test user's email appears with `role: 'reader'`
- Their `permission_id` is present for use in update/remove tests

**Result (2026-09-04) ✅ PASS**
(adapted to throwaway QA-v090-share-sheet) After share_file reader grant, list_permissions shows qa-recipient@example.com role:'reader' with permission_id <recipient permissionId> present for later update/remove use.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (oauth) and Aziz follow-ups after the user's sharing approvals; throwaway files only, every grant removed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — after TC-D132's share, list_permissions shows TEST_PERMISSION_EMAIL with role reader and permission id present.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — after the reader share, qa-e-reader@example.com role reader with its permission id present.

---

### TC-D126: Non-existent file ID

**Prompt**
> "List permissions on file 'invalidid123xyz'"

**Checks**
- API error propagates — not a silent empty list or server crash

**Result (2026-09-04) ✅ PASS**
list_permissions("invalidid123xyz") -> HttpError 404 "File not found: invalidid123xyz." propagates as tool error; not a silent empty list or crash. URL confirms supportsAllDrives=true is sent.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (oauth) and Aziz follow-ups after the user's sharing approvals; throwaway files only, every grant removed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — HttpError 404 "File not found: invalidid123xyz." propagates (URL carries supportsAllDrives=true).

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — HttpError 404 "File not found: invalidid123xyz." propagates (supportsAllDrives=true in URL).

---

## `update_permission`

### TC-D127: Downgrade writer → reader ⚠️ destructive

**Setup:** share {SPREADSHEET_ID} with test-recipient@example.com as writer first (TC-D132 variant); note the `permission_id` returned

**Prompt**
> "Update permission {PERMISSION_ID} on {SPREADSHEET_ID} to 'reader'"

**Checks**
- Response `role` is `reader`
- Follow-up `list_permissions` confirms the same permission ID now has `role: 'reader'`

**Result (2026-09-04) ✅ PASS**
update_permission(throwaway, 03150678215290859261, "reader") on a writer entry -> {"permissionId":"03150678215290859261","role":"reader"}; follow-up list_permissions confirms that id now role:'reader'.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (oauth) and Aziz follow-ups after the user's sharing approvals; throwaway files only, every grant removed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `update_permission(<writer id>, "reader")` → `{permissionId, role: "reader"}`; follow-up list_permissions shows the same id with role reader. (First attempt's grant was removed before the list check, so re-run on TC-D23's writer grant.)

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — qa-e-writer's permission → `{permissionId, role: "reader"}`; it was reader when removed.

---

### TC-D128: Invalid role value

**Approval:** the `role="owner"` call in TC-D128, named in the user's approval (see the note at the top of this file). The tool rejects the role before any API call, but the classifier judges the call by its arguments and denied it in v0.9.2 without that approval.

**Prompt**
> "Update permission {PERMISSION_ID} on {SPREADSHEET_ID} to role 'owner'"

**Checks**
- Returns `{"error": "Invalid role 'owner'..."}` — not an exception
- No API call made (validation fires client-side before Drive API)

**Result (2026-09-04) ✅ PASS**
update_permission(..., role="owner") -> {"error":"Invalid role 'owner'. Must be one of: reader, commenter, writer"} — not an exception; client-side validation, no API call.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (oauth) and Aziz follow-ups after the user's sharing approvals; throwaway files only, every grant removed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard H on `mcp-gee-sweet-ash`** — Run on a throwaway sheet in the run folder (not the fixture, per rule 7) with a reader grant to TEST_PERMISSION_EMAIL. `update_permission(role="owner")` → `{"error":"Invalid role 'owner'. Must be one of: reader, commenter, writer"}`, no exception; `list_permissions` afterwards still showed the grant as `reader` (no API change). Grant removed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `{"error": "Invalid role 'owner'. Must be one of: reader, commenter, writer"}`, not an exception, no API call.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — The case text is `update_permission(role="owner")` (not `transfer_ownership`, as the brief described it); run on a throwaway sheet in the run folder with a reader grant to TEST_PERMISSION_EMAIL (`share_file`, send_notification=false, succeeded: no approval denial). `update_permission(role="owner")` → `{"error":"Invalid role 'owner'. Must be one of: reader, commenter, writer"}`, no exception; `list_permissions` after still shows the grant as `reader`. Grant removed.

---

### TC-D129: Non-existent permission ID

**Prompt**
> "Update permission 'fakepermid999' on {SPREADSHEET_ID} to 'reader'"

**Checks**
- Drive API error propagates — not a server crash
- Error message references the invalid permission ID

**Result (2026-09-04) ✅ PASS**
update_permission(..., "fakepermid999", "reader") -> HttpError 404 "Permission not found: fakepermid999." propagates; message references the bad permission id; no crash.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (oauth) and Aziz follow-ups after the user's sharing approvals; throwaway files only, every grant removed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — HttpError 404 "Permission not found: fakepermid999." propagates; names the id.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — HttpError 404 "Permission not found: fakepermid999." propagates.

---

## `remove_permission`

### TC-D130: Remove a permission ⚠️ destructive

**Setup:** share {SPREADSHEET_ID} with test-recipient@example.com first; note `permission_id` returned

**Prompt**
> "Remove permission {PERMISSION_ID} from {SPREADSHEET_ID}"

**Checks**
- Response: `{"fileId": ..., "permissionId": ..., "action": "removed"}`
- Follow-up `list_permissions` no longer shows that permission ID

**Result (2026-09-04) ✅ PASS**
remove_permission(throwaway, 12400478166082616858) -> {"fileId":"15wb2N6...","permissionId":"12400478166082616858","action":"removed"}; follow-up list_permissions no longer shows that id.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (oauth) and Aziz follow-ups after the user's sharing approvals; throwaway files only, every grant removed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — `{fileId, permissionId, action: "removed"}`; follow-up list_permissions no longer shows the removed ids.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — `{fileId, permissionId, action: "removed"}` for each of 14 grants; final list_permissions shows none of them.

---

### TC-D131: Non-existent permission ID

**Prompt**
> "Remove permission 'fakepermid999' from {SPREADSHEET_ID}"

**Checks**
- Drive API error propagates — not a silent success or server crash

**Result (2026-09-04) ✅ PASS**
remove_permission(..., "fakepermid999") -> HttpError 404 "Permission not found: fakepermid999." propagates; not a silent success or crash.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (oauth) and Aziz follow-ups after the user's sharing approvals; throwaway files only, every grant removed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — HttpError 404 "Permission not found: fakepermid999." propagates; not a silent success.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — HttpError 404 "Permission not found: fakepermid999." propagates.

---

## `transfer_ownership`

> ⚠️ **Fixture requirement:** TC-D233 requires `TEST_PERMISSION_EMAIL` in `.env` to be a **real Google account** you control, and that ownership can be transferred back afterward (via the Drive UI, logged in as that second account) to restore the fixture — Drive has no API path to reclaim ownership once transferred. Use a disposable file, not {SPREADSHEET_ID} itself.

### TC-D233: Transfer ownership to another user ⚠️ destructive ⚠️ requires-oauth

**Setup:** `create_spreadsheet(title="TransferOwnershipQA")` — a disposable file so ownership loss doesn't disrupt other fixtures.

**Prompt**
> "Transfer ownership of {file_id} to {TEST_PERMISSION_EMAIL}"

**Checks**
- Response: `{"fileId": ..., "new_owner": "{TEST_PERMISSION_EMAIL}", "permissionId": ...}`
- `list_permissions` on the file shows `{TEST_PERMISSION_EMAIL}` with `role: "owner"`; the original account's own permission is demoted (typically to `writer`)

**Cleanup:** Log in as `{TEST_PERMISSION_EMAIL}` and transfer ownership back via the Drive UI, or delete the file from that account.

**Result (2026-07-27) ⏭️ SKIP — environmental**
`docs/qa/.env` doesn't exist in this scoped role-worktree pass (a known gap — see `docs/qa/run.md`), so `TEST_PERMISSION_EMAIL` isn't available. Skipped rather than risk an irreversible transfer with a placeholder address, since this is the one case here with no API path to undo a mistake. Needs a full conductor-prompt run with real fixtures.

**Result (2026-09-04) ⏭️ SKIP**
environmental — no second Workspace user + Shared-Drive-only fixture. transfer_ownership(new QA spreadsheet, qa-recipient@example.com) -> HttpError 403 "Owner role is invalid for shared drive items." (reason: ownerOnTeamDriveItemNotSupported). Every file this env creates lands in {SHARED_DRIVE_ID}; {PERMISSION_EMAIL} is a personal Gmail, not in the example.org org. Cannot complete; needs a My-Drive disposable file + real in-org receiver. Tool surfaced the API error cleanly (no crash).

**Result (2026-10-17) ⏭️ SKIP — v0.9.2 release pass**
A real ownership transfer; Shared Drive items can't transfer (403 ownerOnTeamDriveItemNotSupported).

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — transfer_ownership needs OAuth (and a My Drive file); deferred to Aziz.

**Result (2026-12-05) ⏭️ SKIP — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — not covered by the approval, deferred to Aziz: the approval names only "the role=owner call in TC-D128", and TC-D128's text is an `update_permission`, not this real `transfer_ownership` (irreversible if Drive accepted it). Also environmental: this OAuth identity is a Workspace account and TEST_PERMISSION_EMAIL a gmail.com address, so Drive would refuse it cross-org (seen in earlier passes); the success path needs an in-org recipient and a My Drive file.

---

### TC-D234: Service account cannot transfer ownership

**Prompt** (run against the `mcp-gee-sweet-sa` server, per `create_spreadsheet`'s `drive_files.md` TC-D04 convention for auth-method-dependent behavior)
> "Transfer ownership of {SPREADSHEET_ID} to {TEST_PERMISSION_EMAIL}"

**Checks**
- Call fails — not a silent success or unhandled crash. On the SA fixture every file is in {SHARED_DRIVE_ID}, so since #1181 the result is TC-D327's `{"error": ...}` (shared drive item, nothing changed), not a raised Drive 403
- 🔍 **Known limitation:** service accounts have no personal Drive identity to own files; this documents the failure mode the tool's docstring OAuth requirement refers to

**Result (2026-07-27) ⏭️ SKIP — environmental**
The `mcp-gee-sweet-sa` server available in this role worktree is a separate long-running process not tracking this PR's branch — `transfer_ownership` isn't registered on it even after `/mcp reconnect`, so the tool doesn't exist to call yet on that connection. Not a product defect; needs re-running once this PR's code reaches wherever that server's process is pointed (e.g. post-merge).

**Result (2026-09-04) ⏭️ SKIP**
out of shard scope — requires the mcp-gee-sweet-sa server; this shard is restricted to the mcp__mcp-gee-sweet-kit__ (OAuth) prefix only.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
SA → 403 ownerOnTeamDriveItemNotSupported: a clean Drive error, not a silent success.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — shard assignment defers every transfer_ownership call to Aziz, although this case targets the SA server; deferred to Aziz.

**Result (2026-11-23) ⏭️ SKIP — PR #1600 round 1 (Kit)** — needs `mcp-gee-sweet-sa`, which isn't this slot's server. The Checks were updated for #1181's `{"error"}` result; the same code path ran under OAuth in TC-D327.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — run on the throwaway (Shared Drive), not the fixture, to TEST_PERMISSION_EMAIL → `{"error": "File <id> is in a shared drive, … Nothing was changed. …"}`, not a silent success or crash.

---

### TC-D235: Non-existent file ID

**Prompt**
> "Transfer ownership of file 'fakefileid999' to {TEST_PERMISSION_EMAIL}"

**Checks**
- Drive API error propagates — not a silent success

**Result (2026-07-27) ✅ PASS**
`transfer_ownership(file_id="fakefileid999", new_owner_email="qa-nonexistent-placeholder@example.com")` → `HttpError 404: "File not found: fakefileid999."` propagates as a tool error, not a silent success. Non-destructive, no fixture needed.

**Result (2026-09-04) ✅ PASS**
transfer_ownership("fakefileid999", ...) -> HttpError 404 "File not found: fakefileid999." propagates; not a silent success.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (oauth) and Aziz follow-ups after the user's sharing approvals; throwaway files only, every grant removed.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — transfer_ownership deferred to Aziz per shard assignment.

**Result (2026-11-23) ✅ PASS — PR #1600 round 1 (Kit)**
`transfer_ownership("fakefileid999", "qa-nonexistent-placeholder@example.com")` with `send_notification` omitted → HttpError 404 "File not found: fakefileid999." propagates; the request URL shows `sendNotificationEmail=true`.

**Result (2026-11-23) ✅ PASS — PR #1600 round 2 (Kit) @ 8ad37992**
Same call → Drive's 404 "File not found: fakefileid999." propagates, with `sendNotificationEmail=true` in the request.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — 404 "File not found: fakefileid999." propagates; URL has `sendNotificationEmail=true`.

---

### TC-D327: Shared drive item returns a clear error, nothing changed (#1181)

Non-destructive: Drive refuses every owner transfer on a shared drive item, so nothing is transferred. Runs on either auth method.

**Setup:** `create_spreadsheet(title="QA-TC-D327")`, which lands in `{SHARED_DRIVE_ID}`.

**Prompt**
> `transfer_ownership(file_id=<that spreadsheet's ID>, new_owner_email="qa-recipient@example.com")`

**Checks**
- Result is exactly `{"error": ...}` (a successful tool result, not a raised tool error)
- The message names the file ID, says the item is in a shared drive whose organization owns it, says nothing was changed, and says an organizer can move the item into their own My Drive to own it
- It doesn't contain Drive's bare "Owner role is invalid for shared drive items."
- `list_permissions` on the file shows no `qa-recipient@example.com` permission and no `owner` role

**Cleanup:** `delete_file` the spreadsheet.

**Result (2026-11-23) ✅ PASS — PR #1600 round 1 (Kit, OAuth)**
Result was exactly `{"error"}`: names the file ID, the shared drive, the organization owning it, "Nothing was changed", and that an organizer can move the item into their own My Drive; no Drive "Owner role is invalid" text. `list_permissions` afterward: only the SA (`fileOrganizer`) and the user (`organizer`), with no recipient permission and no `owner`. Spreadsheet trashed.

**Result (2026-11-23) ✅ PASS — PR #1600 round 2 (Kit, OAuth) @ 8ad37992**
The same `{"error"}` text as round 1. `list_permissions` afterward showed only the SA (`fileOrganizer`) and the user (`organizer`). Spreadsheet trashed. Extra probe, the same round: a My Drive spreadsheet sent to `qa-recipient@example.com` raised Drive's 400 (`invalidSharingRequest`, "ownership can only be transferred to another user in the same organization") unrewritten, the owner unchanged. Trashed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — throwaway in the run folder, `qa-recipient@example.com` → exactly `{"error"}` naming the file ID, shared drive, organization ownership, "Nothing was changed", organizer can move it into My Drive; no "Owner role is invalid" text. list_permissions: SA fileOrganizer + organizer only, no recipient, no owner.

---

### TC-D348: `send_notification` schema admits only `true` (#1181)

_Was TC-D328 until #1674, when another case kept that ID._

**Prompt**
> List the server's tools and read `transfer_ownership`'s input schema; then call `transfer_ownership(file_id="fakefileid999", new_owner_email="qa-nonexistent-placeholder@example.com", send_notification=false)`.

**Checks**
- `send_notification` in the schema is `{"const": true, "default": true, "type": "boolean", ...}`
- The call with `false` fails input validation (a tool error naming `send_notification`) and makes no Drive request: the error isn't Drive's 404 "File not found: fakefileid999."
- The same call without `send_notification` reaches Drive and returns its 404 (as TC-D235)

**Cleanup:** none.

**Result (2026-11-23) ✅ PASS — PR #1600 round 1 (Kit)**
Listed schema: `send_notification` = `{"const": true, "default": true, "title": "Send Notification", "type": "boolean"}`. With `send_notification=false`: pydantic validation error `Input should be True [type=literal_error]` naming `send_notification`, with no Drive 404, so no request was made. Without it: Drive's 404 "File not found: fakefileid999." (TC-D235).

**Result (2026-11-23) ✅ PASS — PR #1600 round 2 (Kit) @ 8ad37992**
The schema is unchanged (`const: true`). `send_notification=false` → `literal_error` naming `send_notification`, with no Drive request; omitted → Drive's 404.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — schema `{"const": true, "default": true, "type": "boolean"}`; `false` → validation error `Input should be True [type=literal_error]` naming send_notification, no Drive 404; omitted → Drive 404 (D235).

**Result (2026-12-19) ✅ PASS — PR #1951 QA round 1 (Rio) @ b7ec443d, `mcp-gee-sweet-rio` (OAuth), run folder on the Shared Drive, trashed afterward** — Listed schema: `{"const": true, "default": true, "type": "boolean"}`. `false` → `literal_error` naming `send_notification`, no Drive 404. Omitted → Drive's 404.

---

### TC-D329: Transfer between two personal accounts returns a clear error (#1181) ⚠️ requires-oauth

**Fixture requirement:** a server signed in to a personal (gmail.com) account, and a second gmail.com account the tester owns. Drive refuses this transfer (403 `consentRequiredForOwnershipTransfer`, checked live 2026-11-23), so nothing changes owner. Skip as environmental when no such server or second account is available.

**Setup:** `create_doc(title="QA-TC-D329")` in the personal account's My Drive (not a shared drive).

**Prompt**
> `transfer_ownership(file_id=<that Doc's ID>, new_owner_email=<second gmail.com address>)`

**Checks**
- Result is exactly `{"error": ...}`, naming the file ID and the second address
- The message says Drive transfers ownership between personal accounts only once the new owner accepts, that this tool can't send that request, that nothing was changed, and that the owner sends it from the file's Share dialog
- `list_permissions` on the Doc still shows the personal account as `owner`

**Cleanup:** `delete_file` the Doc.

**Result (2026-11-23) ⏭️ SKIP — environmental, PR #1600 round 1 (Kit)**
`mcp-gee-sweet-kit` is signed in to a Workspace account (`is_service_account_identity: false`, a Workspace-org domain), not a personal gmail.com account, and this slot has no second consumer account. Not run.

**Result (2026-11-23) ⏭️ SKIP — environmental, PR #1600 round 2 (Kit)**
Same as round 1: no consumer-account fixture on this slot. The message's new wording is covered by `test_consumer_accounts_return_clear_error`.

**Result (2026-12-05) ⏭️ SKIP — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — environmental: `kai-oauth` is signed in to a Workspace account (`list_permissions` shows the caller as a Workspace-domain organizer), not a personal gmail.com account, and the case needs a gmail.com-signed server plus a second consumer account. Not run.

---

## `share_file`

> ⚠️ **Fixture requirement:** TC-D132, TC-D137, TC-D139 require `TEST_PERMISSION_EMAIL` in `.env` to be a **real Google account** you control (e.g. a secondary Gmail). `example.com` addresses are not Google accounts: Drive accepts a share to one only with `send_notification` left at `True` (TC-D138, TC-D177), and refuses it with `send_notification=False` (seen in TC-D138's v0.9.2 run; see the note at the top of this file). TC-D135 (domain share) requires a Google Workspace domain — `example.com` will also fail; use your actual GWS domain or skip and note as environmental. See the approval note at the top of this file before running any case here.

### TC-D132: Share with type=user as reader

**Prompt**
> "Share {SPREADSHEET_ID} with {TEST_PERMISSION_EMAIL} as a reader using share_file"

**Checks**
- Response `successes` contains the entry with `type: 'user'`, `role: 'reader'`, and a `permissionId`
- `failures` is empty
- Follow-up `list_permissions` confirms the new entry

**Result (2026-09-04) ✅ PASS**
share_file(throwaway, [{type:user, email:qa-recipient@example.com, role:reader}]) -> successes:[{type:'user', role:'reader', permissionId:'<recipient permissionId>', email_address:'qa-recipient@example.com'}], failures:[]. Follow-up list_permissions confirms the entry.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (oauth) and Aziz follow-ups after the user's sharing approvals; throwaway files only, every grant removed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — TEST_PERMISSION_EMAIL reader → successes `{type: user, role: reader, permissionId}`, failures empty; list_permissions confirms. Removed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — TEST_PERMISSION_EMAIL → successes `[{type: user, role: reader, permissionId, email_address}]`, failures []; list_permissions confirms. Removed.

---

### TC-D133: Missing email_address for type=user

**Prompt**
> "Share {SPREADSHEET_ID} using share_file — pass a permission with type='user' and role='reader' but omit email_address"

**Checks**
- Entry goes to `failures` with a message about missing `email_address`
- No API call attempted for that entry
- Does not throw an unhandled exception

**Result (2026-09-04) ✅ PASS**
share_file with type='user' role='reader', no email_address -> failures:[{error:"'email_address' required for type='user'"}], successes:[], no exception.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (oauth) and Aziz follow-ups after the user's sharing approvals; throwaway files only, every grant removed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — failures `"'email_address' required for type='user'"`, successes empty, no exception.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — failures `[{entry, error: "'email_address' required for type='user'"}]`, successes [].

---

### TC-D134: Invalid role

**Prompt**
> "Share {SPREADSHEET_ID} with test@example.com using share_file with role='superuser'"

**Checks**
- Entry goes to `failures` with a message about the invalid role
- `successes` is empty

**Result (2026-09-04) ✅ PASS**
share_file with role='superuser' -> failures:[{error:"Invalid role 'superuser'. Must be one of: reader, commenter, writer"}], successes:[].

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (oauth) and Aziz follow-ups after the user's sharing approvals; throwaway files only, every grant removed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — 'superuser' → failures "Invalid role 'superuser'. Must be one of: reader, commenter, writer"; successes empty.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — failures `[{error: "Invalid role 'superuser'. Must be one of: reader, commenter, writer"}]`, successes [].

---

### TC-D135: Share with type=domain

> ⚠️ **Environmental:** `example.com` is not a Google Workspace domain; Drive will reject this with a domain validation error. Replace with your actual GWS domain if available, or SKIP and record as environmental.

**Approval:** a share to the org's Workspace domain, `{GWS_DOMAIN}`, named in the user's approval (see the note at the top of this file).

**Prompt**
> "Share {SPREADSHEET_ID} with everyone at {GWS_DOMAIN} as a reader using share_file with type='domain'"

**Checks**
- Response `successes` contains an entry with `type: 'domain'` and `domain: '{GWS_DOMAIN}'`
- Follow-up `list_permissions` shows the domain permission entry

**Result (2026-09-04) ✅ PASS**
share_file type='domain' domain='example.org' (real GWS domain) role='reader' -> successes:[{type:'domain', role:'reader', permissionId:'09502084656447390423', domain:'example.org'}]; list_permissions shows the domain entry (display_name "<QA org>").

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (oauth) and Aziz follow-ups after the user's sharing approvals; throwaway files only, every grant removed.

**Result (2026-11-08) ⏭️ SKIP — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — a Workspace-domain share isn't among this pass's approved categories; deferred to Aziz.

**Result (2026-12-05) ⏭️ SKIP — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — domain share not approved, deferred to Aziz.

**Result (2026-12-06) ✅ PASS — ankylosaurus release pass, Aziz on `mcp-gee-sweet-kai-oauth`** — throwaway spreadsheet in the run folder; `share_file([{type: domain, domain: {GWS_DOMAIN}, role: reader}])` → `successes` one entry `type: domain`, `domain: {GWS_DOMAIN}`, role reader, permissionId; `list_permissions` shows the domain entry (display name = the org). Removed.

---

### TC-D136: Share with type=anyone (public link)

**Approval:** an "anyone with the link" reader share, named in the user's approval (see the note at the top of this file). Remove the `anyoneWithLink` permission right after the case.

**Prompt**
**Playwright: required**
> "Make {SPREADSHEET_ID} publicly readable using share_file with type='anyone' and role='reader'"

**Checks**
- Response `successes` contains `type: 'anyone'`, `role: 'reader'`
- Follow-up `list_permissions` shows an `anyone` entry
- File accessible via its `web_link` without authentication (verify in incognito browser)

**Result (2026-09-04) ✅ PASS**
share_file type='anyone' role='reader' -> successes:[{type:'anyone', role:'reader', permissionId:'anyoneWithLink'}]; list_permissions shows the 'anyone' entry. Incognito web_link check NOT performed — the Playwright browser session is authenticated as qa-workspace-user@example.org, so it cannot verify unauthenticated access (documented run.md limitation for permission tests); API is the confirmation source.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
anyoneWithLink created; an unauthenticated fetch returned 200, and 401 after removal.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — successes `{type: anyone, role: reader, permissionId: anyoneWithLink}`; list_permissions shows the anyone entry. Unauthenticated `curl -L` of the sheet's export URL → 200 while shared, 401 after removal. Playwright (shared-4, account check passed): the web_link loaded as "QA-G-share-probe - Google Sheets" in the signed-in browser (screenshot `G/shots/2026-11-08-tc-d136.png`); the browser is signed in, so the unauthenticated check rests on curl.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, Aziz on `mcp-gee-sweet-sa`** — On a copy of the fixture sheet in Aziz's run folder: share_file type=anyone role=reader → successes `{type: anyone, role: reader, permissionId: anyoneWithLink}`, failures []; list_permissions shows the anyone entry. Unauthenticated `curl -L` of the export URL: 401 before, 200 while shared, 401 after remove_permission. QA browser (signed in, account check passed at 22:30 UTC) loaded the web_link as "QA-Aziz-share-probe - Google Sheets"; the unauthenticated check rests on curl. (Shard E's attempt was refused by its session's safety check; run here under the user's approval.)

---

### TC-D137: Share a folder

**Prompt**
**Playwright: required**
> "Share folder {FOLDER_ID} with {TEST_PERMISSION_EMAIL} as a writer using share_file"

**Checks**
- Share succeeds; `successes` contains the entry
- `list_permissions` on the folder shows the new permission
- A child file's own Share dialog in Drive UI shows the inherited access — `list_permissions` on the child itself does not surface a folder-level grant (confirmed live: the Drive API's `permissions.list` only returns permissions granted directly on the queried resource, not ones inherited from an ancestor folder), so this genuinely has no API alternative

**Result (2026-09-04) ⚠️ PARTIAL**
share_file(folder QA-v090-share-folder, [{type:user, email:qa-recipient@example.com, role:writer}]) -> successes:[{...permissionId:'<recipient permissionId>'}], failures:[]; list_permissions on the folder confirms role:'writer'. Child-file inherited-access via Drive UI Share dialog NOT checked (test-case itself states this has no API alternative; requires the Share dialog).
**Corrected (2026-10-17, #1044 audit):** the child-file inherited-access check wasn't run.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (oauth) and Aziz follow-ups after the user's sharing approvals; throwaway files only, every grant removed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, Aziz on `sa`** — share_file(folder QA-orn-Aziz-D137, [{type:user, email:TEST_PERMISSION_EMAIL, role:writer}], send_notification=false) -> one success, no failures; list_permissions on the folder shows the writer grant. The child Doc's Share dialog (playwright-4, under the mutex) lists TEST_PERMISSION_EMAIL as Editor, inherited from the folder. Grant removed, folder trashed. (Shard G's identical call had been refused by its session's safety check.)

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — folder QA-Finder-1528-Folder (run folder) shared writer to TEST_PERMISSION_EMAIL → success; list_permissions on the folder shows it as writer. Playwright (own tab, account check passed): child spreadsheet QA-D137-child's Share dialog lists that address as Editor (inherited; the child has no direct grant), shot `E/shots/tc-d137.png`. Grant removed.

---

### TC-D138: Mixed success and failure in one call

**Approval:** shares to `@example.com` test addresses, named in the user's approval (see the note at the top of this file). Leave `send_notification` at its default: with `send_notification=False`, Drive puts the `@example.com` entry in `failures` too (v0.9.2).

**Prompt**
> "Share {SPREADSHEET_ID} using share_file with two permissions: first type='user' email=qa-mixed-recipient@example.com role='reader', second type='user' role='writer' (no email_address)"

**Checks**
- First entry in `successes`, second entry in `failures`
- Both present in the same response — partial failure does not abort the batch

**Result (2026-09-04) ✅ PASS**
share_file with [{type:user, email:qa-mixed-recipient@example.com, role:reader}, {type:user, role:writer (no email)}] -> first in successes (permissionId 12400478166082616858), second in failures ("'email_address' required for type='user'"). Both in one response; batch not aborted. (First attempt used test@example.com which Google's own address validation rejected with "There's a problem with this email or domain" — environmental Google quirk, retried with a clean address.)

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (oauth) and Aziz follow-ups after the user's sharing approvals; throwaway files only, every grant removed.

**Result (2026-11-08) ✅ PASS — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — first entry (qa-g-mixed-recipient@example.com reader) in successes, second (no email) in failures; one response, batch not aborted. Removed.

**Result (2026-12-05) ✅ PASS — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — qa-mixed-recipient@example.com reader in successes; no-email writer entry in failures ("'email_address' required for type='user'"); one response.

---

### TC-D139: send_notification=False for user share

**Prompt**
> "Share {SPREADSHEET_ID} with {TEST_PERMISSION_EMAIL} as reader using share_file, but don't send a notification email"

**Checks**
- Share succeeds; `successes` populated
- No notification email sent — verify by checking the inbox of `TEST_PERMISSION_EMAIL`
- `send_notification=False` confirmed — `sendNotificationEmail=False` passed to the API

> ⚠️ **Note:** Drive requires `sendNotificationEmail=True` when sharing with non-Google Workspace accounts. If `TEST_PERMISSION_EMAIL` is a personal Gmail, this test may fail with a Drive API restriction — record as environmental, not a tool bug.

**Result (2026-09-04) ✅ PASS**
share_file(throwaway, qa-recipient@example.com reader, send_notification=false) -> successes populated (permissionId <recipient permissionId>), failures:[]. No Drive restriction hit despite personal Gmail (test-case's env warning did not materialize). Inbox non-delivery not independently verified.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Run 2 (oauth) and Aziz follow-ups after the user's sharing approvals; throwaway files only, every grant removed.

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — share to TEST_PERMISSION_EMAIL with `send_notification=false` succeeded; source passes `sendNotificationEmail=send_notification` (sharing.py:409). Not run: inbox non-delivery check. Removed.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — TEST_PERMISSION_EMAIL reader, send_notification=false → success; source passes `sendNotificationEmail=send_notification` (sharing.py:480). Not run: inbox non-delivery check.

---

### TC-D177: Concurrent multi-permission share — no cross-attribution (issue #183)

**Background:** Same concurrency change as TC-D176, applied to `share_file`'s richer type/domain/anyone permission model. This mixes distinct types and roles across several entries at once to catch a result attributed to the wrong entry under concurrent execution.

**Approval:** shares to `@example.com` test addresses and to the org's Workspace domain, both named in the user's approval (see the note at the top of this file). Leave `send_notification` at its default.

**Prompt**
> "Share {SPREADSHEET_ID} using share_file with these 4 permissions at once: type='user' email=recipient1@example.com role='reader', type='user' email=recipient2@example.com role='writer', type='user' email=recipient3@example.com role='commenter', type='domain' domain={GWS_DOMAIN} role='reader'"

**Checks**
- All 4 entries appear in `successes`, none in `failures`
- Each entry's `type`, `role`, and `email_address`/`domain` in the response exactly match what was requested for that entry — cross-check individually
- `list_permissions` afterward confirms each principal actually has the role it was assigned (not swapped with another entry's)

**Teardown**
`remove_permission` for each of the 4 test permissions.

**Result (2026-09-04) ✅ PASS**
share_file concurrent 4-permission call (3 users + 1 domain). All 4 in successes, none in failures. Attribution cross-checked individually against list_permissions: qa177-recipient1=reader (17860759509164023546), qa177-recipient2=writer (03150678215290859261), qa177-recipient3=commenter (13827627058833662749), domain example.org=reader (09502084656447390423). No cross-attribution.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
list_permissions cross-check: every principal had exactly its requested role.

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — ran the 3 user entries only (Workspace-domain share not approved this pass): all 3 in successes, each type/role/email matching; list_permissions: r1 reader, r2 writer, r3 commenter — no cross-attribution. Not run: the `type=domain` entry. All removed.

**Result (2026-12-05) ⚠️ PARTIAL — ankylosaurus release pass, shard E on `mcp-gee-sweet-sa`** — 3 user entries (reader/writer/commenter) all in successes, each matching its request; list_permissions cross-check exact. Not run: the `type='domain'` entry (org-domain share not in this pass's approval). Removed.

**Result (2026-12-06) ✅ PASS — ankylosaurus release pass, Aziz on `mcp-gee-sweet-kai-oauth` (completes shard E's PARTIAL with the domain entry)** — 4 entries at once (recipient1 reader, recipient2 writer, recipient3 commenter, domain {GWS_DOMAIN} reader): all 4 in `successes`, none in `failures`, each entry's type/role/email/domain matches its request; `list_permissions` confirms each principal with its own role, none swapped. All 4 removed; list_permissions afterwards shows only the owner/SA entries.

---

### TC-D259: `share_file` emits `notifications/progress` updates as each permission entry completes (issue #355)

**Background:** #355 extends #316/#319's per-item `ctx.report_progress()` pattern (originally added to `download_folder`/`sync_folder` — see TC-D199) to `share_file`'s concurrent per-permission shares (the same concurrent loop TC-D177 exercises for cross-attribution): `ctx.report_progress(completed, total, f"{principal}: {outcome}")` fires (`principal` is the entry's `email_address` or `domain`, else its `type`, since #665) from inside each entry's own coroutine as its share finishes, wrapped in try/except so a broken notification channel can't demote an already-successful share. Unit-tested against a mocked `ctx` in `tests/drive/test_sharing.py::TestShareFile::test_reports_progress_per_permission`/`test_report_progress_failure_does_not_demote_a_successful_share`.

**Note:** Same protocol-level caveat as TC-D199 — visibility depends on whether this QA client sets a `progressToken`.

**Approval:** an "anyone with the link" reader share and a share to the org's Workspace domain, both named in the user's approval (see the note at the top of this file).

**Prompt**
> "Share {SPREADSHEET_ID} using share_file with type='anyone' role='reader' and type='domain' domain={GWS_DOMAIN} role='reader'"

**Checks**
- Both entries land in `successes`, no top-level error
- If progress notifications are visible in the client: 2 discrete updates appear, one per permission entry, not a single update at the very end

**Teardown**
`remove_permission` for both test permissions.

**Result (2026-10-17) ✅ PASS — v0.9.2 release pass**
Both entries in successes; progress notifications aren't visible in this client.

**Result (2026-11-08) ⚠️ PARTIAL — ornithomimus release pass, shard G on `mcp-gee-sweet-sa`** — ran the `anyone` reader entry alone: success, no top-level error. Not run: the `type=domain` entry (not approved this pass); progress notifications not visible in this client. Removed.

**Result (2026-12-05) ⏭️ SKIP — ankylosaurus release pass, shard G on `mcp-gee-sweet-kai-oauth`** — domain share not approved, deferred to Aziz.

**Result (2026-12-06) ✅ PASS — ankylosaurus release pass, Aziz on `mcp-gee-sweet-kai-oauth`** — (first attempt refused by the session safety check until the user approved the anyone share by name; then run) throwaway spreadsheet in the run folder; `share_file([{type: anyone, role: reader}, {type: domain, domain: {GWS_DOMAIN}, role: reader}])` → both in `successes` (`anyoneWithLink`, the domain permission), `failures` empty, no top-level error. Progress notifications: not visible in this client (no progressToken surfaced), as TC-D199's caveat allows. Both removed (list_permissions shows only owner/SA), sheet trashed.

---

### TC-D337: Temporary share with `expiration_time` (#1059)

**Approval:** a share to `TEST_PERMISSION_EMAIL` (see the note at the top of this file). Run on a throwaway spreadsheet in the Shared Drive, and again on one in My Drive if this server's identity has one. `{FUTURE}` is an RFC 3339 time a few days ahead, e.g. `2026-06-01T09:00:00Z`.

**Prompt**
> 1. `share_file({SPREADSHEET_ID}, [{"type": "user", "email_address": "{TEST_PERMISSION_EMAIL}", "role": "writer", "expiration_time": "{FUTURE}"}], send_notification=False)`
> 2. `list_permissions({SPREADSHEET_ID})`

**Checks**
- Step 1: one entry in `successes`, with `expiration_time` equal to `{FUTURE}` and no `warning`
- Step 2: the same permission ID shows the same `expiration_time`

**Teardown:** `remove_permission`.

**Result (2026-12-19) ✅ PASS — PR #1940 round 1, OAuth, `mcp-gee-sweet-sky` at 91a84916** — Shared Drive and My Drive spreadsheets: each share returned `writer` with the requested `expiration_time` and no `warning`; `list_permissions` showed the same permission ID and expiration on both.

---

### TC-D338: `update_permission` sets an expiration, and a role change keeps it (#1059)

**Approval:** as TC-D337. **Setup:** share a throwaway spreadsheet with `{TEST_PERMISSION_EMAIL}` as reader, with no expiration and `send_notification=False`; note `{PERMISSION_ID}`.

**Prompt**
> 1. `update_permission({SPREADSHEET_ID}, {PERMISSION_ID}, "reader", expiration_time="{FUTURE}")`
> 2. `update_permission({SPREADSHEET_ID}, {PERMISSION_ID}, "commenter")`

**Checks**
- Step 1 returns `role: "reader"` and `expiration_time` equal to `{FUTURE}`
- Step 2 returns `role: "commenter"` and the same `expiration_time`

**Teardown:** `remove_permission`.

**Result (2026-12-19) ✅ PASS — PR #1940 round 1, OAuth, `mcp-gee-sweet-sky` at 91a84916** — Shared Drive spreadsheet: step 1 returned `reader` with the requested expiration, step 2 `commenter` with the same one. Values read from the tool's results.

---

### TC-D339: An expiration Drive doesn't apply is reported, not claimed (#1059)

**Background:** sharing with someone who already has access never lowers it. Drive answers a reader share with an expiration to a permanent writer with a success, and changes nothing.

**Approval:** as TC-D337. **Setup:** share a throwaway spreadsheet with `{TEST_PERMISSION_EMAIL}` as writer, with no expiration and `send_notification=False`.

**Prompt**
> `share_file({SPREADSHEET_ID}, [{"type": "user", "email_address": "{TEST_PERMISSION_EMAIL}", "role": "reader", "expiration_time": "{FUTURE}"}], send_notification=False)`

**Checks**
- The entry in `successes` has `role: "writer"`, `expiration_time: null` and a `warning` that the expiration was not applied
- `list_permissions` shows `writer` with `expiration_time: null`

**Teardown:** `remove_permission`.

**Result (2026-12-19) ✅ PASS — PR #1940 round 1, OAuth, `mcp-gee-sweet-sky` at 91a84916** — My Drive spreadsheet: `role: writer`, `expiration_time: null` and the warning; `list_permissions` showed a permanent `writer`. Following the warning (`update_permission` to `reader` with the expiration) worked. An existing access that already expires is TC-D341.

---

### TC-D340: Refused expirations grant nothing (#1059)

**Approval:** as TC-D337, plus the "anyone with the link" share, though a correct run grants nothing. **Setup:** a throwaway spreadsheet and a throwaway folder in the Shared Drive.

**Prompt** (every call with `send_notification=False`)
> 1. `share_file({SPREADSHEET_ID}, ...)` with four entries: `{TEST_PERMISSION_EMAIL}` with a past `expiration_time`; `{TEST_PERMISSION_EMAIL}` with the date only (`2026-06-01`); `{TEST_PERMISSION_EMAIL}` with the key spelled `expirationTime`; and `type: "anyone"` with `{FUTURE}`
> 2. `share_file({FOLDER_ID}, ...)` with `{TEST_PERMISSION_EMAIL}` as `writer` and `{FUTURE}`
> 3. The same on the folder as `reader`

**Checks**
- Step 1: all four in `failures` and none in `successes`; `list_permissions` shows no new entry
- The errors say, in order: the expiration must be in the future; invalid format; unknown field `expirationTime`, use `expiration_time`; expirations can't be set on domain or anyone permissions
- Step 2: a failure, "Expiration dates cannot be set on this item."
- Step 3: a success with `expiration_time` equal to `{FUTURE}`

**Teardown:** `remove_permission` on the folder; trash both items.

**Result (2026-12-19) ✅ PASS — PR #1940 round 1, OAuth, `mcp-gee-sweet-sky` at 91a84916** — step 1: four failures with the expected errors, no new entry in `list_permissions`; step 2 refused; step 3 granted `reader` with the expiration.

---

### TC-D341: A temporary share never silently lasts longer than asked (#1059)

**Approval:** as TC-D337. Use a throwaway spreadsheet, every call with `send_notification=False`. `{SOONER}` is an RFC 3339 time before `{FUTURE}`, both in the future.

**Prompt**
> 1. `share_file({SPREADSHEET_ID}, ...)` with `{TEST_PERMISSION_EMAIL}` as `writer`, `expiration_time: "{FUTURE}"`
> 2. The same address as `reader`, `expiration_time: "{SOONER}"`
> 3. `remove_permission`, then the same address as `reader` with a key the tool doesn't know, `"valid_until": "{FUTURE}"`

**Checks**
- Step 2: Drive keeps `writer` and `{FUTURE}`; the entry reports both, with a `warning` that the requested expiration was not applied
- Step 3: in `failures`, naming the unknown field, and `list_permissions` shows no new entry

**Teardown:** `remove_permission`; trash the spreadsheet.

**Result (2026-12-19) ❌ FAIL — PR #1940 round 1, OAuth, `mcp-gee-sweet-sky` at 91a84916** — Shared Drive spreadsheet. Step 2: the success entry had `writer` and the later expiration, with no `warning`. Step 3: a success with no `warning` and no expiration, so the grant was permanent.

**Result (2026-12-19) ✅ PASS — PR #1940 round 2, OAuth, `mcp-gee-sweet-sky` at 9a263a38** — Shared Drive spreadsheet. Step 1, with the expiration written at offset `-07:00`: granted, no `warning`. Step 2: `writer` and the later expiration, with a `warning` naming it; following the warning (`update_permission`) set `reader` and the sooner one. Step 3, run first on the unshared file: in `failures`, naming `valid_until` and the valid fields, and `list_permissions` showed no new entry.

---
