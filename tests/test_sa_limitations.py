"""The service-identity limitations server://auth-status lists (#517, #1010).

A tool names its category at its own decorator (`tool(sa_limitation=...)`), so the
lists can't drift from a list kept elsewhere. What a decorator can't catch is a tool
that starts creating Drive files without being tagged: #447 (transfer_ownership)
and #1010 (export_revision, create_doc_from_file, import_csv_to_sheet,
insert_local_images) were both that. So every Drive, Docs or Sheets `create`/`copy`
call in `src/` is held here to a decision: which tools it limits, or why none.
A new call site fails `test_every_create_site_is_accounted_for` until it's added.

What this can't see: an existing site reached from a new tool. Name a tool here
when it starts calling one of these functions, directly or through a helper.
"""

import ast
from pathlib import Path

import pytest

from mcp_gee_sweet import server

_SRC = Path(__file__).resolve().parent.parent / "src" / "mcp_gee_sweet"
_RESOURCES = {"files", "documents", "spreadsheets"}
_CREATES = {"create", "copy"}

STORAGE = server.SA_NO_STORAGE

# Every function in src/ that sends a file-creating request, by the innermost
# function the call sits in: the tools it makes fail for a service identity outside a
# Shared Drive, or None with the reason none is listed.
CREATE_SITES: dict[tuple[str, str], frozenset[str] | str] = {
    ("tools/drive/files.py", "create_spreadsheet"): frozenset({"create_spreadsheet"}),
    ("tools/drive/files.py", "import_csv_to_sheet"): frozenset({"import_csv_to_sheet"}),
    ("tools/drive/files.py", "copy_file"): frozenset({"copy_file"}),
    ("tools/drive/files.py", "create_folder"): (
        "a folder holds no content, and Drive's quota error hasn't been seen for one"
    ),
    ("tools/drive/files.py", "create_shortcut"): (
        "a shortcut holds no content, and Drive's quota error hasn't been seen for one"
    ),
    ("tools/drive/transfer.py", "upload_file"): frozenset({"upload_file"}),
    ("tools/drive/transfer.py", "_upload_local_file"): frozenset(
        {"upload_local_file", "upload_local_folder", "insert_local_images"}
    ),
    ("tools/drive/transfer.py", "_sync_level"): frozenset({"sync_folder"}),
    ("tools/drive/transfer.py", "_run_one"): frozenset({"sync_folder"}),
    ("tools/docs/content.py", "_create_doc_file"): frozenset(
        {"create_doc", "create_doc_from_file", "upload_file"}
    ),
    ("tools/docs/content.py", "_copy_for_backup"): (
        "the backup before a replace: a quota error lets the replace go ahead "
        "without one (_no_backup_reason)"
    ),
    ("tools/docs/images.py", "upload_and_share_image"): frozenset({"insert_local_images"}),
    ("tools/docs/markdown_export.py", "export_doc_revision_markdown"): frozenset(
        {"export_revision"}
    ),
}

# Tools that upload an image to Drive for some inputs only (a local image in their
# content, or auto_downscale's resized copy): that image fails, the rest of the call
# runs. Not listed as limited, since the call works; the category's reason names them.
PARTIAL_IMAGE_TOOLS = frozenset(
    {"write_doc_content", "update_doc_from_file", "insert_inline_image"}
)


def _receiver_resource(call: ast.Call) -> str | None:
    """`files` for `x.files().create(...)`, chained or not; None for anything else."""
    node = call.func.value if isinstance(call.func, ast.Attribute) else None
    while node is not None:
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Attribute) and func.attr in _RESOURCES and not node.args:
                return func.attr
            node = func
        elif isinstance(node, ast.Attribute):
            node = node.value
        else:
            return None
    return None


def _create_sites() -> set[tuple[str, str]]:
    sites = set()

    def visit(node: ast.AST, path: str, function: str | None) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            function = node.name
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in _CREATES
            and _receiver_resource(node)
        ):
            assert function is not None, f"{path}: a create call outside any function"
            sites.add((path, function))
        for child in ast.iter_child_nodes(node):
            visit(child, path, function)

    for file in sorted(_SRC.rglob("*.py")):
        visit(ast.parse(file.read_text(encoding="utf-8")), file.relative_to(_SRC).as_posix(), None)
    return sites


def _limitation(category: str) -> dict:
    return next(lim for lim in server._SA_LIMITATIONS if lim["category"] == category)


class TestCreateSites:
    def test_the_scan_finds_the_known_sites(self):
        # Guards the scan itself: it must see a chained call (`files()\n.create(`).
        assert ("tools/drive/transfer.py", "upload_file") in _create_sites()

    def test_every_create_site_is_accounted_for(self):
        found = _create_sites()
        new = sorted(found - CREATE_SITES.keys())
        gone = sorted(CREATE_SITES.keys() - found)
        assert not new, (
            f"New file-creating calls in {new}. A service account outside a Shared "
            "Drive can't create files: tag each tool that reaches one with "
            '`sa_limitation="no_drive_storage_quota"` and add the site to CREATE_SITES '
            "(or give the reason it limits nothing)."
        )
        assert not gone, f"CREATE_SITES names functions that no longer create files: {gone}"

    def test_every_tool_a_site_limits_is_listed(self):
        listed = set(_limitation(STORAGE)["tools"])
        for site, decision in CREATE_SITES.items():
            if isinstance(decision, frozenset):
                assert decision <= listed, f"{site} limits {sorted(decision - listed)}"

    def test_the_storage_list_is_exactly_the_sites_tools(self):
        # Nothing listed that no site explains, so a stale tag fails too.
        expected = set().union(*(d for d in CREATE_SITES.values() if isinstance(d, frozenset)))
        assert set(_limitation(STORAGE)["tools"]) == expected


class TestPartialImageTools:
    def test_each_is_a_real_tool(self):
        assert server._known_tools.keys() >= PARTIAL_IMAGE_TOOLS

    @pytest.mark.parametrize("name", sorted(PARTIAL_IMAGE_TOOLS))
    def test_the_reason_names_it_and_the_list_doesnt(self, name):
        assert name in _limitation(STORAGE)["reason"]
        assert name not in _limitation(STORAGE)["tools"]

    def test_the_reason_covers_auto_downscale(self):
        assert "auto_downscale" in _limitation(STORAGE)["reason"]


class TestRegistry:
    def test_every_listed_tool_is_a_tool(self):
        for lim in server._SA_LIMITATIONS:
            assert set(lim["tools"]) <= server._known_tools.keys(), lim["category"]

    def test_categories_are_disjoint(self):
        tools = [t for lim in server._SA_LIMITATIONS for t in lim["tools"]]
        assert len(tools) == len(set(tools))

    def test_transfer_ownership_is_the_identity_category(self):
        assert _limitation(server.SA_NO_IDENTITY)["tools"] == ["transfer_ownership"]

    def test_every_alternatives_text_starts_from_the_shared_oauth_advice(self):
        # #517: the shared wording lives in one constant, so a reword can't miss one.
        for lim in server._SA_LIMITATIONS + server._SA_LIMITATIONS_ADC:
            assert lim["alternatives"].startswith(server._SWITCH_TO_OAUTH), lim["category"]

    def test_export_revision_is_scoped_to_docs(self):
        # #1010: a spreadsheet revision downloads as XLSX and needs no storage.
        reason = _limitation(STORAGE)["reason"]
        assert "export_revision" in reason
        assert "Google Doc" in reason

    def test_an_unknown_category_raises(self):
        with pytest.raises(ValueError, match="unknown sa_limitation 'no_such'"):
            server._sa_limitation_of("t", frozenset({"drive"}), "no_such")

    def test_a_gmail_tool_is_limited_by_its_service_group(self):
        assert server._sa_limitation_of("t", frozenset({"gmail"}), None) == server.SA_NO_MAILBOX

    def test_a_gmail_tool_cant_name_its_own_category(self):
        with pytest.raises(ValueError, match="drop sa_limitation"):
            server._sa_limitation_of("t", frozenset({"gmail"}), STORAGE)

    def test_an_untagged_tool_is_unlimited(self):
        assert server._sa_limitation_of("t", frozenset({"sheets"}), None) is None
