import tempfile
import unittest
from pathlib import Path

from core.file_safety import build_output_path, relative_download_path


class FileSafetyTests(unittest.TestCase):
    def test_generated_path_is_unique_and_inside_root(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            first = build_output_path(temp_dir, default_stem="tiktok_123")
            second = build_output_path(temp_dir, default_stem="tiktok_123")

            self.assertNotEqual(first, second)
            self.assertEqual(relative_download_path(first, temp_dir), Path(first).name)

    def test_custom_filename_cannot_escape_root(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            for value in ("../video.mp4", "folder/video.mp4", "C:\\video.mp4"):
                with self.subTest(value=value):
                    with self.assertRaises(ValueError):
                        build_output_path(
                            temp_dir,
                            default_stem="video",
                            custom_filename=value,
                        )


if __name__ == "__main__":
    unittest.main()
