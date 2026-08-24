import unittest

from core.security import validate_public_http_url


class SecurityTests(unittest.TestCase):
    def test_rejects_private_and_loopback_urls_without_dns(self):
        blocked = (
            "http://127.0.0.1/video",
            "http://10.0.0.1/video",
            "http://169.254.169.254/latest/meta-data",
            "http://localhost/video",
            "http://service.internal/video",
        )
        for value in blocked:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    validate_public_http_url(value, resolve_dns=False)

    def test_accepts_public_http_url_shape(self):
        self.assertEqual(
            validate_public_http_url("https://www.youtube.com/watch?v=abc", resolve_dns=False),
            "https://www.youtube.com/watch?v=abc",
        )


if __name__ == "__main__":
    unittest.main()
