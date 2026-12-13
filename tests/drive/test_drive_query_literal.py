"""tests/drive/test_drive_query_literal.py

#1166: every value a Drive `files().list()` query compares goes through one
builder, `_drive_query_literal`. The MIME filter used to escape only the single
quote, so a caller's `text/plain\\` escaped the closing quote and Drive answered
with a 400; `_upload_local_file`'s name clause escaped by hand. The source scan at
the bottom fails on the next site that quotes an interpolated value itself.
"""

import ast
import re
from pathlib import Path
from unittest.mock import MagicMock

from mcp_gee_sweet.tools.drive import _drive_query_literal, _in_parents_clause
from mcp_gee_sweet.tools.drive import files as files_module
from mcp_gee_sweet.tools.drive import transfer as transfer_module

SRC = Path(__file__).resolve().parents[2] / "src" / "mcp_gee_sweet"


class TestDriveQueryLiteral:
    def test_plain_value_is_quoted(self):
        assert _drive_query_literal("text/plain") == "'text/plain'"

    def test_single_quote_is_backslash_escaped(self):
        # Drive's grammar, not SQL-style doubling (#494).
        assert _drive_query_literal("it's") == "'it\\'s'"

    def test_trailing_backslash_cannot_escape_the_closing_quote(self):
        assert _drive_query_literal("text/plain\\") == "'text/plain\\\\'"

    def test_backslash_is_escaped_before_the_quote(self):
        # Escaping the quote first would double the backslash it adds.
        assert _drive_query_literal("a\\'b") == "'a\\\\\\'b'"

    def test_in_parents_clause(self):
        assert _in_parents_clause("x'y") == "'x\\'y' in parents"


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
    lc.folder_id = None
    for k, v in services.items():
        setattr(lc, k, v)
    return ctx


def _drive_svc():
    svc = MagicMock()
    svc.files.return_value.list.return_value.execute.return_value = {"files": []}
    return svc


def _q(svc):
    return svc.files.return_value.list.call_args.kwargs["q"]


_transfer_tool, _transfer_tools = _make_tool_registry()
transfer_module.register(_transfer_tool)
_files_tool, _files_tools = _make_tool_registry()
files_module.register(_files_tool)

TRAILING_BACKSLASH_MIME = "text/plain\\"
ESCAPED_MIME = "mimeType='text/plain\\\\'"


class TestMimeFilterEscapesBackslash:
    """Each tool that takes a caller's MIME type sends it escaped in full."""

    async def test_download_folder(self, tmp_path):
        svc = _drive_svc()
        ctx = _make_ctx(drive_service=svc, drive_folder_cache=MagicMock())

        await _transfer_tools["download_folder"](
            folder_id="f1",
            local_path=str(tmp_path),
            mime_type_filter=TRAILING_BACKSLASH_MIME,
            ctx=ctx,
        )

        assert _q(svc) == f"'f1' in parents and trashed=false and {ESCAPED_MIME}"

    async def test_list_files(self):
        svc = _drive_svc()
        cache = MagicMock()
        cache.get.return_value = None
        ctx = _make_ctx(drive_service=svc, drive_folder_cache=cache)

        await _files_tools["list_files"](folder_id="f1", mime_type=TRAILING_BACKSLASH_MIME, ctx=ctx)

        assert _q(svc) == f"'f1' in parents and trashed=false and {ESCAPED_MIME}"

    async def test_search_files(self):
        svc = _drive_svc()
        ctx = _make_ctx(drive_service=svc)

        await _files_tools["search_files"](mime_type=TRAILING_BACKSLASH_MIME, ctx=ctx)

        assert ESCAPED_MIME in _q(svc)


class TestUploadNameClause:
    async def test_name_with_trailing_backslash(self, tmp_path):
        # The clause used to escape by hand and now goes through the builder like
        # every other value. Given as name=, since a trailing backslash in a local
        # path is a separator on Windows.
        local_file = tmp_path / "a.txt"
        local_file.write_text("x")
        svc = _drive_svc()

        await transfer_module._upload_local_file(svc, str(local_file), "f1", name="a\\")

        assert _q(svc) == "(name='a\\\\') and 'f1' in parents and trashed=false"


# Text that marks an f-string as a Drive query rather than a message.
_QUERY_TEXT = re.compile(
    r"in parents|mimeType\s*[=!<>]|\bcontains\b|modifiedTime\s*[<>=]|\bname\s*=|"
    r"fullText|trashed\s*=|sharedWithMe|starred\s*="
)


def _hand_quoted_interpolations(tree: ast.AST) -> list[int]:
    """Lines of each Drive-query f-string or `.format()` template that puts a quote
    right beside an interpolated value, i.e. quotes it by hand instead of through
    `_drive_query_literal`."""
    lines = []
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            parts = node.values
            text = "".join(p.value for p in parts if isinstance(p, ast.Constant))
            if not _QUERY_TEXT.search(text):
                continue
            for i, part in enumerate(parts):
                if not isinstance(part, ast.FormattedValue):
                    continue
                before = parts[i - 1] if i > 0 else None
                after = parts[i + 1] if i + 1 < len(parts) else None
                if (
                    isinstance(before, ast.Constant) and str(before.value).endswith(("'", '"'))
                ) or (isinstance(after, ast.Constant) and str(after.value).startswith(("'", '"'))):
                    lines.append(node.lineno)
                    break
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "format"
            and isinstance(node.func.value, ast.Constant)
            and isinstance(node.func.value.value, str)
        ):
            template = node.func.value.value
            if _QUERY_TEXT.search(template) and re.search(
                r"['\"]\{[^}]*\}|\{[^}]*\}['\"]", template
            ):
                lines.append(node.lineno)
    return lines


class TestNoHandQuotedQueryValues:
    def test_scan_catches_a_hand_quoted_value(self):
        tree = ast.parse(
            "q = f\"'{folder}' in parents\"\n"
            "m = f\"mimeType='{mime}'\"\n"
            "n = \"name='{}'\".format(x)\n"
            "ok = f\"Invalid role '{role}'\"\n"
        )
        assert _hand_quoted_interpolations(tree) == [1, 2, 3]

    def test_no_source_file_quotes_a_query_value_itself(self):
        offenders = [
            f"{path.relative_to(SRC)}:{line}"
            for path in sorted(SRC.rglob("*.py"))
            for line in _hand_quoted_interpolations(ast.parse(path.read_text(encoding="utf-8")))
        ]
        assert offenders == [], (
            "Quote a Drive query value with _drive_query_literal (tools/drive/__init__.py), "
            f"not by hand: {offenders}"
        )
