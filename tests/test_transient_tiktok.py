import unittest
from unittest.mock import Mock

from core.providers.base import ProviderError
from core.providers.registry import ProviderRegistry
from core.service import classify_extract_error


class TransientTikTokTests(unittest.TestCase):
    def test_registry_preserves_provider_failure_reason(self):
        provider = Mock()
        provider.name = "tiktok-native"
        provider.parallel_group = None
        provider.can_handle.return_value = True
        provider.extract.side_effect = ProviderError("upstream tạm thời")
        registry = ProviderRegistry([provider])

        with self.assertRaisesRegex(ProviderError, "upstream tạm thời"):
            registry.extract("https://www.tiktok.com/@creator/video/123")

    def test_unexpected_tiktok_response_is_503_not_404(self):
        error = classify_extract_error(ProviderError("Unexpected response from webpage request"))
        self.assertEqual(error.status_code, 503)
        self.assertEqual(error.code, "upstream_temporarily_unavailable")


if __name__ == "__main__":
    unittest.main()
