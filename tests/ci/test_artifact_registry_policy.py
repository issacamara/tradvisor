"""Offline behavior checks for the Artifact Registry lifecycle declaration."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import unittest


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
TERRAFORM_DIR = REPOSITORY_ROOT / "terraform"


def _policy_blocks(source: str) -> list[str]:
    return [
        match.group("body")
        for match in re.finditer(
            r'dynamic\s+"cleanup_policies"\s*\{(?P<body>.*?)(?=\n\s*dynamic\s+"cleanup_policies"|\n\s*lifecycle\s*\{)',
            source,
            re.DOTALL,
        )
    ]


def _policy(source: str, label: str) -> str:
    for block in _policy_blocks(source):
        if re.search(rf'id\s*=\s*"{re.escape(label)}"', block):
            return block
    raise AssertionError(f"missing cleanup policy {label}")


def _quoted_value(block: str, key: str) -> str:
    match = re.search(rf'{re.escape(key)}\s*=\s*"([^"]+)"', block)
    if match is None:
        raise AssertionError(f"missing {key} in policy")
    return match.group(1)


@dataclass(frozen=True)
class ImageFixture:
    age_days: int
    tags: tuple[str, ...] = ()
    package_rank: int = 1


def _delete_candidate(source: str, environment: str, image: ImageFixture) -> bool:
    if environment == "production":
        return False

    tagged_policy = _policy(source, "keep-tagged")
    latest_policy = _policy(source, "keep-latest-three")
    delete_policy = _policy(source, "delete-old-untagged")

    if image.tags and _quoted_value(tagged_policy, "action") == "KEEP":
        return False

    keep_count = int(re.search(r"keep_count\s*=\s*(\d+)", latest_policy).group(1))
    if image.package_rank <= keep_count and _quoted_value(latest_policy, "action") == "KEEP":
        return False

    age_seconds = int(re.search(r'older_than\s*=\s*"(\d+)s"', delete_policy).group(1))
    minimum_age_days = age_seconds // 86_400
    return (
        not image.tags
        and image.age_days > minimum_age_days
        and _quoted_value(delete_policy, "action") == "DELETE"
    )


class ArtifactRegistryPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.resource = (TERRAFORM_DIR / "artifact_registry.tf").read_text()
        cls.variables = (TERRAFORM_DIR / "variables.tf").read_text()

    def test_repository_management_is_opt_in_and_environment_local(self) -> None:
        flat_variables = re.sub(r"\s+", " ", self.variables)
        flat_resource = re.sub(r"\s+", " ", self.resource)

        self.assertRegex(
            flat_variables,
            r'variable "manage_artifact_registry_repository" \{.*?type\s*=\s*bool.*?default\s*=\s*false',
        )
        self.assertIn("count = var.manage_artifact_registry_repository ? 1 : 0", flat_resource)
        self.assertIn("project = var.project_id", flat_resource)
        self.assertIn("location = var.region", flat_resource)
        self.assertIn('repository_id = "tradvisor"', flat_resource)
        self.assertIn('format = "DOCKER"', flat_resource)
        self.assertIn("cleanup_policy_dry_run = true", flat_resource)
        self.assertIn("prevent_destroy = true", flat_resource)
        self.assertIn("var.v1_environment_project_id == var.project_id", flat_resource)
        self.assertIn('var.environment == "development" && var.project_id == "dev-tradvisor"', flat_resource)
        self.assertIn('var.environment == "production" && var.project_id == "prod-tradvisor"', flat_resource)

    def test_development_keep_and_delete_precedence_is_narrow(self) -> None:
        for block in _policy_blocks(self.resource):
            self.assertIn('for_each = var.environment == "development" ? [1] : []', block)

        self.assertEqual(_quoted_value(_policy(self.resource, "keep-tagged"), "action"), "KEEP")
        self.assertEqual(_quoted_value(_policy(self.resource, "keep-tagged"), "tag_state"), "TAGGED")
        self.assertEqual(_quoted_value(_policy(self.resource, "keep-latest-three"), "action"), "KEEP")
        self.assertIn("keep_count = 3", _policy(self.resource, "keep-latest-three"))
        self.assertEqual(_quoted_value(_policy(self.resource, "delete-old-untagged"), "action"), "DELETE")
        delete = _policy(self.resource, "delete-old-untagged")
        self.assertEqual(_quoted_value(delete, "tag_state"), "UNTAGGED")
        self.assertEqual(_quoted_value(delete, "older_than"), "2592000s")

    def test_development_fixtures_respect_age_tags_and_package_rank(self) -> None:
        self.assertFalse(_delete_candidate(self.resource, "development", ImageFixture(age_days=1)))
        self.assertFalse(
            _delete_candidate(self.resource, "development", ImageFixture(age_days=30, package_rank=4))
        )
        self.assertFalse(
            _delete_candidate(self.resource, "development", ImageFixture(age_days=31, package_rank=2))
        )
        self.assertTrue(
            _delete_candidate(self.resource, "development", ImageFixture(age_days=31, package_rank=4))
        )
        self.assertFalse(
            _delete_candidate(
                self.resource,
                "development",
                ImageFixture(age_days=90, tags=("a" * 40,), package_rank=4),
            )
        )

    def test_production_current_and_previous_digests_are_never_cleanup_candidates(self) -> None:
        self.assertTrue(_policy_blocks(self.resource))
        for block in _policy_blocks(self.resource):
            self.assertIn('for_each = var.environment == "development" ? [1] : []', block)
        self.assertFalse(
            _delete_candidate(self.resource, "production", ImageFixture(age_days=180, tags=("failed-push",), package_rank=9))
        )
        self.assertFalse(
            _delete_candidate(self.resource, "production", ImageFixture(age_days=365, package_rank=20))
        )


if __name__ == "__main__":
    unittest.main()
