import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path


@unittest.skipUnless(
    os.getenv("RUN_CONTAINER_CLEANUP_TESTS") == "1",
    "Requires an isolated container with an empty /app/temp tmpfs",
)
class TempCleanupContainerTests(unittest.TestCase):
    script = "/app/scripts/temp-cleanup-entrypoint.sh"

    def run_cleanup(self, mode="--once", retention="1"):
        return subprocess.run(
            ["bash", self.script, mode],
            env={**os.environ, "TEMP_CLEANUP_RETENTION_SECONDS": retention},
            capture_output=True,
            text=True,
            timeout=15,
        )

    def test_only_stale_closed_regular_files_are_removed(self):
        with tempfile.TemporaryDirectory(dir="/app/temp") as directory, tempfile.TemporaryDirectory() as external:
            root = Path(directory)
            stale = root / "-缓存 带空格\nand-newline.mp4"
            opened = root / "in-use.mp4"
            fresh = root / "fresh.mp4"
            outside = Path(external) / "keep.mp4"
            link = root / "link.mp4"
            for file in (stale, opened, fresh, outside):
                file.write_bytes(b"fixture")
            link.symlink_to(outside)
            with opened.open("rb"):
                time.sleep(2.1)
                recent = root / "new-download-with-old-mtime.mp4"
                recent.write_bytes(b"new")
                os.utime(recent, (1, 1))
                os.utime(fresh, None)
                preview = self.run_cleanup("--dry-run")
                self.assertEqual(preview.returncode, 0, preview.stderr)
                self.assertIn("files=1 bytes=7 skipped_open=1 errors=0", preview.stdout)
                self.assertTrue(stale.exists())
                result = self.run_cleanup()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("files=1 bytes=7 skipped_open=1 errors=0", result.stdout)
                self.assertFalse(stale.exists())
                for file in (opened, fresh, recent, outside, link):
                    self.assertTrue(file.exists(), str(file))

    def test_invalid_retention_refuses_to_delete(self):
        with tempfile.TemporaryDirectory(dir="/app/temp") as directory:
            file = Path(directory) / "keep.mp4"
            file.write_bytes(b"fixture")
            result = self.run_cleanup(retention="invalid")
            self.assertEqual(result.returncode, 2)
            self.assertTrue(file.exists())


if __name__ == "__main__":
    unittest.main()
