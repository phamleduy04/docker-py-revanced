"""Tests for authenticating GitHub lookups made by lastversion."""

# ruff: noqa: PT009

import os
from typing import Self
from unittest import TestCase
from unittest.mock import patch

from environs import Env
from lastversion.repo_holders.github import GitHubRepoSession

from src.config import RevancedConfig


class GithubTokenTests(TestCase):
    """Verify lastversion requests carry the configured token."""

    def _authorization(self: Self, environment: dict[str, str]) -> str | None:
        """Return the Authorization header lastversion would send after the builder is configured."""
        with patch.dict(os.environ, environment, clear=True):
            RevancedConfig(Env())
            return GitHubRepoSession("MorpheApp/morphe-patches", None).headers.get("Authorization")

    def test_personal_access_token_reaches_lastversion(self: Self) -> None:
        """Prerelease lookups must not fall back to the anonymous rate limit when a token is configured."""
        self.assertEqual("token configured", self._authorization({"PERSONAL_ACCESS_TOKEN": "configured"}))

    def test_explicit_lastversion_token_wins(self: Self) -> None:
        """An operator-supplied lastversion token must not be replaced."""
        environment = {"PERSONAL_ACCESS_TOKEN": "configured", "GITHUB_API_TOKEN": "explicit"}
        self.assertEqual("token explicit", self._authorization(environment))

    def test_no_token_stays_anonymous(self: Self) -> None:
        """Builds without a token keep working anonymously."""
        self.assertIsNone(self._authorization({}))
