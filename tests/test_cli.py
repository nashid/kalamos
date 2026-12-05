"""The command line, run as a separate process the way a user runs it."""
import json
import subprocess
import sys


def kalamos(*args, cwd=None):
    return subprocess.run([sys.executable, "-m", "kalamos", *map(str, args)],
                          capture_output=True, text=True, cwd=cwd)


def test_convert_writes_markdown_and_report(one_column, tmp_path):
    md, rep = tmp_path / "out.md", tmp_path / "rep.json"
    r = kalamos("convert", one_column, "-b", "textlayer", "-o", md, "--report", rep)
    assert r.returncode == 0, r.stderr
    assert "<!-- page 3 -->" in md.read_text()
    assert json.loads(rep.read_text())["passed"] == 3
    assert "3 pages, 3 passed" in r.stderr


def test_convert_to_stdout_with_page_subset(one_column):
    r = kalamos("convert", one_column, "-b", "textlayer", "-p", "2", "--no-page-markers")
    assert r.returncode == 0 and "<!-- page" not in r.stdout and r.stdout.strip()


def test_strict_exits_2_when_a_page_fails(one_column):
    r = kalamos("convert", one_column, "-b", "textlayer", "--min-coverage", "1.01", "--strict")
    assert r.returncode == 2
    r = kalamos("convert", one_column, "-b", "textlayer", "--min-coverage", "1.01")
    assert r.returncode == 0


def test_check_passes_good_markdown_and_fails_truncated(one_column, tmp_path):
    good = tmp_path / "good.md"
    assert kalamos("convert", one_column, "-b", "textlayer", "-o", good).returncode == 0
    r = kalamos("check", one_column, good)
    assert r.returncode == 0 and json.loads(r.stdout)["failed"] == 0
    bad = tmp_path / "bad.md"
    text = good.read_text()
    bad.write_text(text[: len(text) // 3])
    r = kalamos("check", one_column, bad)
    assert r.returncode == 2


def test_backends_lists_every_backend():
    r = kalamos("backends")
    assert r.returncode == 0
    for name in ("docling", "marker", "mineru", "textlayer"):
        assert name in r.stdout


def test_version():
    r = kalamos("--version")
    assert r.returncode == 0 and r.stdout.startswith("kalamos ")
