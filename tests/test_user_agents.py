import unittest
from core.user_agents import (
    MOBILE_USER_AGENTS,
    ACCEPT_LANGUAGES,
    get_random_mobile_user_agent,
    get_random_mobile_headers,
)


class TestUserAgents(unittest.TestCase):
    def test_get_random_mobile_user_agent(self):
        ua = get_random_mobile_user_agent()
        self.assertIsInstance(ua, str)
        self.assertIn(ua, MOBILE_USER_AGENTS)
        self.assertTrue(len(ua) > 20)

    def test_get_random_mobile_headers(self):
        headers = get_random_mobile_headers()
        self.assertIn("User-Agent", headers)
        self.assertIn("Accept-Language", headers)
        self.assertIn(headers["User-Agent"], MOBILE_USER_AGENTS)
        self.assertIn(headers["Accept-Language"], ACCEPT_LANGUAGES)


if __name__ == "__main__":
    unittest.main()
