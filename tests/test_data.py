"""The transcribed deal data hangs together."""

import pytest

from clo_admin.terms import RATED


def test_notes_add_up(deal):
    assert sum(deal.notes[c].principal for c in RATED) == 273_000_000
    assert deal.notes["Sub"].principal == 26_280_000
    assert [deal.notes[c].deferrable for c in RATED] == [False, False, True, True, True, True]


def test_waterfalls_are_in_clause_order(deal):
    letters = list("ABCDEFGHIJKLMNOPQRSTUVWXYZ") + ["AA", "BB", "CC", "DD", "EE", "FF", "GG", "HH"]
    assert list(deal.interest_steps["clause"]) == letters
    assert list(deal.principal_steps["clause"]) == list("ABCDEFGHIJKLMNOPQRSTUVWX")


def test_matrices_have_the_published_shape(deal):
    assert deal.moodys_matrix.shape == (19, 18)
    assert deal.moodys_matrix.loc[0.042, 40] == 2881 and deal.moodys_matrix.loc[0.044, 40] == 2948
    assert deal.fitch_matrices["A"].loc[0.042, 26] == pytest.approx(0.627)
    assert (deal.moodys_matrix.max().max() == 3350)


def test_coverage_levels(deal):
    pv = deal.coverage[deal.coverage["kind"] == "par_value"].set_index("test")["required"]
    assert list(pv) == [1.3085, 1.2174, 1.1430, 1.0786, 1.0589]


def test_diversity_table_runs_to_five(tables):
    d = tables.diversity
    assert d["unit_score"].is_monotonic_increasing and d["diversity_score"].is_monotonic_increasing
    assert d.iloc[-1].tolist() == [19.95, 5.0]


def test_book_is_made_up_but_complete():
    from clo_admin.portfolio import load_book

    book = load_book()
    assert book.positions["position_id"].is_unique
    assert set(book.notices["position_id"]) <= set(book.positions["position_id"])
    assert set(book.trades["position_id"]) <= set(book.positions["position_id"])
    assert len(book.planted) == 10
