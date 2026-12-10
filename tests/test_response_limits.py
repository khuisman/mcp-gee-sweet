"""Tests for tools/response_limits.py — shared response-size safety net (issue #242)."""

import ast
import importlib
import json
import os
import re
from pathlib import Path

import pytest

from mcp_gee_sweet.tools import response_limits

from .fakes import needs_symlinks


class TestEnforceResponseSizeFloor:
    """#825: reject a known-over-cap response before fetching it."""

    def test_at_or_under_cap_succeeds(self, monkeypatch):
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 100)
        response_limits.enforce_response_size_floor(100, tool_name="some_tool")

    def test_over_cap_raises_with_lower_bound_wording(self, monkeypatch):
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 100)
        with pytest.raises(ValueError) as exc_info:
            response_limits.enforce_response_size_floor(
                101, tool_name="some_tool", hint="Big body. "
            )
        message = str(exc_info.value)
        assert message.startswith("some_tool: the response would be at least 101 characters")
        assert "100-character safety cap. Big body. Pass local_path" in message

    def test_local_path_omitted_when_unavailable(self, monkeypatch):
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 1)
        with pytest.raises(ValueError) as exc_info:
            response_limits.enforce_response_size_floor(
                2, tool_name="some_tool", local_path_available=False
            )
        assert "local_path" not in str(exc_info.value)


class TestEnforceResponseSizeCap:
    def test_under_cap_succeeds(self):
        response_limits.enforce_response_size_cap({"filler": "x" * 10}, tool_name="some_tool")

    def test_over_cap_raises(self, monkeypatch):
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 500)
        with pytest.raises(ValueError, match="safety cap"):
            response_limits.enforce_response_size_cap({"filler": "x" * 1000}, tool_name="some_tool")

    def test_works_on_list_results(self, monkeypatch):
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 500)
        with pytest.raises(ValueError, match="safety cap"):
            response_limits.enforce_response_size_cap(
                [{"filler": "x" * 1000}], tool_name="some_tool"
            )

    def test_error_names_the_tool_and_measured_size(self, monkeypatch):
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 10)
        with pytest.raises(ValueError, match="some_tool") as exc_info:
            response_limits.enforce_response_size_cap({"a": "bb"}, tool_name="some_tool")
        assert "10-character safety cap" in str(exc_info.value)

    def test_hint_is_included_in_message(self, monkeypatch):
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 5)
        with pytest.raises(ValueError, match="Lower max_results"):
            response_limits.enforce_response_size_cap(
                {"a": "bb"}, tool_name="some_tool", hint="Lower max_results and paginate. "
            )

    def test_local_path_mentioned_when_available(self, monkeypatch):
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 5)
        with pytest.raises(ValueError, match="local_path"):
            response_limits.enforce_response_size_cap({"a": "bb"}, tool_name="some_tool")

    def test_local_path_omitted_when_unavailable(self, monkeypatch):
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 5)
        with pytest.raises(ValueError) as exc_info:
            response_limits.enforce_response_size_cap(
                {"a": "bb"}, tool_name="some_tool", local_path_available=False
            )
        assert "local_path" not in str(exc_info.value)

    def test_local_path_unavailable_starts_a_new_sentence(self, monkeypatch):
        """#1430: with local_path unavailable the env-var clause is its own
        sentence, so it must not start lowercase after the period."""
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 5)
        with pytest.raises(ValueError) as exc_info:
            response_limits.enforce_response_size_cap(
                {"a": "bb"}, tool_name="some_tool", local_path_available=False
            )
        assert "safety cap. Set MAX_TOOL_RESPONSE_CHARS" in str(exc_info.value)

    def test_full_sentence_hint_with_local_path_starts_a_new_sentence(self, monkeypatch):
        """#1430: a hint is a complete sentence, so the text after it starts a
        fresh sentence — 'Pass local_path' is never spliced onto a trailing
        'or ' (the get_sheet_data case)."""
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 5)
        with pytest.raises(ValueError) as exc_info:
            response_limits.enforce_response_size_cap(
                {"a": "bb"},
                tool_name="some_tool",
                hint="Narrow the range. ",
            )
        assert "Narrow the range. Pass local_path to write the result" in str(exc_info.value)

    def test_full_sentence_hint_without_local_path_reads_as_one_message(self, monkeypatch):
        """#1430: the list_messages/list_file_activity/list_file_comments form —
        hint sentence, then the env-var sentence, capitalized."""
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 5)
        with pytest.raises(ValueError) as exc_info:
            response_limits.enforce_response_size_cap(
                {"a": "bb"},
                tool_name="some_tool",
                hint="Lower max_results and paginate via next_page_token. ",
                local_path_available=False,
            )
        assert "next_page_token. Set MAX_TOOL_RESPONSE_CHARS" in str(exc_info.value)

    def test_local_path_param_overrides_hint_name(self, monkeypatch):
        # sync_folder's own local_path param already means the sync destination
        # (#512) — it needs the hint to name a different param for the response
        # offramp instead of the generic default.
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 5)
        with pytest.raises(ValueError) as exc_info:
            response_limits.enforce_response_size_cap(
                {"a": "bb"}, tool_name="some_tool", local_path_param="result_local_path"
            )
        assert "result_local_path" in str(exc_info.value)

    def test_env_var_sets_cap_at_import_time(self, monkeypatch):
        monkeypatch.setenv("MAX_TOOL_RESPONSE_CHARS", "12345")
        reloaded = importlib.reload(response_limits)
        try:
            assert reloaded.MAX_TOOL_RESPONSE_CHARS == 12345
        finally:
            monkeypatch.delenv("MAX_TOOL_RESPONSE_CHARS", raising=False)
            importlib.reload(response_limits)


_ENFORCE_CALL_NAMES = ("enforce_response_size_cap", "enforce_response_size_floor")
# A call to this checks the cap with pagination_hint(page_param) (#329), so its
# page_param is a hint source. Its own body, which passes the parameter
# through, isn't resolved, since every value it can take is collected at a
# call; _check_page_finisher fails loudly unless that body's every cap call
# passes exactly that hint (PR #1588 QA round 1).
_PAGE_FINISHER = "finish_list_page"


def _is_page_param_hint(node: ast.expr) -> bool:
    """Whether `node` is exactly `pagination_hint(page_param)`, positional or
    by keyword."""
    if not (isinstance(node, ast.Call) and _call_name(node.func) == "pagination_hint"):
        return False
    args = list(node.args) + [kw.value for kw in node.keywords if kw.arg == "page_param"]
    return (
        len(args) == 1
        and len(node.args) + len(node.keywords) == 1
        and isinstance(args[0], ast.Name)
        and args[0].id == "page_param"
    )


def _check_page_finisher(fn: ast.FunctionDef | ast.AsyncFunctionDef, filename: str) -> None:
    """Fail loudly unless the page finisher checks the cap, and every cap call
    in it passes exactly `hint=pagination_hint(page_param)`: the hint the
    collector credits to each call of it. Anything else there, a sentence
    added after the hint included, would escape the sentence-form checks."""
    calls = [
        node
        for node in ast.walk(fn)
        if isinstance(node, ast.Call) and _call_name(node.func) in _ENFORCE_CALL_NAMES
    ]
    if not calls:
        raise AssertionError(f"{filename}:{fn.lineno}: {_PAGE_FINISHER} checks no cap")
    for call in calls:
        hints = [kw.value for kw in call.keywords if kw.arg == "hint"]
        if len(hints) != 1 or not _is_page_param_hint(hints[0]):
            raise AssertionError(
                f"{filename}:{call.lineno}: {_PAGE_FINISHER}'s cap call must pass exactly "
                "hint=pagination_hint(page_param), the hint collected at its calls"
            )


def _call_name(func: ast.expr) -> str | None:
    """The plain function name of a call target: `enforce_response_size_cap(...)`
    or `response_limits.enforce_response_size_cap(...)` both resolve to the name."""
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _resolve_hint_expr(
    node: ast.expr,
    scope: dict[str, list[ast.expr]],
    where: str,
    resolving: frozenset[str] = frozenset(),
) -> set[str]:
    """Every string `node` can evaluate to as a hint, or AssertionError.

    Concatenated strings and f-strings fold whole (#1552: the old collector
    collected their pieces as whole hints). A hint that can't be resolved
    statically — a computed variable, a dynamic f-string field — fails loudly
    naming the call site, instead of being skipped.
    """
    if isinstance(node, ast.Constant):
        if isinstance(node.value, str):
            return {node.value}
        raise AssertionError(f"{where}: hint is the non-string constant {node.value!r}")
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _resolve_hint_expr(node.left, scope, where, resolving)
        right = _resolve_hint_expr(node.right, scope, where, resolving)
        return {a + b for a in left for b in right}
    if isinstance(node, ast.JoinedStr):
        combos = {""}
        for value in node.values:
            combos = {
                c + p for c in combos for p in _resolve_hint_expr(value, scope, where, resolving)
            }
        return combos
    if isinstance(node, ast.FormattedValue):
        # #1560: honor the !r/!a conversion and the format spec instead of a
        # bare str() — hints interpolate plain values, and an unresolvable
        # field still fails loudly below.
        texts = _resolve_hint_expr(node.value, scope, where, resolving)
        specs = (
            _resolve_hint_expr(node.format_spec, scope, where, resolving)
            if node.format_spec is not None
            else {""}
        )
        converted: dict[int, type] = {-1: str, ord("s"): str, ord("r"): repr, ord("a"): ascii}
        if node.conversion not in converted:
            raise AssertionError(f"{where}: unknown f-string conversion {node.conversion!r}")
        return {format(converted[node.conversion](text), spec) for text in texts for spec in specs}
    if isinstance(node, ast.IfExp):
        return _resolve_hint_expr(node.body, scope, where, resolving) | _resolve_hint_expr(
            node.orelse, scope, where, resolving
        )
    if isinstance(node, ast.Name):
        assigned = scope.get(node.id, [])
        # #1568 review: an inner `hint` reads only the assignments on lines
        # above the read — never a later `hint = …` (an UnboundLocalError at
        # runtime) and never the assignment being expanded. Every recorded
        # value carries a line — the synthetic BinOp for `+=` its statement's
        # — so both are one lineno comparison. A read with nothing before it
        # fails below: as self-referential while that very assignment is
        # being expanded.
        earlier = [value for value in assigned if value.lineno < node.lineno]
        if not earlier:
            if node.id in resolving:
                raise AssertionError(f"{where}: hint {node.id!r} is self-referential")
            if not assigned:
                raise AssertionError(
                    f"{where}: hint reads {node.id!r}, which no assignment in this "
                    "function's scope defines"
                )
            raise AssertionError(
                f"{where}: hint reads {node.id!r} before any earlier assignment of it"
            )
        values: set[str] = set()
        for value in earlier:
            # `hint = hint + "…"` reads the name's earlier assignments,
            # never the one being expanded — dropping the value being
            # expanded keeps recursion bounded; a reference with nothing
            # left to read fails loudly above, and a mutual cycle lands on
            # the self-referential message once the shrinking lists run empty.
            reduced = dict(scope)
            reduced[node.id] = [other for other in earlier if other is not value]
            values |= _resolve_hint_expr(value, reduced, where, resolving | {node.id})
        return values
    if isinstance(node, ast.Call) and _call_name(node.func) == "pagination_hint":
        page_params: set[str] = set()
        if len(node.args) == 1:
            page_params |= _resolve_hint_expr(node.args[0], scope, where, resolving)
        for kw in node.keywords:
            if kw.arg == "page_param":
                page_params |= _resolve_hint_expr(kw.value, scope, where, resolving)
        if not page_params:
            raise AssertionError(
                f"{where}: pagination_hint() call with no statically resolvable page_param"
            )
        return {response_limits.pagination_hint(page) for page in page_params}
    raise AssertionError(
        f"{where}: hint expression of type {type(node).__name__} can't be resolved statically"
    )


def _iter_own_stmts(stmts: list[ast.stmt]):
    """Every statement in these statements, compound bodies included, but not
    the bodies of functions or classes defined among them — those get their
    own scope."""
    for stmt in stmts:
        yield stmt
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        for field in ("body", "orelse", "finalbody"):
            sub = getattr(stmt, field, None)
            if isinstance(sub, list):
                yield from _iter_own_stmts(sub)
        if isinstance(stmt, (ast.Try, getattr(ast, "TryStar", ast.Try))):
            for handler in stmt.handlers:
                yield from _iter_own_stmts(handler.body)
        if isinstance(stmt, ast.Match):
            for case in stmt.cases:
                yield from _iter_own_stmts(case.body)


def _walk_scope(node: ast.AST):
    """ast.walk without entering the bodies of functions or classes nested
    inside — those are visited with their own scope (#1560), so a call inside
    a function defined in a compound statement or a class is not resolved
    against this one."""
    yield node
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        yield from _walk_scope(child)


def _record_assign(scope: dict[str, list[ast.expr]], target: ast.expr, value: ast.expr) -> None:
    """Record `target = value` for later Name resolution. Tuple unpacking
    pairs element-wise when the lengths match (#1560); other non-Name targets
    (attributes, subscripts) can't be read by a bare-name hint."""
    if isinstance(target, ast.Name):
        scope.setdefault(target.id, []).append(value)
    elif isinstance(target, ast.Tuple) and isinstance(value, ast.Tuple):
        if len(target.elts) != len(value.elts):
            return
        for elt, val in zip(target.elts, value.elts, strict=True):
            _record_assign(scope, elt, val)


_SCOPE_DEFS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def _collect_scope_hints(
    body: list[ast.stmt],
    scope: dict[str, list[ast.expr]],
    filename: str,
    hints: set[str],
) -> None:
    """Collect this scope's hint values, then recurse into its functions.

    Assignments are recorded for the whole scope before any call in it is
    resolved, so a `hint = ...` beside the call resolves regardless of
    statement order. Each function defined here is visited with its own scope
    (a copy of this one), so two tools that each build a local `hint` don't
    merge (#1552)."""
    own = list(_iter_own_stmts(body))
    for stmt in own:
        if isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                _record_assign(scope, target, stmt.value)
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
            if stmt.value is not None:
                _record_assign(scope, stmt.target, stmt.value)
        elif isinstance(stmt, ast.AugAssign) and isinstance(stmt.target, ast.Name):
            # `hint += "…"` is `hint = hint + "…"` — record the BinOp
            # carrying its statement's location (#1568 review): the inner
            # Name then sits on the statement's line, so the line-ordered
            # lookup below reads only the assignments above it.
            chained = ast.BinOp(
                left=ast.Name(id=stmt.target.id, ctx=ast.Load()),
                op=ast.Add(),
                right=stmt.value,
            )
            ast.copy_location(chained, stmt)
            ast.copy_location(chained.left, stmt)
            _record_assign(scope, stmt.target, chained)
    for stmt in own:
        if isinstance(stmt, _SCOPE_DEFS):
            continue
        for node in _walk_scope(stmt):
            if isinstance(node, ast.Call) and _call_name(node.func) in _ENFORCE_CALL_NAMES:
                where = f"{filename}:{node.lineno}"
                for kw in node.keywords:
                    if kw.arg == "hint":
                        hints |= _resolve_hint_expr(kw.value, scope, where)
            if isinstance(node, ast.Call) and _call_name(node.func) == _PAGE_FINISHER:
                where = f"{filename}:{node.lineno}"
                page_params = [kw.value for kw in node.keywords if kw.arg == "page_param"]
                as_hint = ast.Call(
                    func=ast.Name(id="pagination_hint"), args=page_params, keywords=[]
                )
                hints |= _resolve_hint_expr(as_hint, scope, where)
    for stmt in own:
        if isinstance(stmt, _SCOPE_DEFS):
            if not isinstance(stmt, ast.ClassDef) and stmt.name == _PAGE_FINISHER:
                _check_page_finisher(stmt, filename)
                continue
            # Fresh lists, not the parent's: a nested function's `hint`
            # assignments must not append into its parent's or a sibling's
            # scope (#1560) — a shallow dict copy shared the list objects.
            _collect_scope_hints(stmt.body, {k: list(v) for k, v in scope.items()}, filename, hints)


def _collect_cap_hints(src: Path | None = None) -> list[str]:
    """Every hint string reachable from a size-cap call site in src/ (#1465):
    constant `hint=` arguments, the string values of local `hint = ...`
    assignments those calls read by name (gmail builds its get_message/
    get_thread/get_draft hints conditionally; sync_folder builds its hint
    from the call's own arguments), and `pagination_hint(...)` calls with
    constant arguments — positional or `page_param=` by keyword (#1552).
    Both direct calls and `response_limits.enforce_*` attribute calls count.
    Concatenated and f-string hints fold whole; any hint that can't be
    resolved statically fails loudly naming the call site. Call sites with no
    hint (the empty default) contribute nothing."""
    if src is None:
        src = Path(__file__).resolve().parents[1] / "src" / "mcp_gee_sweet"
    hints: set[str] = set()
    for path in sorted(src.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        # #1560: several of the package's __init__.py files share that bare
        # filename — label a call site by its path under the scanned root.
        try:
            label = path.relative_to(src).as_posix()
        except ValueError:
            label = path.name
        _collect_scope_hints(tree.body, {}, label, hints)
    return sorted(hints)


class TestCapHintsAreCompleteSentences:
    """#1465: nothing enforced #1430's full-sentence hint form — two callers
    shipped old ", or " fragments before anyone noticed. These pin the form for
    every hint in src/, so a new call site can't quietly reintroduce one."""

    def test_collects_the_known_call_sites(self):
        hints = _collect_cap_hints()
        assert len(hints) >= 9, hints
        assert all(hints), hints
        assert "Lower max_results and paginate via next_page_token. " in hints
        assert "Lower page_size and paginate via next_page_token. " in hints
        assert "The message body is large. " in hints
        # #1552: sync_folder's hint is built from the call's own arguments —
        # every reachable variant lands here as its own complete sentence.
        assert (
            "Recursive syncs can produce very large result lists. Sync a "
            "narrower subfolder, a single direction, or set recursive=False. " in hints
        )
        assert (
            "Recursive syncs can produce very large result lists. Sync a "
            "narrower subfolder or set recursive=False. " in hints
        )
        assert (
            "A folder's direct children can still produce a very large result "
            "list. Sync a single direction. " in hints
        )
        assert "A folder's direct children can still produce a very large result list. " in hints

    def test_non_recursive_sync_hints_name_no_recursive_remedies(self):
        # #1560: "Sync a narrower subfolder" can't shrink a non-recursive
        # sync — its overflow is the folder's own direct children — and the
        # recursive opener must not appear in a non-recursive message.
        for hint in _collect_cap_hints():
            if not hint.startswith("A folder's direct children"):
                continue
            assert "Sync a narrower subfolder" not in hint, hint
            assert "Recursive syncs" not in hint, hint
            message = str(
                response_limits._over_cap_error(
                    "the response is large",
                    tool_name="sync_folder",
                    hint=hint,
                    local_path_available=True,
                    local_path_param="result_local_path",
                )
            )
            assert "Sync a narrower subfolder" not in message, message
            assert "Recursive syncs" not in message, message

    def test_every_hint_ends_a_complete_sentence(self):
        for hint in _collect_cap_hints():
            assert hint.endswith(". "), repr(hint)

    def test_no_composed_message_splices_sentences(self, monkeypatch):
        # The composed message must never contain ", or " followed by a capital
        # letter — the shape the old fragments read as ("…overhead, or Set
        # MAX_TOOL_RESPONSE_CHARS…").
        for hint in _collect_cap_hints():
            for usable in (True, False):

                def _usable(value: bool = usable) -> bool:
                    return value

                monkeypatch.setattr(response_limits.local_files, "local_paths_usable", _usable)
                message = str(
                    response_limits._over_cap_error(
                        "the response is 2 characters",
                        tool_name="some_tool",
                        hint=hint,
                        local_path_available=True,
                        local_path_param="local_path",
                    )
                )
                assert not re.search(r", or [A-Z]", message), message


class TestFinishListPage:
    """#329: the shared tail of a list tool that pages via next_page_token."""

    def test_adds_next_page_token_when_the_response_has_one(self):
        result = {"items": [1]}
        out = response_limits.finish_list_page(
            result, {"nextPageToken": "tok"}, tool_name="t", page_param="page_size"
        )
        assert out is result
        assert out == {"items": [1], "next_page_token": "tok"}

    @pytest.mark.parametrize("response", [{}, {"nextPageToken": ""}, {"nextPageToken": None}])
    def test_no_token_key_on_the_last_page(self, response):
        out = response_limits.finish_list_page(
            {"items": []}, response, tool_name="t", page_param="page_size"
        )
        assert out == {"items": []}

    def test_over_cap_names_the_page_param_and_no_local_path(self, monkeypatch):
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 10)
        with pytest.raises(ValueError) as excinfo:
            response_limits.finish_list_page(
                {"items": ["x" * 50]}, {}, tool_name="list_things", page_param="max_results"
            )
        message = str(excinfo.value)
        assert "list_things" in message
        assert "Lower max_results and paginate via next_page_token." in message
        assert "local_path" not in message


class TestCollectCapHints:
    """#1552: the collector itself — attribute call sites, keyword pagination
    hints, whole-string folding, per-function scoping and loud failure."""

    def _pkg(self, tmp_path, text):
        src = tmp_path / "pkg"
        src.mkdir(exist_ok=True)
        (src / "a.py").write_text(text, encoding="utf-8")
        return src

    def test_attribute_call_sites_are_collected(self, tmp_path):
        # response_limits.enforce_response_size_cap(...) — an Attribute call
        # target the old collector walked past entirely.
        src = self._pkg(
            tmp_path,
            "def one(x):\n"
            "    response_limits.enforce_response_size_cap(\n"
            '        x, tool_name="t", hint="A full sentence. "\n'
            "    )\n",
        )
        assert _collect_cap_hints(src) == ["A full sentence. "]

    def test_pagination_hint_by_keyword_resolves(self, tmp_path):
        # pagination_hint(page_param=...) crashed the old collector with a
        # TypeError (it read only positional args).
        src = self._pkg(
            tmp_path,
            "def one(x):\n"
            "    enforce_response_size_cap(\n"
            '        x, tool_name="t", hint=pagination_hint(page_param="page_size")\n'
            "    )\n",
        )
        assert _collect_cap_hints(src) == ["Lower page_size and paginate via next_page_token. "]

    def test_finish_list_page_call_resolves_its_page_param(self, tmp_path):
        # #329: a list tool's page goes through finish_list_page, which checks
        # the cap with pagination_hint(page_param): the call is the hint site,
        # and the helper's own pass-through body isn't resolved.
        src = self._pkg(
            tmp_path,
            "def finish_list_page(result, response, *, tool_name, page_param):\n"
            "    enforce_response_size_cap(\n"
            "        result, tool_name=tool_name, hint=pagination_hint(page_param)\n"
            "    )\n"
            "def one(x, r):\n"
            '    return finish_list_page(x, r, tool_name="t", page_param="max_results")\n',
        )
        assert _collect_cap_hints(src) == ["Lower max_results and paginate via next_page_token. "]

    @pytest.mark.parametrize(
        "hint",
        [
            'pagination_hint(page_param) + "see docs, or Set it. "',
            'pagination_hint("page_size")',
            "pagination_hint(page_param, extra)",
            '"A full sentence. "',
        ],
    )
    def test_finish_list_page_body_with_another_hint_fails_loudly(self, tmp_path, hint):
        # PR #1588 QA round 1: the helper's body isn't resolved, so any hint
        # there but exactly pagination_hint(page_param) would escape the
        # sentence-form checks.
        src = self._pkg(
            tmp_path,
            "def finish_list_page(result, response, *, tool_name, page_param):\n"
            f"    enforce_response_size_cap(result, tool_name=tool_name, hint={hint})\n",
        )
        with pytest.raises(AssertionError, match="must pass exactly"):
            _collect_cap_hints(src)

    def test_finish_list_page_body_with_no_cap_call_fails_loudly(self, tmp_path):
        src = self._pkg(
            tmp_path,
            "def finish_list_page(result, response, *, tool_name, page_param):\n"
            "    return result\n",
        )
        with pytest.raises(AssertionError, match="checks no cap"):
            _collect_cap_hints(src)

    def test_finish_list_page_hint_by_keyword_passes(self, tmp_path):
        src = self._pkg(
            tmp_path,
            "def finish_list_page(result, response, *, tool_name, page_param):\n"
            "    enforce_response_size_cap(\n"
            "        result, tool_name=tool_name, hint=pagination_hint(page_param=page_param)\n"
            "    )\n",
        )
        assert _collect_cap_hints(src) == []

    def test_finish_list_page_without_page_param_fails_loudly(self, tmp_path):
        src = self._pkg(
            tmp_path,
            'def one(x, r):\n    return finish_list_page(x, r, tool_name="t")\n',
        )
        with pytest.raises(AssertionError, match="no statically resolvable page_param"):
            _collect_cap_hints(src)

    def test_concatenated_and_f_string_hints_fold_whole(self, tmp_path):
        # The old collector collected the pieces of a concatenated or
        # f-string hint as whole hints; both fold to the full string now.
        src = self._pkg(
            tmp_path,
            "def one(x):\n"
            '    hint = "Sync a " + "narrower subfolder. "\n'
            '    enforce_response_size_cap(x, tool_name="t", hint=hint)\n'
            "\n"
            "def two():\n"
            '    page = "max_results"\n'
            "    enforce_response_size_cap(\n"
            '        x, tool_name="t", hint=f"Lower {page} and paginate. "\n'
            "    )\n",
        )
        assert _collect_cap_hints(src) == [
            "Lower max_results and paginate. ",
            "Sync a narrower subfolder. ",
        ]

    def test_assignments_do_not_merge_across_functions(self, tmp_path):
        # The old collector kept one assignment map per file, so a `hint`
        # built in a second tool leaked into the first tool's call.
        src = self._pkg(
            tmp_path,
            "def one(x):\n"
            '    hint = "One sentence. "\n'
            '    enforce_response_size_cap(x, tool_name="t", hint=hint)\n'
            "\n"
            "def two(x):\n"
            '    hint = "fragment without a period"\n'
            "    other(x, hint)\n",
        )
        assert _collect_cap_hints(src) == ["One sentence. "]

    def test_unresolvable_hint_fails_loudly(self, tmp_path):
        src = self._pkg(
            tmp_path,
            'def one(p):\n    enforce_response_size_cap(x, tool_name="t", hint=build_hint(p))\n',
        )
        with pytest.raises(AssertionError, match="can't be resolved statically"):
            _collect_cap_hints(src)

    def test_dynamic_f_string_field_fails_loudly(self, tmp_path):
        src = self._pkg(
            tmp_path,
            "def one(p):\n"
            "    enforce_response_size_cap(\n"
            '        x, tool_name="t", hint=f"Lower {p} and paginate. "\n'
            "    )\n",
        )
        with pytest.raises(AssertionError, match="no assignment in this"):
            _collect_cap_hints(src)

    def test_a_nested_functions_assignments_stay_in_its_scope(self, tmp_path):
        # #1560: the child scope was a shallow dict copy — the nested
        # function's `hint` append hit the parent's list too, so a *sibling*
        # nested function reading the name resolved the leaked assignment
        # (here: `extra`, a name only the first child defines) and failed
        # falsely.
        src = self._pkg(
            tmp_path,
            "def one(x):\n"
            '    hint = "One sentence. "\n'
            "    def inner(y):\n"
            '        extra = "Inner sentence. "\n'
            "        hint = extra\n"
            '        enforce_response_size_cap(y, tool_name="t", hint=hint)\n'
            "    def inner2(y):\n"
            '        enforce_response_size_cap(y, tool_name="t", hint=hint)\n'
            "    inner(x)\n"
            "    inner2(x)\n"
            '    enforce_response_size_cap(x, tool_name="t", hint=hint)\n',
        )
        assert _collect_cap_hints(src) == ["Inner sentence. ", "One sentence. "]

    def test_a_function_defined_in_a_compound_stmt_gets_its_own_scope(self, tmp_path):
        # #1560: ast.walk entered functions nested in a compound statement
        # and resolved their calls against the outer scope — a false
        # "no assignment" failure here.
        src = self._pkg(
            tmp_path,
            "if FLAG:\n"
            "    def one(x):\n"
            '        hint = "One sentence. "\n'
            '        enforce_response_size_cap(x, tool_name="t", hint=hint)\n',
        )
        assert _collect_cap_hints(src) == ["One sentence. "]

    def test_a_method_gets_its_own_scope(self, tmp_path):
        # #1560: same for a function defined in a class body — ast.walk on the
        # ClassDef resolved the method's call against the module scope.
        src = self._pkg(
            tmp_path,
            "class C:\n"
            "    def one(self, x):\n"
            '        hint = "One sentence. "\n'
            '        enforce_response_size_cap(x, tool_name="t", hint=hint)\n',
        )
        assert _collect_cap_hints(src) == ["One sentence. "]

    def test_augassign_annassign_tuple_and_match_assignments_resolve(self, tmp_path):
        # #1560: `hint += …` was missed without an error, `hint: str = …` and
        # tuple unpacking gave a misleading "no assignment", and a match
        # body was never walked.
        src = self._pkg(
            tmp_path,
            "def one(x):\n"
            '    hint: str = "One sentence. "\n'
            '    hint += "And another. "\n'
            '    enforce_response_size_cap(x, tool_name="t", hint=hint)\n'
            "\n"
            "def two(x):\n"
            '    hint, other = "Two sentences. ", 1\n'
            '    enforce_response_size_cap(x, tool_name="t", hint=hint)\n'
            "\n"
            "def three(x):\n"
            "    match x:\n"
            "        case 1:\n"
            '            hint = "Three sentences. "\n'
            '            enforce_response_size_cap(x, tool_name="t", hint=hint)\n',
        )
        assert _collect_cap_hints(src) == [
            "One sentence. ",
            "One sentence. And another. ",
            "Three sentences. ",
            "Two sentences. ",
        ]

    def test_hint_assignment_chaining_is_not_self_referential(self, tmp_path):
        # #1560: `hint = hint + "…"` after an earlier plain assignment read
        # as self-referential; it names the earlier value. Both the plain and
        # the chained assignment are reachable, so both land in the set.
        src = self._pkg(
            tmp_path,
            "def one(x):\n"
            '    hint = "One sentence. "\n'
            '    hint = hint + "And another. "\n'
            '    enforce_response_size_cap(x, tool_name="t", hint=hint)\n',
        )
        assert _collect_cap_hints(src) == [
            "One sentence. ",
            "One sentence. And another. ",
        ]

    def test_a_pure_self_reference_still_fails_loudly(self, tmp_path):
        # The shrinking-lookup fix must not turn a genuine self-reference
        # into a silent pass: with nothing else to read, the name fails
        # loudly, as before (#1560).
        src = self._pkg(
            tmp_path,
            "def one(x):\n"
            '    hint = hint + "And another. "\n'
            '    enforce_response_size_cap(x, tool_name="t", hint=hint)\n',
        )
        with pytest.raises(AssertionError, match="self-referential"):
            _collect_cap_hints(src)

    def test_a_chained_assignment_before_the_plain_one_fails(self, tmp_path):
        # #1568 review: `hint = hint + "…"` *above* `hint = "…"` used to
        # resolve its inner read against the later plain assignment —
        # "A. B. " — where runtime raises UnboundLocalError. The inner
        # reference reads only earlier assignments now, so with nothing
        # before it the chain fails as self-referential.
        src = self._pkg(
            tmp_path,
            "def one(x):\n"
            '    hint = hint + "And another. "\n'
            '    hint = "One sentence. "\n'
            '    enforce_response_size_cap(x, tool_name="t", hint=hint)\n',
        )
        with pytest.raises(AssertionError, match="self-referential"):
            _collect_cap_hints(src)

    def test_chained_augassigns_resolve_in_source_order(self, tmp_path):
        # #1568 review: every `hint += …` used to read every other
        # assignment of the name, so the pieces combined in any order —
        # "A. C. B. " — and the combinations grew factorially with the
        # number of lines. Reads are line-ordered now: each collected
        # string is a prefix chain (B. never before A., C. never before
        # B.), the full chain reads "A. B. C. ", and a read can still
        # name any earlier value, so the sub-chains a conditional would
        # genuinely produce stay in the set.
        src = self._pkg(
            tmp_path,
            "def one(x):\n"
            '    hint = "A. "\n'
            '    hint += "B. "\n'
            '    hint += "C. "\n'
            '    enforce_response_size_cap(x, tool_name="t", hint=hint)\n',
        )
        assert _collect_cap_hints(src) == [
            "A. ",
            "A. B. ",
            "A. B. C. ",
            "A. C. ",
        ]

    def test_f_string_conversions_and_format_specs_resolve(self, tmp_path):
        # #1560: !r and the format spec were flattened to a bare str().
        src = self._pkg(
            tmp_path,
            "def one():\n"
            '    thing = "a folder"\n'
            '    hint = f"Sync {thing!r} or {thing:>12} instead. "\n'
            '    enforce_response_size_cap(x, tool_name="t", hint=hint)\n',
        )
        assert _collect_cap_hints(src) == ["Sync 'a folder' or     a folder instead. "]

    def test_failure_labels_name_the_package_path(self, tmp_path):
        # #1560: every __init__.py shared one bare-filename label.
        tools = tmp_path / "pkg" / "tools"
        drive = tmp_path / "pkg" / "drive"
        tools.mkdir(parents=True)
        drive.mkdir(parents=True)
        (tools / "__init__.py").write_text(
            'def one(x):\n    enforce_response_size_cap(x, tool_name="t", hint=build(p))\n',
            encoding="utf-8",
        )
        (drive / "__init__.py").write_text("", encoding="utf-8")
        with pytest.raises(AssertionError, match=r"tools/__init__\.py:2"):
            _collect_cap_hints(tmp_path / "pkg")


class TestWriteCappedResultToDisk:
    async def test_writes_dict_result(self, tmp_path):
        dest = tmp_path / "out.json"
        result = await response_limits.write_capped_result_to_disk(
            {"a": 1}, str(dest), default_filename="fallback.json", manifest_extra={"id": "x"}
        )
        assert result["local_path"] == str(dest)
        assert result["id"] == "x"
        assert result["bytes_written"] == dest.stat().st_size
        assert json.loads(dest.read_text()) == {"a": 1}

    async def test_writes_list_result(self, tmp_path):
        dest = tmp_path / "out.json"
        await response_limits.write_capped_result_to_disk(
            [{"a": 1}, {"b": 2}], str(dest), default_filename="fallback.json", manifest_extra={}
        )
        assert json.loads(dest.read_text()) == [{"a": 1}, {"b": 2}]

    async def test_str_result_written_verbatim(self, tmp_path):
        """#958: a str is written as raw UTF-8 text, not JSON-quoted, with no
        newline translation."""
        dest = tmp_path / "out.md"
        text = '# Title\r\nline "two" 😀\n'
        result = await response_limits.write_capped_result_to_disk(
            text, str(dest), default_filename="fallback.md", manifest_extra={}
        )
        assert dest.read_bytes() == text.encode("utf-8")
        assert result["bytes_written"] == len(text.encode("utf-8"))

    async def test_failed_write_leaves_previous_file_intact(self, tmp_path, monkeypatch):
        """PR #982 QA round 1: a write that fails partway must not leave a
        truncated file over a previous good export."""
        dest = tmp_path / "out.md"
        dest.write_text("previous export", encoding="utf-8")

        def _replace_fails(src, dst):
            raise OSError("disk full")

        monkeypatch.setattr(os, "replace", _replace_fails)
        with pytest.raises(OSError, match="disk full"):
            await response_limits.write_capped_result_to_disk(
                "new export", str(dest), default_filename="fallback.md", manifest_extra={}
            )
        assert dest.read_text(encoding="utf-8") == "previous export"
        assert sorted(p.name for p in tmp_path.iterdir()) == ["out.md"]

    async def test_directory_path_uses_default_filename(self, tmp_path):
        result = await response_limits.write_capped_result_to_disk(
            {"a": 1}, str(tmp_path), default_filename="fallback.json", manifest_extra={}
        )
        dest = tmp_path / "fallback.json"
        assert result["local_path"] == str(dest)
        assert dest.exists()

    async def test_missing_directory_with_trailing_slash_is_created(self, tmp_path):
        """#990: 'dir/' for a directory that doesn't exist yet means a directory,
        not a file named 'dir'."""
        missing = tmp_path / "new" / "sub"
        result = await response_limits.write_capped_result_to_disk(
            {"a": 1}, f"{missing}/", default_filename="fallback.json", manifest_extra={}
        )
        dest = missing / "fallback.json"
        assert missing.is_dir()
        assert result["local_path"] == str(dest)
        assert json.loads(dest.read_text()) == {"a": 1}

    async def test_existing_directory_with_trailing_slash_uses_default_filename(self, tmp_path):
        result = await response_limits.write_capped_result_to_disk(
            "text", f"{tmp_path}/", default_filename="fallback.md", manifest_extra={}
        )
        dest = tmp_path / "fallback.md"
        assert result["local_path"] == str(dest)
        assert dest.read_text() == "text"

    async def test_trailing_slash_on_existing_file_raises_and_keeps_file(self, tmp_path):
        """#990: a trailing slash naming an existing regular file is refused,
        never overwritten as if the slash weren't there."""
        existing = tmp_path / "out"
        existing.write_text("keep me", encoding="utf-8")
        with pytest.raises(ValueError, match="non-directory path component"):
            await response_limits.write_capped_result_to_disk(
                {"a": 1}, f"{existing}/", default_filename="fallback.json", manifest_extra={}
            )
        assert existing.read_text(encoding="utf-8") == "keep me"

    @pytest.mark.parametrize(
        ("local_path", "shown"),
        [(r"C:\a\b", r'"C:\a\b"'), ('/a/"b"', "'/a/\"b\"'"), ("/a\nb", r"'/a\nb'")],
    )
    def test_blocked_destination_shows_the_path(self, local_path, shown):
        # #1815: as written, or as its repr when that would be ambiguous.
        error = response_limits._blocked_destination_error(local_path, Path("blocker"))
        assert str(error) == (f'local_path {shown} has a non-directory path component at "blocker"')

    async def test_existing_file_further_up_the_path_raises(self, tmp_path):
        """PR #1000 QA round 1: 'file/sub/' raised a raw NotADirectoryError
        from mkdir; every ancestor is checked, not just the immediate parent."""
        existing = tmp_path / "out"
        existing.write_text("keep me", encoding="utf-8")
        for local_path in (f"{existing}/sub/", f"{existing}/sub/x.json"):
            with pytest.raises(ValueError, match=r'non-directory path component at ".*out"'):
                await response_limits.write_capped_result_to_disk(
                    {"a": 1}, local_path, default_filename="fallback.json", manifest_extra={}
                )
        assert existing.read_text(encoding="utf-8") == "keep me"

    @needs_symlinks
    async def test_dangling_symlink_with_trailing_slash_raises(self, tmp_path):
        """PR #1000 QA round 1: a dangling symlink raised a raw FileExistsError."""
        link = tmp_path / "link"
        link.symlink_to(tmp_path / "missing")
        with pytest.raises(ValueError, match="symlink to a missing target"):
            await response_limits.write_capped_result_to_disk(
                {"a": 1}, f"{link}/", default_filename="fallback.json", manifest_extra={}
            )
        assert not (tmp_path / "missing").exists()

    async def test_default_filename_with_separators_stays_inside_the_directory(self, tmp_path):
        """PR #1000 QA round 2: a sheet named '../x' wrote x_data.json beside the
        chosen directory, and 'a/b' created a subdirectory."""
        out = tmp_path / "out"
        for name, expected in (
            ("../x_data.json", ".._x_data.json"),
            ("a/b_data.json", "a_b_data.json"),
        ):
            result = await response_limits.write_capped_result_to_disk(
                {"a": 1}, f"{out}/", default_filename=name, manifest_extra={}
            )
            assert result["local_path"] == str(out / expected)
        assert sorted(p.name for p in out.iterdir()) == [".._x_data.json", "a_b_data.json"]
        assert sorted(p.name for p in tmp_path.iterdir()) == ["out"]

    @needs_symlinks
    async def test_dangling_symlink_at_joined_filename_raises(self, tmp_path):
        """PR #1000 QA round 2: a dangling symlink at <dir>/<default_filename> was
        written through to its target; the same symlink as local_path is refused."""
        out = tmp_path / "out"
        out.mkdir()
        (out / "fallback.json").symlink_to(tmp_path / "elsewhere")
        with pytest.raises(ValueError, match="symlink to a missing target"):
            await response_limits.write_capped_result_to_disk(
                {"a": 1}, f"{out}/", default_filename="fallback.json", manifest_extra={}
            )
        assert not (tmp_path / "elsewhere").exists()

    async def test_missing_directory_with_trailing_dot_is_created(self, tmp_path):
        """Path() drops a trailing '/.', so 'dir/.' must be read from the string,
        the same as download_file (#874)."""
        missing = tmp_path / "new"
        result = await response_limits.write_capped_result_to_disk(
            {"a": 1}, f"{missing}/.", default_filename="fallback.json", manifest_extra={}
        )
        assert missing.is_dir()
        assert json.loads((missing / "fallback.json").read_text()) == {"a": 1}
        assert result["bytes_written"] == (missing / "fallback.json").stat().st_size

    async def test_error_names_the_callers_parameter(self, tmp_path):
        existing = tmp_path / "out"
        existing.write_text("keep me", encoding="utf-8")
        with pytest.raises(ValueError, match=r"^result_local_path "):
            await response_limits.write_capped_result_to_disk(
                {"a": 1},
                f"{existing}/",
                default_filename="fallback.json",
                manifest_extra={},
                local_path_param="result_local_path",
            )

    async def test_creates_missing_parent_dirs(self, tmp_path):
        dest = tmp_path / "nested" / "sub" / "out.json"
        await response_limits.write_capped_result_to_disk(
            {"a": 1}, str(dest), default_filename="fallback.json", manifest_extra={}
        )
        assert dest.exists()

    async def test_bypasses_cap_even_when_genuinely_oversized(self, tmp_path, monkeypatch):
        monkeypatch.setattr(response_limits, "MAX_TOOL_RESPONSE_CHARS", 5)
        dest = tmp_path / "out.json"
        big_result = {"filler": "x" * 1000}
        result = await response_limits.write_capped_result_to_disk(
            big_result, str(dest), default_filename="fallback.json", manifest_extra={}
        )
        assert json.loads(dest.read_text()) == big_result
        assert result["bytes_written"] == dest.stat().st_size


class TestSafeFilename:
    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            ("Sheet1_data.json", "Sheet1_data.json"),
            ("../x_data.json", ".._x_data.json"),
            ("a/b\\c_data.json", "a_b_c_data.json"),
            ("nul\x00_data.json", "nul__data.json"),
            (".", "_."),
            ("..", "_.."),
            (".gee-sweet-partial-0123456789abcdef", "_.gee-sweet-partial-0123456789abcdef"),
        ],
    )
    def test_reduces_to_one_ordinary_component(self, name, expected):
        assert response_limits._safe_filename(name) == expected
