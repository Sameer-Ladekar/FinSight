"""
The MCP server (src/finsight/mcp_server.py), tested like a real AI app would use it:
an MCP Client connects to the server (in memory, no separate program) and calls its tools.

Nothing goes online: the database search and the AI are replaced by fakes (monkeypatch).
The tools are "async" (MCP talks in async), so these tests use anyio's pytest plugin.
"""

import pytest

from mcp import Client

from finsight import mcp_server
from finsight.graph import REFUSAL

pytestmark = pytest.mark.anyio          # every test in this file is async


@pytest.fixture
def anyio_backend():
    return "asyncio"                    # run the async tests with Python's built-in asyncio


# A fake page, in the same shape the real search returns: (ticker, quarter, page number, text)
FAKE_PAGE = ("TCS", "Q2 FY27", 1, "Revenue from operations ₹73,188 crore. " + "x" * 1000)


async def call(tool, arguments=None):
    # Connect a client to our server and call one tool. Returns the MCP result.
    async with Client(mcp_server.server) as client:
        return await client.call_tool(tool, arguments or {})


def text_of(result):
    return result.content[0].text


async def test_the_three_tools_are_listed():
    async with Client(mcp_server.server) as client:
        names = sorted(tool.name for tool in (await client.list_tools()).tools)
    assert names == ["ask_finsight", "list_filings", "search_filings"]


async def test_list_filings_has_all_ten_filings():
    result = await call("list_filings")
    assert not result.is_error
    filings = result.structured_content["result"]
    assert len(filings) == 10
    tcs = next(f for f in filings if f["company"] == "TCS" and f["quarter"] == "Q2 FY27")
    assert tcs["source"] == "https://www.tcs.com"              # the official page
    assert tcs["pdf"].endswith("/filings/tcs_q2fy27_press_inr.pdf#page=1")   # our copy of the PDF


async def test_search_filings_returns_citations(monkeypatch):
    seen = {}

    def fake_retrieve(state):
        seen.update(state)              # remember what the tool asked for
        return {"pages": [FAKE_PAGE]}

    monkeypatch.setattr(mcp_server, "retrieve", fake_retrieve)
    result = await call("search_filings", {"question": "TCS revenue", "company": "Tata Consultancy", "quarter": "q2fy27"})

    assert not result.is_error
    assert seen["companies"] == ["TCS"] and seen["quarters"] == ["Q2 FY27"]   # name and quarter were cleaned up
    page = result.structured_content["result"][0]
    assert page["citation"] == "[TCS Q2 FY27, page 1]"
    assert len(page["text"]) == mcp_server.SNIPPET_LENGTH                      # long pages are shortened
    assert page["url"].startswith("https://") and page["url"].endswith("#page=1")   # a full link, at the page


@pytest.mark.parametrize("arguments, message", [
    ({"question": "TCS revenue", "company": "Google"}, "Unknown company"),
    ({"question": "TCS revenue", "company": "TCS", "quarter": "Q4 FY30"}, "Unknown quarter"),
    ({"question": "TCS revenue", "company": "TCS", "limit": 50}, "limit must be between"),
    ({"question": "hi", "company": "TCS"}, "at least 3 characters"),
    ({"question": "x" * 600, "company": "TCS"}, "too long"),
])
async def test_search_filings_rejects_bad_input(monkeypatch, arguments, message):
    monkeypatch.setattr(mcp_server, "retrieve", lambda state: pytest.fail("should not search"))
    result = await call("search_filings", arguments)
    assert result.is_error
    assert message in text_of(result)


async def test_ask_finsight_returns_answer_and_sources(monkeypatch):
    class FakeGraph:
        def invoke(self, state):
            print("Gemini is busy...")   # old code prints like this: it must NOT break the server
            return {"answer": "TCS revenue was ₹73,188 crore [TCS Q2 FY27, page 1].", "model": "fake-model"}

    monkeypatch.setattr(mcp_server, "get_graph", lambda: FakeGraph())
    result = await call("ask_finsight", {"question": "What was TCS revenue in Q2 FY27?"})

    assert not result.is_error
    data = result.structured_content
    assert data["refused"] is False
    assert data["sources"] == [{
        "citation": "[TCS Q2 FY27, page 1]",
        "url": "https://finsight-api-f5adli3wya-el.a.run.app/filings/tcs_q2fy27_press_inr.pdf#page=1",
    }]
    assert data["model"] == "fake-model"


async def test_ask_finsight_marks_a_refusal(monkeypatch):
    class FakeGraph:
        def invoke(self, state):
            return {"answer": REFUSAL, "model": None}

    monkeypatch.setattr(mcp_server, "get_graph", lambda: FakeGraph())
    result = await call("ask_finsight", {"question": "What was TCS revenue in Q4 FY30?"})
    assert result.structured_content["refused"] is True
    assert result.structured_content["sources"] == []


async def test_ask_finsight_rejects_an_empty_question():
    result = await call("ask_finsight", {"question": "   "})
    assert result.is_error
    assert "at least 3 characters" in text_of(result)
