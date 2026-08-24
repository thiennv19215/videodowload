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


if __name__ == "__main__":
    unittest.main()
