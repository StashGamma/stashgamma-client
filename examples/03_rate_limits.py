"""03 - Know your quota, and back off properly.

Every response carries X-RateLimit-* headers (parsed into res.rate_limit). A 429 carries Retry-After.
The client sleeps for short waits and raises RateLimitError for long ones, so a script never hangs for
an hour. get_api_usage over MCP is free: it does not count against the quota.
"""
from stashgamma import RateLimitError, StashGammaClient, session

with session() as s:
    print(f"mode: {s.mode}")
    r = s.rest.eod("QQQ", "2026-12-01", "2026-12-28")
    rl = r.rate_limit
    print(f"plan={rl['plan']}  left this hour={rl['remaining_hour']}/{rl['limit_hour']}  day={rl['remaining_day']}  week={rl['remaining_week']}")

    usage = s.mcp.usage()
    print("via MCP get_api_usage:", usage["remaining"])

    if s.demo:  # the demo server can make a 429 on demand; the live one only when you really hit a limit
        strict = StashGammaClient(s.rest.api_key, base_url=s.rest.base_url, max_retries=0)
        try:
            strict.eod("RATELIMIT")
        except RateLimitError as e:
            print(f"\nRateLimitError: wait {e.retry_after}s ({e})")
