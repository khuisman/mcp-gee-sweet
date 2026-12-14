"""Guard tests for rules in the Docs package's module docstrings (#1893).

Each test checks, from the source or from the modules as imported, a rule that a module
docstring states. A test fails whether or not the person changing the code read that
docstring, which matters most for a rule that binds a module's callers.
"""

import ast
import sys
from pathlib import Path

import markdown_it

from mcp_gee_sweet.tools.docs import md_to_html

DOCS_DIR = Path(__file__).resolve().parents[1] / "src" / "mcp_gee_sweet" / "tools" / "docs"


def _parse(name: str) -> ast.Module:
    return ast.parse((DOCS_DIR / name).read_text(encoding="utf-8"), filename=name)


def _docs_modules() -> list[Path]:
    return sorted(DOCS_DIR.glob("*.py"))


class TestRegexSearchImportsOnlyTheStandardLibrary:
    """content.py: `regex_search.py` is run by path, isolated (`-I`), so it imports only
    the standard library."""

    def test_every_import_is_stdlib(self):
        tree = _parse("regex_search.py")
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                assert node.level == 0, "regex_search.py runs by path: no relative import"
                imported.add((node.module or "").split(".")[0])
        assert imported, "found no imports: the guard isn't reading the file"
        assert sorted(imported - sys.stdlib_module_names) == []


class TestMarkdownItPin:
    """md_to_html.py: `_balance_pairs`/`_process_delimiters` mirror markdown-it-py
    4.3.0's `processDelimiters` and must be re-diffed against upstream on every bump."""

    def test_markdown_it_is_the_version_the_pairing_mirrors(self):
        assert markdown_it.__version__ == "4.3.0", (
            "markdown-it-py moved: re-diff md_to_html._process_delimiters against the new "
            "version's processDelimiters, then update this pin"
        )


class TestParserNesting:
    """md_to_html.py: `maxNesting` is `_MAX_NESTING` on every parser instance, and
    `_MAX_QUOTE_DEPTH` matches it."""

    def test_every_parser_uses_max_nesting(self):
        parsers = [*md_to_html._MARKDOWN_PARSERS.values(), md_to_html._BLOCK_SCANNER]
        for parser in parsers:
            assert parser.options["maxNesting"] == md_to_html._MAX_NESTING

    def test_quote_depth_matches(self):
        assert md_to_html._MAX_QUOTE_DEPTH == md_to_html._MAX_NESTING


def _calls_self_method(func: ast.AST, method: str) -> bool:
    return any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == method
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "self"
        for node in ast.walk(func)
    )


class TestHtmlParserLeafFields:
    """html_parser.py: every leaf-node construction (`Heading`, `Paragraph`,
    `BulletItem`, `NamedBlock`) passes `**self._blockquote_fields()`, and every one but
    `BulletItem` passes `**self._list_item_fields()`.

    A construction passes them either directly or through a `**name` dict that its own
    function builds with them.
    """

    LEAVES = frozenset({"Heading", "Paragraph", "BulletItem", "NamedBlock"})

    def _constructions(self):
        tree = _parse("html_parser.py")
        for func in ast.walk(tree):
            if not isinstance(func, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            for node in ast.walk(func):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id in self.LEAVES
                ):
                    yield func, node, node.func.id

    @staticmethod
    def _passes(func, call, method: str) -> bool:
        for kw in call.keywords:
            if kw.arg is not None:
                continue
            value = kw.value
            if (
                isinstance(value, ast.Call)
                and isinstance(value.func, ast.Attribute)
                and value.func.attr == method
            ):
                return True
            if isinstance(value, ast.Name) and _calls_self_method(func, method):
                return True
        return False

    def test_every_leaf_passes_its_fields(self):
        found = list(self._constructions())
        assert len(found) >= 6, "too few constructions found: the guard isn't reading them"
        missing = []
        for func, call, name in found:
            if not self._passes(func, call, "_blockquote_fields"):
                missing.append(f"{name} at line {call.lineno}: _blockquote_fields")
            if name != "BulletItem" and not self._passes(func, call, "_list_item_fields"):
                missing.append(f"{name} at line {call.lineno}: _list_item_fields")
        assert missing == []


class TestTemporarySharesGoThroughImages:
    """images.py: `ImageShareLifecycle` is the one temporary-share lifecycle for an
    image-embedding doc edit. In the Docs package only images.py calls Drive's
    `permissions()`."""

    def test_only_images_touches_permissions(self):
        callers = []
        for path in _docs_modules():
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "permissions"
                ):
                    callers.append(path.name)
        assert "images.py" in callers, "found no permissions() call: the guard is stale"
        assert sorted(set(callers)) == ["images.py"]


def _builds_font_value(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant) and node.value is None:
        return True
    if isinstance(node, ast.IfExp):
        return _builds_font_value(node.body) and _builds_font_value(node.orelse)
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id.lstrip("_") == "weighted_font_family"
    )


class TestFontValuesGoThroughOneBuilder:
    """style.py: every font value a request writes goes through
    `emitter.weighted_font_family`."""

    KEY = "weightedFontFamily"

    def _writes(self):
        for path in _docs_modules():
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Assign):
                    for target in node.targets:
                        if (
                            isinstance(target, ast.Subscript)
                            and isinstance(target.slice, ast.Constant)
                            and target.slice.value == self.KEY
                        ):
                            yield path.name, node.lineno, node.value
                elif isinstance(node, ast.Dict):
                    for key, value in zip(node.keys, node.values, strict=True):
                        if isinstance(key, ast.Constant) and key.value == self.KEY:
                            yield path.name, node.lineno, value

    def test_every_write_uses_the_builder(self):
        writes = list(self._writes())
        assert writes, "found no font writes: the guard isn't reading them"
        offenders = [
            f"{name}:{line}" for name, line, value in writes if not _builds_font_value(value)
        ]
        assert offenders == []
