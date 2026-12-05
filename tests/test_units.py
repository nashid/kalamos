"""Unit tests for tokenizing, cleaning, scoring and recovery."""
from kalamos.backends.base import ranges
from kalamos.backends.marker import split_pages
from kalamos.checks import Thresholds, coverage, order, run_together, score_page
from kalamos.postprocess import IMAGE_PLACEHOLDER, clean
from kalamos.recover import MARKER, append_recovered, missing_lines, repeated_lines
from kalamos.text import normalize, tokens

from conftest import sentences


def test_normalize_splits_ligatures_and_rejoins_hyphenated_words():
    assert normalize("eﬃcient") == "efficient"
    assert normalize("a va-\nriety of") == "a variety of"


def test_markdown_tokens_ignore_images_links_and_tags():
    md = "See [the docs](http://x.org/a-b) <sup>1</sup> ![Image](data:image/png;base64,AAAA)"
    assert tokens(md, markdown=True) == ["see", "the", "docs", "1"]


def test_coverage_counts_words_with_multiplicity():
    assert coverage("a a b".split(), "a b".split()) == 2 / 3
    assert coverage([], ["x"]) == 1.0


def test_order_is_high_for_same_order_and_low_for_interleaved_columns():
    left = " ".join(sentences(12, seed=1)).split()
    right = " ".join(sentences(12, seed=2)).split()
    ref = left + right
    assert order(ref, ref) == 1.0
    # A converter that reads straight across the page alternates short runs.
    inter = []
    for i in range(0, len(left), 6):
        inter += left[i:i + 6] + right[i:i + 6]
    assert order(ref, inter) < 0.8


def test_order_tolerates_one_moved_block():
    a = " ".join(sentences(3, seed=3)).split()
    b = " ".join(sentences(20, seed=4)).split()
    moved = b[:40] + a + b[40:]  # the abstract placed after the first paragraph
    assert 0.8 < order(a + b, moved) < 1.0


def test_order_is_none_without_enough_anchors():
    assert order("a b c".split(), "a b c".split()) is None


def test_run_together_flags_long_letter_runs_only():
    assert run_together("Overthepastyearrecentlyreleasedtools are here") > 0
    assert run_together("https://example.org/a/very/long/path/that/is/fine ok") == 0


def test_score_page_reports_each_problem():
    ref = " ".join(sentences(10, seed=5))
    ok = score_page(1, ref, ref)
    assert ok.passed and ok.verifiable and ok.coverage == 1.0
    half = score_page(1, ref, ref[: len(ref) // 2])
    assert not half.passed and any("text lost" in p for p in half.problems)
    b64 = score_page(1, ref, ref + " ![x](data:image/png;base64,AAAA)")
    assert any("base64" in p for p in b64.problems)


def test_page_without_text_layer_is_unverifiable_but_not_failed():
    s = score_page(2, "", "<!-- image -->")
    assert s.passed and not s.verifiable


def test_thresholds_are_respected():
    ref = " ".join(sentences(10, seed=6))
    out = ref[: int(len(ref) * 0.9)]
    assert score_page(1, ref, out, Thresholds(min_coverage=0.8)).passed
    assert not score_page(1, ref, out, Thresholds(min_coverage=0.99)).passed


def test_clean_replaces_base64_images_ligatures_and_soft_hyphens():
    md = "Fig ![Image](data:image/png;base64,iVBOR) ﬁnal co­operate  \n\n\n\nend"
    out = clean(md)
    assert IMAGE_PLACEHOLDER in out and "base64" not in out
    assert "final cooperate" in out and "\n\n\n" not in out


def test_missing_lines_skips_present_text_headers_and_page_numbers():
    ref = "Prose that is present here\nResponses 33,662 total\n12\nRunning Header Text"
    md = "Prose that is present here"
    skip = {"running header text"}
    assert missing_lines(ref, md, skip) == ["Responses 33,662 total"]


def test_repeated_lines_finds_running_headers():
    pages = ["Journal of Tests\nbody %d alpha beta" % i for i in range(4)]
    assert "journal of tests" in repeated_lines(pages)
    assert repeated_lines(pages[:2]) == set()


def test_append_recovered_marks_the_block():
    out = append_recovered("Body.", ["Lost label 1"])
    assert MARKER in out and out.endswith("> Lost label 1")
    assert append_recovered("Body.", []) == "Body."


def test_ranges_groups_consecutive_pages():
    assert ranges([5, 1, 2, 3, 7, 8]) == [(1, 3), (5, 5), (7, 8)]


def test_split_pages_reads_marker_pagination():
    md = "\n\n{0}" + "-" * 48 + "\n\nFirst page.\n\n{2}" + "-" * 48 + "\n\nThird page."
    assert split_pages(md) == {1: "First page.", 3: "Third page."}
