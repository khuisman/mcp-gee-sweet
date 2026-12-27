# Configuration

## Environment variables

| Variable | Description | Default |
|---|---|---|
| `AUTH_METHOD` | Pin auth to one method: `oauth`, `service_account`, `adc` | waterfall |
| `SERVICE_ACCOUNT_PATH` | Path to service account JSON key | `service_account.json` |
| `GOOGLE_APPLICATION_CREDENTIALS` | Google's standard service account path (feeds ADC) | — |
| `DRIVE_FOLDER_ID` | Default Drive folder for service account operations | — |
| `CREDENTIALS_PATH` | Path to OAuth client ID JSON | `credentials.json` |
| `TOKEN_PATH` | Path to store the OAuth refresh token | `token.json` |
| `OAUTH_CONSENT_TIMEOUT_SECONDS` | SSE only: how long the server waits for the browser consent when there's no usable OAuth token, before starting without Google access. See [Authentication](auth.md) | `300` |
| `CREDENTIALS_CONFIG` | Base64-encoded service account JSON key (for containers), used in place of `SERVICE_ACCOUNT_PATH` | — |
| `ENABLED_TOOLS` | Comma-separated tool names and [tool groups](#tool-groups) to register, e.g. `default,local-files`; `all` for every tool. See [Tool filtering](#tool-filtering) | chosen per client: every tool for Claude Code, the `default` group for any other client ([Default tool set per client](#default-tool-set-per-client)) |
| `TOOL_SEARCH` | `auto`: when `ENABLED_TOOLS` hides any tool, also register `search_tools`, `run_read_tool` and `run_tool` so the model can find and run them. `off`: never register them. `--tool-search` on the CLI. See [Reaching hidden tools](#reaching-hidden-tools) | `auto` |
| `LOCAL_FILE_ACCESS` | Which local files tools may read and write: `full`, `roots`, or `off`. See [Local file access](#local-file-access) | `full` under stdio, `off` under SSE and streamable HTTP |
| `LOCAL_FILE_ROOTS` | With `LOCAL_FILE_ACCESS=roots`, the directories tools may use, separated by `:` (`;` on Windows), like `PATH` | — |
| `LOCAL_FILE_ROOT` | With `LOCAL_FILE_ACCESS=roots`, one more directory tools may use, taken whole: not split on `:` or `;` and not stripped of spaces, so it can name any folder. The [bundle](client-setup.md#install-as-a-bundle)'s **Local file folder** sets it | — |
| `CACHE_DB_PATH` | Path to the SQLite cache database (`:memory:` for none) | `mcp-gee-sweet/cache.db` in the user's cache directory (see [Caching](#caching)) |
| `CACHE_TTL` | Cache time-to-live in seconds. Also adjustable at runtime via the `set_cache_ttl` tool, no restart needed | `1800` (30 min) |
| `CACHE_VALIDATE_MODIFIED_TIME` | Validate sheet/doc cache hits against the source file before serving them, catching edits from other sessions without waiting out the TTL. Costs one extra API call per cache lookup. Sheet structure and data are checked against the spreadsheet's head Drive revision, and `get_doc_as_markdown` against the Docs API's `revisionId`, since Drive's `modifiedTime` lags an edit by minutes. An identity that can't read a spreadsheet's revisions (a viewer or commenter) is checked against `modifiedTime`, so it still sees an outside edit minutes late. See [Caching](#caching) | `true` |
| `MAX_TOOL_RESPONSE_CHARS` | Safety cap on response size, in characters, for tools that can return large inline payloads (`get_sheet_data` with `include_grid_data=True`, `get_multiple_sheet_data`, `get_multiple_spreadsheet_summary`, `find_in_spreadsheet`, `get_doc_as_markdown`, `find_in_doc`, `get_doc_structure`, `insert_doc_table`, `list_file_comments`, `get_file_comment`, `list_file_activity`, `export_file`, `export_revision`, `upload_local_folder`, `download_folder`, `sync_folder`, `list_events`, `list_all_events`, `list_calendar_acl`, `list_messages`, `get_message`, `list_threads`, `get_thread`, `list_drafts`, `get_draft`). Defense-in-depth against MCP clients that don't degrade gracefully on an oversized tool response — see [decision-response-size-cap-reevaluation-519.md](decisions/decision-response-size-cap-reevaluation-519.md) for why the default was raised and what it does and doesn't protect against, and [Response-size cap per client](#response-size-cap-per-client) for the value to use behind a client that truncates or has no limit | `1000000` |
| `LIST_ALL_EVENTS_MAX_CONCURRENCY` | Most calendars `list_all_events` queries at once, shared across every concurrent `list_all_events` call on the server, to stay under the Calendar API's per-user rate limit. Raise it for faster fan-out on accounts subscribed to many calendars; lower it for a stricter rate-limit posture. Values below 1 are treated as 1 | `20` |
| `HTTP_TIMEOUT_SECONDS` | How long one socket operation of a Google API request (connecting, sending, or waiting for data) may block before the request fails. It applies per operation, not to the whole request: a long download or upload that keeps moving data never hits it. A read that times out is retried once on a new connection; a write isn't, and its error says it may still have been applied. Raise it if Google legitimately takes longer than this to start answering a request, such as a very large export or `batchUpdate`. An invalid or non-positive value logs a warning and uses the default; a value over one day (`86400`), `inf` included, logs a warning and uses one day. See [decision-http-socket-timeout.md](decisions/decision-http-socket-timeout.md) | `60` |
| `GMAIL_SEND` | How `send_message`, `reply_to_message`, `forward_message` and `send_draft` deliver mail: `confirm` or `direct`. An unrecognized value logs a warning and uses `confirm`. See [Gmail sending](#gmail-sending) | `confirm` |
| `GMAIL_SEND_WARN_RECIPIENTS` | Flag a send whose unique To, Cc and Bcc addresses number more than this. An invalid or negative value logs a warning and uses the default. See [Gmail sending](#gmail-sending) | `10` |
| `HOST` (or `FASTMCP_HOST`) | Bind address for the SSE and streamable HTTP transports. `FASTMCP_HOST` is a fallback if `HOST` isn't set. Any address other than loopback needs `MCP_SERVER_TOKEN`. See [HTTP transport authentication](#http-transport-authentication) | `127.0.0.1` |
| `PORT` (or `FASTMCP_PORT`) | Port for the SSE and streamable HTTP transports. `FASTMCP_PORT` is a fallback if `PORT` isn't set | `8000` |
| `MCP_SERVER_TOKEN` | Bearer token every SSE and streamable HTTP request must send. See [HTTP transport authentication](#http-transport-authentication) | — |
| `ALLOW_UNAUTHENTICATED_HTTP` | `1` or `true` lets a non-loopback `HOST` serve with no token, for a deployment behind an authenticating reverse proxy. Ignored when `MCP_SERVER_TOKEN` is set | — |
| `DEBUG_LEVEL` | Logging level: `DEBUG`, `INFO`, `WARNING`, `ERROR` — controls package and access logs | — |
| `LOG_FILE` | Write server logs to this file path (requires `DEBUG_LEVEL`) | — |
| `ACCESS_LOG_FILE` | Write tool access logs to this file path (requires `DEBUG_LEVEL`) | — |

See [Authentication](auth.md) for auth-specific variable details.

## .env file

The server loads `src/mcp_gee_sweet/.env` at startup (before any environment variables are read), so you can configure it without shell exports or MCP client config changes. A template with all available variables is at `src/mcp_gee_sweet/.env.template` — copy it to `.env` and uncomment what you need.

Environment variables set by the OS or the MCP client always take precedence over `.env`.

## Logging

By default the server logs warnings and above to stderr. Set `DEBUG_LEVEL` to enable richer output — it controls both the package logger and uvicorn HTTP access logs with a single value.

```ini
# src/mcp_gee_sweet/.env
DEBUG_LEVEL=DEBUG   # DEBUG | INFO | WARNING | ERROR
```

Every tool call emits a single access log line at `INFO` level to the `mcp_gee_sweet.access` logger:

```
2026-06-23 22:45:19 INFO mcp_gee_sweet.access "127.0.0.1" "claude-code/1.x" "TOOL search_files" 200 0.475s
```

IP and user agent are populated from the HTTP request in SSE mode; they fall back to `-` in stdio mode.

The status is `200` for a result and `500` for a failure, whether the tool raised it or returned it as an error result: `{"error": ...}`, or a list holding only that, as the list tools return. That holds for a tool run through `run_tool` or `run_read_tool` too, so a Google API outage shows up as `500` rather than `200`. A call that needs Google re-authorization (a re-authorization offer, or a token missing a scope the tool needs) logs `401` instead, and a call that returns a confirmation form for the client to answer logs `202` (its retry logs `200`). A per-item failure inside a result that also carries data, such as one file of a folder upload or a listing that stopped after its first page, still logs `200`.

**Docker** (`make logs`): `DEBUG_LEVEL=DEBUG` is the default in `docker-compose.yml`. Server logs, tool access lines, and uvicorn HTTP access logs all write to stderr; Docker captures everything in `make logs`.

**stdio** (OAuth server via Claude Code): stderr is dropped by the host. Set `LOG_FILE` to capture all output — server debug lines and access log lines are mixed in the same file, differentiated by logger name (`mcp_gee_sweet.server` vs `mcp_gee_sweet.access`). Set `ACCESS_LOG_FILE` to also write access lines to a separate file.

```ini
DEBUG_LEVEL=DEBUG
LOG_FILE=/tmp/mcp-gee-sweet.log
ACCESS_LOG_FILE=/tmp/mcp-gee-sweet-access.log   # optional, access-only view
```

```bash
make dev-logs      # tail mixed server + access logs
make access-logs   # tail access lines only (requires ACCESS_LOG_FILE)
```

Access logs are emitted at `INFO` level — they appear when `DEBUG_LEVEL` is `DEBUG` or `INFO` and are suppressed at `WARNING` or above.

A log file is readable by you only (`0600`): the server creates a new one that way, and at startup sets an existing one of yours that others could read or write to `0600`, with one line saying so (earlier versions created it `0644`). At startup the server stops with a `refusing LOG_FILE` line, rather than writing, when the path is a symlink, a FIFO or a directory, a file another user owns, or a file with a second hard link. A character device such as `/dev/null` is kept, and so is `/dev/stderr`, whatever the process's own stderr is (a terminal, a pipe, or a file it was redirected to). `/dev/stdout` is kept the same way under `--transport sse`, but not under stdio, where stdout carries the MCP protocol. Only the file itself is checked, not the directories above it: see [known limitations](known-limitations.md#log_file-checks-the-file-not-the-directories-above-it).

**Claude Desktop:** logs are written automatically to `~/Library/Logs/Claude/mcp-server-<name>.log` — no extra configuration needed.

## Tool filtering

<!-- Auto-generated by `scripts/gen_tool_docs.py` — do not edit by hand, your changes will be overwritten on the next commit. -->

By default the server chooses the tool set per client: a client that usually loads tools lazily, such as Claude Code, lists every tool, and any other client lists the `default` tool group, 37 of the 132 tools (see [Default tool set per client](#default-tool-set-per-client)). Use `ENABLED_TOOLS` (or `--include-tools` on the CLI) to choose the tools you need for every client: it takes tool names and group names, and the server registers their union. Fewer tools reduce the AI's context window cost for a client that loads every tool up front — each registered tool is a name the model must reason about on every call.

```bash
# Environment variable: the default set, plus the local-file tools
ENABLED_TOOLS=default,local-files

# CLI flag: every Docs tool, plus one Calendar tool
uv run mcp-gee-sweet --include-tools docs,list_events
```

If neither is set, or the value is empty, the tool set is chosen per client. Set, even to `default` or `all`, it's the same list for every client. `ENABLED_TOOLS=all` (or `--include-tools all`) registers every tool. Listed with other entries, `all` still registers every tool. Entries are case-sensitive, and one that names no tool or group (`ALL`, a typo) is logged as a warning at startup and otherwise ignored. The startup log, the server's instructions to the client, and `server://auth-status` each say which tools loaded; with `ENABLED_TOOLS` unset, the instructions name no set, and the log records the set each client gets when it connects. `ENABLED_TOOLS` also decides which Google scopes the server asks for: with no Gmail tool selected, it never asks for mailbox access.

A tool left out isn't lost. Unless `ENABLED_TOOLS` is `all` or `TOOL_SEARCH=off` is set, the server also registers `search_tools`, `run_read_tool` and `run_tool`, which find and run the tools it doesn't list; see [Reaching hidden tools](#reaching-hidden-tools). With `ENABLED_TOOLS` unset, only a client listing `default` lists them. So `ENABLED_TOOLS` decides what a client lists, not what the model can run: to keep the model away from local files, set `LOCAL_FILE_ACCESS=off` ([Local file access](#local-file-access)).

### Tool groups

| Group | Tools | What it holds |
|---|---|---|
| `default` | 37 | Everyday reading and writing across all five services. What an unset or empty `ENABLED_TOOLS` lists for a client that loads every tool up front |
| `all` | 132 | Every tool, plus the deprecated alias of each recently renamed tool |
| `sheets` | 32 | Every spreadsheet tool: data, sheets, formatting, charts, and creating, listing, searching, importing and sharing spreadsheets (which are in `drive` too) |
| `drive` | 37 | Every Drive tool: files, sharing, comments, activity, upload, download, local sync, and creating, listing, searching, importing and sharing spreadsheets (also in `sheets`) |
| `docs` | 30 | Every Docs tool |
| `calendar` | 18 | Every Calendar tool |
| `gmail` | 16 | Every Gmail tool |
| `cache` | 3 | The cache controls: `get_cache_ttl`, `set_cache_ttl`, `refresh_cache` |
| `local-files` | 9 | The tools that only work on files on the server's machine: local upload, download and sync, CSV import, a Doc written from a local Markdown or HTML file, and local images inserted into a Doc. Not registered when `LOCAL_FILE_ACCESS=off` |
| `comments` | 6 | Comments on any Drive file (Docs, Sheets, Slides, ...): `list_file_comments`, `add_file_comment`, `reply_to_comment`, `get_file_comment`, `update_comment`, `delete_comment` |

Each tool's groups are listed in [Tools](tools.md). A group never loads a deprecated alias: only `all`, or the old name itself, does.

**What `default` holds:**
```
get_sheet_data,find_in_spreadsheet,update_cells,batch_update,list_sheets,create_spreadsheet,list_files,search_files,get_file_metadata,create_folder,copy_file,rename_file,share_file,export_file,upload_file,create_doc,write_doc_content,get_doc_structure,find_in_doc,insert_doc_text,delete_doc_range,style_doc_range,get_doc_as_markdown,list_calendars,list_events,create_event,update_event,delete_event,find_free_slots,list_messages,get_thread,list_labels,send_message,create_draft,send_draft,reply_to_message,modify_labels
```

**What `default` leaves out.** It has no tool that only works on local files, so local upload, download and sync, CSV import, and the Markdown file tools (`upload_local_file`, `download_folder`, `sync_folder`, `import_csv_to_sheet`, `create_doc_from_file`, `update_doc_from_file`, ...) are listed only with `local-files` or their own names. It also leaves out most structural tools: Sheets formatting and charts, Docs tables and themes, file comments, calendar management, and Drive trash. Add a service group, or the tool names, for those.

**Combining entries.** Join groups and names with a comma, e.g. `default,local-files` or `default,comments,insert_doc_table`; a tool named twice loads once. Some MCP clients cap how many tools they accept, and every group but `all` is under 100, the lowest cap a current client documents. `default` with the tool-search tools (40) is exactly the 40 older Cursor builds allowed, so there it leaves no room for another server's tools. A combination can go over a cap. Adding up the counts above gives an upper bound, since groups overlap and a tool in two loads once; Windsurf's cap also counts every other server's tools. See [Clients with a tool limit](client-setup.md#clients-with-a-tool-limit) for each client's setting.

## Default tool set per client

With `ENABLED_TOOLS` unset (or empty), the server registers every tool and chooses what each connection lists from the client name the client sends (`clientInfo.name`):

| Client | Lists |
|---|---|
| One that usually loads tools lazily: `claude-code` (Claude Code) | Every tool, as under `all`, without the deprecated aliases and without `search_tools`, `run_read_tool` and `run_tool`, which would have nothing to find |
| Any other, and a client that sends no name | The `default` group, plus `search_tools`, `run_read_tool` and `run_tool` for the rest ([Reaching hidden tools](#reaching-hidden-tools)) |

A client that loads every tool schema up front (Cursor, VS Code, Windsurf, ChatGPT, Claude Desktop) pays for each one and may cap the count, so it gets the smaller set. A client that loads tools lazily pays for nothing it doesn't use, so the smaller set would only hide tools from it. The name is matched exactly, and the list means clients that *usually* load tools lazily: a Claude Code session with tool search turned off loads every schema up front, so set `ENABLED_TOOLS=default` there. Under the 2026-07-28 protocol `clientInfo` is optional, so a client that sends no name gets `default`.

A tool outside a connection's list behaves for that connection as one that isn't registered: a call to it by name fails with the same unknown-tool error. Over HTTP each session gets its own list.

The server's instructions to the client say the list depends on the client and on `ENABLED_TOOLS`, without a count, since the same line goes to every client. The startup log says the set is chosen per client, and the log records the set each client gets when it connects (at `initialize`, or the first request that names a 2026-07-28 client).

**Which list a connection got.** `server://auth-status` reports it under `tool_selection`, for the client reading it: `client_name` is the `clientInfo.name` that client sent (`null` if none), and `default_source` is `per_client_all` (a lazy-loading client, listing every tool), `per_client_default` (any other client, or none) or `explicit` (`ENABLED_TOOLS` is set). With `per_client_default` it also carries a `hint` saying how to list every tool (`ENABLED_TOOLS=all`) and, when they're registered, that `search_tools` reaches the rest.

**Opting out.** Set `ENABLED_TOOLS` to any value, `default` or `all` included, and every client gets that one list.

## Reaching hidden tools

A tool `ENABLED_TOOLS` leaves out isn't registered, so the client never lists it. With `ENABLED_TOOLS` unset, the tools outside `default` are registered but hidden from a client that lists `default` ([Default tool set per client](#default-tool-set-per-client)), and the same three tools reach them for that client. Whenever at least one tool is left out (every selection but `all`), the server registers three more, so the model can still reach the rest without a config change and a restart:

| Tool | Annotations | What it does |
|---|---|---|
| `search_tools` | read-only | Finds tools the server doesn't list, by keyword, optionally within one [group](#tool-groups). Returns up to five, each with its description, input schema, annotations, availability, and which runner to call it through. |
| `run_read_tool` | read-only | Runs a hidden tool that is itself read-only, and refuses any other. It also refuses `download_file` and `download_folder`: read-only to Google, but they write files on the server's machine. |
| `run_tool` | destructive | Runs any hidden tool. A client that asks before a write asks before this one. |

There are two runners because a tool carries one set of annotations. A client that allows only read-only tools can still use `search_tools` and `run_read_tool`, and a client's confirmation before a write still comes up for a hidden write, in front of `run_tool`. When `ENABLED_TOOLS` is set, the server's instructions to the client end with "Tools not listed here can be found with `search_tools`." when they're registered; unset, they say to use `search_tools` if it's available.

A hidden tool run this way behaves as it would registered: the same argument validation (unknown arguments refused), the same result, and the same errors, including the [re-authorization link](auth.md) when a token refresh fails. The tool list itself is still fixed at startup.

**Availability.** `ENABLED_TOOLS` also decides the scopes the server requests (#790), so a hidden tool isn't always one that can run. Each search result says which:

| `availability` | Meaning |
|---|---|
| `ready` | The tool can run. |
| `needs_reauthorization` | Its scope was requested, but the OAuth token wasn't authorized for it. The result carries the re-authorization instructions, and running it returns them as the tool's own error. |
| `not_enabled` | Its scope was never requested: Gmail's, on a server with no Gmail tool selected. The result names the setting to add, and the runners refuse it before any Google call. |

**What's never reachable.** The tools `LOCAL_FILE_ACCESS=off` leaves out are absent, not hidden: search never returns them and the runners refuse them. Deprecated tools and the old names of renamed tools aren't searched; searching an old name finds the tool that replaced it.

**Turning it off.** With tool search on, `ENABLED_TOOLS` decides what the client lists, not what the model can run: `run_tool` reaches every hidden tool, writes and deletes included. To limit what the model can run as well, set `TOOL_SEARCH=off` (or `--tool-search off`), which keeps the tool list exactly what `ENABLED_TOOLS` selects. That limits every client only when `ENABLED_TOOLS` is set. Unset, every tool is registered: `TOOL_SEARCH=off` then limits a client listing `default` to `default`, but a client whose name is on the lazy-loading list (`claude-code`, whatever the client says its name is) still lists and can run every tool, writes and deletes included ([Default tool set per client](#default-tool-set-per-client)). To limit what every client can run, set `ENABLED_TOOLS` and `TOOL_SEARCH=off`. Case doesn't matter. Any other value is logged as a warning at startup and treated as `off`, as an invalid `LOCAL_FILE_ACCESS` is.

## HTTP transport authentication

Under `--transport sse` or `--transport streamable-http`, the server listens on `127.0.0.1` by default, so only this machine can reach it. stdio is unaffected by everything in this section.

To serve on any other address (`HOST=0.0.0.0`, a LAN address, a hostname), set `MCP_SERVER_TOKEN` to a long random value, for example from `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`. Every request must then send it:

```
Authorization: Bearer <token>
```

A request with a missing or wrong token gets `401 Unauthorized` with `WWW-Authenticate: Bearer`, the same response either way. The server logs the client address and path of each rejected request, and never logs the token or the `Authorization` header. A token set on a loopback `HOST` is enforced there too.

**Refusing to start.** The server stops at startup, before it serves, with a one-line message naming the setting to fix when:

- `HOST` isn't a loopback address (`127.0.0.0/8`, `::1`, or `localhost`) and `MCP_SERVER_TOKEN` is unset or empty, or
- `ALLOW_UNAUTHENTICATED_HTTP` is set to anything other than `1` or `true`.

`mcp-gee-sweet auth` still runs either way.

**With no token, the server still fails closed per request**, however it was launched (`uvicorn mcp_gee_sweet.server:app` directly included). It serves a request only when the connection arrived on a loopback address and its `Host` header is `localhost` or a loopback IP such as `127.0.0.1` or `[::1]` (with or without a port), or, on a non-loopback `HOST`, when `ALLOW_UNAUTHENTICATED_HTTP` is `1` or `true`. Everything else gets the same `401`. The `Host` check stops a web page from reaching a local server through DNS rebinding. The first such rejection is logged as a warning naming `MCP_SERVER_TOKEN`, and later ones only at `DEBUG`.

**Behind an authenticating reverse proxy**, set `ALLOW_UNAUTHENTICATED_HTTP=1` to serve a non-loopback `HOST` without a token. The server then accepts every request it receives, so make sure only the proxy can reach it. It also has no DNS-rebinding protection on a non-loopback `HOST`. The setting does nothing on a loopback `HOST`, and is ignored, with a warning, when `MCP_SERVER_TOKEN` is set.

**A proxy forwarding to a loopback `HOST`**, with or without a token, must pass `Host` as `localhost` or `127.0.0.1` (with the port). mcp checks the `Host` and `Origin` headers itself when `HOST` is `127.0.0.1`, `localhost` or `::1`, and answers anything else with `421 Invalid Host header`; with no token, the server also answers `401` to a `Host` that isn't `localhost` or a loopback IP.

**Docker.** The image sets `HOST=0.0.0.0` so a published port reaches the server, so a container needs `MCP_SERVER_TOKEN`:

```bash
docker run --rm -p 127.0.0.1:8000:8000 \
  -e MCP_SERVER_TOKEN=<token> \
  -e CREDENTIALS_CONFIG=<base64> \
  mcp-gee-sweet
```

`docker-compose.yml` reads `MCP_SERVER_TOKEN` from a `.env` file next to it, falling back to `src/mcp_gee_sweet/.env` when that one doesn't set it, and publishes port 47000 on `127.0.0.1` only. `ENABLED_TOOLS` and `DRIVE_FOLDER_ID` work the same way, except that an empty value in the first file isn't replaced by the second's. See [Client Setup](client-setup.md#sse-docker) for the matching client config and where other settings go.

A token doesn't change [local file access](#local-file-access): an HTTP transport still defaults to `off`.

## Local file access

Some tools read or write files on the machine the server runs on: uploads, downloads, `sync_folder`, `create_doc_from_file`, Gmail attachments, local images in Markdown, and the `local_path` destination that large results can be written to. `LOCAL_FILE_ACCESS` decides which files they may use:

| Mode | What tools may use |
|---|---|
| `full` | Any local path the server process can open |
| `roots` | Only paths under a directory listed in `LOCAL_FILE_ROOTS` or named by `LOCAL_FILE_ROOT`. Paths are resolved first, symlinks included, so a link inside a root that points outside it is refused |
| `off` | No local files |

**Default:** `full` under stdio, where the caller is the person running the server, and `off` under SSE and streamable HTTP, where it may not be. A network-facing server that should use local files needs `LOCAL_FILE_ACCESS` set explicitly.

**Always refused, in every mode:** the server's own credential, config, cache, and log files. That's `CREDENTIALS_PATH`, `TOKEN_PATH`, `SERVICE_ACCOUNT_PATH`, `GOOGLE_APPLICATION_CREDENTIALS`, gcloud's default ADC file, `src/mcp_gee_sweet/.env`, `CACHE_DB_PATH` (and its `-wal`/`-shm` files and temporary `-wal.pin-*`/`-shm.pin-*` links; with the default location, the whole `mcp-gee-sweet` cache directory), the pre-0.9.3 cache `/tmp/mcp_gee_sweet.db` (and its `-wal`/`-shm` files), `LOG_FILE`, and `ACCESS_LOG_FILE`. A file is matched by identity, so a hardlink or a differently cased path to one of them is refused too.

**`ENABLED_TOOLS` decides whether a client lists those tools, not whether the model can run them.** The ones that can only work on local files are the `local-files` [tool group](#tool-groups), which the `default` group leaves out; add it (`ENABLED_TOOLS=default,local-files`) or name the tools to list them. In `full` or `roots` mode, a local-file tool the client doesn't list can still be run through `run_tool` ([Reaching hidden tools](#reaching-hidden-tools)). To keep the model away from local files, use `off` mode (in the [bundle](client-setup.md#install-as-a-bundle), its **Local file access** setting); `TOOL_SEARCH=off` with `ENABLED_TOOLS` set also keeps out the tools it doesn't select.

**In `off` mode** these tools aren't registered, even when `ENABLED_TOOLS` selects them, since they can only work on local files: `upload_local_file`, `upload_local_folder`, `download_file`, `download_folder`, `sync_folder`, `import_csv_to_sheet`, `create_doc_from_file`, `update_doc_from_file`, and `insert_local_images`. Tools with an optional local path stay registered and return an error if one is used. That covers `local_path` on large-result tools, Gmail's `attachments[].local_path` (`content_base64` still works), and local image paths in `create_doc`/`write_doc_content` content, which fail per image while the doc is still written.

During a folder walk (`upload_local_folder`, `download_folder`, `sync_folder`), each file and subfolder is checked, not just the top directory. A refused entry is listed under `failed`, and the rest of the walk continues.

`server://auth-status` reports the active policy under `local_file_access`: its `mode`, whether it was set `explicit`ly, the `roots` in `roots` mode, and the `unregistered_tools` that `off` mode left out.

Docker example, with the host's `./data` directory as the only one tools may use:

```bash
docker run --rm -p 127.0.0.1:8000:8000 \
  -v "$PWD/data:/data" \
  -e MCP_SERVER_TOKEN=<token> \
  -e LOCAL_FILE_ACCESS=roots \
  -e LOCAL_FILE_ROOTS=/data \
  -e CREDENTIALS_CONFIG=<base64> \
  mcp-gee-sweet
```

An invalid `LOCAL_FILE_ACCESS` value, `roots` mode with neither `LOCAL_FILE_ROOTS` nor `LOCAL_FILE_ROOT`, or a root that isn't an existing directory stops the server at startup, before it serves. `mcp-gee-sweet auth` still runs, so a root that isn't mounted yet doesn't block re-authorization. Design: [local-file-access-policy.md](design/local-file-access-policy.md).

## Caching

The server caches responses in a local SQLite database to reduce API calls and latency. Five namespaces are cached: sheet structure, sheet data, Drive folder listings, doc content, and calendar metadata.

- TTL-based expiry: controlled by `CACHE_TTL` (default 30 minutes); change it at runtime with the `set_cache_ttl` tool instead of restarting the server
- Dirty invalidation: write operations mark the relevant cache entries stale immediately
- Change-based invalidation: for sheet structure/data and doc content (the namespaces keyed by a single Drive file), a cache hit is checked against the live file before being served — an edit from another session or tab invalidates the entry immediately instead of waiting out the TTL. Sheet structure and data are checked against the spreadsheet's head Drive revision, which moves as soon as the spreadsheet is edited; Drive's `modifiedTime` and `version` lag a Sheets edit by one to three minutes. `get_doc_as_markdown`'s entry is checked against the Doc's live `revisionId` from the Docs API, for the same reason. Only an editor can read a spreadsheet's revisions: a viewer or commenter is checked against `modifiedTime` instead, two Drive calls per lookup, so it sees an outside edit only once Drive's `modifiedTime` catches up. When Google doesn't answer the check (a 5xx, a 429 or a rate limit), a cached entry is served by TTL alone and nothing new is stored; when it refuses both reads (no access, or the file is gone), nothing cached is served. Controlled by `CACHE_VALIDATE_MODIFIED_TIME` (default `true`); disable it if the extra API call per lookup isn't worth the freshness guarantee for your usage pattern. Not applied to Drive folder listings (a folder's own `modifiedTime` doesn't change when its children do) or calendar metadata (no comparable field via the Calendar API)
- Scoped flush: `refresh_cache` accepts a `spreadsheet_id`, `doc_id`, `folder_id`, or `calendar_id` to invalidate only that resource; omit all params to flush everything

The DB lives in the user's own cache directory by default: `~/.cache/mcp-gee-sweet/cache.db` on Linux (or under an absolute `$XDG_CACHE_HOME`), `~/Library/Caches/mcp-gee-sweet/cache.db` on macOS, and `%LOCALAPPDATA%\mcp-gee-sweet\cache.db` on Windows. In the Docker image that's `/root/.cache/mcp-gee-sweet/cache.db`. Set `CACHE_DB_PATH` to use another file (an empty value counts as unset), for example one on a volume so the cache survives container restarts, or `:memory:` for no file at all.

The cache directory is created owner-only (`0700`) and the DB and its `-wal`/`-shm` files are `0600`; an existing default directory with looser permissions is tightened. An explicit `CACHE_DB_PATH`'s files get the same `0600`, but its directory is left as it is. A cache directory or file owned by another user, or a symlink in place of one, isn't used: the server warns and caches in memory instead. The same happens when there's no home directory to put the cache in, e.g. a container run with `--user` and no home.

Each entry is stored under the Google identity it was fetched as (the account's Drive permission ID, or a service account's email when Drive can't say), so two accounts sharing one DB file never see each other's entries. Invalidation isn't per identity: `refresh_cache` and a write's invalidation reach every identity's copy. Until the server has read the identity (at connection start, retried on every tool call), nothing is cached. A cached sheet list is served stale only when Google couldn't answer (a 5xx, a 429, or a network failure), never in place of a refusal such as a 403 or 404.

Versions up to 0.9.2 kept the cache in `/tmp/mcp_gee_sweet.db`, readable by every local user. The server never reads that file again; on start-up with `CACHE_DB_PATH` unset it makes the file owner-only if it's yours, but doesn't delete it. Delete `/tmp/mcp_gee_sweet.db` and its `-wal`/`-shm` files yourself.

## Response-size cap per client

A tool that would return more than `MAX_TOOL_RESPONSE_CHARS` characters returns an error instead. One tool answers smaller instead of erroring: an `insert_doc_table` response too big for the cap returns the table's indices and leaves out the cells list, since the table is already in the Doc and an error would read as a failed call whose retry adds a second table. Where the tool has a way to ask for less (a range, a time window, a page size), the error says so, and it offers `local_path` only when the [local-file policy](#local-file-access) allows it, which by default it doesn't outside stdio. Most MCP clients have a size limit of their own, and what they do past it decides whether you should lower this server's cap:

- **The client saves a large result to a file** and the model reads it from there. Nothing is lost, so keep the default.
- **The client truncates a large result.** The model gets part of the data without knowing what's missing. Set the cap low enough that this server refuses first, so the model gets an error it can act on instead.
- **The client has no limit.** The whole result goes into the model's context. Set the cap to what the context window can hold.

**The server and the client measure different text.** The server counts the result as compact JSON. The client gets it as indented JSON, which is longer: about 1.2 times for a list of records, 2–3 times for a grid of short cells, and up to about 4.2 times for a single-column grid of short values, the widest gap measured. Prose, such as a Doc as Markdown, is about the same length either way. So the values below are about a fifth of each client's own limit, which keeps the cap ahead of the client for every shape measured.

| Client | What it does past its own limit | Suggested `MAX_TOOL_RESPONSE_CHARS` |
|---|---|---|
| Claude Code, Cursor, VS Code / GitHub Copilot, Gemini CLI, Goose | saves to a file | default (`1000000`) |
| claude.ai / Claude Desktop chat, as a remote connector | documented maximum ~150,000 characters | `30000` |
| Open WebUI | truncates at 100,000 characters (`TOOL_OUTPUT_MAX_CHARS`) | `20000`, or a fifth of its own setting if you changed it |
| OpenAI Codex CLI | truncates at each model's limit, 10,000 tokens (about 40,000 bytes) for the listed models | `8000` |
| Cline | truncates at 8,000 characters | raise Cline's own limit (`CLINE_MESSAGE_BUILDER_MAX_TOOL_RESULT_CHARS`); a cap of about `1600` refuses most useful results |
| ChatGPT (developer mode) | truncates; limit not documented | start near `8000`, lower it if results arrive cut |
| Roo Code, Continue, Zed | no limit found | about a fifth of what your model's context should hold, e.g. `20000`–`40000` |

These limits come from each client's documentation and source code as of 2026-12-13. They weren't tested against a running client, and clients change them between releases. The cap covers only the tools listed for `MAX_TOOL_RESPONSE_CHARS` in the [table above](#environment-variables): any other tool's result reaches the client whatever its size. Details and sources: [decision-response-size-cap-client-guidance-555.md](decisions/decision-response-size-cap-client-guidance-555.md).

## Gmail sending

By default (`GMAIL_SEND=confirm`) no email goes out on the agent's call alone:

- `send_message`, `reply_to_message` and `forward_message` first save the message as a Gmail draft. A reply draft goes in the original thread; a forward starts a new one.
- If the MCP client can show a form, the server asks the user to confirm. The form shows any recipient flags (below) first, then the From address, every recipient grouped by To, Cc and Bcc, the subject, the attachment names, and the first 500 characters of the body, with its full length. When the email has an HTML part that most mail apps show instead, its text is shown too. That text is an approximation of what a mail app renders: it errs toward showing more (for example, the content of Outlook-only conditional comments), not less. Body text is marked off line by line, so it can't pass for the form's own lines. The form is built from the draft as Gmail stores it.
- Only an explicit yes sends the draft. Declining, cancelling, no answer within 10 minutes, or a failed request leaves the draft unsent. The tool then returns `sent: false`, a `reason`, the `draft_id`, and a note saying the email is waiting in Gmail's Drafts folder, where the user can review and send it.
- If the client can't show a form, nothing is sent: `send_message`, `reply_to_message` and `forward_message` return the held draft, and `send_draft` refuses.
- A draft changed after the user confirmed it (for example by `update_draft`) isn't sent, since it's no longer what the user saw.

Confirmation needs a client that supports form elicitation, on either protocol version. On a 2025-11-25 connection the server asks mid-call. On a 2026-07-28 connection, which has no server-initiated requests, the call returns the form to the client, and the client asks the user and re-sends the same call with the answer; only that second round can send (#1235). Claude Code (2.1.317, checked 2026-11-02) connects on 2026-07-28 and shows the form this way. Under `claude -p` there's no one to ask, so Claude Code answers "cancel" and the email stays a draft.

On a 2026-07-28 connection, the answer has to come back within 10 minutes and to the same server process: the form's state is sealed with a key held only by that process. A later answer, or one after a restart, fails the call with `Invalid or expired requestState` (the SDK's own text, before the tool runs), and the email stays an unsent draft in Gmail's Drafts folder. A multi-worker HTTP deployment has the same limit when the retry reaches another worker.

**Claude Desktop holds sends.** On the Chat tab, Claude Desktop 4.23118.0 with the bundle installed (checked 2026-11-07) never showed this server's confirmation form: `send_message` returned `reason: no_elicitation` and left the email as a draft. Claude Desktop's own permission prompt may appear first, showing To, Subject and Body. Allowing it only saves the draft; nothing is sent. Which protocol version Claude Desktop connects on, and whether it declares form elicitation, hasn't been checked since #1235.

Send the draft from Gmail's Drafts folder. To send at once instead, set `GMAIL_SEND=direct`; in the [bundle](client-setup.md#install-as-a-bundle), that's its **Gmail sending** setting.

**A client hook that auto-accepts elicitations with a yes makes `confirm` behave like `direct`.** The server can't tell a hook's answer from the user's.

`GMAIL_SEND=direct` restores immediate delivery for all four tools, with no draft step and no confirmation. Their only guard is then `destructiveHint`, which clients treat as a hint and skip once a tool is auto-approved.

**Recipient flags.** Every send under `confirm` reports these in the confirmation and in the result's `recipient_flags`:

| Flag | When |
|---|---|
| `outside_organization` | Google Workspace accounts only: a recipient whose domain isn't the account's own domain or one of its send-as alias domains. A consumer alias domain (`gmail.com`, `googlemail.com`) doesn't count, so a personal Gmail alias doesn't hide the flag for Gmail recipients. Matching is exact, so `sub.example.com` counts as outside `example.com`. Never shown on consumer accounts |
| `outside_organization_unchecked` | The server couldn't look up the mailbox's own address, so the check above didn't run |
| `many_recipients` | More than `GMAIL_SEND_WARN_RECIPIENTS` unique addresses across To, Cc and Bcc |
| `hidden_recipients` | Any Bcc, with the count |
