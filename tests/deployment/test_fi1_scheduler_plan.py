import pytest

from scripts.deployment.verify_fi1_scheduler_plan import JOBS, SCHEDULER, verify


def plan(before="legacy", after="replacement"):
    def values(target):
        return {
            "paused": True,
            "http_target": [{"uri": f"https://example.test/jobs/{JOBS[target]}:run"}],
        }

    return {
        "resource_changes": [{
            "address": SCHEDULER,
            "change": {
                "actions": ["update"] if before != after else ["no-op"],
                "before": values(before),
                "after": values(after),
            },
        }],
    }


@pytest.mark.parametrize(("before", "after"), [("legacy", "replacement"), ("replacement", "legacy")])
def test_manual_plan_and_apply_agree_on_the_configured_target(before, after):
    document = plan(before, after)
    assert verify(document, after, "transition")
    assert verify(document, after, "apply")
    with pytest.raises(ValueError, match="unexpected target"):
        verify(document, before, "apply")


def test_automatic_plan_cannot_switch_the_scheduler():
    with pytest.raises(ValueError, match="reviewed manual plan"):
        verify(plan(), "replacement", "steady")
    assert not verify(plan("replacement", "replacement"), "replacement", "steady")


@pytest.mark.parametrize("additional_change", ["resource", "pause", "output"])
def test_cutover_plan_rejects_additional_changes(additional_change):
    document = plan()
    if additional_change == "resource":
        document["resource_changes"].append({"address": "another_resource", "change": {"actions": ["delete"]}})
    elif additional_change == "pause":
        document["resource_changes"][0]["change"]["after"]["paused"] = False
    else:
        document["output_changes"] = {"unrelated": {"actions": ["update"]}}
    for mode in ("transition", "apply"):
        with pytest.raises(ValueError, match="only the FI-1 Scheduler target"):
            verify(document, "replacement", mode)


def test_plan_with_unknown_new_uri_fails_closed():
    document = plan()
    document["resource_changes"][0]["change"]["after"]["http_target"][0].pop("uri")
    with pytest.raises(ValueError, match="target is unknown"):
        verify(document, "replacement", "steady")
