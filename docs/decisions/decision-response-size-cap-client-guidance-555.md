# Decision: `MAX_TOOL_RESPONSE_CHARS` guidance per MCP client (issue #555)

**Date:** 2026-12-13
**Snapshot commit:** branch `doc/joy/issue-555`; see `src/mcp_gee_sweet/tools/response_limits.py`

## Background

[#519](decision-response-size-cap-reevaluation-519.md) live-tested one client, Claude Code. It found that the client saves an oversized result to a file instead of dropping the connection, and it raised the `MAX_TOOL_RESPONSE_CHARS` default from 40,000 to 1,000,000. It left the cap in place as defense-in-depth for clients it hadn't tested, and filed #555 to find out what those clients do.

## How this was checked

Every result here was **checked against documentation or source code on 2026-12-13. None was tested live.** No client other than Claude Code was run against this server. For an open-source client, its default branch was read for the limit constant and the code path an MCP tool result takes. For a closed-source client, its documentation and its maintainers' or support staff's statements were read. Each row names its evidence. Numbers with an asterisk were converted at about 4 characters per token, the ratio Codex's own source uses. Clients change these values between releases, and two of them (VS Code, Codex) can change them without one, so treat every number as dated.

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
| OpenAI Codex CLI | 10,000 tokens (≈40,000 chars*), per model | `tool_output_token_limit`; per tool `output_token_limit` | **Truncates the middle**, with a warning header | source + docs |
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
   - **Truncate** (Cline, Codex, Open WebUI, ChatGPT): the model silently gets part of the result. A middle-cut JSON array looks like data and isn't all of it. This server's over-cap error says how to narrow the call (a smaller range, a page size, `local_path`), so a cap at or below the client's own limit swaps silent partial data for an error the model can act on.
   - **No limit** (Roo Code, Continue, Zed): a 1,000,000-char result is about 250,000 tokens*, beyond most models' context windows. Lower the cap to something the model's context can hold.
3. **The cap applies only to the tools listed for `MAX_TOOL_RESPONSE_CHARS` in [configuration.md](../configuration.md).** Every other tool's result reaches the client whatever its size, so on a truncating client a lower cap narrows the gap without closing it.
4. **The two measurements don't match exactly.** The server measures `len(json.dumps(result))`, which escapes every non-ASCII character to 6 characters. A client counts the text it receives. So for non-ASCII content the server's count is the higher of the two, and a cap equal to the client's limit trips early, never late.

## Decision

Document per-client guidance for operators in [configuration.md](../configuration.md#response-size-cap-per-client), from the table above:

| Client | Suggested `MAX_TOOL_RESPONSE_CHARS` |
|---|---|
| Claude Code, Cursor, VS Code / Copilot, Gemini CLI, Goose | default (`1000000`) |
| claude.ai / Claude Desktop chat, as a remote connector | `150000` |
| Open WebUI | `100000`, or its own `TOOL_OUTPUT_MAX_CHARS` if changed |
| Codex CLI | `40000` (its 10,000-token default) |
| Cline | `8000`; this is tight, so raising Cline's own limit may suit better |
| ChatGPT | unknown; start near `40000` and lower it if results arrive cut |
| Roo Code, Continue, Zed | `100000`–`200000`, sized to the model's context window |

The code and the default don't change in this decision.

## Open options (not decided here)

These follow from the findings. Each one changes behaviour, so each needs the maintainer's call before it's ticketed:

- **A. A default per client.** `client_views.py` already reads `clientInfo.name` to pick a connection's tool view (#1751), so the cap could be chosen the same way: the default for a file-saving client, a lower one for a truncating or unlimited one. Cost: it needs each client's exact `clientInfo.name`, which this research didn't collect, and it moves a value that changes between client releases into code.
- **B. A lower global default.** Something like `100000` would protect the truncating and unlimited clients with no configuration, but it turns complete results into errors on every file-saving client, Claude Code included. That is the #512 complaint #519 fixed.
- **C. Declare `_meta["anthropic/maxResultSizeChars"]` on the capped tools.** This affects Claude Code only. It would keep more of a result inline instead of in a file, which helps nothing found here. Not recommended.
- **D. Guidance only (this decision).** Costs nothing. An operator has to know which client they run behind and read the table.

#519's own fifth option, writing an oversized result to a server-side file automatically, remains outside this decision. Its caveat still holds: a remote SSE caller can't read the server's disk.

## When to re-evaluate

- When a client in the "no limit" group gains one, or a client moves between groups.
- If the per-client option (A) is taken, when any client's limit changes.
- If a live test against any client contradicts its row here. Every row is unverified against a running client.
