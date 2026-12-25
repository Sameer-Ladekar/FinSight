"""Rate limiting: too many questions -> "please try again later" (HTTP 429), without calling the AI."""

from fastapi.testclient import TestClient

from finsight import mcp_server, ratelimit
from finsight.ratelimit import ONE_DAY, TEN_MINUTES, RateLimiter, client_ip, too_many_message


# --- the limiter itself (we pass our own clock, `now`, so the tests don't have to wait 10 minutes) ---
def test_allows_up_to_the_limit_then_says_how_long_to_wait():
    limiter = RateLimiter(limit=2, window_seconds=TEN_MINUTES)
    assert limiter.wait_time("ip1", now=0) == 0
    assert limiter.wait_time("ip1", now=100) == 0
    assert limiter.wait_time("ip1", now=200) == 401      # the first question leaves the window at second 600


def test_old_questions_leave_the_window():
    limiter = RateLimiter(limit=1, window_seconds=TEN_MINUTES)
    assert limiter.wait_time("ip1", now=0) == 0
    assert limiter.wait_time("ip1", now=300) > 0
    assert limiter.wait_time("ip1", now=601) == 0        # 10 minutes later it's allowed again


def test_each_visitor_has_their_own_count():
    limiter = RateLimiter(limit=1, window_seconds=TEN_MINUTES)
    assert limiter.wait_time("ip1", now=0) == 0
    assert limiter.wait_time("ip2", now=0) == 0


def test_client_ip_uses_the_last_forwarded_address():
    # Google's front end adds the real address at the END.
    assert client_ip({"x-forwarded-for": "203.0.113.7"}, "10.0.0.1") == "203.0.113.7"
    assert client_ip({}, "127.0.0.1") == "127.0.0.1"     # locally: no header, use the direct connection


def test_forged_header_cannot_dodge_the_limit():
    # A script sends a NEW fake first address every time; Google appends the same real address each time.
    ratelimit.visitors = RateLimiter(2, TEN_MINUTES)
    waits = []
    for fake in ["1.1.1.1", "2.2.2.2", "3.3.3.3"]:
        ip = client_ip({"x-forwarded-for": f"{fake}, 203.0.113.7"}, "10.0.0.1")
        assert ip == "203.0.113.7"                       # the forged part is ignored
        waits.append(ratelimit.question_wait_time(ip=ip))
    assert waits[:2] == [0, 0] and waits[2] > 0          # still limited after 2


def test_forged_header_over_the_api(monkeypatch):
    from finsight import api
    ratelimit.visitors = RateLimiter(1, TEN_MINUTES)
    monkeypatch.setattr(api.graph, "stream", lambda *a, **k: iter([]))   # no AI
    client = TestClient(api.app)
    first = client.post("/ask/stream", json={"question": "What was TCS revenue?"},
                        headers={"X-Forwarded-For": "1.1.1.1, 203.0.113.7"})
    forged = client.post("/ask/stream", json={"question": "What was TCS revenue?"},
                         headers={"X-Forwarded-For": "9.9.9.9, 203.0.113.7"})
    assert first.status_code == 200
    assert forged.status_code == 429                     # a different fake address, but the same real one
    seen = client.get("/client-ip", headers={"X-Forwarded-For": "9.9.9.9, 203.0.113.7"}).json()
    assert seen == {"ip": "203.0.113.7", "x_forwarded_for": "9.9.9.9, 203.0.113.7"}


# --- the three limits ---
def test_visitors_get_10_per_10_minutes():
    results = [ratelimit.question_wait_time(ip="1.2.3.4") for _ in range(11)]
    assert results[:10] == [0] * 10 and results[10] > 0


def test_signed_in_users_get_30_per_10_minutes():
    results = [ratelimit.question_wait_time(email="sam@example.com") for _ in range(31)]
    assert results[:30] == [0] * 30 and results[30] > 0


def test_daily_cap_stops_everyone():
    ratelimit.daily = RateLimiter(2, ONE_DAY)
    assert ratelimit.question_wait_time(ip="1.1.1.1") == 0
    assert ratelimit.question_wait_time(email="a@example.com") == 0
    assert ratelimit.question_wait_time(ip="9.9.9.9") > 0      # a brand-new visitor, but the day's cap is used up


def test_friendly_message():
    assert too_many_message(30) == "You've asked a lot of questions in a short time. Please try again in 30 seconds."
    assert "about 5 minute(s)" in too_many_message(300)


# --- the website's API: 429 + Retry-After, and the AI is never called ---
def test_ask_stream_answers_429_when_asking_too_often(monkeypatch):
    from finsight import api

    def no_ai(*args, **kwargs):
        raise AssertionError("the AI must not be called")

    monkeypatch.setattr(api.graph, "stream", no_ai)
    ratelimit.visitors = RateLimiter(0, TEN_MINUTES)            # this visitor has no questions left

    response = TestClient(api.app).post("/ask/stream", json={"question": "What was TCS revenue?"})
    assert response.status_code == 429
    assert int(response.headers["retry-after"]) > 0
    assert "Please try again in" in response.json()["detail"]


# --- MCP: ask_finsight is limited too ---
def test_mcp_ask_finsight_is_rate_limited(monkeypatch):
    monkeypatch.setattr(mcp_server, "get_graph", lambda: (_ for _ in ()).throw(AssertionError("AI was called")))
    ratelimit.users = RateLimiter(0, TEN_MINUTES)
    try:
        mcp_server.ask_finsight("What was TCS revenue?")
        raise AssertionError("expected a ToolError")
    except mcp_server.ToolError as error:
        assert "Please try again in" in str(error) and "Retry after" in str(error)
