import unittest

from core.security import resolve_client_ip, validate_public_http_url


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
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_public_http_url(value, resolve_dns=False)

    def test_accepts_public_http_url_shape(self):
        self.assertEqual(
            validate_public_http_url("https://www.youtube.com/watch?v=abc", resolve_dns=False),
            "https://www.youtube.com/watch?v=abc",
        )

    def test_proxy_client_ip_is_used_only_when_explicitly_trusted(self):
        self.assertEqual(
            resolve_client_ip(
                "172.20.0.2",
                cf_connecting_ip="203.0.113.10",
                trust_proxy_headers=False,
            ),
            "172.20.0.2",
        )
        self.assertEqual(
            resolve_client_ip(
                "172.20.0.2",
                cf_connecting_ip="8.8.8.8",
                trust_proxy_headers=True,
            ),
            "8.8.8.8",
        )

    def test_proxy_client_ip_rejects_private_or_invalid_headers(self):
        self.assertEqual(
            resolve_client_ip(
                "172.20.0.2",
                cf_connecting_ip="127.0.0.1",
                x_forwarded_for="not-an-ip, 10.0.0.1",
                trust_proxy_headers=True,
            ),
            "172.20.0.2",
        )


if __name__ == "__main__":
    unittest.main()
