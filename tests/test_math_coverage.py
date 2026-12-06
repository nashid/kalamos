"""A formula written as LaTeX must count as the same words as its text layer."""
from kalamos.checks import Thresholds, score_page

PROSE = ("We therefore obtain a collection of toric supervarieties which are not "
         "equivariantly isomorphic, and many of them are isomorphic via toric morphisms. ")


def test_subscripted_symbols_match_the_text_layer():
    ref = PROSE + "the ray ρi must be decorated by a subspace Vρi such that Vρi ⊆ Cxi and a1x1 + anxn"
    md = PROSE + (r"the ray $\rho_{i}$ must be decorated by a subspace $V_{\rho_i}$ such that "
                  r"$V_{\rho_i}\subseteq \mathbb{C}x_{i}$ and $a_1 x_1 + a_n x_n$")
    s = score_page(1, ref, md)
    assert s.coverage == 1.0, s.missing


def test_display_math_with_spaced_tokens_matches():
    ref = PROSE + "C[t1 , ..., tn , t1 ξ1 , ..., tn ξn ]"
    md = PROSE + "$$\n\\mathbb {C} [ t _ {1}, \\dots , t _ {n}, t _ {1} \\xi_ {1}, \\dots , t _ {n} \\xi_ {n} ]\n$$"
    assert score_page(1, ref, md).coverage == 1.0


def test_words_inside_text_commands_stay_separate():
    ref = PROSE + "where the loss is minimal for every batch"
    md = PROSE + r"where $\text{the loss is minimal}$ for every batch"
    assert score_page(1, ref, md).coverage == 1.0


def test_a_dropped_formula_is_still_lost():
    # rendering math must not hide a formula that the engine never wrote
    ref = PROSE + " ".join("Vρ%d = Cθ%d" % (i, i) for i in range(30))
    s = score_page(1, ref, PROSE)
    assert s.coverage < Thresholds().min_coverage


def test_a_wrong_subscript_is_not_a_match():
    ref = PROSE * 3 + " ".join("x%d" % i for i in range(1, 40))
    md = PROSE * 3 + " ".join("$x_{%d}$" % (i + 1) for i in range(1, 40))
    assert score_page(1, ref, md).coverage < 1.0
