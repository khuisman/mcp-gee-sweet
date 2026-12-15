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


_REGEX_MODULES = frozenset({"re", "regex"})


def _compiled_regex_names(tree: ast.Module) -> set[str]:
    """Module-level names assigned from `re.compile(...)` (or `regex.compile`)."""
    names = set()
    for node in tree.body:
        if (
            isinstance(node, ast.Assign | ast.AnnAssign)
            and isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Attribute)
            and node.value.func.attr == "compile"
            and isinstance(node.value.func.value, ast.Name)
            and node.value.func.value.id in _REGEX_MODULES
        ):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names.update(t.id for t in targets if isinstance(t, ast.Name))
    return names


def _regex_uses(source: str, root: str) -> list[str]:
    """Each regex use in `root` and every same-module function it calls, transitively:
    a `re`/`regex` attribute, or a module-level compiled pattern."""
    tree = ast.parse(source)
    functions = {
        node.name: node
        for node in tree.body
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
    }
    assert root in functions, f"{root} not found: the guard is stale"
    compiled = _compiled_regex_names(tree)
    seen, queue, uses = set(), [root], []
    while queue:
        name = queue.pop()
        if name in seen:
            continue
        seen.add(name)
        for node in ast.walk(functions[name]):
            if isinstance(node, ast.Name) and node.id in compiled:
                uses.append(f"{name}: {node.id} at line {node.lineno}")
            elif (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id in _REGEX_MODULES
            ):
                uses.append(f"{name}: {node.value.id}.{node.attr} at line {node.lineno}")
            elif (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in functions
            ):
                queue.append(node.func.id)
    return uses


class TestGmailHtmlScanUsesNoRegex:
    """tools/gmail.py: `_html_body_content` is a `str.find` scan, never a regex: the HTML
    is untrusted, and a regex there was quadratic while holding the GIL. The check covers
    the same-module helpers it calls (`_find_tag`) and module-level compiled patterns."""

    def test_html_body_content_uses_no_regex(self):
        source = (SRC / "tools/gmail.py").read_text(encoding="utf-8")
        assert _regex_uses(source, "_html_body_content") == []

    def test_guard_sees_its_own_helpers(self):
        source = (SRC / "tools/gmail.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        body = next(
            n
            for n in tree.body
            if isinstance(n, ast.FunctionDef) and n.name == "_html_body_content"
        )
        called = {
            n.func.id
            for n in ast.walk(body)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
        }
        assert "_find_tag" in called, (
            "_html_body_content no longer calls _find_tag: update the guard's docstring"
        )

    def test_guard_catches_the_precompiled_shape_it_replaced(self):
        # PR #1873's first version: a module-level compiled pattern used inside the function.
        source = (
            "import re\n"
            "_HTML_BODY_RE = re.compile(r'<body>(.*?)</body>', re.IGNORECASE | re.DOTALL)\n"
            "def _html_body_content(html):\n"
            "    match = _HTML_BODY_RE.search(html)\n"
            "    return match.group(1) if match else html\n"
        )
        assert _regex_uses(source, "_html_body_content") != []

    def test_guard_catches_a_regex_in_a_helper(self):
        source = (
            "import re\n"
            "def _find_tag(html, tag):\n"
            "    return re.search(tag, html)\n"
            "def _html_body_content(html):\n"
            "    return _find_tag(html, 'body')\n"
        )
        assert _regex_uses(source, "_html_body_content") != []
