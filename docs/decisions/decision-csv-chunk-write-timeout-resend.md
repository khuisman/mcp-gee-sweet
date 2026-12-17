# Resending a Timed-Out CSV Chunk Write

**Date:** 2026-12-17
**Status:** decided 2026-12-17: option B (the maintainer)
**Issue:** #1616 (review follow-up of PR #1615, #1577)
**Module:** `src/mcp_gee_sweet/tools/drive/files.py` (`import_csv_to_sheet`)

## Question

When a stall on Google's side times out one of `import_csv_to_sheet`'s chunk writes (`spreadsheets.values.update`), may the tool resend it once, given that the timed-out write may already have landed?

Today it never does. The chunk comes back in `failed_ranges`, with the transport's `TimeoutError` text as its `error`. In one of two live 20M × 1 imports (#1577), 10 consecutive chunks (rows 16.6M–18.6M) timed out at 60 s, the chunks sent after them landed, and the call returned 2,000,000 rows in `failed_ranges`. A normal write of that size takes about 4 s, so this was a stall at Google, not an oversized request.

## The rules this touches

Three recorded rules bear on this. None of them forbids a resend outright, but the second one says no for this tool, so a "yes" here overturns it.

1. **The connection layer never resends a write** (`http_transport._RESENDABLE_METHODS`). The code gives its reason: "the server may have applied it before the connection died, and a repeated create or append would land twice." The transport can't tell one write from another, so it treats them all as non-repeatable. That rule is about the transport. It doesn't rule out a caller that knows its own write is safe to repeat. `decision-http-socket-timeout.md` §3 and `_timeout_message` both say so: a caller's `execute(num_retries=N)` "can still resend either one, and `markdown_export._discard_temp_doc` does". **This recommendation leaves the transport rule and its message unchanged.**
2. **`import_csv_to_sheet` resends only a 429** (`docs/design/csv-import-grid-and-quota.md`, "A 429 is resent; nothing else is", #1573, and the module docstring: "a 5xx is never resent, since the write may have landed"). The design doc gives the reason itself: "resending a values write is harmless in itself, but the codebase's rule is never to resend a write whose fate is unknown". So the decision on record wasn't that this write is unsafe to repeat. It was to follow a codebase-wide rule. **Resending a timed-out chunk reverses this decision.** That's why it's the maintainer's call.
3. **The `TimeoutError` message** says a write "may still have been applied: check the result before repeating it." It's meant for a caller that doesn't know whether its write can be repeated. This tool does know, so the message's caution doesn't apply to it. The message stays as it is for every other caller.

There's already a precedent for a write resent after a timeout. `_discard_new_spreadsheet` and `markdown_export._discard_temp_doc` both call `execute(num_retries=_CLEANUP_RETRIES)`. googleapiclient's `_retry_request` resends on a socket timeout, a `ConnectionError`, an SSL error and a 5xx, not only on a 429, and the request it resends there is a `files.delete` or a trash `files.update`. Those writes are resent because sending them twice leaves the same end state. That's the test this question needs too.

## Is this write safe to send twice?

Yes, for this tool's chunk writes, because of what the request is and what else is writing to the same spreadsheet:

- **The request is a fixed overwrite.** It sends `values.update` with `range=<sheet>!A{start+1}` and a fixed `values` array. That's not `values.append`, and it's not an insert. Applied twice, it writes the same values into the same cells. Applied in either order alongside a late original, the result is the same, since both requests carry identical bytes.
- **`USER_ENTERED` doesn't change that.** The same strings parse to the same cell contents. A volatile formula (`=NOW()`, `=RAND()`) is stored as the same formula either way, and it recalculates on its own schedule whichever request wrote it.
- **No other write in the import touches those cells.** Chunks cover disjoint row ranges (the "Safe to parallelize" comment in `import_csv_to_sheet`). The 400-split path resends halves of a chunk that wrote nothing. The rename-and-resize finishes before any chunk is sent. The grid is already sized exactly, so a repeated write can't grow it.
- **Nobody else is expected to write the sheet yet.** The spreadsheet was created by this call, and its ID first reaches the caller in the result. It's visible in its folder from the create on, so a person *could* open it from Drive and edit a cell during the import. A resend could then overwrite that edit with the CSV's value. A late original could do the same, though, and so could a chunk that simply hadn't been sent yet. That risk is already part of a running import and isn't new with a resend.

The one way a resend could hurt is if the original and the resend weren't byte-identical. They are: the resend reuses the same `rows_part` list. Nothing mutates it after planning, and a test should pin that the resend sends the same body.

## Options

**A. Keep it as is.** A timed-out chunk is reported in `failed_ranges`. This is the cheapest option and changes nothing. The caller has to write the missing rows again itself, and the only tool for that is `update_cells`/`batch_update_cells`, row range by row range. For the observed case that's 2,000,000 rows of data the caller has to re-read from the CSV and send through the model's own context or a script. So a stall at Google turns into work the caller is badly placed to do, even though the server could repeat the same request safely.

**B. Resend each timed-out chunk once, in a second pass after the first.** This is the recommended option; details below.

**C. Option B, but also resend on a 5xx and a `ConnectionError`.** The argument that repeating the write is safe is the same for those errors: they're "fate unknown" failures, and `is_rejection` already sorts them with the timeout. Nobody has seen either one on a chunk write, though. Under the project's defect-vs-hardening triage, an unobserved failure doesn't widen a fix by itself. I'm laying it out so the maintainer can choose it, not recommending it. If B ships, C is a one-predicate change whenever a 5xx is seen live.

## Decision: B

### What gets resent

A chunk write, or a split half of one, whose request raised `TimeoutError`. That's the class `_RefreshTrackingHttp` raises for both the socket timeout and the OS's `ETIMEDOUT`. Nothing else is resent beyond what's resent today: 429s go through `_RateLimitPause`, and the 400-split still applies. Each range is resent at most once.

### When: a second pass, not inline

The resend goes in a pass after the first `gather_with_fallback` over all chunks has finished. It doesn't happen inside `_write_rows` the moment the timeout comes back. Here's why:

- A stall at Google lasts a while. In the observed run, 10 consecutive chunks timed out with 4 in flight, which is about 2½ minutes of stall, and the chunks sent after it landed. An immediate resend lands in the same stall, waits out another 60 s, and holds one of the four `_CSV_WRITE_CONCURRENCY` slots the whole time, which delays the chunks behind it. A pass at the end goes out after every other chunk has been sent. In the observed run, that's after the chunks that were landing again.
- It keeps `_write_rows` and `_RateLimitPause.send()` as they are. The resend is a new step between the gather and the result. It isn't a new branch inside the code that the 429 pause and the 400 split already share.

The pass sends its writes through the same `_RateLimitPause` (so a 429 there pauses like any other write) and the same `invalidating` block for `sheet_data_cache`.

### How much it can cost: stop at the first resend that times out

If a resend times out too, the stall is still going on. The resends that haven't been sent yet are then reported as they stand, with no further attempts. At most `_CSV_WRITE_CONCURRENCY` resends are in flight when that happens, so the pass adds at most about one socket timeout (60 s by default, or `HTTP_TIMEOUT_SECONDS`) on top of the time the successful resends take. That bound holds whether 1 chunk timed out or 100 did. Without the stop, an import where everything times out (an outage, not a stall) would take twice as long and still fail. A per-import cap like `_CSV_SPLIT_MAX_WRITES` isn't needed on top of this. The 429 deadline (`_CSV_RATE_LIMIT_MAX_WAIT`) applies to the resends as it does to every write.

### Rules the resend must keep

- **A resent range is never `rejected`.** If its first attempt may have landed, a 4xx on the resend proves only that the resend ran nothing, not that the rows are missing. If such a range counted as rejected, an import where every chunk timed out and then got a 4xx would take #1574's all-refused path and delete a spreadsheet that may hold every row. A test must pin this.
- **A 400 on a resend doesn't split.** The split relies on a 400 meaning nothing was written, and for these rows that may not be true. The range is reported whole.
- **Progress:** a progress update when the pass starts (`Resending N row writes that timed out`) and one per resend, so a client that resets its timeout on progress keeps hearing from the tool. `total_chunks` doesn't change. The pass uses its own label instead of pushing `completed` past the total.

### What the caller sees

- **The resend lands:** the normal success result, with `rows_written` and no extra field. The cells hold exactly what a write with no timeout would have left, so there's nothing for the caller to act on. One `INFO` log line per resent range records it for diagnosis.
- **The resend fails, or was never sent because an earlier resend timed out:** the range stays in `failed_ranges`. Its `error` says so ahead of the transport's text, for example `Timed out, and its one resend timed out too: <TimeoutError text>` or `Timed out; not resent, since another resend timed out: <TimeoutError text>`. The transport's "check the result before repeating it" advice is still in there, so the top-level `error` summary should add the fact that makes it safe for this tool: writing a failed range's rows again overwrites the same cells, so it can't duplicate them. That sentence is true under option A too, and it can ship with either option.
- **Unchanged:** what's left behind (#1574: a resent range counts as maybe-landed, so the spreadsheet is kept), `written_ranges`, and the transport's message for every other tool.

### What changes besides the code

- The `files.py` module docstring's invariants: its "resends a 429 only" and "a 5xx is never resent, since the write may have landed" get a sentence on the one timeout resend, its second pass, its stop rule and the never-`rejected` rule.
- `docs/design/csv-import-grid-and-quota.md`: a section recording the reversal, linked from its "A 429 is resent; nothing else is" decision and from the "A stall on Google's side still fails a chunk" bullet.
- `docs/known-limitations.md`'s "a CSV of very large rows can time out" entry. A chunk that times out because of its own size (a row over 5 MB) will time out again when it's resent. So for that file, B adds one wasted resend, at most about one timeout long because of the stop rule, before the range is reported. The entry should say timed-out rows are resent once and can still come back in `failed_ranges`. Its workaround (raise `HTTP_TIMEOUT_SECONDS`) doesn't change.
- The tool docstring (and so `docs/tools.md` through `scripts/gen_tool_docs.py`): one sentence that a write that times out is resent once after the others.
- `http_transport.py`, `decision-http-socket-timeout.md` and `CLAUDE.md`: no change. The transport rule stands, and this follows the exception those documents already allow for.

### Verification for the lane

- **Unit:** a mocked `.execute()` that raises `TimeoutError` once for one chunk and then succeeds gives a full success with the resend's body identical to the first. A resend that times out stops the pass, and the remaining timed-out ranges are reported unsent with their own wording. A 4xx on a resend after a timeout keeps `rejected` false, so all chunks timing out and then getting a 4xx keeps the spreadsheet. A 400 on a resend doesn't split. A 429 on a resend goes through the shared pause. A 5xx or a `ConnectionError` isn't resent (under B).
- **Live, fresh interpreter:** a stall can't be ordered up, but a write that lands *and* times out can. Lower the socket timeout to below a normal chunk's time (about 4 s for a 200k-cell chunk) for the first attempt only, by patching the per-thread transport's timeout in the script, and restore it for the resend pass. The first attempts land and time out, the resends land again, and the sheet's values and row count must match the CSV exactly. That checks the claim that a second write is harmless against the real API. Also run a case where the resends time out too (the low timeout left in place), which must return `failed_ranges` with the stop wording and keep the spreadsheet.

## Not in scope

- The connection-layer rule and `_timeout_message` (unchanged, above).
- Making chunks smaller to avoid stalls. #1577 already measured that smaller chunks don't help with a stall at Google.
- Option C's 5xx and `ConnectionError` resend. Not chosen; revisit if one is seen live on a chunk write.
- The hygiene items folded into #1616 from the review of PR #1640 (#1638): the `_pad_rows` docstring, the 1.36 s figure, the padding-thread sentence in the module docstring and code comment, and the missing refusal-before-padding test. They're on the same ticket but are independent of this decision, and whichever lane takes #1616 does them either way.
