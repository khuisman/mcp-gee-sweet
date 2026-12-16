# mcp-gee-sweet

An MCP server that gives AI clients deep, direct access to Google Workspace — Sheets, Drive, Docs, Calendar, and Gmail.

## What it does

- **Read and write Google Sheets** — cell values, formulas, sheet structure, batch updates
- **Manage Google Drive** — list, search, upload, download, move, copy, and sync files and folders (local-folder upload, download and sync are in the `local-files` [tool group](configuration.md#tool-groups) and need [local file access](configuration.md#local-file-access), which is off by default over HTTP)
- **Work with Google Docs** — create documents, read content, write formatted content from HTML or Markdown (a Doc from a local Markdown file is in the `local-files` [tool group](configuration.md#tool-groups) and needs [local file access](configuration.md#local-file-access))
- **Access Google Calendar** — list calendars and events, create and update events, find free slots
- **Use Gmail** — search and read messages and threads, send, reply and forward, manage drafts and labels (OAuth only)

## Why it exists

This project started as a fork of [xing5/mcp-google-sheets](https://github.com/xing5/mcp-google-sheets) and has since diverged substantially — full Sheets read/write/formulas/structure/formatting/charts plus a raw `batch_update` passthrough for anything a named tool doesn't cover, an AST-based Docs pipeline (HTML and Markdown input, theming, structural table editing), Drive file/sharing/sync operations, Calendar, and Gmail. See [Project Fork](decisions/decision-fork.md) for the original fork history.

This project deliberately consolidates related operations into fewer, more parameterized tools, with `batch_update` as the escape hatch for whatever doesn't fit a named tool — see [Design Principles](design.md#tool-count-as-a-cost) for the reasoning ("Tool count as a cost").

Known gaps (conditional formatting and protected ranges as named tools, reading every tab of a multi-tab Doc and writing to a chosen tab, and more) are tracked as candidates in the [roadmap](roadmap.md), not silently ignored.

## Key design decisions

**Tool count is a cost.** Every registered tool is a name the AI must reason about on every call. This server applies a strict inclusion test — see [Design Principles](design.md) — and defers borderline cases to the `batch_update` passthrough rather than adding named tools speculatively.

**Composite tools only when it matters.** Multi-step workflows are left to the AI client unless they involve binary data, pagination loops, or encoding decisions that Claude handles inconsistently in practice. See [Design Principles](design.md#when-to-build-a-composite) for the policy.

**Caching by default.** Sheet structure, sheet data, Drive folder listings, doc content, and calendar metadata are all cached in a local SQLite database with TTL + dirty invalidation. See [Configuration](configuration.md#caching) for details.

## Quickstart

New to MCP servers or Google Cloud? [Getting started with Claude Desktop](getting-started.md) walks you from nothing to your first questions about your own Sheets, Docs and Drive files, including the Google Cloud setup. The [README's Quick start](https://github.com/khuisman/mcp-gee-sweet#quick-start) has the same steps in short form.

```bash
# Run the published package (a stdio server, started by your MCP client)
uvx mcp-gee-sweet

# Run from a cloned repo
uv run mcp-gee-sweet

# Docker
docker run --rm -p 127.0.0.1:8000:8000 \
  -e MCP_SERVER_TOKEN=<token> \
  -e CREDENTIALS_CONFIG=<base64-service-account> \
  -e DRIVE_FOLDER_ID=<folder-id> \
  mcp-gee-sweet
```

## Reference

- [Tools](tools.md) — the full tool reference, grouped by domain
- [Authentication](auth.md) — four auth methods and when to use each
- [Configuration](configuration.md) — env vars, tool filtering, caching
- [Client Setup](client-setup.md) — Claude Desktop and Claude Code config examples
- [Known Limitations](known-limitations.md) — API constraints and workarounds
- [`sync_folder` reference](sync-folder.md) — the full matching, conflict and `resolve` rules behind `sync_folder`
- [Style Guide](style-guide.md) — module size, test structure, linting conventions
