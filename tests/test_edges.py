"""Hostile input and misbehaving engines. Written to fail first."""
import os
import stat
import subprocess
import sys
import textwrap

import pytest

from kalamos import convert


def kalamos(*args):
    return subprocess.run([sys.executable, "-m", "kalamos", *map(str, args)],
                          capture_output=True, text=True)


# --- Input the user gets wrong ------------------------------------------------

def test_not_a_pdf_gives_a_clear_error_not_a_traceback(tmp_path):
    bad = tmp_path / "notes.pdf"
    bad.write_text("this is not a pdf")
    r = kalamos("convert", bad, "-b", "textlayer")
    assert r.returncode == 1
    assert "Traceback" not in r.stderr and "notes.pdf" in r.stderr


def test_missing_file_gives_a_clear_error(tmp_path):
    r = kalamos("convert", tmp_path / "absent.pdf")
    assert r.returncode == 1 and "Traceback" not in r.stderr


@pytest.mark.parametrize("spec", ["0", "3-1", "x", "9"])
def test_bad_page_ranges_are_rejected_cleanly(one_column, spec):
    r = kalamos("convert", one_column, "-b", "textlayer", "-p", spec)
    assert r.returncode == 1 and "Traceback" not in r.stderr, r.stderr


def test_unknown_backend_on_the_command_line(one_column):
    r = kalamos("convert", one_column, "-b", "nonesuch")
    assert r.returncode == 1 and "nonesuch" in r.stderr and "Traceback" not in r.stderr


# --- External engines that misbehave -----------------------------------------

def _program(tmp_path, name, body):
    path = tmp_path / name
    path.write_text("#!%s\n%s" % (sys.executable, textwrap.dedent(body)))
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


@pytest.mark.skipif(os.name == "nt", reason="shebang scripts")
def test_crashing_marker_falls_through_to_the_next_backend(tmp_path, one_column, monkeypatch):
    prog = _program(tmp_path, "marker_single", "import sys; sys.stderr.write('CUDA out of memory'); sys.exit(3)\n")
    monkeypatch.setenv("KALAMOS_MARKER", str(prog))
    doc = convert(one_column, backends=["marker"])
    first = doc.report()["page_results"][0]["attempts"][0]
    assert first["backend"] == "marker" and "CUDA out of memory" in first["error"]
    assert all(r.chosen.backend == "textlayer" for r in doc.pages)


@pytest.mark.skipif(os.name == "nt", reason="shebang scripts")
def test_marker_output_for_pages_not_asked_for_is_ignored(tmp_path, one_column, monkeypatch):
    # Asked for pages 1-3, this fake marker labels its pages 5, 6 and 7.
    body = '''
    import sys, pathlib
    out = pathlib.Path(sys.argv[sys.argv.index("--output_dir") + 1]) / "x"
    out.mkdir(parents=True)
    sep = "-" * 48
    (out / "x.md").write_text("".join("\\n\\n{%d}%s\\n\\nstray page" % (i, sep) for i in (4, 5, 6)))
    '''
    monkeypatch.setenv("KALAMOS_MARKER", str(_program(tmp_path, "marker_single", body)))
    doc = convert(one_column, backends=["marker"])
    assert all(r.chosen.backend == "textlayer" for r in doc.pages)
    assert "stray page" not in doc.markdown()


@pytest.mark.skipif(os.name == "nt", reason="shebang scripts")
def test_marker_receives_zero_based_pages_and_its_output_is_mapped_back(tmp_path, one_column, monkeypatch):
    log = tmp_path / "args.txt"
    body = '''
    import sys, pathlib
    from kalamos.reference import text_layer
    args = sys.argv
    pathlib.Path(%r).write_text(" ".join(args[1:]))
    pdf = args[1]
    pages = [int(p) for p in args[args.index("--page_range") + 1].split(",")]
    layer = text_layer(pdf)
    out = pathlib.Path(args[args.index("--output_dir") + 1]) / "x"
    out.mkdir(parents=True)
    sep = "-" * 48
    (out / "x.md").write_text("".join("\\n\\n{%%d}%%s\\n\\n%%s" %% (p, sep, layer[p]) for p in pages))
    ''' % str(log)
    monkeypatch.setenv("KALAMOS_MARKER", str(_program(tmp_path, "marker_single", body)))
    doc = convert(one_column, backends=["marker"], pages=[2, 3])
    assert "--page_range 1,2" in log.read_text()
    assert [r.chosen.backend for r in doc.pages] == ["marker", "marker"], doc.report()


@pytest.mark.skipif(os.name == "nt", reason="shebang scripts")
def test_mineru_that_writes_nothing_falls_through(tmp_path, one_column, monkeypatch):
    monkeypatch.setenv("KALAMOS_MINERU", str(_program(tmp_path, "mineru-kit", "pass\n")))
    doc = convert(one_column, backends=["mineru"])
    assert all(r.chosen.backend == "textlayer" for r in doc.pages)
    assert all("no output" in r.attempts[0].error for r in doc.pages)


@pytest.mark.skipif(os.name == "nt", reason="shebang scripts")
def test_external_engines_never_get_telemetry_or_remote_flags(tmp_path, one_column, monkeypatch):
    log = tmp_path / "env.txt"
    body = '''
    import os, sys, pathlib
    pathlib.Path(%r).write_text("|".join([os.environ.get("MINERU_TELEMETRY_DISABLED", ""),
                                          os.environ.get("MINERU_MODEL_VLM_SERVER_URL", "unset"),
                                          " ".join(sys.argv)]))
    ''' % str(log)
    monkeypatch.setenv("KALAMOS_MINERU", str(_program(tmp_path, "mineru-kit", body)))
    monkeypatch.setenv("MINERU_MODEL_VLM_SERVER_URL", "https://vlm.example.com")
    convert(one_column, backends=["mineru"], pages=[1])
    env, server, argv = log.read_text().split("|", 2)
    assert env == "1" and "--remote" not in argv and "--api-key" not in argv
    assert server == "", "a remote VLM server from the MinerU configuration must not be used"


def test_an_empty_page_list_is_an_error_not_every_page(one_column):
    with pytest.raises(ValueError):
        convert(one_column, backends=["textlayer"], pages=[])
