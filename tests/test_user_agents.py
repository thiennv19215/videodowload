import unittest

from core.user_agents import (
    ACCEPT_LANGUAGES,
    MOBILE_USER_AGENTS,
    get_random_mobile_headers,
    get_random_mobile_user_agent,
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
