import os
import unittest
from unittest.mock import patch

from core.rate_limit import FixedWindowRateLimiter


class RateLimitTests(unittest.TestCase):
    def test_rejects_requests_after_configured_limit(self):
        limiter = FixedWindowRateLimiter()
        with patch.dict(os.environ, {"PUBLIC_RATE_LIMIT_PER_MINUTE": "2"}, clear=False):
            self.assertTrue(limiter.check("client-a")[0])
            self.assertTrue(limiter.check("client-a")[0])
            allowed, remaining, retry_after = limiter.check("client-a")
        self.assertFalse(allowed)
        self.assertEqual(remaining, 0)
        self.assertGreaterEqual(retry_after, 1)

    def test_tracks_clients_independently(self):
        limiter = FixedWindowRateLimiter()
        with patch.dict(os.environ, {"PUBLIC_RATE_LIMIT_PER_MINUTE": "1"}, clear=False):
            self.assertTrue(limiter.check("client-a")[0])
            self.assertTrue(limiter.check("client-b")[0])

    def test_configured_limiter_uses_process_memory(self):
        limiter = FixedWindowRateLimiter("TEST_LIMIT", 1)
        with patch.dict(os.environ, {"TEST_LIMIT": "1"}):
            self.assertTrue(limiter.check("client-a")[0])
            self.assertFalse(limiter.check("client-a")[0])

    def test_weighted_cost_cannot_bypass_url_quota(self):
        limiter = FixedWindowRateLimiter("TEST_WEIGHTED_LIMIT", 5)
        with patch.dict(os.environ, {"TEST_WEIGHTED_LIMIT": "5"}):
            allowed, remaining, _ = limiter.check("client-a", cost=3)
            self.assertTrue(allowed)
            self.assertEqual(remaining, 2)
            self.assertFalse(limiter.check("client-a", cost=3)[0])
            self.assertTrue(limiter.check("client-a", cost=2)[0])


if __name__ == "__main__":
    unittest.main()
