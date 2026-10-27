from __future__ import annotations

import ast
import builtins
import copy
import sys
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from coverage import CoverageData

TESTS: Final = "tests"
PLACEHOLDER: Final = "<literal>"
CHECKERS: Final = frozenset({"raises", "fail", "warns"})
BUILTINS: Final = frozenset(dir(builtins))
RECORD: Final = "uv run coverage run -m pytest -n 0 -p no:randomly"

Function = ast.FunctionDef | ast.AsyncFunctionDef


@dataclass(frozen=True, slots=True)
class Test:
    path: Path
    name: str
    node: Function

    @property
    def where(self) -> str:
        return f"{self.path.as_posix()}:{self.node.lineno} {self.name}"


def tests_in(path: Path, tree: ast.Module) -> Iterator[Test]:
    for node in tree.body:
        if isinstance(node, Function) and node.name.startswith("test"):
            yield Test(path, node.name, node)
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            for member in node.body:
                if isinstance(member, Function) and member.name.startswith("test"):
                    yield Test(path, f"{node.name}.{member.name}", member)


def called(node: ast.Call) -> str | None:
    match node.func:
        case ast.Name(id=name):
            return name
        case ast.Attribute(attr=name):
            return name
    return None


def checks_directly(node: ast.AST, helpers: frozenset[str]) -> bool:
    for child in ast.walk(node):
        if isinstance(child, ast.Assert):
            return True
        if isinstance(child, ast.Call):
            name = called(child)
            if name is None:
                continue
            if name in helpers or name.startswith("assert_"):
                return True
            if (
                name in CHECKERS
                and isinstance(child.func, ast.Attribute)
                and isinstance(child.func.value, ast.Name)
                and child.func.value.id == "pytest"
            ):
                return True
    return False


def asserting_helpers(tree: ast.Module) -> frozenset[str]:
    functions = [
        node
        for node in tree.body
        if isinstance(node, Function) and not node.name.startswith("test")
    ]
    found: frozenset[str] = frozenset()
    while True:
        grown = frozenset(node.name for node in functions if checks_directly(node, found))
        if grown == found:
            return found
        found = grown


class Literals(ast.NodeTransformer):
    def visit_Constant(self, node: ast.Constant) -> ast.Constant:
        return ast.copy_location(ast.Constant(value=PLACEHOLDER), node)


def shape(node: Function) -> str:
    stripped = Literals().visit(copy.deepcopy(ast.Module(body=node.body, type_ignores=[])))
    arguments = [argument.arg for argument in node.args.args]
    return f"{type(node).__name__}{arguments}{ast.dump(stripped, include_attributes=False)}"


@dataclass(frozen=True, slots=True)
class Findings:
    assert_free: list[Test]
    duplicates: list[list[Test]]

    def __bool__(self) -> bool:
        return bool(self.assert_free or self.duplicates)


def typed_lines(tree: ast.Module) -> frozenset[int]:
    return frozenset(ignore.lineno for ignore in tree.type_ignores if ignore.tag.startswith("["))


def checked_by_mypy(node: Function, typed: frozenset[int]) -> bool:
    end = node.end_lineno or node.lineno
    return any(node.lineno <= line <= end for line in typed)


def audit_module(path: Path, tree: ast.Module) -> Findings:
    helpers = asserting_helpers(tree)
    typed = typed_lines(tree)
    tests = list(tests_in(path, tree))
    groups: defaultdict[str, list[Test]] = defaultdict(list)
    for test in tests:
        groups[shape(test.node)].append(test)
    return Findings(
        assert_free=[
            test
            for test in tests
            if not checks_directly(test.node, helpers) and not checked_by_mypy(test.node, typed)
        ],
        duplicates=[group for group in groups.values() if len(group) > 1],
    )


def modules(root: Path) -> Iterator[tuple[Path, ast.Module]]:
    for path in sorted((root / TESTS).glob("test_*.py")):
        source = path.read_text(encoding="utf-8")
        yield path.relative_to(root), ast.parse(source, str(path), type_comments=True)


def audit(root: Path) -> Findings:
    found = Findings([], [])
    for path, tree in modules(root):
        module = audit_module(path, tree)
        found.assert_free.extend(module.assert_free)
        found.duplicates.extend(module.duplicates)
    return found


def asserted(node: Function) -> frozenset[str]:
    names: set[str] = set()
    for child in ast.walk(node):
        scopes: list[ast.AST] = []
        if isinstance(child, ast.Assert):
            scopes.append(child.test)
        elif isinstance(child, ast.With | ast.AsyncWith) and any(
            isinstance(item.context_expr, ast.Call) and called(item.context_expr) in CHECKERS
            for item in child.items
        ):
            scopes.extend(child.body)
        for scope in scopes:
            names.update(
                name
                for call in ast.walk(scope)
                if isinstance(call, ast.Call) and (name := called(call)) is not None
            )
    return frozenset(names - BUILTINS)


def covered_by_test(data: CoverageData, root: Path) -> dict[str, frozenset[tuple[str, int]]]:
    tests = (root / TESTS).resolve()
    lines: defaultdict[str, set[tuple[str, int]]] = defaultdict(set)
    for measured in data.measured_files():
        if Path(measured).resolve().is_relative_to(tests):
            continue
        for number, contexts in data.contexts_by_lineno(measured).items():
            for context in contexts:
                if context:
                    lines[context].add((measured, number))
    return {context: frozenset(found) for context, found in lines.items()}


@dataclass(frozen=True, slots=True)
class Candidate:
    smaller: Test
    larger: Test
    equal: bool


def candidates(root: Path, coverage_file: Path) -> list[Candidate]:
    data = CoverageData(basename=str(coverage_file))
    data.read()
    covered = covered_by_test(data, root)
    found: list[Candidate] = []
    for path, tree in modules(root):
        measured = [
            (test, covered[context], asserted(test.node))
            for test in tests_in(path, tree)
            if (context := f"{path.stem}.{test.name}") in covered
        ]
        for smaller, small_lines, small_names in measured:
            for larger, large_lines, large_names in measured:
                if smaller is larger or not small_names or small_names != large_names:
                    continue
                if not small_lines <= large_lines:
                    continue
                equal = small_lines == large_lines
                if equal and smaller.node.lineno > larger.node.lineno:
                    continue
                found.append(Candidate(smaller, larger, equal))
                break
    return found


def report(found: Findings) -> None:
    for test in found.assert_free:
        print(f"{test.where}: no assert and no pytest.raises")
    for group in found.duplicates:
        print(f"{group[0].path.as_posix()}: same body once literals are replaced:")
        for test in group:
            print(f"  {test.where}")


def main(argv: list[str]) -> int:
    arguments = argv[1:]
    coverage_file: Path | None = None
    if arguments[:1] == ["--coverage"]:
        if len(arguments) < 2:
            print(f"usage: {Path(argv[0]).name} [--coverage <data-file>] [root]", file=sys.stderr)
            return 2
        coverage_file = Path(arguments[1])
        arguments = arguments[2:]
        if not coverage_file.is_file():
            print(f"no coverage data at {coverage_file}; record it with: {RECORD}", file=sys.stderr)
            return 2
    root = Path(arguments[0]).resolve() if arguments else Path.cwd()
    try:
        found = audit(root)
    except SyntaxError as error:
        print(f"cannot parse {error.filename}: {error.msg}", file=sys.stderr)
        return 2
    report(found)
    if coverage_file is not None:
        for candidate in candidates(root, coverage_file):
            relation = "covers the same lines as" if candidate.equal else "covers a subset of"
            print(f"candidate: {candidate.smaller.where} {relation} {candidate.larger.name}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
