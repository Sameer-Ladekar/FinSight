"""
Shared setup for all tests. pytest runs this file first, automatically.

The tests must work OFFLINE: no Gemini, no Groq, no Neon database, no model downloads.
So before any FinSight code is imported we:
  1. set fake settings, so Settings() doesn't need a real .env (on GitHub there is none), and
  2. replace finsight.embed with a fake one, because the real one loads two AI models
     (~200 MB) the moment it is imported. The functions we test never use them.
"""

import os
import sys
import types

# 1. Fake settings. These win over the .env file, so even on your laptop the tests use these.
os.environ["DATABASE_URL"] = "postgresql://test:test@localhost:1/none"   # port 1: nothing there, so never used
os.environ["GOOGLE_API_KEY"] = "fake-google-key"
os.environ["GROQ_API_KEY"] = "fake-groq-key"
os.environ["AUTH_API_SECRET"] = "test-secret-for-pytest-only-0123456789"
os.environ["MCP_API_KEY"] = "test-mcp-key-for-pytest-only"
os.environ["ALLOWED_ORIGINS"] = "http://localhost:3000"
os.environ["LANGSMITH_TRACING"] = "false"                                  # don't send traces anywhere

# 2. A fake finsight.embed with the two functions graph.py imports.
fake_embed = types.ModuleType("finsight.embed")
fake_embed.semantic_search = lambda *args, **kwargs: []
fake_embed.rerank = lambda question, pages, keep=3: pages[:keep]
sys.modules["finsight.embed"] = fake_embed


# 3. Fresh rate-limit counts for every test, so one test's questions never block the next test.
import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_rate_limits():
    from finsight import mcp_server, ratelimit
    ratelimit.visitors = ratelimit.RateLimiter(10, ratelimit.TEN_MINUTES)
    ratelimit.users = ratelimit.RateLimiter(30, ratelimit.TEN_MINUTES)
    ratelimit.daily = ratelimit.RateLimiter(300, ratelimit.ONE_DAY)
    mcp_server.mcp_http_limiter = ratelimit.RateLimiter(60, 60)
