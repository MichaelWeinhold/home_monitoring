from __future__ import annotations

from pathlib import Path

import pytest
from coverage import CoverageData

from audit_tests import audit, candidates, main


def suite(root: Path, **modules: str) -> Path:
    directory = root / "tests"
    directory.mkdir(parents=True, exist_ok=True)
    for name, source in modules.items():
        (directory / f"{name}.py").write_text(source, encoding="utf-8")
    return root


def assert_free(root: Path) -> list[str]:
    return [test.name for test in audit(root).assert_free]


@pytest.mark.parametrize(
    ("source", "listed"),
    [
        ("def test_it() -> None:\n    print(1)\n", "test_it"),
        ("def test_it() -> None:\n    compute()  # type: ignore\n", "test_it"),
        ("class TestThing:\n    def test_it(self) -> None:\n        go()\n", "TestThing.test_it"),
    ],
)
def test_a_test_that_checks_nothing_is_listed(tmp_path: Path, source: str, listed: str) -> None:
    assert assert_free(suite(tmp_path, test_a=source)) == [listed]


@pytest.mark.parametrize(
    "body",
    [
        "assert compute() == 1",
        "with pytest.raises(ValueError):\n        compute()",
        "pytest.fail('never')",
        "mock.assert_called_once_with(1)",
        "checked(compute())",
        "outer(compute())",
        "compute(misspelt=1)  # type: ignore[call-arg]",
    ],
)
def test_every_way_of_checking_counts(tmp_path: Path, body: str) -> None:
    helpers = (
        "def checked(value: int) -> None:\n    assert value\n\n\n"
        "def outer(value: int) -> None:\n    checked(value)\n\n\n"
    )
    root = suite(tmp_path, test_a=f"{helpers}def test_it() -> None:\n    {body}\n")
    assert assert_free(root) == []


def test_tests_that_differ_only_in_literals_are_one_group(tmp_path: Path) -> None:
    root = suite(
        tmp_path,
        test_a=(
            "def test_one() -> None:\n    assert double(1) == 2\n\n\n"
            "def test_two() -> None:\n    assert double(3) == 6\n\n\n"
            "def test_other() -> None:\n    assert triple(1) == 3\n"
        ),
    )
    assert [[test.name for test in group] for group in audit(root).duplicates] == [
        ["test_one", "test_two"]
    ]


def test_the_same_body_in_two_modules_is_not_a_group(tmp_path: Path) -> None:
    body = "def test_one() -> None:\n    assert double(1) == 2\n"
    root = suite(tmp_path, test_a=body, test_b=body)
    assert audit(root).duplicates == []


def test_different_fixtures_keep_two_bodies_apart(tmp_path: Path) -> None:
    root = suite(
        tmp_path,
        test_a=(
            "def test_one(tmp_path: Path) -> None:\n    assert go()\n\n\n"
            "def test_two(capsys: object) -> None:\n    assert go()\n"
        ),
    )
    assert audit(root).duplicates == []


@pytest.mark.parametrize(
    ("source", "code"),
    [("def test_one() -> None:\n    assert go()\n", 0), ("def test_one(:\n", 2)],
)
def test_a_clean_suite_exits_zero_and_one_that_does_not_parse_two(
    tmp_path: Path, source: str, code: int
) -> None:
    assert main(["audit_tests.py", str(suite(tmp_path, test_a=source))]) == code


def test_a_finding_exits_one_and_names_the_test(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = suite(tmp_path, test_a="def test_one() -> None:\n    go()\n")
    assert main(["audit_tests.py", str(root)]) == 1
    assert capsys.readouterr().out == "tests/test_a.py:1 test_one: no assert and no pytest.raises\n"


@pytest.mark.parametrize("arguments", [["--coverage"], ["--coverage", "absent"]])
def test_coverage_without_a_file_is_a_usage_error(arguments: list[str]) -> None:
    assert main(["audit_tests.py", *arguments]) == 2


def test_absent_coverage_data_says_how_to_record_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["audit_tests.py", "--coverage", str(tmp_path / ".coverage")]) == 2
    assert "uv run coverage run -m pytest -n 0" in capsys.readouterr().err


SUBSET = (
    "def test_small() -> None:\n    assert parse('a')\n\n\n"
    "def test_large() -> None:\n    assert parse('a, b')\n\n\n"
    "def test_elsewhere() -> None:\n    assert render('a')\n"
)


def recorded(root: Path, covered: dict[str, list[int]]) -> Path:
    source = str(root / "src" / "parser.py")
    data = CoverageData(basename=str(root / ".coverage"))
    for context, lines in covered.items():
        data.set_context(context)
        data.add_lines({source: lines})
    data.write()
    return root / ".coverage"


def test_a_subset_asserting_on_the_same_function_is_a_candidate(tmp_path: Path) -> None:
    root = suite(tmp_path, test_a=SUBSET)
    found = candidates(
        root,
        recorded(
            root,
            {
                "test_a.test_small": [1, 2],
                "test_a.test_large": [1, 2, 3],
                "test_a.test_elsewhere": [1],
            },
        ),
    )
    assert [(c.smaller.name, c.larger.name, c.equal) for c in found] == [
        ("test_small", "test_large", False)
    ]


def test_equal_lines_are_reported_once(tmp_path: Path) -> None:
    root = suite(tmp_path, test_a=SUBSET)
    found = candidates(
        root, recorded(root, {"test_a.test_small": [1, 2], "test_a.test_large": [1, 2]})
    )
    assert [(c.smaller.name, c.larger.name, c.equal) for c in found] == [
        ("test_small", "test_large", True)
    ]


def test_lines_inside_the_tests_directory_are_not_compared(tmp_path: Path) -> None:
    root = suite(tmp_path, test_a=SUBSET)
    data = CoverageData(basename=str(root / ".coverage"))
    data.set_context("test_a.test_small")
    data.add_lines({str(root / "tests" / "test_a.py"): [1, 2]})
    data.set_context("test_a.test_large")
    data.add_lines({str(root / "tests" / "test_a.py"): [5, 6]})
    data.write()
    assert candidates(root, root / ".coverage") == []
