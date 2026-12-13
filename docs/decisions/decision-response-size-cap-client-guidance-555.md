# Decision: `MAX_TOOL_RESPONSE_CHARS` guidance per MCP client (issue #555)

**Date:** 2026-12-13
**Snapshot commit:** branch `doc/joy/issue-555`; see `src/mcp_gee_sweet/tools/response_limits.py`

## Background

[#519](decision-response-size-cap-reevaluation-519.md) live-tested one client, Claude Code. It found that the client saves an oversized result to a file instead of dropping the connection, and it raised the `MAX_TOOL_RESPONSE_CHARS` default from 40,000 to 1,000,000. It left the cap in place as defense-in-depth for clients it hadn't tested, and filed #555 to find out what those clients do.

## How this was checked

Every result here was **checked against documentation or source code on 2026-12-13. None was tested live.** No client other than Claude Code was run against this server. For an open-source client, its default branch was read for the limit constant and the code path an MCP tool result takes. For a closed-source client, its documentation and its maintainers' or support staff's statements were read. Each row names its evidence. Numbers with an asterisk were converted at about 4 characters per token, a rough ratio for English text and JSON; Codex's own source estimates 4 bytes per token (`APPROX_BYTES_PER_TOKEN`). Clients change these values between releases, and two of them (VS Code, Codex) can change them without one, so treat every number as dated.

## What each client does with a large tool result

| Client | Its own limit | Setting | Past the limit | Evidence |
|---|---|---|---|---|
| Claude Code | 50,000 chars, then a 25,000-token limit (≈100,000 chars*); a tool can raise its char limit to 500,000 through `_meta["anthropic/maxResultSizeChars"]` | `MAX_MCP_OUTPUT_TOKENS` | **Saves to a file**, and the model gets the path | docs ([MCP output limits](https://code.claude.com/docs/en/mcp)) |
| claude.ai / Claude Desktop chat (remote connectors) | ~150,000 chars | none found | not documented | docs ([building connectors](https://claude.com/docs/connectors/building)) |
| Claude Desktop, Code tab | as Claude Code | as Claude Code | **Saves to a file** | anecdote (bug report) |
| Cursor | not documented | none found | **Saves to a file** in the workspace, with a pointer; cuts the text inline only if that write fails | anecdote (Cursor support, forum) |
| VS Code / GitHub Copilot agent | 8,192 (string length; the setting says bytes); experiment-controlled | `…agent.largeToolResultsToDisk.thresholdBytes` | **Saves to a file**, with a pointer | source |
| Gemini CLI | 40,000 chars | `tools.truncateToolOutputThreshold` | **Saves to a file**; the model gets the head and tail plus the path. Only for a single-text-part result | docs + source |
| Goose | 200,000 chars per text block | `GOOSE_MAX_TOOL_RESPONSE_SIZE` | **Saves to a file**, with a path | source |
| Cline | 8,000 chars | `CLINE_MESSAGE_BUILDER_MAX_TOOL_RESULT_CHARS` | **Truncates the middle**; names a temporary full copy when one is cached | source |
| OpenAI Codex CLI | Each model's `truncation_policy` in `models-manager/models.json`: 10,000 tokens (≈40,000 bytes) for the listed models; 10,000 *bytes* for the built-in fallback model | `tool_output_token_limit` (unset by default, so the model's policy applies); per tool `output_token_limit` | **Truncates the middle**, with a warning header | source + docs |
| Open WebUI (mcpo passes through) | 100,000 chars | `TOOL_OUTPUT_MAX_CHARS` (0 = none) | **Truncates the end**; names a saved copy only when a sandbox is attached | source |
| ChatGPT (developer mode / connectors) | not documented | none found | **Truncates** "at a line boundary" | anecdote (user reports) |
| LibreChat | no text limit; 16 MiB per Streamable HTTP response | `MCP_STREAMABLE_HTTP_MAX_RESPONSE_BYTES` | **Errors** | source |
| Roo Code (archived) | none found | — | **Whole result into context** | source |
| Continue | none found on the MCP path | — | **Whole result into context**, subject to chat-history pruning | source (absence) |
| Zed | none found | — | **Whole result into context** | source (absence) |
| Windsurf (Devin Desktop) | not found | not found | not found | not found |

Claude Code over HTTP/SSE also refuses a response over 16 MiB, as LibreChat does. The server's own default (1,000,000 chars of `json.dumps` output, at most a few MiB) stays well under both.

## Findings

1. **At the 1,000,000 default, every client with a limit acts before this server's cap does.** The cap is reached first only on the clients with no limit (Roo Code, Continue, Zed). That is the one case where the default is the protection.
2. **The clients fall into three groups, and the right setting differs for each:**
   - **Save to a file** (Claude Code, Cursor, VS Code, Gemini CLI, Goose): nothing is lost. The model reads the file. Keep the default. A lower cap would only turn a complete result into an error.
   - **Truncate** (Cline, Codex, Open WebUI, ChatGPT): the model silently gets part of the result. A middle-cut JSON array looks like data and isn't all of it. This server's over-cap error says how to narrow the call where the tool has a narrower (a range, a time window, a page size), and offers `local_path` only when the local-file policy allows it (by default not outside stdio). A cap that trips before the client's limit swaps silent partial data for that error. `list_calendar_acl` passes no hint, so its error names only the setting.
   - **No limit** (Roo Code, Continue, Zed): a 1,000,000-char result is about 250,000 tokens*, beyond most models' context windows. Lower the cap to something the model's context can hold.
3. **The cap applies only to the tools listed for `MAX_TOOL_RESPONSE_CHARS` in [configuration.md](../configuration.md)** (24 at this snapshot; the list there was brought up to date in this PR, since ten tools that enforce the cap were missing from it). Every other tool's result reaches the client whatever its size, so on a truncating client a lower cap narrows the gap without closing it.
4. **The server and the client measure different text, and the client's is usually longer.** The server counts `len(json.dumps(result))`, compact JSON. The client receives mcp's text content, `pydantic_core.to_json(result, indent=2)` (`func_metadata.py`), and a tool with an output schema sends a structured copy too. Measured on sample results: a list of file records was 1.2 times longer as the client gets it, a grid of short cells 2.2–2.9 times, a single-column grid of short values 3.3–4.2 times (`[[1]]*1000` is 4.19, the widest gap measured; a single-column range read through `get_multiple_sheet_data` or `find_in_spreadsheet` has this shape), and a Doc's Markdown (one long string) the same length. Only heavily non-ASCII text counts higher on the server's side, since `json.dumps` escapes each such character to 6. So a cap equal to the client's limit trips *late*: the client truncates results the server let through. The suggested values below are therefore about a fifth of each client's limit, which covers every shape measured. A third, as first proposed, let single-column grids through (PR #1878 QA round 2).

## Decision

Document per-client guidance for operators in [configuration.md](../configuration.md#response-size-cap-per-client), from the table above:

| Client | Suggested `MAX_TOOL_RESPONSE_CHARS` |
|---|---|
| Claude Code, Cursor, VS Code / Copilot, Gemini CLI, Goose | default (`1000000`) |
| claude.ai / Claude Desktop chat, as a remote connector | `30000` (a fifth of ~150,000) |
| Open WebUI | `20000`, or a fifth of its own `TOOL_OUTPUT_MAX_CHARS` if changed |
| Codex CLI | `8000` (a fifth of ~40,000 bytes) |
| Cline | raise Cline's own limit; a fifth of 8,000 (about `1600`) refuses most useful results |
| ChatGPT | unknown; start near `8000` and lower it if results arrive cut |
| Roo Code, Continue, Zed | about a fifth of what the model's context should hold, e.g. `20000`–`40000` |

The code and the default don't change in this decision.

## Open options (not decided here)

These follow from the findings. Each one changes behaviour, so each needs the maintainer's call before it's ticketed:

- **A. A default per client.** `client_views.py` already reads `clientInfo.name` to pick a connection's tool view (#1751), so the cap could be chosen the same way: the default for a file-saving client, a lower one for a truncating or unlimited one. Cost: it needs each client's exact `clientInfo.name`, which this research didn't collect, and it moves a value that changes between client releases into code.
- **B. A lower global default.** Something like `100000` would protect the truncating and unlimited clients with no configuration, but it turns complete results into errors on every file-saving client, Claude Code included. That is the #512 complaint #519 fixed.
- **C. Declare `_meta["anthropic/maxResultSizeChars"]` on the capped tools.** This affects Claude Code only. It would keep more of a result inline instead of in a file, which helps nothing found here. Not recommended.
- **D. Guidance only (this decision).** Costs nothing. An operator has to know which client they run behind and read the table.

#519's option 4, writing an oversized result to a server-side file automatically, remains outside this decision. Its caveat still holds: a remote SSE caller can't read the server's disk.

## When to re-evaluate

- When a client in the "no limit" group gains one, or a client moves between groups.
- If the per-client option (A) is taken, when any client's limit changes.
- If a live test against any client contradicts its row here. Every row is unverified against a running client.
