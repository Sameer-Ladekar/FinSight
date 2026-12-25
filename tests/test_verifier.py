"""The number verifier: every number in an answer must be printed on a page the answer cites."""

from finsight.graph import REFUSAL, find_citations, find_numbers, is_answer_ok, is_number_on_page, verify

PAGE = "Revenue from operations ₹73,188 crore, up 1.3% QoQ. Operating margin 24.5%."


def test_number_found_with_or_without_commas():
    assert is_number_on_page("73,188", PAGE)
    assert is_number_on_page("73188", PAGE)      # commas are ignored on both sides


def test_number_not_on_page():
    assert not is_number_on_page("99,999", PAGE)


def test_find_citations_handles_several_sources_and_pages():
    answer = "Up [TCS Q1 FY27, page 1; TCS Q2 FY27, page 9] and [HCLTECH Q2 FY27, pages 6 and 7]"
    assert find_citations(answer) == [
        ("TCS", "Q1 FY27", 1), ("TCS", "Q2 FY27", 9), ("HCLTECH", "Q2 FY27", 6), ("HCLTECH", "Q2 FY27", 7),
    ]


def test_find_numbers_skips_citations_and_quarter_names():
    # "Q2", "FY27" and the page number inside [...] are not numbers we need to check.
    assert find_numbers("TCS revenue in Q2 FY27 was ₹73,188 crore [TCS Q2 FY27, page 1].") == ["73,188"]


def test_verify_accepts_a_number_on_the_cited_page():
    state = {
        "answer": "TCS revenue was ₹73,188 crore [TCS Q2 FY27, page 1].",
        "pages": [("TCS", "Q2 FY27", 1, PAGE)],
    }
    assert verify(state)["unverified_numbers"] == []


def test_verify_flags_a_made_up_number():
    state = {
        "answer": "TCS revenue was ₹80,000 crore [TCS Q2 FY27, page 1].",
        "pages": [("TCS", "Q2 FY27", 1, PAGE)],
    }
    assert verify(state)["unverified_numbers"] == ["80,000"]


def test_verify_trusts_numbers_our_code_calculated():
    state = {
        "answer": "Revenue grew 1.3% [TCS Q2 FY27, page 2].",     # page 2 isn't given, but 1.3 is ours
        "pages": [("TCS", "Q2 FY27", 1, PAGE)],
        "computed_numbers": ["1.3"],
    }
    assert verify(state)["unverified_numbers"] == []


def test_answer_without_a_citation_is_retried_then_refused():
    state = {"answer": "Revenue was big.", "unverified_numbers": [], "tries": 1}
    assert is_answer_ok(state) == "try again"
    assert is_answer_ok({**state, "tries": 2}) == "no"
    assert is_answer_ok({**state, "answer": REFUSAL}) == "yes"   # an honest "I couldn't find it" is fine
