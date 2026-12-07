"""Verify development FI-1 Scheduler transitions without logging plan contents."""

from __future__ import annotations

import argparse
from copy import deepcopy
import json
import sys
from typing import Any

SCHEDULER = "google_cloud_scheduler_job.fi1_financials[0]"
JOBS = {"legacy": "tradvisor-fi1-financials", "replacement": "scrape-financials"}


def _target_uri(values: dict[str, Any] | None) -> str | None:
    targets = values.get("http_target") if values else None
    return targets[0].get("uri") if targets else None


def verify(plan: dict[str, Any], target: str, mode: str) -> bool:
    changes = plan["resource_changes"]
    if not isinstance(changes, list):
        raise ValueError("Invalid Terraform plan.")
    matching = [item for item in changes if item["address"] == SCHEDULER]
    if len(matching) > 1:
        raise ValueError("The plan has multiple FI-1 Scheduler entries.")
    scheduler = matching[0] if matching else None
    change = scheduler["change"] if scheduler else {}
    before = _target_uri(change.get("before"))
    after = _target_uri(change.get("after"))
    if scheduler and before and change["actions"] == ["update"] and not after:
        raise ValueError("The planned FI-1 Scheduler target is unknown.")
    if not before or not after or before == after:
        if mode == "transition":
            raise ValueError("The plan does not change the existing FI-1 Scheduler target.")
        return False
    if mode == "steady":
        raise ValueError("Changing the FI-1 Scheduler target requires a reviewed manual plan.")

    previous_target = "replacement" if target == "legacy" else "legacy"
    prefix, separator, old_job = before.rpartition("/jobs/")
    if (
        not separator
        or old_job != f"{JOBS[previous_target]}:run"
        or after != f"{prefix}/jobs/{JOBS[target]}:run"
    ):
        raise ValueError("The plan changes the FI-1 Scheduler to an unexpected target.")

    changed = [item for item in changes if item["change"]["actions"] != ["no-op"]]
    previous = deepcopy(change["before"])
    previous["http_target"][0]["uri"] = after
    if (
        changed != [scheduler]
        or change["actions"] != ["update"]
        or previous != change["after"]
        or any(output["actions"] != ["no-op"] for output in plan.get("output_changes", {}).values())
    ):
        raise ValueError("The cutover plan must change only the FI-1 Scheduler target in place.")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("steady", "transition", "apply"))
    parser.add_argument("target", choices=tuple(JOBS))
    args = parser.parse_args()
    try:
        transition = verify(json.load(sys.stdin), args.target, args.mode)
    except (KeyError, TypeError, AttributeError, IndexError, json.JSONDecodeError):
        print("Invalid Terraform plan.", file=sys.stderr)
        return 1
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    print(f"transition={str(transition).lower()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
