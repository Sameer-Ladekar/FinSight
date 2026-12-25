"""
Rate limiting: stop anyone from asking too many questions too fast.

Why? Every question costs AI calls. Gemini's and Groq's free tiers allow only so many per minute and per day.
Without a limit, one person (or a script) could use up the whole quota and FinSight stops for everyone.

Three limits, all "sliding windows" (we count the questions of the LAST 10 minutes / 24 hours):
  - logged out:  10 questions per 10 minutes per internet address (IP)   VISITOR_QUESTIONS_PER_10_MIN
  - logged in:   30 questions per 10 minutes per email                   USER_QUESTIONS_PER_10_MIN
  - everyone:    300 questions per 24 hours in total                     DAILY_QUESTION_CAP

The counts live in this program's memory ("per instance"). Cloud Run may run up to 2 copies of the API,
each with its own counts, so in the worst case the real limits are 2x. That's fine for us; big sites keep
the counts in a shared store like Redis instead. A restart also resets them.
"""

import threading
import time
from collections import deque

from finsight.config import Settings

TEN_MINUTES = 10 * 60
ONE_DAY = 24 * 60 * 60


class RateLimiter:
    def __init__(self, limit, window_seconds):
        self.limit = limit
        self.window = window_seconds
        self.times = {}                 # key -> deque of the times (in seconds) of its recent requests
        self.lock = threading.Lock()    # several requests can arrive at once; only one may change the counts

    def wait_time(self, key, now=None, count=True):
        """
        Returns 0 if `key` may make one more request (and counts it, if count=True),
        otherwise how many seconds until it may. A refused request is NOT counted, so waiting really helps.
        """
        now = time.monotonic() if now is None else now   # monotonic: a clock that never jumps back
        with self.lock:
            recent = self.times.setdefault(key, deque())
            while recent and recent[0] <= now - self.window:   # forget requests older than the window
                recent.popleft()
            if len(recent) >= self.limit:
                if not recent:                                  # limit 0: never allowed
                    return self.window
                return int(recent[0] + self.window - now) + 1  # when the oldest one leaves the window
            if count:
                recent.append(now)
            return 0


def client_ip(headers, fallback):
    """
    The visitor's internet address. On Cloud Run, Google's front end puts it in the X-Forwarded-For header.
    Anyone can SEND their own X-Forwarded-For with a made-up address, e.g. "1.2.3.4". Google doesn't remove it,
    it ADDS the real address at the end:
        X-Forwarded-For: 1.2.3.4, 203.0.113.7      <- 1.2.3.4 is forged, 203.0.113.7 was added by Google
    So we trust only the LAST entry: the first ones can be anything the caller wants (a new fake address on
    every request would dodge the per-IP limit). Locally there's no such header: use the direct connection.
    (Check what Cloud Run really sends with GET /client-ip, see api.py.)
    """
    forwarded = headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[-1].strip()
    return fallback or "unknown"


# ---------------------------------------------------------------------------
# The limits for questions, shared by the website's API and the MCP server.
# ---------------------------------------------------------------------------
_settings = Settings()
visitors = RateLimiter(_settings.visitor_questions_per_10_min, TEN_MINUTES)
users = RateLimiter(_settings.user_questions_per_10_min, TEN_MINUTES)
daily = RateLimiter(_settings.daily_question_cap, ONE_DAY)


def question_wait_time(email=None, ip=None):
    """
    0 = go ahead (and the question is counted). Otherwise: seconds to wait.
    Logged in -> limited by email (30 / 10 min). Logged out -> by IP (10 / 10 min). Everyone -> 300 / day.
    """
    # 1. Is the site's daily cap reached? (Only peek here: count=False.)
    wait = daily.wait_time("everyone", count=False)
    if wait:
        return wait
    # 2. The person's own limit (this one counts the question).
    wait = users.wait_time(email) if email else visitors.wait_time(ip or "unknown")
    if wait:
        return wait
    # 3. Allowed: count it for the daily cap too.
    daily.wait_time("everyone")
    return 0


def too_many_message(wait):
    # A friendly message: "2 minutes" reads better than "117 seconds".
    if wait >= 3600:
        when = f"about {round(wait / 3600)} hour(s)"
    elif wait >= 60:
        when = f"about {round(wait / 60)} minute(s)"
    else:
        when = f"{wait} seconds"
    return f"You've asked a lot of questions in a short time. Please try again in {when}."
