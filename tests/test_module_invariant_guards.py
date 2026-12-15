"""Guard tests for rules in module docstrings outside the Docs and Drive packages (#1893).

Each test checks, from the source, a rule that a module docstring states. A test fails
whether or not the person changing the code read that docstring.
"""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "mcp_gee_sweet"


def _parse(relative: str) -> ast.Module:
    return ast.parse((SRC / relative).read_text(encoding="utf-8"), filename=relative)


def _function(tree: ast.Module, name: str) -> ast.FunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f"{name} not found: the guard is stale")


class TestCacheChmodNeverSkipsSymlinks:
    """cache.py: no `chmod(follow_symlinks=False)`, which raises `NotImplementedError` on
    glibc < 2.32. Check with `lstat`, then a plain `chmod`."""

    def test_no_chmod_passes_follow_symlinks(self):
        tree = _parse("cache.py")
        chmods = [
            (node, node.func.attr)
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in {"chmod", "lchmod"}
        ]
        assert chmods, "found no chmod call: the guard isn't reading them"
        offenders = [
            node.lineno
            for node, name in chmods
            if name == "lchmod" or any(kw.arg == "follow_symlinks" for kw in node.keywords)
        ]
        assert offenders == []


class TestGmailHtmlScanUsesNoRegex:
    """tools/gmail.py: `_html_body_content` is a `str.find` scan, never a regex: the HTML
    is untrusted, and a regex there was quadratic while holding the GIL."""

    def test_html_body_content_calls_no_re_function(self):
        func = _function(_parse("tools/gmail.py"), "_html_body_content")
        uses = [
            node.lineno
            for node in ast.walk(func)
            if isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id in {"re", "regex"}
        ]
        assert uses == []
