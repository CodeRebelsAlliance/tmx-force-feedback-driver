"""Unit tests for CDN update selection (no network required)."""

from __future__ import annotations

import unittest

from tmxdrv.updater import UpdateInfo, _parse_checksums, select_update, version_key


def entry(version: str, file: str, *, platform="linux", arch="x64", available=True):
    return {
        "version": version,
        "file": file,
        "platform": platform,
        "architecture": arch,
        "available": available,
        "url": f"./package/cra-apps/tmx-force-feedback-driver/{version}/{file}",
        "original_file_url": (
            f"https://github.com/CodeRebelsAlliance/tmx-force-feedback-driver/"
            f"releases/download/v{version}/{file}"
        ),
    }


class UpdaterTests(unittest.TestCase):
    def test_version_key(self) -> None:
        self.assertEqual(version_key("1.2.3"), (1, 2, 3))
        self.assertGreater(version_key("0.10.0"), version_key("0.9.9"))
        self.assertEqual(version_key("v0.2.0"), (0, 2, 0))

    def test_selects_newest_tarball_and_checksum(self) -> None:
        files = {
            "a": entry("0.2.0", "TMXForceFeedbackDriver-0.2.0-linux-x64.tar.gz"),
            "b": entry("0.3.0", "TMXForceFeedbackDriver-0.3.0-linux-x64.tar.gz"),
            "c": entry("0.3.0", "TMXForceFeedbackDriver-0.3.0-linux-x64.deb"),
            "d": entry(
                "0.3.0",
                "TMXForceFeedbackDriver-0.3.0-SHA256SUMS.txt",
                platform=None,
                arch=None,
            ),
        }
        update = select_update(files, "0.2.0", base_url="https://cdn.example")
        self.assertIsInstance(update, UpdateInfo)
        assert update is not None
        self.assertEqual(update.version, "0.3.0")
        self.assertTrue(update.file.endswith(".tar.gz"))
        self.assertTrue(update.url.startswith("https://cdn.example/package/"))
        self.assertIsNotNone(update.checksums_url)

    def test_no_update_when_current(self) -> None:
        files = {
            "a": entry("0.2.0", "TMXForceFeedbackDriver-0.2.0-linux-x64.tar.gz")
        }
        self.assertIsNone(select_update(files, "0.2.0"))

    def test_ignores_wrong_platform(self) -> None:
        files = {
            "a": entry(
                "0.3.0",
                "TMXForceFeedbackDriver-0.3.0-linux-arm64.tar.gz",
                arch="arm64",
            )
        }
        self.assertIsNone(select_update(files, "0.2.0"))

    def test_parse_checksums(self) -> None:
        text = (
            "abc123  TMXForceFeedbackDriver-0.2.0-linux-x64.tar.gz\n"
            "def456 *other.deb\n"
        )
        parsed = _parse_checksums(text)
        self.assertEqual(
            parsed["TMXForceFeedbackDriver-0.2.0-linux-x64.tar.gz"], "abc123"
        )
        self.assertEqual(parsed["other.deb"], "def456")


if __name__ == "__main__":
    unittest.main()
