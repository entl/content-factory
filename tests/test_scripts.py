"""The helpers in scripts/, run as copies in a throwaway project.

test.py and check.py run pytest, so running them against this repo would run
this file from inside itself.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HELPERS = ["lint", "format", "typecheck", "test", "check"]

CLEAN = "VALUE: int = 1\n"
UNUSED_IMPORT = "import os\n"
BADLY_FORMATTED = "VALUE  =  [1,2]\n"
TYPE_ERROR = 'VALUE: int = "one"\n'
PASSING_TEST = "def test_value() -> None:\n    assert True\n"
FAILING_TEST = "def test_value() -> None:\n    assert False\n"


@pytest.fixture(scope="session")
def mypy_cache(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One for all the copied projects, so the standard library is read once."""
    return tmp_path_factory.mktemp("mypy-cache")


@pytest.fixture(autouse=True)
def shared_mypy_cache(mypy_cache: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MYPY_CACHE_DIR", str(mypy_cache))


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A clean project that holds copies of the helpers and their settings."""
    root = tmp_path / "project"
    shutil.copytree(
        ROOT / "scripts",
        root / "scripts",
        # Not a helper, and it needs the package, which the project does not have.
        ignore=shutil.ignore_patterns("__pycache__", "check_web_role.py"),
    )
    shutil.copy(ROOT / "pyproject.toml", root)
    write(root / "src" / "app.py", CLEAN)
    write(root / "tests" / "test_app.py", PASSING_TEST)
    return root


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode())
    return path


def run(project: Path, helper: str, *args: str) -> subprocess.CompletedProcess[str]:
    """Run a helper from outside its project, with stderr kept in stdout."""
    return subprocess.run(
        [sys.executable, str(project / "scripts" / f"{helper}.py"), *args],
        cwd=project.parent,
        # The copied settings ask for workers; the one-test projects need none.
        env=os.environ | {"PYTEST_ADDOPTS": "-n 0"},
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
    )


def sources(project: Path) -> dict[Path, bytes]:
    return {path: path.read_bytes() for path in project.rglob("*.py")}


def test_lint_reports_and_fixes(project: Path) -> None:
    module = write(project / "src" / "unused.py", UNUSED_IMPORT)

    report = run(project, "lint")
    assert report.returncode == 1, report.stdout
    assert "unused.py" in report.stdout
    assert module.read_text() == UNUSED_IMPORT

    fix = run(project, "lint", "--fix")
    assert fix.returncode == 0, fix.stdout
    assert "import" not in module.read_text()


def test_format_checks_and_rewrites(project: Path) -> None:
    module = write(project / "src" / "ugly.py", BADLY_FORMATTED)

    check = run(project, "format", "--check")
    assert check.returncode == 1, check.stdout
    assert module.read_text() == BADLY_FORMATTED

    rewrite = run(project, "format")
    assert rewrite.returncode == 0, rewrite.stdout
    assert module.read_text() == "VALUE = [1, 2]\n"
    assert run(project, "format", "--check").returncode == 0


@pytest.mark.parametrize(
    ("helper", "path", "broken"),
    [
        ("typecheck", "src/app.py", TYPE_ERROR),
        ("test", "tests/test_app.py", FAILING_TEST),
    ],
)
def test_typecheck_and_test_exit_codes(
    project: Path, helper: str, path: str, broken: str
) -> None:
    passing = run(project, helper)
    assert passing.returncode == 0, passing.stdout

    write(project / path, broken)
    failing = run(project, helper)
    assert failing.returncode == 1, failing.stdout


def test_check_runs_every_step_and_names_the_failures(project: Path) -> None:
    write(project / "src" / "unused.py", UNUSED_IMPORT)
    write(project / "src" / "ugly.py", BADLY_FORMATTED)
    write(project / "src" / "app.py", TYPE_ERROR)
    write(project / "tests" / "test_app.py", FAILING_TEST)
    before = sources(project)

    result = run(project, "check")

    assert result.returncode == 1, result.stdout
    # Each label sits above its own tool's output, although stdout is a pipe.
    expected = [
        "==> lint",
        "F401",
        "==> format check",
        "ugly.py",
        "==> type check",
        "Incompatible types",
        "==> tests",
        "1 failed",
        "Failed: lint, format check, type check, tests",
    ]
    position = 0
    for text in expected:
        assert text in result.stdout[position:], result.stdout
        position = result.stdout.index(text, position) + len(text)
    assert sources(project) == before


def test_check_fails_on_lint_alone(project: Path) -> None:
    write(project / "src" / "unused.py", UNUSED_IMPORT)

    result = run(project, "check")

    assert result.returncode == 1, result.stdout
    assert result.stdout.splitlines()[-1] == "Failed: lint"


def test_check_passes_on_a_clean_project(project: Path) -> None:
    result = run(project, "check")

    assert result.returncode == 0, result.stdout
    assert result.stdout.splitlines()[-1] == "All checks passed."


@pytest.mark.parametrize("helper", HELPERS)
def test_arguments(project: Path, helper: str) -> None:
    usage = run(project, helper, "--help")
    assert usage.returncode == 0, usage.stdout
    assert usage.stdout.startswith(f"usage: {helper}.py")

    unknown = run(project, helper, "--unknown")
    assert unknown.returncode == 2, unknown.stdout
    assert "--unknown" in unknown.stdout
