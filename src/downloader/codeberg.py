"""Codeberg release resolver."""

import re
from typing import Any
from urllib.parse import quote, unquote, urlparse

import requests
from loguru import logger

from src.exceptions import DownloadError
from src.utils import handle_request_response, request_timeout, tool_user_agent, update_changelog

CODEBERG_HOST = "codeberg.org"
# Matches `owner/repo`, optionally followed by `releases`, `releases/latest`, `releases/latest-prerelease`
# or `releases/tag/<tag>`. Direct file links such as `releases/download/...` deliberately do not match.
RELEASE_PATH = re.compile(
    r"/(?P<owner>[^/]+)/(?P<repo>[^/]+)(?:/releases(?:/(?:latest|(?P<pre>latest-prerelease)|tag/(?P<tag>.+)))?)?/?",
)


def is_codeberg_url(url: str) -> bool:
    """Return whether the URL is hosted on Codeberg."""
    return urlparse(url).hostname == CODEBERG_HOST


def is_codeberg_release_url(url: str) -> bool:
    """Return whether the URL names a Codeberg repository or release rather than a file."""
    return is_codeberg_url(url) and RELEASE_PATH.fullmatch(urlparse(url).path) is not None


def _fetch_release(url: str) -> tuple[str, dict[str, Any]]:
    """Return the `owner/repo` name and the release the URL refers to."""
    match = RELEASE_PATH.fullmatch(urlparse(url).path)
    if not match:
        msg = "Invalid Codeberg release URL."
        raise DownloadError(msg, url=url)
    repo_path = f"{match['owner']}/{match['repo']}"
    api_url = f"https://{CODEBERG_HOST}/api/v1/repos/{repo_path}/releases"
    if match["pre"]:
        # Releases are listed newest first, and the list includes pre-releases, unlike `/latest`.
        api_url += "?draft=false&limit=1"
    elif match["tag"]:
        api_url += f"/tags/{quote(unquote(match['tag']), safe='')}"
    else:
        api_url += "/latest"

    # PERSONAL_ACCESS_TOKEN is a GitHub/GitLab credential, so it is never sent to Codeberg.
    response = requests.get(api_url, headers={"User-Agent": tool_user_agent}, timeout=request_timeout)
    handle_request_response(response, api_url)
    release = response.json()
    if match["pre"]:
        if not release:
            msg = f"No releases found for {repo_path}."
            raise DownloadError(msg, url=url)
        release = release[0]
    return repo_path, release


def resolve_release_asset(url: str, assets_filter: str) -> tuple[str, str]:
    """Return the release tag and the download URL of the first asset matching the filter."""
    try:
        filter_pattern = re.compile(assets_filter)
    except re.error as e:
        msg = f"Invalid regex {assets_filter} pattern provided."
        raise DownloadError(msg) from e

    repo_path, release = _fetch_release(url)
    tag = release["tag_name"]
    for asset in release["assets"]:
        # The name alone is matched because the URL also holds the repository name, which can satisfy the filter.
        if filter_pattern.search(asset["name"]):
            logger.debug(f"Found {asset['name']} to be downloaded from {asset['browser_download_url']}")
            update_changelog(f"{CODEBERG_HOST}/{repo_path}", release)
            return tag, asset["browser_download_url"]
    msg = f"No asset matching {assets_filter} in {repo_path} release {tag}."
    raise DownloadError(msg, url=url)
