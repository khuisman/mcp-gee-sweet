# Safe-by-Default Gmail Sending

**Date:** 2026-10-25
**Issue:** #1081 (spec revised from the design pass in its thread). Follow-ups: #1235 (confirming on 2026-07-28 connections, section below), #1236 (the same capability-only check in the OAuth re-authorization offer).

## Problem

`send_message`, `reply_to_message` and `send_draft` delivered mail immediately, guarded only by `destructiveHint`. Clients treat that as a hint and skip it once a tool is auto-approved, and an instruction in the prompt can be lost when an agent's context is compacted. So the gate has to be in the server.

## Shape

`GMAIL_SEND=confirm` (the default) never delivers on the agent's call alone:

1. `send_message` and `reply_to_message` compose the message as before, then save it with `drafts.create` instead of `messages.send`. A reply carries the original's `threadId`, so the held draft sits in the thread.
2. Every send then goes through `_confirm_and_send_draft`, which `send_draft` uses too:
   - It reads the draft back (`drafts.get(format="full")`) and builds the confirmation from the stored message. Gmail stamps the draft's From when storing it (checked live), so the form shows the real sender, not the tool's arguments.
   - It computes recipient flags (`_recipient_flags`) from the stored To/Cc/Bcc.
   - If the call can't elicit (`_can_elicit_form`), it returns the held-draft result.
   - Otherwise it asks through `ctx.elicit` with a one-field form (`send: bool`, required, no default), bounded by `_CONFIRM_TIMEOUT_SECONDS`.
   - Only an accepted form with `send` true continues. It re-reads the draft (`format="minimal"`) and sends with `drafts.send({"id": draft_id})` only if the message ID matches the one the form was built from.
3. Every other outcome returns `{"sent": false, "reason", "draft_id", "message", "recipient_flags", "note"}`. The reasons are `no_elicitation`, `declined`, `cancelled`, `timeout`, `error`, and `changed`.

`GMAIL_SEND=direct` keeps the old code paths unchanged. The only change there is that results gain `sent: true`, so both modes share one result shape.

## Decisions

**Draft first, then ask.** The draft exists before the question, so every non-yes outcome, including a cancelled tool call or a dropped connection mid-form, leaves something the user can find in Gmail. Asking first and composing after would lose the message on every refusal.

**Detection needs `can_send_request`.** On an MCP 2026-07-28 connection, mcp 2.3.0 still reports the client's form capability, but `session.can_send_request` is `False` and `ctx.elicit` raises `NoBackChannelError` (probed in the design pass, and confirmed again by this PR's in-process `mcp.Client(mode="2026-07-28")` test and live run). A capability-only check, like `reauth._supports_url_elicitation`, would elicit and fail. A bare `elicitation: {}` counts as form support, matching mcp's own `_require_capability`.

**`NoBackChannelError` is caught in the tool.** It's an `MCPError`, so letting it propagate would end the call as a protocol error and lose `draft_id`. It's the backstop for a channel that drops between the check and the request. In this PR's own tests it also covered the 2026-07-28 path when the `can_send_request` check was removed as a mutation check.

**Confirmed content = sent content, by message ID.** `drafts.update` replaces a draft's message ID and keeps its draft ID (checked live before implementing: one `update_draft` gave the draft a new message ID under the same draft ID). So the message ID recorded at confirmation identifies what the user saw, and the hash fallback the spec allowed wasn't needed. `drafts.send` has no precondition, so the check is a separate read, and a short window remains (`docs/known-limitations.md`). `send_draft` keeps `draft_id` as its only argument, since `drafts.send` also accepts replacement content.

**The form treats the draft as untrusted.** The agent being guarded against writes the draft, so nothing in it may change what the form appears to say (PR #1249 QA round 1). Body text sits under a `Body (first 500 of N characters):` label with every line prefixed `│ `. Subject, names and filenames are flattened to one line. The HTML part, which recipients' mail apps show instead of the plain text, is rendered as text and shown too, unless it reads the same. Addresses are shown decoded rather than through `formataddr`, which re-encodes non-ASCII names as RFC 2047 and raises on a non-ASCII address.

**Organization = the primary address's domain plus non-consumer alias domains.** `_own_addresses` now also records `gmail_primary_address` (`isPrimary` from `sendAs.list`, else `getProfile`). A consumer primary (`gmail.com`, `googlemail.com`) turns the outside-organization flag off. Keying it on "any alias is a consumer domain" instead would wrongly disable the flag for a Workspace user with an external send-as alias. For the same reason, a consumer alias domain isn't added to the organization set: a personal gmail.com alias would otherwise hide the flag for every gmail.com recipient (PR #1249 QA round 1). An unknown primary returns `outside_organization_unchecked` instead of an empty list, so the result never implies every recipient is inside.

**Unrecognized `GMAIL_SEND` falls back to `confirm`.** A typo should fail safe, not send.

## Confirming on 2026-07-28 connections (#1235)

Revision 2026-07-28 has no server-to-client requests, so `ctx.elicit` can't run there. The form goes through the multi-round-trip flow instead: the tool returns an `InputRequiredResult` carrying the elicitation, the client asks the user, and it re-sends the same `tools/call` with `input_responses` and the echoed `request_state`. Claude Code 2.1.317 declares form elicitation on 2026-07-28 and drives that round trip (checked 2026-11-02 in the issue thread), so its sends get a one-step confirmation instead of a held draft.

**Branch by protocol, not capability.** `_asks_through_result` checks `ctx.protocol_version in MODERN_PROTOCOL_VERSIONS`. An `InputRequiredResult` on a 2025-11-25 connection fails with "Handler returned an invalid result", so that path keeps `ctx.elicit`, unchanged. A 2026-07-28 client that doesn't declare form elicitation gets `no_elicitation`, as before.

**Round 1** is #1081's flow up to the ask: `send_message`/`reply_to_message` save the draft, `send_draft` reads its draft, the preview and flags are built from the stored draft, and `_confirmation_request` returns the same form text and schema `ctx.elicit` would send, under the key `confirm_send`. Its state is JSON holding the draft ID, the message ID the form was built from, the held result's `thread_id` and `label_ids`, the recipient flags, whether this call created the draft, and `extra` (the fields a tool adds to its result: a reply's own-address `warning`).

**Round 2** is the retry, recognized by its `request_state`. Each send tool calls `_confirmation_second_round` before anything else, so it never composes a message, creates a draft, or reads the original again. A retry that carries an answer but no state can't be matched to a draft, and running it as a first round would save a second draft and ask again (a client that keeps doing that would add a draft per round), so it returns `{"error"}` and changes nothing. `_finish_confirmed_send` takes the draft from the state, never from the arguments, reads the answer as `ctx.elicit` reads one (`_answer_outcome`: accept with `send` true sends; accept with `send` false is `declined`; accept with no or invalid content, or no answer, is `error`), and on a yes goes through `_send_if_unchanged`, the same message-ID re-read and `drafts.send` the 2025-11-25 path uses. A decline needs no Gmail read, since the state holds the held result.

**Trusting the state.** `MCPServer` seals `request_state` by default (`RequestStateBoundary`: AES-GCM under a key generated per process, 600 s TTL, bound to the method, tool name, a digest of the arguments, and the server's name as audience). A client can't read the state, forge one, or replay one on another tool or other arguments: the SDK answers `-32602 "Invalid or expired requestState"` before the tool runs. A restart or an answer after 10 minutes is refused the same way, and the draft stays in Drafts. That text is the SDK's, so the tool can't add the draft's location; `docs/known-limitations.md` and the tool docstrings say where it is.

**A client that never retries** leaves round 1's draft, #1081's settled outcome for every non-yes.

**Access log.** `_timed` sees two calls per confirmed send. Round 1 logs 202, round 2 logs 200, so the log still shows one completed send.

**Not reachable on this path:** `timeout`. The client holds the form, and the state's 600 s TTL takes `_CONFIRM_TIMEOUT_SECONDS`'s place.
