"""Tests for reusing downloaded APKs across builder runs."""

# ruff: noqa: PT009

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, Self, cast
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from src.downloader.apkmirror import ApkMirror
from src.downloader.download import Downloader

if TYPE_CHECKING:
    from src.app import APP
    from src.config import RevancedConfig


class _FakeSource(Downloader):
    """Downloader that writes a local file and counts how often the network would have been used."""

    def __init__(self: Self, config: "RevancedConfig", *, extension: str = "apk", valid: bool = True) -> None:
        super().__init__(config)
        self.extension = extension
        self.valid = valid
        self.fetches = 0

    def specific_version(self: Self, app: "APP", version: str) -> tuple[str, str]:
        """Write the artifact an app source would have served."""
        self.fetches += 1
        file_name = f"{app.app_name}.{self.extension}"
        path = self.config.temp_folder.joinpath(file_name)
        if self.valid:
            with ZipFile(path, "w") as apk:
                apk.writestr("AndroidManifest.xml", version)
                apk.writestr("resources.arsc", b"")
        else:
            path.write_text("<html>blocked</html>")
        return file_name, "https://example.test/apk"

    def latest_version(self: Self, app: "APP", **_: Any) -> tuple[str, str]:
        """Serve a build whose version the source does not reveal."""
        return self.specific_version(app, "unknown")


def _app(**overrides: Any) -> "APP":
    fields = {
        "app_name": "YOUTUBE",
        "app_version": "20.51.39",
        "package_name": "com.google.android.youtube",
        "download_source": "https://www.apkmirror.com/apk/google-inc/youtube/",
        "effective_cli_argsf": "revanced-cli",
    }
    return cast("APP", SimpleNamespace(**(fields | overrides)))


class ApkVersionCacheTests(TestCase):
    """Verify which downloads are reused by a later run."""

    def setUp(self: Self) -> None:
        """Give each test its own artifact folder."""
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.config = cast(
            "RevancedConfig",
            SimpleNamespace(
                temp_folder=self.folder,
                dry_run=False,
                disable_caching=False,
                existing_downloaded_apks=[],
            ),
        )

    def _fetches(self: Self, app: "APP", **source_options: Any) -> int:
        """Download through a fresh downloader, as a new run would, and return the network fetch count."""
        source = _FakeSource(self.config, **source_options)
        file_name, _ = source.download(app.app_version, app)
        self.assertTrue(self.folder.joinpath(file_name).is_file())
        return source.fetches

    def test_same_version_is_downloaded_once(self: Self) -> None:
        """A second run, including another app on the same package and source, reuses the APK."""
        self.assertEqual(1, self._fetches(_app()))
        self.assertEqual(0, self._fetches(_app()))
        self.assertEqual(0, self._fetches(_app(app_name="YOUTUBE_ALT")))

    def test_changed_version_source_or_patcher_downloads_again(self: Self) -> None:
        """Anything that changes the file contents must miss the cache."""
        self._fetches(_app())
        self.assertEqual(1, self._fetches(_app(app_version="20.51.40")))
        self.assertEqual(1, self._fetches(_app(download_source="https://youtube.en.uptodown.com/android")))
        self.assertEqual(1, self._fetches(_app(effective_cli_argsf="morphe-cli"), extension="apkm"))
        self.assertEqual(0, self._fetches(_app(effective_cli_argsf="morphe-cli"), extension="apkm"))

    def test_unresolved_latest_is_never_reused(self: Self) -> None:
        """An unknown version could hide a newer release, so it is always fetched."""
        self._fetches(_app(app_version="latest"))
        self.assertEqual(1, self._fetches(_app(app_version="latest")))

    def test_disabled_caching_downloads_again(self: Self) -> None:
        """DISABLE_CACHING ignores APKs saved by earlier runs."""
        self._fetches(_app())
        self.config.disable_caching = True
        self.assertEqual(1, self._fetches(_app()))

    def test_invalid_download_is_not_kept(self: Self) -> None:
        """A saved error page must not be reused by later runs."""
        self._fetches(_app(), valid=False)
        self.assertEqual(1, self._fetches(_app()))

    def test_apkmirror_latest_reuses_the_version_it_resolves_to(self: Self) -> None:
        """APKMirror reveals the latest version before the download, so a cached copy skips the download."""
        self._fetches(_app(app_version="20.51.39"))
        app = _app(app_version="latest")
        downloader = ApkMirror(self.config)
        spec = SimpleNamespace(find=lambda **_: "Version: 20.51.39")

        with (
            patch.object(
                downloader, "latest_version", side_effect=lambda a: downloader.specific_version(a, "latest", "page"),
            ),
            patch.object(downloader, "get_download_page", return_value="download-page"),
            patch.object(downloader, "_extracted_search_div", return_value=spec),
            patch.object(downloader, "extract_download_link_for_app") as download,
        ):
            file_name, _ = downloader.download("latest", app)

        download.assert_not_called()
        self.assertEqual("20.51.39", app.app_version)
        self.assertTrue(self.folder.joinpath(file_name).is_file())
