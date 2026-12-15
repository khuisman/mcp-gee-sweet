"""Guard tests for rules in the Drive package's module docstrings (#1893).

Each test checks, from the source, a rule that a module docstring states. A test fails
whether or not the person changing the code read that docstring.
"""

import ast
from pathlib import Path

DRIVE_DIR = Path(__file__).resolve().parents[2] / "src" / "mcp_gee_sweet" / "tools" / "drive"


def _parse(name: str) -> ast.Module:
    return ast.parse((DRIVE_DIR / name).read_text(encoding="utf-8"), filename=name)


def _functions(tree: ast.Module):
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            yield node


def _is_files_list(node: ast.AST) -> bool:
    """`<x>.files().list(...)`."""
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "list"
        and isinstance(node.func.value, ast.Call)
        and isinstance(node.func.value.func, ast.Attribute)
        and node.func.value.func.attr == "files"
    )


class TestTransferListsEveryPage:
    """transfer.py: every `files().list()` here reads all pages, through
    `_list_all_files`."""

    def test_only_list_all_files_calls_files_list(self):
        tree = _parse("transfer.py")
        owners = []
        for func in _functions(tree):
            for node in ast.walk(func):
                if _is_files_list(node):
                    owners.append(func.name)
        assert owners, "found no files().list() call: the guard isn't reading them"
        assert set(owners) == {"_list_all_files"}, sorted(set(owners))


class TestTransferNeverRemovesADirectory:
    """transfer.py: local directories are created at the first local write, and never
    get an `rmdir` rollback, which can race another call writing into the same new
    directory."""

    REMOVERS = frozenset({"rmdir", "rmtree", "removedirs"})

    def test_no_directory_removal(self):
        tree = _parse("transfer.py")
        calls = [
            node.lineno
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute | ast.Name)
            and (node.func.attr if isinstance(node.func, ast.Attribute) else node.func.id)
            in self.REMOVERS
        ]
        assert calls == []


class TestCommentsOptionalText:
    """comments.py: every optional text parameter of these tools is
    `tools/params.OptionalText = ""`, never `str | None` or a bare `str`."""

    def test_every_empty_default_is_optional_text(self):
        tree = _parse("comments.py")
        found = []
        offenders = []
        for func in _functions(tree):
            args = func.args
            positional = args.posonlyargs + args.args
            pairs = list(
                zip(positional[len(positional) - len(args.defaults) :], args.defaults, strict=True)
            )
            pairs += [
                (a, d)
                for a, d in zip(args.kwonlyargs, args.kw_defaults, strict=True)
                if d is not None
            ]
            for arg, default in pairs:
                if isinstance(default, ast.Constant) and default.value == "":
                    found.append(arg.arg)
                    annotation = arg.annotation
                    if not (isinstance(annotation, ast.Name) and annotation.id == "OptionalText"):
                        offenders.append(f"{func.name}({arg.arg}) at line {arg.lineno}")
        assert found, "found no text parameter defaulting to '': the guard isn't reading them"
        assert offenders == []


class TestWriteConcurrencyFitsTheExecutor:
    """files.py and transfer.py: `_CSV_WRITE_CONCURRENCY` and
    `_UPLOAD_FOLDER_CONCURRENCY` stay below the default executor's smallest thread
    count, so a write isn't queued for a thread.

    `ThreadPoolExecutor`'s default is `min(32, os.cpu_count() + 4)`, smallest at one CPU.
    """

    SMALLEST_DEFAULT_EXECUTOR = min(32, 1 + 4)

    def test_caps_are_below_the_smallest_default_executor(self):
        from mcp_gee_sweet.tools.drive import files, transfer

        assert files._CSV_WRITE_CONCURRENCY < self.SMALLEST_DEFAULT_EXECUTOR
        assert transfer._UPLOAD_FOLDER_CONCURRENCY < self.SMALLEST_DEFAULT_EXECUTOR
