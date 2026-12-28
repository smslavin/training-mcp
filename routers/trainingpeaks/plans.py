import json
import re
from collections import Counter
from datetime import date, datetime, timedelta
from typing import Optional

from app import mcp
from client_trainingpeaks import get_client, handle_response, tp_user_id
from plan_checks import check_plan
from plan_format import plan_from_tp, plans_dir, save_plan


@mcp.tool()
def tp_list_plans(search: Optional[str] = None) -> str:
    """
    List the training plans available in the TrainingPeaks account, such as a
    coaching program's plan library.

    Args:
        search: Only plans whose title contains every word of this text
            (case-insensitive), e.g. "off season 8".
    """
    with get_client() as c:
        r = c.get("/plans/v1/plans")
    handle_response(r)
    words = (search or "").lower().split()
    plans = [
        {
            "plan_id": str(p["planId"]),
            "title": p["title"],
            "workouts": p.get("workoutCount"),
        }
        for p in r.json()
        if all(w in p["title"].lower() for w in words)
    ]
    plans.sort(key=lambda p: p["title"])
    return json.dumps(plans, indent=1)


def _next_monday_a_year_out() -> date:
    d = date.today() + timedelta(days=365)
    return d + timedelta(days=-d.weekday() % 7)


def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def _calendar_workouts(c, user_id: str, start: date, end: date) -> list[dict]:
    r = c.get(f"/fitness/v6/athletes/{user_id}/workouts/{start}/{end}")
    handle_response(r)
    return r.json()


def _day_range(
    info: dict, from_date: Optional[str], to_date: Optional[str]
) -> tuple[int, int, list[str]]:
    """First and last day offsets to take from a plan, with a warning when the
    requested dates run past the plan's own."""
    last = info["dayCount"] - 1
    if not from_date and not to_date:
        return 0, last, []
    if not info.get("isDynamic"):
        raise ValueError(
            f"{info['title']!r} has no real dates; from_date and to_date only apply to dynamic plans"
        )
    plan_start = datetime.fromisoformat(info["startDate"]).date()
    plan_end = plan_start + timedelta(days=last)
    wanted_from = date.fromisoformat(from_date) if from_date else plan_start
    wanted_to = date.fromisoformat(to_date) if to_date else plan_end
    if wanted_from < plan_start or wanted_from > plan_end:
        raise ValueError(
            f"from_date {wanted_from} is outside the plan, which covers {plan_start} to {plan_end}"
        )
    if wanted_from > wanted_to:
        raise ValueError(f"from_date {wanted_from} is after to_date {wanted_to}")
    warnings = []
    if wanted_to > plan_end:
        warnings.append(
            f"the plan ends {plan_end}; it has nothing for the rest of the range to {wanted_to}"
        )
        wanted_to = plan_end
    return (wanted_from - plan_start).days, (wanted_to - plan_start).days, warnings


@mcp.tool()
def tp_fetch_plan(
    plan_id: str,
    start_date: Optional[str] = None,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    keep_on_calendar: bool = False,
    filename: Optional[str] = None,
    overwrite: bool = False,
    fix_obvious_errors: bool = True,
) -> str:
    """
    Fetch a TrainingPeaks training plan's workouts and save them as a plan file
    for analysis, editing and pushing to intervals.icu.

    A TP plan is a template, so this applies it to the TP calendar, reads the
    workouts it created, then removes it again. With the default start date (a
    Monday about a year out) the round trip never touches real workouts.
    Workouts already on the calendar in that range are left out of the plan.

    A dynamic plan is a rolling program written for real dates (e.g. three
    seasons, extended by the coach). Use from_date and to_date to take part of
    one; push the file with start_date set to the result's push_start_date.

    Args:
        plan_id: Plan id from tp_list_plans.
        start_date: YYYY-MM-DD to apply the plan from. Only matters with
            keep_on_calendar; the saved file uses day offsets either way.
        from_date: Dynamic plans only: first real date to take, YYYY-MM-DD.
            Becomes day 0 of the file. Defaults to the plan's first day.
        to_date: Dynamic plans only: last real date to take, YYYY-MM-DD.
            Defaults to the plan's last day.
        keep_on_calendar: Leave the applied plan on the TP calendar.
            intervals.icu is the source of truth, so usually leave this off.
            Not available for dynamic plans.
        filename: File name inside the plans directory (TP_PLANS_DIR, default
            plans/). Defaults to a slug of the plan title, plus from_date if given.
        overwrite: Replace an existing file. Off by default so a re-fetch
            can't wipe edits to a plan.
        fix_obvious_errors: Repair unambiguous coach data-entry errors (swim
            distances entered 1000x too large). Every fix and every other
            implausible value is listed in the result's warnings.
    """
    if keep_on_calendar and not start_date:
        raise ValueError("keep_on_calendar needs an explicit start_date")
    start = date.fromisoformat(start_date) if start_date else _next_monday_a_year_out()

    with get_client() as c:
        r = c.get(f"/plans/v1/plans/{plan_id}")
        handle_response(r)
        info = r.json()
        title = info["title"]
        day_count = info.get("dayCount") or 0
        if not day_count:
            raise ValueError(f"{title!r} has no workouts")
        first_day, last_day, warnings = _day_range(info, from_date, to_date)
        dynamic = bool(info.get("isDynamic"))
        if dynamic and keep_on_calendar:
            raise ValueError(
                f"{title!r} is a dynamic plan; keep_on_calendar would shift all {day_count} days of it"
            )
        path = plans_dir() / (
            filename or f"{_slug(title)}{f'-{from_date}' if from_date else ''}.json"
        )
        if path.exists() and not overwrite:
            raise ValueError(
                f"{path} already exists; pass overwrite=True to replace it"
            )

        user_id = tp_user_id()
        # TP shifts the whole plan so that its first day lands on start. Work out
        # the end from the plan's length: TP has returned an applied endDate
        # that was the plan's original one, before start.
        read_from, read_to = start + timedelta(days=first_day), start + timedelta(
            days=last_day
        )
        # Workouts already there must not end up in the plan.
        existing = {
            w["workoutId"] for w in _calendar_workouts(c, user_id, read_from, read_to)
        }
        r = c.post(
            "/plans/v1/commands/applyplan",
            json=[
                {
                    "athleteId": user_id,
                    "planId": plan_id,
                    "targetDate": str(start),
                    "startType": "1",
                }
            ],
        )
        handle_response(r)
        applied = r.json()[0]
        try:
            on_calendar = _calendar_workouts(c, user_id, read_from, read_to)
        finally:
            if not keep_on_calendar:
                handle_response(
                    c.post(
                        "/plans/v1/commands/removeplan",
                        json={"appliedPlanId": applied["appliedPlanId"]},
                    )
                )

    plan_workouts = [w for w in on_calendar if w["workoutId"] not in existing]
    skipped = len(on_calendar) - len(plan_workouts)
    if not plan_workouts:
        raise RuntimeError(
            f"found no workouts from {title!r} on the calendar between {read_from} and {read_to}"
        )
    expected = info.get("workoutCount")
    if not (from_date or to_date) and expected and len(plan_workouts) != expected:
        warnings.append(
            f"TrainingPeaks lists {expected} workouts in this plan but {len(plan_workouts)} were read"
        )
    plan, format_warnings = plan_from_tp(plan_workouts, plan_id, title, read_from)
    warnings += format_warnings + check_plan(plan, fix=fix_obvious_errors)
    save_plan(plan, path)

    sports = Counter(w.sport for w in plan.workouts)
    last_workout_day = max(w.day for w in plan.workouts)
    push_start = None
    if dynamic:
        push_start = str(
            datetime.fromisoformat(info["startDate"]).date() + timedelta(days=first_day)
        )
    return json.dumps(
        {
            "path": str(path),
            "title": title,
            "workouts": len(plan.workouts),
            "weeks": last_workout_day // 7 + 1,
            "by_sport": dict(sports),
            "structured": sum(1 for w in plan.workouts if w.blocks),
            "skipped_existing_calendar_workouts": skipped,
            "push_start_date": push_start,
            "left_on_calendar": (
                f"{read_from} to {read_to}" if keep_on_calendar else None
            ),
            "warnings": warnings,
        },
        indent=1,
    )
