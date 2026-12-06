"""Numbers that a page loses or changes. Word coverage barely moves when one
figure goes missing, yet that figure is what a reader extracts. Written to fail
first; the failure mode is reported in NameetP/pdfmux#41."""
from kalamos.checks import score_page

from conftest import sentences

PROSE = sentences(20, seed=700)


def page(*extra):
    return "\n".join(PROSE[:10] + list(extra) + PROSE[10:])


def test_one_dropped_figure_fails_the_page_although_coverage_is_high():
    ref = page("Total revenue was 1,348,243,150 dollars in the year.")
    out = page("Total revenue was dollars in the year.")
    s = score_page(1, ref, out)
    assert s.coverage > 0.95
    assert not s.passed and any("number" in p for p in s.problems), s.problems


def test_a_changed_value_fails_the_page():
    ref = page("The model reached an accuracy of 0.85 on the test split.")
    out = page("The model reached an accuracy of 0.58 on the test split.")
    s = score_page(1, ref, out)
    assert not s.passed, s.as_dict()


def test_a_digit_dropped_from_a_table_cell_fails_the_page():
    ref = page("Precision 91.27 Recall 88.40 F1 89.81")
    out = page("| Precision | Recall | F1 |\n|---|---|---|\n| 91.2 | 88.40 | 89.81 |")
    assert not score_page(1, ref, out).passed


def test_number_formats_that_mean_the_same_value_pass():
    ref = page("Revenue 1,348,243,150.00 and a ratio of 0.50 over 12,000 runs.")
    out = page("Revenue 1348243150 and a ratio of 0.5 over 12000 runs.")
    s = score_page(1, ref, out)
    assert s.passed, s.as_dict()


def test_numbers_inside_latex_count_as_present():
    ref = page("The difference was significant with p = 0.003 and d = 1.42 overall.")
    out = page("The difference was significant with $p = 0.003$ and $d = 1.42$ overall.")
    s = score_page(1, ref, out)
    assert s.passed, s.as_dict()


def test_page_numbers_years_and_small_counts_do_not_need_to_survive():
    """Short integers are page numbers, list indices and years in headers;
    word coverage already accounts for them."""
    ref = page("See Section 3 and Table 12 from 2026.")
    out = page("See Section and Table from.")
    s = score_page(1, ref, out)
    assert not any("number" in p for p in s.problems), s.problems


def test_digits_spaced_out_inside_latex_still_count():
    """Seen in real marker output: $8 . 1 \\%$ and dropout $= 0 . 0 5$."""
    ref = page("S rises from 8.1% to 15.1% with dropout = 0.05 and r = 16 over 1,024 runs.")
    out = page("S rises from $8 . 1 \\%$ to $1 5 . 1 \\%$ with dropout $= 0 . 0 5$ and $r = 1 6$ over $1 , 0 2 4$ runs.")
    s = score_page(1, ref, out)
    assert not s.missing_numbers, s.missing_numbers


def test_spaces_outside_latex_are_not_joined():
    """Two separate values in prose must not merge into one."""
    ref2 = page("Values 1234 and 5678 were recorded.")
    out2 = page("Values 12345678 were recorded.")
    assert score_page(1, ref2, out2).missing_numbers == ["1234", "5678"]
