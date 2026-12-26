"""Tests for Codeberg release resolution."""

# unittest assertions keep these tests runnable without adding pytest as a project dependency.
# ruff: noqa: PT009, PT027

from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, Self, cast
from unittest import TestCase
from unittest.mock import patch

from src.app import APP
from src.downloader.codeberg import resolve_release_asset
from src.exceptions import DownloadError

if TYPE_CHECKING:
    from src.config import RevancedConfig

REPO = "https://codeberg.org/hoodles/morphe-patches"
API = "https://codeberg.org/api/v1/repos/hoodles/morphe-patches/releases"
PATCHES_FILTER = ".*(rvp|mpp)"


def _release(tag: str, *names: str) -> dict[str, Any]:
    """Build the Codeberg release fields the resolver reads."""
    return {
        "tag_name": tag,
        "html_url": f"{REPO}/releases/tag/{tag}",
        "body": "notes",
        "published_at": "2026-12-01T00:00:00Z",
        "assets": [{"name": n, "browser_download_url": f"{REPO}/releases/download/{tag}/{n}"} for n in names],
    }


def _response(payload: Any) -> SimpleNamespace:
    """Build a successful API response."""
    return SimpleNamespace(status_code=200, text="", json=lambda: payload)


class CodebergTests(TestCase):
    """Verify Codeberg URLs resolve like the existing GitHub resource URLs."""

    def test_stable_urls_use_latest_release(self: Self) -> None:
        """Repository and `latest` URLs should exclude pre-releases."""
        release = _release("v1", "notes.txt", "patches-1.mpp")
        for suffix in ("", "/", "/releases", "/releases/latest"):
            with (
                self.subTest(suffix=suffix),
                patch("src.downloader.codeberg.requests.get", return_value=_response(release)) as get,
            ):
                result = resolve_release_asset(REPO + suffix, PATCHES_FILTER)
                self.assertEqual(("v1", f"{REPO}/releases/download/v1/patches-1.mpp"), result)
                self.assertEqual(f"{API}/latest", get.call_args.args[0])

    def test_latest_prerelease_uses_newest_listed_release(self: Self) -> None:
        """The pre-release suffix should take the newest release of any kind."""
        payload = [_release("v2-dev.1", "patches-2.mpp")]
        with patch("src.downloader.codeberg.requests.get", return_value=_response(payload)) as get:
            tag, _ = resolve_release_asset(f"{REPO}/releases/latest-prerelease", PATCHES_FILTER)
        self.assertEqual("v2-dev.1", tag)
        self.assertEqual(f"{API}?draft=false&limit=1", get.call_args.args[0])

    def test_tag_url_uses_that_release(self: Self) -> None:
        """A release page URL should stay on its tag."""
        with patch(
            "src.downloader.codeberg.requests.get",
            return_value=_response(_release("v1", "patches-1.mpp")),
        ) as get:
            resolve_release_asset(f"{REPO}/releases/tag/v1", PATCHES_FILTER)
        self.assertEqual(f"{API}/tags/v1", get.call_args.args[0])

    def test_missing_release_or_asset_is_reported(self: Self) -> None:
        """Nothing to download should fail with an error instead of an empty URL."""
        cases = (("/releases/latest-prerelease", []), ("", _release("v1", "notes.txt")))
        for suffix, payload in cases:
            with (
                self.subTest(suffix=suffix),
                patch("src.downloader.codeberg.requests.get", return_value=_response(payload)),
                self.assertRaises(DownloadError),
            ):
                resolve_release_asset(REPO + suffix, PATCHES_FILTER)

    def test_app_download_reports_resolved_tag(self: Self) -> None:
        """The real tag must be returned because update checks compare it between builds."""
        config = cast("RevancedConfig", SimpleNamespace())
        with (
            patch(
                "src.downloader.codeberg.requests.get",
                return_value=_response(_release("v1", "patches-1.mpp")),
            ),
            patch("src.downloader.download.Downloader.direct_download") as download,
        ):
            tag, file_name = APP.download(REPO, config, PATCHES_FILTER)
        self.assertEqual("v1", tag)
        download.assert_called_once_with(f"{REPO}/releases/download/v1/patches-1.mpp", file_name)

    def test_direct_file_url_skips_release_lookup(self: Self) -> None:
        """Pinned file links must download exactly the file they name."""
        url = f"{REPO}/releases/download/v1/patches-1.mpp"
        config = cast("RevancedConfig", SimpleNamespace())
        with (
            patch("src.downloader.codeberg.requests.get") as get,
            patch("src.downloader.download.Downloader.direct_download") as download,
        ):
            _, file_name = APP.download(url, config, PATCHES_FILTER)
        get.assert_not_called()
        download.assert_called_once_with(url, file_name)
