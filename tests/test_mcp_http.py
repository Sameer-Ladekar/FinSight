"""
MCP over HTTP (phase 2): the /mcp address on our API, behind an API key.

We talk to it the way an AI app does over the internet: a POST request with a JSON-RPC message
({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) and the key in the Authorization header.
TestClient runs the whole API in memory, so nothing goes online. The key is a fake one (see conftest.py).
"""

import pytest
from fastapi.testclient import TestClient

from finsight import mcp_server
from finsight.api import app
from finsight.links import filing_url

KEY = "test-mcp-key-for-pytest-only"
HEADERS = {
    "Accept": "application/json, text/event-stream",   # MCP clients must say they accept both
    "Content-Type": "application/json",
}


@pytest.fixture(scope="module")
def client():
    # "with" starts the API's lifespan (which starts the MCP session manager) and stops it at the end.
    # scope="module": one API for all tests in this file (the MCP part can only be started once).
    with TestClient(app) as test_client:
        yield test_client


def rpc(client, method, params=None, key=KEY):
    # Send one MCP message. key=None sends no Authorization header at all.
    headers = dict(HEADERS)
    if key is not None:
        headers["Authorization"] = f"Bearer {key}"
    message = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    return client.post("/mcp", headers=headers, json=message)


# --- the key check ---
def test_no_key_is_refused(client):
    response = rpc(client, "tools/list", key=None)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_wrong_key_is_refused(client):
    assert rpc(client, "tools/list", key="guess").status_code == 401


def test_no_key_configured_switches_mcp_off(client, monkeypatch):
    # Pretend no key is set: the gatekeeper then reads settings with mcp_api_key = None.
    real_settings = mcp_server.Settings()
    monkeypatch.setattr(mcp_server, "Settings", lambda: real_settings.model_copy(update={"mcp_api_key": None}))
    assert rpc(client, "tools/list").status_code == 503


def test_the_rest_of_the_api_needs_no_key(client):
    assert client.get("/health").json() == {"status": "ok"}


# --- MCP itself ---
def test_list_tools_with_the_right_key(client):
    response = rpc(client, "tools/list")
    assert response.status_code == 200
    names = sorted(tool["name"] for tool in response.json()["result"]["tools"])
    assert names == ["ask_finsight", "list_filings", "search_filings"]


def test_call_a_tool_over_http(client):
    response = rpc(client, "tools/call", {"name": "list_filings", "arguments": {}})
    filings = response.json()["result"]["structuredContent"]["result"]
    assert len(filings) == 10


def test_bad_input_comes_back_as_a_tool_error(client):
    response = rpc(client, "tools/call", {"name": "search_filings", "arguments": {"question": "revenue", "company": "Google"}})
    result = response.json()["result"]
    assert result["isError"] is True
    assert "Unknown company" in result["content"][0]["text"]


# --- links: the website and MCP open the same PDF page ---
def test_links_are_the_same_as_the_website():
    # A filing whose official address IS a PDF: link straight to the company's website.
    assert filing_url("INFY", "Q2 FY27", 7).startswith("https://www.infosys.com/")
    assert filing_url("INFY", "Q2 FY27", 7).endswith(".pdf#page=7")
    # Otherwise: our own copy. The website gets a short link, MCP the full address.
    assert filing_url("TCS", "Q2 FY27", 1) == "/filings/tcs_q2fy27_press_inr.pdf#page=1"
    assert mcp_server.pdf_link("TCS", "Q2 FY27", 1) == \
        "https://finsight-api-f5adli3wya-el.a.run.app/filings/tcs_q2fy27_press_inr.pdf#page=1"
