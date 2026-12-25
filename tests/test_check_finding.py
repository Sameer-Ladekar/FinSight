"""check_finding: the multi-agent critic's test for one number a researcher found."""

from finsight.agents import check_finding

# One page, as the database returns it: (ticker, quarter, page number, text)
PAGE_ROW = ("TCS", "Q2 FY27", 7, "Revenue ₹73,188 crore, up 4.2% YoY. Operating margin 24.5%.")


def test_good_finding_passes():
    assert check_finding("73,188", "₹ crore", "Revenue ₹73,188 crore", 7, PAGE_ROW, "revenue") is None


def test_nothing_found():
    assert check_finding(None, None, None, None, None, "revenue") == "the previous attempt found nothing"


def test_page_that_was_not_given():
    assert "not one of the pages given" in check_finding("73,188", "₹ crore", "x", 99, None, "revenue")


def test_number_not_on_the_page():
    assert "was not found on page 7" in check_finding("80,000", "₹ crore", "80,000", 7, PAGE_ROW, "revenue")


def test_quote_must_contain_the_number():
    assert "quote" in check_finding("73,188", "₹ crore", "Revenue was strong", 7, PAGE_ROW, "revenue")


def test_revenue_cannot_be_a_percentage():
    # 4.2% is a growth rate, not the revenue itself.
    assert "percentage" in check_finding("4.2", "%", "up 4.2% YoY", 7, PAGE_ROW, "revenue")


def test_margin_must_be_a_percentage():
    assert "must be one" in check_finding("73,188", "₹ crore", "₹73,188", 7, PAGE_ROW, "operating margin")
    assert check_finding("24.5", "%", "Operating margin 24.5%", 7, PAGE_ROW, "operating margin") is None
