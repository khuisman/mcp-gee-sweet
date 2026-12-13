"""Tests for docs layout tools — create_header_or_footer, insert_doc_text segment_id."""

from unittest.mock import MagicMock

import pytest
from googleapiclient.errors import HttpError

from mcp_gee_sweet.tools import docs as docs_module


def _make_tool_registry():
    captured = {}

    def tool(annotations=None, local_only=False, **_):
        def decorator(func):
            captured[func.__name__] = func
            return func

        return decorator

    return tool, captured


def _make_ctx(**services):
    ctx = MagicMock()
    lc = ctx.request_context.lifespan_context
    for k, v in services.items():
        setattr(lc, k, v)
    return ctx


_docs_tool, _docs_tools = _make_tool_registry()
docs_module.register(_docs_tool)


# ---------------------------------------------------------------------------
# create_header_or_footer (#147, #1527)
# ---------------------------------------------------------------------------

_KINDS = ["header", "footer"]


def _request_name(kind):
    return "createHeader" if kind == "header" else "createFooter"


def _default_id_field(kind):
    return "defaultHeaderId" if kind == "header" else "defaultFooterId"


class TestCreateHeaderOrFooter:
    def _docs_svc(self, kind, segment_id=None):
        docs_svc = MagicMock()
        docs_svc.documents.return_value.batchUpdate.return_value.execute.return_value = {
            "replies": [{_request_name(kind): {f"{kind}Id": segment_id or f"{kind}-1"}}]
        }
        return docs_svc

    def _bodies(self, docs_svc):
        return [
            c.kwargs["body"] for c in docs_svc.documents.return_value.batchUpdate.call_args_list
        ]

    async def _create(self, docs_svc, kind, **kwargs):
        ctx = _make_ctx(docs_service=docs_svc, doc_cache=MagicMock())
        return await _docs_tools["create_header_or_footer"](
            doc_id="doc1", kind=kind, ctx=ctx, **kwargs
        )

    @pytest.mark.parametrize("kind", _KINDS)
    async def test_returns_the_id_keyed_by_kind(self, kind):
        result = await self._create(self._docs_svc(kind), kind)
        assert result == {"docId": "doc1", "kind": kind, f"{kind}Id": f"{kind}-1"}

    @pytest.mark.parametrize("kind", _KINDS)
    async def test_default_type_sent(self, kind):
        docs_svc = self._docs_svc(kind)
        await self._create(docs_svc, kind)
        (body,) = self._bodies(docs_svc)
        request = body["requests"][0][_request_name(kind)]
        assert request == {"type": "DEFAULT"}

    @pytest.mark.parametrize("kind", _KINDS)
    async def test_reply_id_is_used_without_a_document_read(self, kind):
        docs_svc = self._docs_svc(kind)
        await self._create(docs_svc, kind)
        docs_svc.documents.return_value.get.assert_not_called()

    @pytest.mark.parametrize("kind", _KINDS)
    async def test_content_inserted_when_provided(self, kind):
        docs_svc = self._docs_svc(kind, "seg1")
        await self._create(docs_svc, kind, content="Some text")
        # Two batchUpdate calls: one to create, one to insert text
        bodies = self._bodies(docs_svc)
        assert len(bodies) == 2
        insert_req = bodies[1]["requests"][0]["insertText"]
        assert insert_req["text"] == "Some text"
        assert insert_req["location"] == {"index": 0, "segmentId": "seg1"}

    @pytest.mark.parametrize("kind", _KINDS)
    async def test_no_content_single_api_call(self, kind):
        docs_svc = self._docs_svc(kind)
        await self._create(docs_svc, kind)
        assert docs_svc.documents.return_value.batchUpdate.call_count == 1

    @pytest.mark.parametrize("kind", _KINDS)
    async def test_api_error_returns_error(self, kind):
        docs_svc = MagicMock()
        docs_svc.documents.return_value.batchUpdate.return_value.execute.side_effect = Exception(
            "API error"
        )
        result = await self._create(docs_svc, kind)
        assert result == {"error": "API error"}

    @pytest.mark.parametrize("kind", _KINDS)
    async def test_empty_replies_falls_back_to_document_style(self, kind):
        docs_svc = MagicMock()
        docs_svc.documents.return_value.batchUpdate.return_value.execute.return_value = {
            "replies": []
        }
        docs_svc.documents.return_value.get.return_value.execute.return_value = {
            "documentStyle": {_default_id_field(kind): f"{kind}-fallback"}
        }
        result = await self._create(docs_svc, kind)
        assert result == {"docId": "doc1", "kind": kind, f"{kind}Id": f"{kind}-fallback"}

    @pytest.mark.parametrize("kind", _KINDS)
    async def test_already_exists_error_falls_back_to_document_style(self, kind):
        docs_svc = MagicMock()
        docs_svc.documents.return_value.batchUpdate.return_value.execute.side_effect = HttpError(
            resp=MagicMock(status=400), content=f"Default {kind} already exists.".encode()
        )
        docs_svc.documents.return_value.get.return_value.execute.return_value = {
            "documentStyle": {"defaultHeaderId": "hdr", "defaultFooterId": "ftr"}
        }
        result = await self._create(docs_svc, kind)
        assert result[f"{kind}Id"] == ("hdr" if kind == "header" else "ftr")

    async def test_content_insert_failure_is_a_warning(self):
        docs_svc = self._docs_svc("header")
        docs_svc.documents.return_value.batchUpdate.return_value.execute.side_effect = [
            {"replies": [{"createHeader": {"headerId": "header-1"}}]},
            RuntimeError("insert failed"),
        ]
        result = await self._create(docs_svc, "header", content="Text")
        assert result["headerId"] == "header-1"
        assert "insert failed" in result["warning"]

    @pytest.mark.parametrize("content", ["Text", None])
    async def test_a_failed_id_lookup_is_a_warning_not_a_silent_none(self, content):
        # PR #1548 QA round 1: the doc already has a header, so the create fails,
        # and the documentStyle lookup that would name it fails too.
        docs_svc = MagicMock()
        docs_svc.documents.return_value.batchUpdate.return_value.execute.side_effect = HttpError(
            resp=MagicMock(status=400), content=b"Default header already exists."
        )
        docs_svc.documents.return_value.get.return_value.execute.side_effect = RuntimeError(
            "lookup failed"
        )
        result = await self._create(docs_svc, "header", content=content)
        assert result["headerId"] is None
        assert "lookup failed" in result["warning"]
        assert ("not inserted" in result["warning"]) is (content is not None)
        assert docs_svc.documents.return_value.batchUpdate.call_count == 1

    async def test_no_default_id_in_document_style_is_a_warning(self):
        docs_svc = MagicMock()
        docs_svc.documents.return_value.batchUpdate.return_value.execute.return_value = {
            "replies": []
        }
        docs_svc.documents.return_value.get.return_value.execute.return_value = {
            "documentStyle": {}
        }
        result = await self._create(docs_svc, "footer", content="x")
        assert result["footerId"] is None
        assert "no default footer" in result["warning"]
        assert docs_svc.documents.return_value.batchUpdate.call_count == 1

    async def test_invalid_kind_returns_error_without_a_call(self):
        docs_svc = MagicMock()
        result = await self._create(docs_svc, "sidebar")
        assert "error" in result
        docs_svc.documents.return_value.batchUpdate.assert_not_called()


# ---------------------------------------------------------------------------
# insert_doc_text — segment_id support for headers/footers
# ---------------------------------------------------------------------------


class TestInsertDocTextSegmentId:
    def _ctx(self, docs_svc=None):
        return _make_ctx(docs_service=docs_svc or MagicMock(), doc_cache=MagicMock())

    async def test_segment_id_included_in_location(self):
        docs_svc = MagicMock()
        ctx = self._ctx(docs_svc=docs_svc)
        await _docs_tools["insert_doc_text"](
            doc_id="doc1",
            insertions=[{"index": 1, "text": "Header text", "segment_id": "hdr1"}],
            ctx=ctx,
        )
        body = docs_svc.documents.return_value.batchUpdate.call_args.kwargs["body"]
        loc = body["requests"][0]["insertText"]["location"]
        assert loc["index"] == 1
        assert loc["segmentId"] == "hdr1"

    async def test_no_segment_id_omits_field(self):
        docs_svc = MagicMock()
        ctx = self._ctx(docs_svc=docs_svc)
        await _docs_tools["insert_doc_text"](
            doc_id="doc1",
            insertions=[{"index": 5, "text": "Body text"}],
            ctx=ctx,
        )
        body = docs_svc.documents.return_value.batchUpdate.call_args.kwargs["body"]
        loc = body["requests"][0]["insertText"]["location"]
        assert "segmentId" not in loc

    async def test_mixed_body_and_segment_insertions(self):
        docs_svc = MagicMock()
        ctx = self._ctx(docs_svc=docs_svc)
        await _docs_tools["insert_doc_text"](
            doc_id="doc1",
            insertions=[
                {"index": 10, "text": "Body"},
                {"index": 1, "text": "Header", "segment_id": "hdr1"},
            ],
            ctx=ctx,
        )
        body = docs_svc.documents.return_value.batchUpdate.call_args.kwargs["body"]
        reqs = body["requests"]
        assert len(reqs) == 2
        # Sorted high-index-first: index=10 before index=1
        assert reqs[0]["insertText"]["location"]["index"] == 10
        assert "segmentId" not in reqs[0]["insertText"]["location"]
        assert reqs[1]["insertText"]["location"]["index"] == 1
        assert reqs[1]["insertText"]["location"]["segmentId"] == "hdr1"
