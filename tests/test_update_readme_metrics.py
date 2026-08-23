"""Tests for metrics/update_readme_metrics.py.

The regression here is about the script's __main__ block, not its
functions, so it runs the module as a real subprocess. That is deliberate:
the bug was that `python -m metrics.update_readme_metrics` exited 1 on a
Windows console even though README.md had been written correctly, and no
in-process test of build_results_block()/update_readme() can catch that.

Everything runs in a tmp_path copy of the fixtures, so the repository's
own README.md is never rewritten by the suite.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _isolated_repo(tmp_path):
    """A minimal cwd the script can run against: README + the two data files.

    update_readme_metrics resolves README.md, data/audit.db and
    data/synthetic_batch.csv relative to the working directory, so copying
    just these three is enough to drive a full real run.
    """
    shutil.copy(REPO_ROOT / "README.md", tmp_path / "README.md")
    (tmp_path / "data").mkdir()
    for name in ("audit.db", "synthetic_batch.csv"):
        shutil.copy(REPO_ROOT / "data" / name, tmp_path / "data" / name)
    return tmp_path


def _run_in(cwd, encoding):
    env = {
        **os.environ,
        "PYTHONPATH": str(REPO_ROOT),
        # Force the console encoding the bug depended on. cp1252 is the
        # Windows default and cannot represent the rupee sign.
        "PYTHONIOENCODING": encoding,
    }
    return subprocess.run(
        [sys.executable, "-m", "metrics.update_readme_metrics"],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        # The exit code IS the assertion here -- check=True would raise
        # before the test could report it.
        check=False,
    )


def test_succeeds_on_a_cp1252_console(tmp_path):
    """Regression: the rupee sign in the results block used to crash stdout.

    Symptom was UnicodeEncodeError -> exit 1 from a run that had actually
    updated README.md correctly, i.e. a success reported as a failure.
    """
    cwd = _isolated_repo(tmp_path)

    result = _run_in(cwd, encoding="cp1252")

    assert result.returncode == 0, result.stderr
    assert "UnicodeEncodeError" not in result.stderr

    # The run must really have produced the rupee figures, otherwise exiting
    # 0 would prove nothing about encoding them.
    assert "₹" in (cwd / "README.md").read_text(encoding="utf-8")


def test_writes_the_results_block_between_the_markers(tmp_path):
    cwd = _isolated_repo(tmp_path)

    assert _run_in(cwd, encoding="utf-8").returncode == 0

    content = (cwd / "README.md").read_text(encoding="utf-8")
    body = content.split("<!-- RESULTS:START -->")[1].split("<!-- RESULTS:END -->")[0]
    assert "Expected recovery (simulated)" in body
    assert "Retry attempts used" in body
