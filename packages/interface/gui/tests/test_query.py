import pytest

from sillongui.query import QuerySyntaxError, parse_query


def test_plain_words_are_a_filter_not_a_query():
    query = parse_query("eighp  failed")
    assert not query.is_query
    assert query.words == ["eighp", "failed"]


def test_conditions_become_query_runs_arguments():
    query = parse_query("lr=0.1 optimizer!=adam param.k>=10 meta.sillon.language=python")
    criteria = query.criteria
    assert criteria["parameters"]["lr"] == 0.1  # a literal: equality, as the CLI does
    assert not criteria["parameters"]["optimizer"]("adam")
    assert criteria["parameters"]["optimizer"]("sgd")
    assert criteria["parameters"]["k"](10) and not criteria["parameters"]["k"](9)
    assert criteria["metadata"]["sillon.language"] == "python"


def test_comparisons_say_no_rather_than_raise_on_odd_values():
    lt = parse_query("lr<0.1").criteria["parameters"]["lr"]
    assert lt(0.05) and not lt(0.2)
    assert not lt("adam")  # a string where a number was expected
    assert not lt([1, 2])


def test_contains_is_case_insensitive():
    has = parse_query("optimizer~AD").criteria["parameters"]["optimizer"]
    assert has("adam") and not has("sgd")


def test_keywords():
    criteria = parse_query(
        "tag:a tag:b status:Success after:2026-09-01 before:2026-10-01 "
        "has:eigvec has:param.lr has:artifact.plot"
    ).criteria
    assert criteria["has_tag"] == ["a", "b"]
    assert criteria["fields"]["status"]("SUCCESS")  # case does not matter
    assert criteria["after"] == "2026-09-01" and criteria["before"] == "2026-10-01"
    assert criteria["has_result"] == ["eigvec"]
    assert criteria["has_parameter"] == ["lr"]
    assert criteria["has_artifact"] == ["plot"]


def test_result_and_analysis_conditions_are_kept_apart():
    criteria = parse_query("result.score<0.3 analysis.r2>0.9").criteria
    assert criteria["results"]["score"](0.25)
    assert criteria["analyses"]["r2"](0.95)


def test_quoted_values_keep_their_spaces():
    query = parse_query('note~"two words" first')
    assert query.criteria["parameters"]["note"]("has Two Words in it")
    assert query.words == ["first"]


@pytest.mark.parametrize(
    "text, message",
    [
        ("lr>", "needs a value"),
        ("tag:", "needs a value"),
        ("lr>adam", "compares numbers"),
        ("after:yesterday", "YYYY-MM-DD"),
        ('note~"open', "quotation"),
    ],
)
def test_bad_terms_say_what_is_wrong(text, message):
    with pytest.raises(QuerySyntaxError, match=message):
        parse_query(text)
