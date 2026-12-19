# Design: Multi-Tab Google Docs

**Status:** Implemented. Issue #1203. The API behavior below was checked live against a real
document with four tabs (one nested) from a fresh interpreter on 2026-12-16, before the tools
were built on it.

## Problem

`documents.get` without `includeTabsContent` returns the first tab's content at the document's top
level (`body`, `lists`, `inlineObjects`, ...), and nothing in the response says the document has
other tabs. Every Docs read went through that call, so `get_doc_as_markdown`,
`get_doc_structure` and `find_in_doc` silently skipped every tab after the first, and no edit
could reach one.

## What the API does (checked live)

| Behavior | Result |
|---|---|
| `get(includeTabsContent=True)` | No top-level `body`; `tabs[]` in order, each with `tabProperties` (`tabId`, `title`, `index`, plus `parentTabId` and `nestingLevel` for a child) and `documentTab` (the content fields), children under `childTabs` |
| `get()` without it | The first tab's content at the top level, no `tabs` |
| A request with no `tabId` | Edits the first tab |
| A top-level tab added at `index: 0` | Becomes the first tab: the one a plain `get` returns and an unstamped request edits. The first tab's ID isn't always `t.0` |
| A field mask with `includeTabsContent` | Content fields must sit under `tabs(documentTab(...))`, one level per `childTabs` |
| An unknown `tabId` in a `Location` | 400: `Cannot apply request to an invalid tab ID` |
| `deleteTab` / `updateDocumentTabProperties` / `addDocumentTab` with an unknown tab or parent | 400 naming the ID |
| `deleteTab` of a tab with children | Deletes the children too |

## Reads: one tab, never a silent omission

The ticket left the no-`tab_id` behavior to the design: return every tab labeled, or return the
default tab with the tab list and a note naming the unread tabs. The choice differs per tool,
by what its result is used for:

- **`get_doc_as_markdown` and `get_doc_structure` read one tab** and, on a document with more
  than one, add `tabs`, the read tab's ID, and a `note` naming the tabs not read. Each tab has its
  own index space, its own lists and named styles, so a structure map of several tabs would put
  overlapping indices side by side, and Markdown of several tabs would need a label that is part
  of the content (a heading) and would not round-trip through `write_doc_content`. One tab per
  call keeps each result usable as it was, and the note makes the omission explicit.
- **`find_in_doc` searches every tab.** A match is self-contained: it carries `tab_id` and
  `tab_title`, so the offsets stay usable with `style_doc_range(tab_id=...)`. Searching every tab
  costs nothing extra, since the one read already returns them all.

A one-tab document read without `tab_id` returns exactly the result it did before tabs, with no
`tabs` key, so the existing single-tab results don't change.

`get_doc_as_markdown`'s doc cache stores the whole tabbed resource, under a new key
(`<doc_id>:document-tabs`, since #1280 `<doc_id>:document-checkboxes`), so an entry a pre-tabs server stored (the first tab alone) is never
served as the whole document.

## Writes: a tab-scoped Docs service

Every Docs edit goes through helpers that call `documents().get` and `documents().batchUpdate`
many times (the table fill alone re-reads the document per phase). Threading a tab through each
helper would touch most of the package and leave each new helper one forgotten argument away from
editing the default tab. Instead, a tool with a `tab_id` swaps its context's `docs_service` for
`tabs.TabScopedDocs`:

- its `get` adds `includeTabsContent=True`, rewrites any field mask to reach into the tabs, and
  projects the named tab's `documentTab` onto the top level, the shape every helper already reads;
- its `batchUpdate` stamps `tabId` onto every request: on each `Location`/`Range`/
  `EndOfSegmentLocation` for position requests, at the top level for the requests that take one
  (`updateDocumentStyle`, `updateNamedStyle`, ...), and as `tabsCriteria` for `replaceAllText` and
  the named-range requests.

Stamping fails closed. Every request kind is in one class, a test checks the classes against the
Docs discovery document, and a kind that isn't classified, or a position request with no position
in it, raises instead of going out unstamped. `thread_http` unwraps the view to its base service,
so a per-call view doesn't create a transport per call.

`tab_id=None` never builds the view: a call without a tab sends byte-for-byte the requests it sent
before. A blank `tab_id` is refused when the arguments are validated (every tab ID parameter is
typed `TabId`/`OptionalTabId`, pattern `\S`), because Docs reads `tabId: ""` as no tab and edits
the first one: QA reproduced `delete_doc_range(tab_id="")` deleting from the first tab (PR #1916
round 1).

One fix fell out of this: a `#slug` link resolved to a heading link always named `tab=t.0`. It now
names the edited tab, or the default tab's own ID, which is `t.0` only until that tab is deleted
or another is moved in front of it.

## Tab tools

`add_doc_tab` (optionally a child, optionally at an index), `rename_doc_tab` and `delete_doc_tab`.
`delete_doc_tab` reads the tab tree first (field-masked to tab properties) so it can refuse an
unknown tab with the document's tab list, and report every tab it deletes, children included,
and the tabs left.

## Out of scope

`create_doc`/`create_doc_from_file` make a one-tab document. `replace_doc_text` keeps its own
`tab_ids` list, since one replacement can span tabs. Tab icons (`iconEmoji`) and moving an
existing tab aren't exposed.
