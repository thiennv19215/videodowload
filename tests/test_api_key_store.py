import os
import tempfile
import unittest
from unittest.mock import patch

from core.api_key_store import ApiKeyCapacityError, ApiKeyStore


class ApiKeyStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.store = ApiKeyStore(os.path.join(self.temp_dir.name, "api_keys.sqlite3"))

    def test_issue_authenticate_list_and_revoke(self):
        issued = self.store.issue(
            client_id="service-a",
            description="Integration test",
            expires_in_days=30,
        )

        self.assertTrue(issued["api_key"].startswith("vds_"))
        self.assertEqual(self.store.authenticate(issued["api_key"]), "service-a")

        listed = self.store.list_keys()
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["key_id"], issued["key_id"])
        self.assertEqual(listed[0]["status"], "active")
        self.assertNotIn("api_key", listed[0])
        self.assertNotIn("key_hash", listed[0])

        self.assertTrue(self.store.revoke(issued["key_id"]))
        self.assertIsNone(self.store.authenticate(issued["api_key"]))
        self.assertEqual(self.store.list_keys()[0]["status"], "revoked")
        self.assertFalse(self.store.revoke(issued["key_id"]))

    def test_active_key_capacity_is_enforced(self):
        with patch.dict(os.environ, {"MAX_DYNAMIC_API_KEYS": "1"}, clear=False):
            self.store.issue(client_id="service-a")
            with self.assertRaises(ApiKeyCapacityError):
                self.store.issue(client_id="service-b")


if __name__ == "__main__":
    unittest.main()
