"""The maths our own code does (never the AI): unit conversion, formatting, growth, rankings."""

from finsight.agents import calculate, format_value, percent_change, to_crore


# --- to_crore: 1 crore = 10 million, 1 billion = 100 crore ---
def test_to_crore_from_million_billion_and_crore():
    assert to_crore("247,527", "₹ million") == 24752.7
    assert to_crore("2.5", "INR bn") == 250.0
    assert to_crore("72,275", "Rs. Crores") == 72275.0     # different spellings of the same unit


def test_to_crore_refuses_units_it_does_not_know():
    assert to_crore("24.5", "%") is None
    assert to_crore("3,724", "$ million") is None           # US dollars: we don't convert currencies


# --- format_value: how a number is shown ---
def test_format_value():
    assert format_value("72,275", "₹ crore") == "₹72,275 crore"
    assert format_value("3,724", "USD mn") == "$3,724 million"
    assert format_value("24.0", "percent") == "24.0%"


# --- percent_change ---
def test_percent_change():
    assert percent_change(72275, 73188) == 1.3
    assert percent_change(200, 150) == -25.0
    assert percent_change(0, 10) is None                    # growth from zero has no percentage


# --- calculate: growth and rankings from checked facts ---
def fact(ticker, quarter, value, unit, verified=True):
    return {"ticker": ticker, "quarter": quarter, "value": value, "unit": unit, "page": 1, "verified": verified}


def test_calculate_growth_for_one_company():
    facts = [fact("TCS", "Q1 FY27", "72,275", "₹ crore"), fact("TCS", "Q2 FY27", "73,188", "₹ crore")]
    lines, numbers = calculate(facts, "revenue")
    assert "TCS: revenue changed by +1.3% from Q1 FY27 to Q2 FY27 (calculated)." in lines
    assert numbers == ["1.3"]


def test_calculate_margin_change_is_in_percentage_points():
    facts = [fact("INFY", "Q1 FY27", "21.0", "%"), fact("INFY", "Q2 FY27", "21.5", "%")]
    lines, _ = calculate(facts, "operating margin")
    assert "percentage points" in lines[0] and "+0.5" in lines[0]


def test_calculate_ranks_mixed_units_in_crore_and_names_only_converted_ones():
    facts = [fact("TCS", "Q2 FY27", "73,188", "₹ crore"), fact("WIPRO", "Q2 FY27", "247,527", "₹ million")]
    lines, numbers = calculate(facts, "revenue")
    assert lines[0].startswith("Q2 FY27: ranking by revenue, highest first: TCS")
    assert "₹24,752.7 crore, converted from ₹247,527 million" in lines[0]
    assert "WIPRO. All other values are exactly as reported." in lines[1]
    assert "24,752.7" in numbers                            # so the verifier trusts this number


def test_calculate_names_no_winner_when_a_number_is_missing():
    facts = [fact("TCS", "Q2 FY27", "73,188", "₹ crore"), fact("INFY", "Q2 FY27", None, None, verified=False)]
    lines, _ = calculate(facts, "revenue")
    assert "no ranking, because INFY is missing" in lines[0]
