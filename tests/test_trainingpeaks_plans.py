import json
from datetime import date, timedelta

import httpx
import pytest

from routers.trainingpeaks import plans

START = "2027-10-04"


def workout(workout_id, day, title="R ENDURANCE"):
    return {
        "workoutId": workout_id,
        "workoutDay": f"{date.fromisoformat(START) + timedelta(days=day)}T00:00:00",
        "workoutTypeValueId": 3,
        "title": title,
        "structure": {
            "primaryIntensityMetric": "percentOfThresholdHr",
            "structure": [
                {
                    "type": "step",
                    "length": {"value": 1, "unit": "repetition"},
                    "steps": [
                        {
                            "name": "Easy",
                            "length": {"value": 1800, "unit": "second"},
                            "targets": [{"minValue": 70, "maxValue": 80}],
                            "intensityClass": "active",
                        }
                    ],
                }
            ],
        },
    }


class FakeTP:
    """Just enough of TrainingPeaks' private API for tp_fetch_plan."""

    def __init__(self, existing=(), plan=(), fail_read=False):
        self.existing, self.plan, self.fail_read = list(existing), list(plan), fail_read
        self.applied = False
        self.plan_info = {"dayCount": 56}
        self.end_date = "2027-11-28"
        self.calls = []

    def handler(self, request):
        path = request.url.path
        self.calls.append((request.method, path))
        if path == "/plans/v1/plans":
            return httpx.Response(
                200,
                json=[
                    {
                        "planId": 2,
                        "title": "RECREATIONAL OFF SEASON 8-Weeks",
                        "workoutCount": 89,
                    },
                    {
                        "planId": 1,
                        "title": "COMPETITIVE OFF SEASON 4-Weeks",
                        "workoutCount": 44,
                    },
                    {"planId": 3, "title": "KONA 18 Weeks", "workoutCount": 274},
                ],
            )
        if path == "/plans/v1/plans/459451":
            return httpx.Response(
                200,
                json={
                    "planId": 459451,
                    "title": "RECREATIONAL OFF SEASON 8-Weeks",
                    **self.plan_info,
                },
            )
        if path == "/plans/v1/commands/applyplan":
            assert json.loads(request.content)[0]["targetDate"] == START
            self.applied = True
            return httpx.Response(
                200,
                json=[
                    {
                        "appliedPlanId": "77",
                        "startDate": f"{START}T00:00:00",
                        "endDate": f"{self.end_date}T00:00:00",
                    }
                ],
            )
        if path == "/plans/v1/commands/removeplan":
            assert json.loads(request.content) == {"appliedPlanId": "77"}
            self.applied = False
            return httpx.Response(200, json={})
        if path.startswith("/fitness/v6/athletes/42/workouts/"):
            if self.applied and self.fail_read:
                return httpx.Response(500, json={"message": "boom"})
            start, end = path.split("/")[-2:]
            on_calendar = self.existing + (self.plan if self.applied else [])
            return httpx.Response(
                200,
                json=[w for w in on_calendar if start <= w["workoutDay"][:10] <= end],
            )
        return httpx.Response(404)


@pytest.fixture
def fake_tp(monkeypatch, tmp_path):
    fake = FakeTP()
    monkeypatch.setattr(
        plans,
        "get_client",
        lambda: httpx.Client(
            base_url="https://tpapi.trainingpeaks.com",
            transport=httpx.MockTransport(fake.handler),
        ),
    )
    monkeypatch.setattr(plans, "tp_user_id", lambda: "42")
    monkeypatch.setenv("TP_PLANS_DIR", str(tmp_path))
    return fake


def test_list_plans_filters_on_every_word_and_sorts(fake_tp):
    result = json.loads(plans.tp_list_plans("off season"))
    assert [p["title"] for p in result] == [
        "COMPETITIVE OFF SEASON 4-Weeks",
        "RECREATIONAL OFF SEASON 8-Weeks",
    ]
    assert result[0] == {
        "plan_id": "1",
        "title": "COMPETITIVE OFF SEASON 4-Weeks",
        "workouts": 44,
    }
    assert len(json.loads(plans.tp_list_plans())) == 3


def test_fetch_saves_plan_and_removes_it_from_calendar(fake_tp, tmp_path):
    fake_tp.plan = [workout(1, 0), workout(2, 9)]
    summary = json.loads(plans.tp_fetch_plan("459451", start_date=START))
    assert summary["path"] == str(tmp_path / "recreational-off-season-8-weeks.json")
    assert (summary["workouts"], summary["weeks"], summary["structured"]) == (2, 2, 2)
    assert summary["left_on_calendar"] is None
    assert ("POST", "/plans/v1/commands/removeplan") in fake_tp.calls
    assert not fake_tp.applied
    saved = json.loads((tmp_path / "recreational-off-season-8-weeks.json").read_text())
    assert [w["day"] for w in saved["workouts"]] == [0, 9]
    assert saved["source"]["plan_id"] == "459451"


def test_fetch_leaves_out_workouts_already_on_calendar(fake_tp):
    fake_tp.existing = [workout(99, 2, title="My own run")]
    fake_tp.plan = [workout(1, 0)]
    summary = json.loads(plans.tp_fetch_plan("459451", start_date=START))
    assert summary["workouts"] == 1
    assert summary["skipped_existing_calendar_workouts"] == 1


def test_plan_is_removed_even_when_reading_fails(fake_tp):
    fake_tp.fail_read = True
    with pytest.raises(RuntimeError, match="HTTP 500"):
        plans.tp_fetch_plan("459451", start_date=START)
    assert not fake_tp.applied


def test_keep_on_calendar_skips_removal_and_needs_a_date(fake_tp):
    with pytest.raises(ValueError, match="explicit start_date"):
        plans.tp_fetch_plan("459451", keep_on_calendar=True)
    fake_tp.plan = [workout(1, 0)]
    summary = json.loads(
        plans.tp_fetch_plan("459451", start_date=START, keep_on_calendar=True)
    )
    assert fake_tp.applied
    assert summary["left_on_calendar"] == "2027-10-04 to 2027-11-28"


def test_existing_file_is_not_overwritten_by_default(fake_tp, tmp_path):
    (tmp_path / "mine.json").write_text("edited")
    with pytest.raises(ValueError, match="already exists"):
        plans.tp_fetch_plan("459451", start_date=START, filename="mine.json")
    assert not any(call[1] == "/plans/v1/commands/applyplan" for call in fake_tp.calls)
    fake_tp.plan = [workout(1, 0)]
    plans.tp_fetch_plan(
        "459451", start_date=START, filename="mine.json", overwrite=True
    )
    assert (tmp_path / "mine.json").read_text() != "edited"


def test_default_start_is_a_monday_about_a_year_out():
    start = plans._next_monday_a_year_out()
    assert start.weekday() == 0
    assert 365 <= (start - plans.date.today()).days < 372


def test_wrong_applied_end_date_is_ignored(fake_tp):
    fake_tp.end_date = "2027-01-17"
    fake_tp.plan = [workout(1, 0), workout(2, 55)]
    assert json.loads(plans.tp_fetch_plan("459451", start_date=START))["workouts"] == 2


def test_no_workouts_fails_without_saving(fake_tp, tmp_path):
    with pytest.raises(RuntimeError, match="found no workouts"):
        plans.tp_fetch_plan("459451", start_date=START)
    assert not fake_tp.applied
    assert not list(tmp_path.iterdir())


def test_workout_count_mismatch_is_reported(fake_tp):
    fake_tp.plan_info["workoutCount"] = 3
    fake_tp.plan = [workout(1, 0)]
    warnings = json.loads(plans.tp_fetch_plan("459451", start_date=START))["warnings"]
    assert warnings == ["TrainingPeaks lists 3 workouts in this plan but 1 were read"]


@pytest.fixture
def dynamic_tp(fake_tp):
    """A 1043-day plan written for 2024-03-11 to 2027-01-17."""
    fake_tp.plan_info = {
        "isDynamic": True,
        "dayCount": 1043,
        "startDate": "2024-03-11T00:00:00",
    }
    fake_tp.plan = [
        workout(1, 0),
        workout(2, 1021),
        workout(3, 1022),
        workout(4, 1030),
        workout(5, 1042),
    ]
    return fake_tp


def test_dynamic_plan_range_uses_the_plans_real_dates(dynamic_tp, tmp_path):
    summary = json.loads(
        plans.tp_fetch_plan(
            "459451", start_date=START, from_date="2026-12-28", to_date="2027-01-05"
        )
    )
    path = tmp_path / "recreational-off-season-8-weeks-2026-12-28.json"
    assert summary["path"] == str(path)
    assert summary["push_start_date"] == "2026-12-28"
    assert summary["warnings"] == []
    assert [w["day"] for w in json.loads(path.read_text())["workouts"]] == [0, 8]
    assert not dynamic_tp.applied


def test_dynamic_plan_range_past_the_end_is_cut_and_reported(dynamic_tp):
    summary = json.loads(
        plans.tp_fetch_plan(
            "459451", start_date=START, from_date="2026-12-28", to_date="2027-04-30"
        )
    )
    assert summary["workouts"] == 3
    assert "the plan ends 2027-01-17" in summary["warnings"][0]


def test_whole_dynamic_plan(dynamic_tp):
    summary = json.loads(plans.tp_fetch_plan("459451", start_date=START))
    assert (summary["workouts"], summary["push_start_date"]) == (5, "2024-03-11")


@pytest.mark.parametrize(
    "args, message",
    [
        ({"from_date": "2027-01-18"}, "covers 2024-03-11 to 2027-01-17"),
        ({"from_date": "2024-03-10"}, "covers 2024-03-11 to 2027-01-17"),
        ({"from_date": "2026-12-28", "to_date": "2026-12-27"}, "is after to_date"),
        ({"keep_on_calendar": True}, "keep_on_calendar would shift"),
    ],
)
def test_bad_dynamic_requests_never_touch_the_calendar(dynamic_tp, args, message):
    with pytest.raises(ValueError, match=message):
        plans.tp_fetch_plan("459451", start_date=START, **args)
    assert all(method == "GET" for method, _ in dynamic_tp.calls)


def test_date_range_needs_a_dynamic_plan(fake_tp):
    with pytest.raises(ValueError, match="only apply to dynamic plans"):
        plans.tp_fetch_plan("459451", from_date="2026-12-28")
    assert all(method == "GET" for method, _ in fake_tp.calls)
