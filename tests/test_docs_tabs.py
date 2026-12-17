"""Tests for Docs tab support (#1203): reading one tab without dropping the others
silently, scoping every edit to a tab, and the add/rename/delete tab tools."""

import copy
import inspect
import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import googleapiclient
import pytest

from mcp_gee_sweet.http_transport import thread_http
from mcp_gee_sweet.tools import docs as docs_module
from mcp_gee_sweet.tools.docs import tabs
from mcp_gee_sweet.tools.docs.tabs import (
    TabNotFoundError,
    TabScopedDocs,
    select_tab,
    stamp_requests,
    tab_report,
    tab_scoped_context,
    tabbed_fields,
)


def _make_tool_registry():
    captured = {}
    annotations_by_name = {}

    def tool(annotations=None, local_only=False, **_):
        def decorator(func):
            captured[func.__name__] = func
            annotations_by_name[func.__name__] = annotations
            return func

        return decorator

    return tool, captured, annotations_by_name


_docs_tool, _docs_tools, _docs_annotations = _make_tool_registry()
docs_module.register(_docs_tool)


def _body(text: str) -> dict:
    end = 1 + len(text) + 1
    return {
        "content": [
            {"endIndex": 1, "sectionBreak": {}},
            {
                "startIndex": 1,
                "endIndex": end,
                "paragraph": {
                    "elements": [
                        {
                            "startIndex": 1,
                            "endIndex": end,
                            "textRun": {"content": text + "\n", "textStyle": {}},
                        }
                    ],
                    "paragraphStyle": {"namedStyleType": "NORMAL_TEXT"},
                },
            },
        ]
    }


def _tab(tab_id, title, text, *, parent=None, level=0, children=()):
    props: dict[str, Any] = {"tabId": tab_id, "title": title, "index": 0}
    if parent:
        props["parentTabId"] = parent
        props["nestingLevel"] = level
    return {
        "tabProperties": props,
        "documentTab": {"body": _body(text), "lists": {}, "namedStyles": {"styles": []}},
        "childTabs": list(children),
    }


def _tabbed(*tab_list) -> dict:
    return {"documentId": "doc1", "title": "Tabbed", "revisionId": "r1", "tabs": list(tab_list)}


THREE_TABS = _tabbed(
    _tab("t.0", "One", "alpha needle"),
    _tab(
        "t.b",
        "Two",
        "beta needle",
        children=[_tab("t.c", "Child", "gamma needle", parent="t.b", level=1)],
    ),
)
ONE_TAB = _tabbed(_tab("t.0", "Only", "alpha needle"))


class _FakeDocs:
    """A Docs service whose get() serves `document` as the API does: every tab with
    includeTabsContent=True, else the first tab's content at the top level."""

    def __init__(self, document: dict):
        self.document = document
        self.get_calls: list[dict] = []
        self.batch_bodies: list[dict] = []
        self.service = MagicMock()
        self.service.documents.return_value.get.side_effect = self.get
        self.service.documents.return_value.batchUpdate.side_effect = self.batch_update

    def get(self, **kwargs):
        self.get_calls.append(kwargs)
        doc = copy.deepcopy(self.document)
        if not kwargs.get("includeTabsContent"):
            doc = select_tab(doc, None)[0]
        return MagicMock(execute=MagicMock(return_value=doc), method="GET")

    def batch_update(self, *, documentId, body):
        self.batch_bodies.append(body)
        replies = [{} for _ in body.get("requests", [])]
        return MagicMock(execute=MagicMock(return_value={"replies": replies}), method="POST")


def _ctx(docs_service, **extra):
    ctx = MagicMock()
    lc = ctx.request_context.lifespan_context
    lc.docs_service = docs_service
    lc.doc_cache = extra.pop("doc_cache", MagicMock())
    for key, value in extra.items():
        setattr(lc, key, value)
    return ctx


# ---------------------------------------------------------------------------
# select_tab / tab_report / tabbed_fields
# ---------------------------------------------------------------------------


class TestSelectTab:
    def test_default_is_the_first_tab_projected_to_the_top_level(self):
        doc, summaries, read = select_tab(THREE_TABS, None)
        assert read == "t.0"
        assert doc["body"] == _body("alpha needle")
        assert doc["documentId"] == "doc1" and "tabs" not in doc
        assert [s["tabId"] for s in summaries] == ["t.0", "t.b", "t.c"]
        assert summaries[2] == {
            "tabId": "t.c",
            "title": "Child",
            "parentTabId": "t.b",
            "nestingLevel": 1,
        }

    def test_a_child_tab_by_id(self):
        doc, _, read = select_tab(THREE_TABS, "t.c")
        assert read == "t.c"
        assert doc["body"] == _body("gamma needle")

    def test_unknown_tab_names_the_documents_tabs(self):
        with pytest.raises(TabNotFoundError) as e:
            select_tab(THREE_TABS, "t.nope")
        assert "'t.nope'" in str(e.value)
        assert '"Child" (t.c)' in str(e.value)
        assert isinstance(e.value, ValueError)

    def test_a_response_without_tabs_is_one_tab_as_it_is(self):
        plain = {"documentId": "d", "body": _body("x")}
        assert select_tab(plain, None) == (plain, [], None)
        with pytest.raises(TabNotFoundError):
            select_tab(plain, "t.0")


class TestTabReport:
    def test_one_tab_without_tab_id_adds_nothing(self):
        _, summaries, read = select_tab(ONE_TAB, None)
        assert tab_report(summaries, read, None) == {}

    def test_many_tabs_without_tab_id_names_the_unread_tabs(self):
        _, summaries, read = select_tab(THREE_TABS, None)
        report = tab_report(summaries, read, None)
        assert report["tabId"] == "t.0"
        assert report["tabs"] == summaries
        assert '"Two" (t.b)' in report["note"] and '"Child" (t.c)' in report["note"]
        assert "only the default tab" in report["note"]

    def test_a_named_tab_has_no_note(self):
        _, summaries, read = select_tab(ONE_TAB, "t.0")
        assert tab_report(summaries, read, "t.0", id_key="tab_id") == {
            "tab_id": "t.0",
            "tabs": summaries,
        }


class TestTabbedFields:
    def test_content_fields_move_into_each_tab(self):
        mask = tabbed_fields("revisionId,body/content(startIndex,endIndex),documentStyle")
        assert mask.startswith("revisionId,tabs(tabProperties(")
        assert "documentTab(body/content(startIndex,endIndex),documentStyle)" in mask
        assert "childTabs(" in mask
        # Every tab level asks for the same content.
        assert mask.count("documentTab(") == tabs._MAX_TAB_DEPTH

    def test_document_level_fields_only(self):
        mask = tabbed_fields("documentId,title")
        assert mask.startswith("documentId,title,tabs(")
        assert "documentTab" not in mask


# ---------------------------------------------------------------------------
# stamp_requests
# ---------------------------------------------------------------------------


class TestStampRequests:
    def test_every_position_gets_the_tab(self):
        requests = [
            {"insertText": {"location": {"index": 1}, "text": "x"}},
            {"insertText": {"endOfSegmentLocation": {}, "text": "y"}},
            {"deleteContentRange": {"range": {"startIndex": 1, "endIndex": 2}}},
            {
                "updateTableCellStyle": {
                    "tableRange": {
                        "tableCellLocation": {
                            "tableStartLocation": {"index": 5},
                            "rowIndex": 0,
                            "columnIndex": 0,
                        },
                        "rowSpan": 1,
                        "columnSpan": 1,
                    },
                    "tableCellStyle": {},
                    "fields": "*",
                }
            },
            {"createHeader": {"type": "DEFAULT", "sectionBreakLocation": {"index": 0}}},
        ]
        stamped = stamp_requests(requests, "t.b")
        assert stamped[0]["insertText"]["location"] == {"index": 1, "tabId": "t.b"}
        assert stamped[1]["insertText"]["endOfSegmentLocation"] == {"tabId": "t.b"}
        assert stamped[2]["deleteContentRange"]["range"]["tabId"] == "t.b"
        cell = stamped[3]["updateTableCellStyle"]["tableRange"]["tableCellLocation"]
        assert cell["tableStartLocation"] == {"index": 5, "tabId": "t.b"}
        assert stamped[4]["createHeader"]["sectionBreakLocation"]["tabId"] == "t.b"
        # The caller's requests are left as they were, for a retry to resend.
        assert "tabId" not in requests[0]["insertText"]["location"]

    def test_top_level_tab_id_and_tabs_criteria(self):
        stamped = stamp_requests(
            [
                {"updateDocumentStyle": {"documentStyle": {}, "fields": "marginTop"}},
                {"updateNamedStyle": {"namedStyle": {}, "fields": "*"}},
                {"replaceAllText": {"containsText": {"text": "a"}, "replaceText": "b"}},
                {"addDocumentTab": {"tabProperties": {"title": "New"}}},
            ],
            "t.b",
        )
        assert stamped[0]["updateDocumentStyle"]["tabId"] == "t.b"
        assert stamped[1]["updateNamedStyle"]["tabId"] == "t.b"
        assert stamped[2]["replaceAllText"]["tabsCriteria"] == {"tabIds": ["t.b"]}
        assert stamped[3] == {"addDocumentTab": {"tabProperties": {"title": "New"}}}

    def test_unknown_or_unscoped_kind_is_refused(self):
        with pytest.raises(ValueError, match="someNewRequest"):
            stamp_requests([{"someNewRequest": {"location": {"index": 1}}}], "t.b")
        with pytest.raises(ValueError, match="deleteComment"):
            stamp_requests([{"deleteComment": {"commentId": "c"}}], "t.b")

    def test_a_header_with_no_section_break_gets_the_tabs_first(self):
        stamped = stamp_requests(
            [{"createHeader": {"type": "DEFAULT"}}, {"createFooter": {"type": "DEFAULT"}}],
            "t.b",
        )
        assert stamped[0]["createHeader"]["sectionBreakLocation"] == {"index": 0, "tabId": "t.b"}
        assert stamped[1]["createFooter"]["sectionBreakLocation"] == {"index": 0, "tabId": "t.b"}

    def test_a_location_request_with_no_position_is_refused(self):
        with pytest.raises(ValueError, match="names no position"):
            stamp_requests([{"insertText": {"text": "x"}}], "t.b")


def _discovery() -> dict:
    path = Path(googleapiclient.__file__).parent / "discovery_cache" / "documents" / "docs.v1.json"
    return json.loads(path.read_text())


def _reaches(schemas: dict, name: str, wanted: set[str], seen: set[str]) -> bool:
    """Whether schema `name` holds, at any depth, a field of a type in `wanted`."""
    if name in seen:
        return False
    seen.add(name)
    for prop in schemas[name].get("properties", {}).values():
        ref = prop.get("$ref") or prop.get("items", {}).get("$ref")
        if ref in wanted or (ref and _reaches(schemas, ref, wanted, seen)):
            return True
    return False


class TestRequestClassificationMatchesDiscovery:
    """Every Docs request kind is classified, and each class's rule holds for its
    kinds' schemas, so a kind Google adds fails here before it can edit the wrong
    tab."""

    _SETS = (
        tabs._LOCATION_REQUESTS,
        tabs._TAB_ID_REQUESTS,
        tabs._TABS_CRITERIA_REQUESTS,
        tabs._TAB_FREE_REQUESTS,
        tabs._UNSCOPED_REQUESTS,
    )

    def test_every_kind_is_in_exactly_one_class(self):
        kinds = set(_discovery()["schemas"]["Request"]["properties"])
        for kind in kinds:
            assert sum(kind in s for s in self._SETS) == 1, kind

    def test_each_class_matches_its_schema(self):
        d = _discovery()
        schemas = d["schemas"]
        request_props = schemas["Request"]["properties"]
        positions = {"Location", "Range", "EndOfSegmentLocation"}
        for kind, prop in request_props.items():
            schema = prop["$ref"]
            own = schemas[schema].get("properties", {})
            if kind in tabs._LOCATION_REQUESTS:
                assert _reaches(schemas, schema, positions, set()), kind
            elif kind in tabs._TAB_ID_REQUESTS:
                assert "tabId" in own, kind
            elif kind in tabs._TABS_CRITERIA_REQUESTS:
                assert "tabsCriteria" in own, kind
            elif kind in tabs._UNSCOPED_REQUESTS:
                assert not _reaches(schemas, schema, positions, set()), kind
                assert "tabId" not in own and "tabsCriteria" not in own, kind

    def test_position_keys_cover_every_position_field(self):
        """Each field a request reaches a position through is one stamp_requests
        stamps."""
        schemas = _discovery()["schemas"]
        positions = {"Location", "Range", "EndOfSegmentLocation"}
        keys = set()
        for schema in schemas.values():
            for key, prop in schema.get("properties", {}).items():
                if (prop.get("$ref") or prop.get("items", {}).get("$ref")) in positions:
                    keys.add((key, schema["id"]))
        request_schemas = {p["$ref"] for p in schemas["Request"]["properties"].values()} | {
            "TableCellLocation",
            "TableRange",
        }
        for key, schema_id in keys:
            if schema_id in request_schemas:
                assert key in tabs._POSITION_KEYS, (schema_id, key)


# ---------------------------------------------------------------------------
# TabScopedDocs / tab_scoped_context
# ---------------------------------------------------------------------------


class TestTabScopedDocs:
    def test_get_reads_the_tab_with_a_rewritten_mask(self):
        fake = _FakeDocs(THREE_TABS)
        scoped = TabScopedDocs(fake.service, "t.c")
        doc = scoped.documents().get(documentId="doc1", fields="body").execute()
        assert doc["body"] == _body("gamma needle")
        call = fake.get_calls[-1]
        assert call["includeTabsContent"] is True
        assert call["fields"] == tabbed_fields("body")

    def test_get_of_an_unknown_tab_raises(self):
        scoped = TabScopedDocs(_FakeDocs(THREE_TABS).service, "t.nope")
        with pytest.raises(TabNotFoundError):
            scoped.documents().get(documentId="doc1").execute()

    def test_get_request_stays_a_read(self):
        from mcp_gee_sweet.http_transport import _is_read

        scoped = TabScopedDocs(_FakeDocs(THREE_TABS).service, "t.c")
        assert _is_read(scoped.documents().get(documentId="doc1").execute)

    def test_batch_update_stamps_the_tab(self):
        fake = _FakeDocs(THREE_TABS)
        scoped = TabScopedDocs(fake.service, "t.b")
        scoped.documents().batchUpdate(
            documentId="doc1",
            body={
                "requests": [{"insertText": {"location": {"index": 1}, "text": "x"}}],
                "writeControl": {"targetRevisionId": "r1"},
            },
        ).execute()
        body = fake.batch_bodies[-1]
        assert body["requests"][0]["insertText"]["location"]["tabId"] == "t.b"
        assert body["writeControl"] == {"targetRevisionId": "r1"}

    def test_shares_the_base_services_per_thread_transport(self):
        base = MagicMock()
        base._http.credentials = object()
        assert thread_http(TabScopedDocs(base, "t.b")) is thread_http(base)

    def test_no_tab_is_the_context_itself(self):
        lc = MagicMock()
        assert tab_scoped_context(lc, None) is lc

    def test_a_tab_scopes_only_docs_service(self):
        lc = MagicMock()
        scoped = tab_scoped_context(lc, "t.b")
        assert isinstance(scoped.docs_service, TabScopedDocs)
        assert scoped.docs_service.base_service is lc.docs_service
        assert scoped.drive_service is lc.drive_service
        assert scoped.doc_cache is lc.doc_cache
        assert not isinstance(lc.docs_service, TabScopedDocs)


# ---------------------------------------------------------------------------
# Read tools
# ---------------------------------------------------------------------------


class TestGetDocStructureTabs:
    async def test_one_tab_reads_as_before(self):
        fake = _FakeDocs(ONE_TAB)
        result = await _docs_tools["get_doc_structure"](doc_id="doc1", ctx=_ctx(fake.service))
        assert set(result) == {"docId", "title", "elements"}
        assert result["elements"][1]["text"] == "alpha needle\n"

    async def test_many_tabs_without_tab_id_lists_them_with_a_note(self):
        fake = _FakeDocs(THREE_TABS)
        result = await _docs_tools["get_doc_structure"](doc_id="doc1", ctx=_ctx(fake.service))
        assert result["elements"][1]["text"] == "alpha needle\n"
        assert result["tabId"] == "t.0"
        assert [(t["tabId"], t["parentTabId"]) for t in result["tabs"]] == [
            ("t.0", None),
            ("t.b", None),
            ("t.c", "t.b"),
        ]
        assert "Not read" in result["note"]
        assert fake.get_calls[-1]["includeTabsContent"] is True

    async def test_tab_id_maps_that_tab(self):
        fake = _FakeDocs(THREE_TABS)
        result = await _docs_tools["get_doc_structure"](
            doc_id="doc1", tab_id="t.c", ctx=_ctx(fake.service)
        )
        assert result["elements"][1]["text"] == "gamma needle\n"
        assert result["tabId"] == "t.c"
        assert "note" not in result

    async def test_unknown_tab_id_is_an_error(self):
        fake = _FakeDocs(THREE_TABS)
        result = await _docs_tools["get_doc_structure"](
            doc_id="doc1", tab_id="t.nope", ctx=_ctx(fake.service)
        )
        assert "t.nope" in result["error"] and "Its tabs" in result["error"]


class TestGetDocAsMarkdownTabs:
    def _ctx(self, fake):
        doc_cache = MagicMock()
        doc_cache.get_document.return_value = None
        return _ctx(fake.service, doc_cache=doc_cache)

    async def test_one_tab_reads_as_before(self):
        fake = _FakeDocs(ONE_TAB)
        result = await _docs_tools["get_doc_as_markdown"](doc_id="doc1", ctx=self._ctx(fake))
        assert result == {"doc_id": "doc1", "title": "Tabbed", "markdown": "alpha needle\n"}

    async def test_many_tabs_without_tab_id_names_the_unread_tabs(self):
        fake = _FakeDocs(THREE_TABS)
        result = await _docs_tools["get_doc_as_markdown"](doc_id="doc1", ctx=self._ctx(fake))
        assert result["markdown"] == "alpha needle\n"
        assert result["tab_id"] == "t.0"
        assert len(result["tabs"]) == 3
        assert '"Two" (t.b)' in result["note"]

    async def test_tab_id_exports_that_tab(self):
        fake = _FakeDocs(THREE_TABS)
        result = await _docs_tools["get_doc_as_markdown"](
            doc_id="doc1", tab_id="t.b", ctx=self._ctx(fake)
        )
        assert result["markdown"] == "beta needle\n"
        assert result["tab_id"] == "t.b"
        assert "note" not in result

    async def test_unknown_tab_id_is_an_error(self):
        fake = _FakeDocs(THREE_TABS)
        result = await _docs_tools["get_doc_as_markdown"](
            doc_id="doc1", tab_id="t.nope", ctx=self._ctx(fake)
        )
        assert "t.nope" in result["error"]

    async def test_the_whole_tabbed_document_is_cached(self):
        fake = _FakeDocs(THREE_TABS)
        ctx = self._ctx(fake)
        await _docs_tools["get_doc_as_markdown"](doc_id="doc1", ctx=ctx)
        stored = ctx.request_context.lifespan_context.doc_cache.store_document.call_args
        assert stored.args[1]["tabs"] == THREE_TABS["tabs"]

    def test_the_cache_key_isnt_the_pre_tabs_one(self):
        from mcp_gee_sweet.cache import _document_key

        assert _document_key("doc1") != "doc1:document"
        assert _document_key("doc1").startswith("doc1:")


class TestFindInDocTabs:
    async def test_one_tab_matches_are_as_before(self):
        fake = _FakeDocs(ONE_TAB)
        result = await _docs_tools["find_in_doc"](
            doc_id="doc1", query="needle", ctx=_ctx(fake.service)
        )
        assert result == [
            {
                "start_index": 7,
                "end_index": 13,
                "matched_text": "needle",
                "context": "alpha needle",
            }
        ]

    async def test_without_tab_id_every_tab_is_searched(self):
        fake = _FakeDocs(THREE_TABS)
        result = await _docs_tools["find_in_doc"](
            doc_id="doc1", query="needle", ctx=_ctx(fake.service)
        )
        assert [(m["tab_id"], m["tab_title"], m["start_index"]) for m in result] == [
            ("t.0", "One", 7),
            ("t.b", "Two", 6),
            ("t.c", "Child", 7),
        ]

    async def test_regex_search_spans_every_tab(self):
        fake = _FakeDocs(THREE_TABS)
        result = await _docs_tools["find_in_doc"](
            doc_id="doc1", query=r"\w+a needle", regex=True, ctx=_ctx(fake.service)
        )
        assert [m["tab_id"] for m in result] == ["t.0", "t.b", "t.c"]

    async def test_tab_id_searches_that_tab(self):
        fake = _FakeDocs(THREE_TABS)
        result = await _docs_tools["find_in_doc"](
            doc_id="doc1", query="needle", tab_id="t.c", ctx=_ctx(fake.service)
        )
        assert [(m["tab_id"], m["context"]) for m in result] == [("t.c", "gamma needle")]

    async def test_max_results_spans_tabs(self):
        fake = _FakeDocs(THREE_TABS)
        result = await _docs_tools["find_in_doc"](
            doc_id="doc1", query="needle", max_results=2, ctx=_ctx(fake.service)
        )
        assert [m["tab_id"] for m in result] == ["t.0", "t.b"]

    async def test_unknown_tab_id_is_an_error(self):
        fake = _FakeDocs(THREE_TABS)
        result = await _docs_tools["find_in_doc"](
            doc_id="doc1", query="x", tab_id="t.nope", ctx=_ctx(fake.service)
        )
        assert "t.nope" in result["error"]


# ---------------------------------------------------------------------------
# Write tools
# ---------------------------------------------------------------------------

# Docs tools that edit a document but take no tab_id, with the reason.
_NO_TAB_ID = {
    "create_doc": "creates a new document, which has one tab",
    "create_doc_from_file": "creates a new document, which has one tab",
    "replace_doc_text": "takes tab_ids, a list, since one replacement can span tabs",
    "add_doc_tab": "acts on the tab tree",
    "rename_doc_tab": "takes the tab to rename as tab_id, required",
    "delete_doc_tab": "takes the tab to delete as tab_id, required",
}


class TestEveryDocsToolTakesATab:
    def test_every_docs_tool_but_the_exceptions_takes_tab_id(self):
        missing = [
            name
            for name, func in _docs_tools.items()
            if name not in _NO_TAB_ID and "tab_id" not in inspect.signature(func).parameters
        ]
        assert missing == []

    def test_an_optional_tab_id_scopes_the_whole_call(self):
        """An optional tab_id is used only through tab_scoped_context, applied to the
        context the tool reads every service from."""
        for name, func in _docs_tools.items():
            param = inspect.signature(func).parameters.get("tab_id")
            if param is None or param.default is inspect.Parameter.empty:
                continue
            source = inspect.getsource(func)
            if name in {"get_doc_structure", "find_in_doc", "get_doc_as_markdown"}:
                assert "select_tab(" in source, name
                continue
            assert "tab_scoped_context(ctx.request_context.lifespan_context, tab_id)" in source, (
                name
            )
            assert source.count("lifespan_context") == 1, name


class TestWriteToolsScopeToTheTab:
    async def test_insert_doc_text(self):
        fake = _FakeDocs(THREE_TABS)
        result = await _docs_tools["insert_doc_text"](
            doc_id="doc1",
            insertions=[{"index": 1, "text": "hi "}],
            tab_id="t.c",
            ctx=_ctx(fake.service),
        )
        assert "error" not in result, result
        for call in fake.get_calls:
            assert call["includeTabsContent"] is True
        for body in fake.batch_bodies:
            for request in body["requests"]:
                assert json.dumps(request).count('"tabId": "t.c"') >= 1, request

    async def test_without_tab_id_requests_are_unchanged(self):
        fake = _FakeDocs(THREE_TABS)
        await _docs_tools["delete_doc_range"](
            doc_id="doc1",
            deletions=[{"start_index": 1, "end_index": 3}],
            ctx=_ctx(fake.service),
        )
        assert fake.batch_bodies == [
            {"requests": [{"deleteContentRange": {"range": {"startIndex": 1, "endIndex": 3}}}]}
        ]

    async def test_insert_doc_table_fills_the_tab(self):
        fake = _FakeDocs(THREE_TABS)
        result = await _docs_tools["insert_doc_table"](
            doc_id="doc1", index=1, rows=1, columns=1, tab_id="t.b", ctx=_ctx(fake.service)
        )
        assert "error" in result or fake.batch_bodies
        for body in fake.batch_bodies:
            for request in body["requests"]:
                assert '"tabId": "t.b"' in json.dumps(request), request

    async def test_write_doc_content_replaces_only_the_tab(self):
        fake = _FakeDocs(THREE_TABS)
        drive = MagicMock()
        drive.files.return_value.copy.return_value.execute.return_value = {"id": "backup1"}
        ctx = _ctx(fake.service, drive_service=drive, folder_id="folder1")
        result = await _docs_tools["write_doc_content"](
            doc_id="doc1",
            content="New text",
            content_format="markdown",
            tab_id="t.b",
            ctx=ctx,
        )
        assert "error" not in result, result
        assert fake.batch_bodies
        clears = [
            request["deleteContentRange"]["range"]
            for body in fake.batch_bodies
            for request in body["requests"]
            if "deleteContentRange" in request
        ]
        clear = clears[0]
        # The tab's own end: "beta needle\n" runs from 1 to 13.
        assert clear == {"startIndex": 1, "endIndex": 12, "tabId": "t.b"}
        for body in fake.batch_bodies:
            for request in body["requests"]:
                assert '"tabId": "t.b"' in json.dumps(request), request

    async def test_apply_theme_restyles_the_tab(self):
        fake = _FakeDocs(THREE_TABS)
        result = await _docs_tools["apply_theme"](
            doc_id="doc1",
            theme={"HEADING_1": {"bold": True}},
            tab_id="t.b",
            ctx=_ctx(fake.service),
        )
        assert "error" not in result, result
        for body in fake.batch_bodies:
            for request in body["requests"]:
                assert '"tabId": "t.b"' in json.dumps(request), request


class TestCreateHeaderOrFooterInATab:
    async def test_header_goes_in_the_tab(self):
        fake = _FakeDocs(THREE_TABS)
        fake.service.documents.return_value.batchUpdate.side_effect = None
        batch = fake.service.documents.return_value.batchUpdate
        batch.return_value.execute.return_value = {
            "replies": [{"createHeader": {"headerId": "kix.h"}}]
        }
        result = await _docs_tools["create_header_or_footer"](
            doc_id="doc1", kind="header", content="Top", tab_id="t.b", ctx=_ctx(fake.service)
        )
        assert result["headerId"] == "kix.h"
        create, insert = (c.kwargs["body"]["requests"][0] for c in batch.call_args_list)
        assert create["createHeader"]["sectionBreakLocation"] == {"index": 0, "tabId": "t.b"}
        assert insert["insertText"]["location"] == {
            "index": 0,
            "segmentId": "kix.h",
            "tabId": "t.b",
        }


class TestHeadingAnchorsNameTheTab:
    async def _resolve(self, docs_service):
        from mcp_gee_sweet.tools.docs.content import _resolve_heading_anchors

        return await _resolve_heading_anchors(docs_service, "doc1")

    @staticmethod
    def _doc_with_anchor(first_tab_id: str) -> dict:
        heading = {
            "startIndex": 1,
            "endIndex": 6,
            "paragraph": {
                "elements": [{"startIndex": 1, "endIndex": 6, "textRun": {"content": "Intro\n"}}],
                "paragraphStyle": {"namedStyleType": "HEADING_1", "headingId": "h.1"},
            },
        }
        link = {
            "startIndex": 6,
            "endIndex": 11,
            "paragraph": {
                "elements": [
                    {
                        "startIndex": 6,
                        "endIndex": 10,
                        "textRun": {
                            "content": "jump",
                            "textStyle": {"link": {"url": "#intro"}},
                        },
                    },
                    {"startIndex": 10, "endIndex": 11, "textRun": {"content": "\n"}},
                ],
                "paragraphStyle": {"namedStyleType": "NORMAL_TEXT"},
            },
        }
        tab = _tab(first_tab_id, "First", "")
        tab["documentTab"]["body"] = {
            "content": [{"endIndex": 1, "sectionBreak": {}}, heading, link]
        }
        return _tabbed(tab, _tab("t.other", "Other", "x"))

    async def test_default_tab_link_names_the_first_tabs_own_id(self):
        fake = _FakeDocs(self._doc_with_anchor("t.first"))
        await self._resolve(fake.service)
        url = fake.batch_bodies[-1]["requests"][0]["updateTextStyle"]["textStyle"]["link"]["url"]
        assert "edit?tab=t.first#heading=h.1" in url

    async def test_scoped_link_names_the_edited_tab(self):
        doc = self._doc_with_anchor("t.0")
        # Put the anchored body in the second tab and edit that one.
        doc["tabs"][1]["documentTab"] = copy.deepcopy(doc["tabs"][0]["documentTab"])
        fake = _FakeDocs(doc)
        await self._resolve(TabScopedDocs(fake.service, "t.other"))
        request = fake.batch_bodies[-1]["requests"][0]["updateTextStyle"]
        assert "edit?tab=t.other#heading=h.1" in request["textStyle"]["link"]["url"]
        assert request["range"]["tabId"] == "t.other"


# ---------------------------------------------------------------------------
# Tab tools
# ---------------------------------------------------------------------------


class TestAddDocTab:
    async def test_adds_a_child_tab(self):
        fake = _FakeDocs(THREE_TABS)
        fake.service.documents.return_value.batchUpdate.side_effect = None
        fake.service.documents.return_value.batchUpdate.return_value.execute.return_value = {
            "replies": [
                {
                    "addDocumentTab": {
                        "tabProperties": {
                            "tabId": "t.new",
                            "title": "Notes",
                            "parentTabId": "t.b",
                            "index": 1,
                            "nestingLevel": 1,
                        }
                    }
                }
            ]
        }
        ctx = _ctx(fake.service)
        result = await _docs_tools["add_doc_tab"](
            doc_id="doc1", title="Notes", parent_tab_id="t.b", ctx=ctx
        )
        assert result == {
            "docId": "doc1",
            "tabId": "t.new",
            "title": "Notes",
            "parentTabId": "t.b",
            "index": 1,
            "nestingLevel": 1,
        }
        body = fake.service.documents.return_value.batchUpdate.call_args.kwargs["body"]
        assert body == {
            "requests": [
                {"addDocumentTab": {"tabProperties": {"title": "Notes", "parentTabId": "t.b"}}}
            ]
        }
        ctx.request_context.lifespan_context.doc_cache.mark_dirty.assert_called_with("doc1")

    async def test_bare_add_sends_no_properties(self):
        fake = _FakeDocs(THREE_TABS)
        fake.service.documents.return_value.batchUpdate.side_effect = None
        fake.service.documents.return_value.batchUpdate.return_value.execute.return_value = {
            "replies": [{"addDocumentTab": {"tabProperties": {"tabId": "t.n", "title": "Tab 4"}}}]
        }
        result = await _docs_tools["add_doc_tab"](doc_id="doc1", ctx=_ctx(fake.service))
        assert result["tabId"] == "t.n" and result["parentTabId"] is None
        body = fake.service.documents.return_value.batchUpdate.call_args.kwargs["body"]
        assert body == {"requests": [{"addDocumentTab": {"tabProperties": {}}}]}

    async def test_api_error_is_returned(self):
        service = MagicMock()
        service.documents.return_value.batchUpdate.return_value.execute.side_effect = Exception(
            'A parent tab with ID "t.nope" does not exist.'
        )
        result = await _docs_tools["add_doc_tab"](
            doc_id="doc1", parent_tab_id="t.nope", ctx=_ctx(service)
        )
        assert "t.nope" in result["error"]


class TestRenameDocTab:
    async def test_renames(self):
        fake = _FakeDocs(THREE_TABS)
        result = await _docs_tools["rename_doc_tab"](
            doc_id="doc1", tab_id="t.c", title="Renamed", ctx=_ctx(fake.service)
        )
        assert result == {"docId": "doc1", "tabId": "t.c", "title": "Renamed"}
        assert fake.batch_bodies == [
            {
                "requests": [
                    {
                        "updateDocumentTabProperties": {
                            "tabProperties": {"tabId": "t.c", "title": "Renamed"},
                            "fields": "title",
                        }
                    }
                ]
            }
        ]


class TestDeleteDocTab:
    async def test_deletes_a_tab_and_reports_its_children(self):
        fake = _FakeDocs(THREE_TABS)
        result = await _docs_tools["delete_doc_tab"](
            doc_id="doc1", tab_id="t.b", ctx=_ctx(fake.service)
        )
        assert result["deletedTabIds"] == ["t.b", "t.c"]
        assert [t["tabId"] for t in result["tabs"]] == ["t.0"]
        assert fake.batch_bodies == [{"requests": [{"deleteTab": {"tabId": "t.b"}}]}]
        assert fake.get_calls[0]["fields"] == tabs.tab_fields_only()

    async def test_unknown_tab_is_refused_before_any_write(self):
        fake = _FakeDocs(THREE_TABS)
        result = await _docs_tools["delete_doc_tab"](
            doc_id="doc1", tab_id="t.nope", ctx=_ctx(fake.service)
        )
        assert "t.nope" in result["error"] and "Its tabs" in result["error"]
        assert fake.batch_bodies == []

    def test_is_marked_destructive(self):
        assert _docs_annotations["delete_doc_tab"].destructive_hint is True


# ---------------------------------------------------------------------------
# A blank tab ID (PR #1916 QA round 1)
# ---------------------------------------------------------------------------

_TAB_PARAMS = ("tab_id", "parent_tab_id")


def _registered_tab_fields():
    """Every tab-ID field of a registered Docs tool, through the server's own registry
    and mcp's argument model, as a client call is validated."""
    from mcp_gee_sweet import server

    for name, tool in sorted(server.mcp._tool_manager._tools.items()):
        if name not in _docs_tools:
            continue
        for field in tool.fn_metadata.arg_model.model_fields:
            if field in _TAB_PARAMS:
                yield name, field, tool


class TestBlankTabIdIsRefused:
    """Docs reads `tabId: ""` as no tab and edits the first one: a blank tab ID never
    reaches a request (confirmed live with delete_doc_range before the fix)."""

    def test_every_docs_tab_id_field_is_covered(self):
        names = {name for name, _field, _tool in _registered_tab_fields()}
        expected = {
            name
            for name, func in _docs_tools.items()
            if any(p in inspect.signature(func).parameters for p in _TAB_PARAMS)
        }
        assert names == expected and len(names) >= 25

    @pytest.mark.parametrize("value", ["", " ", "\t\n"])
    def test_blank_is_refused_at_validation(self, value):
        from pydantic import ValidationError

        for _name, field, tool in _registered_tab_fields():
            with pytest.raises(ValidationError):
                tool.fn_metadata.arg_model.model_validate({"doc_id": "d", field: value})

    def test_a_real_id_and_null_pass(self):
        for name, field, tool in _registered_tab_fields():
            model = tool.fn_metadata.arg_model
            field_info = model.model_fields[field]
            if field_info.is_required():
                continue
            for value, expected in (("t.0", "t.0"), (None, None), ("null", None)):
                adapter_value = model.__pydantic_validator__.validate_assignment(
                    model.model_construct(), field, value
                )
                assert getattr(adapter_value, field) == expected, (name, field, value)

    def test_blank_tab_id_in_delete_doc_range_sends_nothing(self):
        """Through mcp's argument validation, as a client's call goes."""
        from mcp_gee_sweet import server

        tool = server.mcp._tool_manager._tools["delete_doc_range"]
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            tool.fn_metadata.validate_arguments(
                {
                    "doc_id": "doc1",
                    "tab_id": "",
                    "deletions": [{"start_index": 1, "end_index": 7}],
                }
            )

    def test_tab_scoped_context_refuses_blank(self):
        with pytest.raises(ValueError, match="blank"):
            tab_scoped_context(MagicMock(), "  ")
