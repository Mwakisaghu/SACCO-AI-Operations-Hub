"""Financial Analyst schedules: timing, duplicate prevention, unchanged data, missed runs, failures and retries."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select, text

from app.agents.financial_analyst.models import AnalystRun, AnalystSchedule
from app.agents.financial_analyst.schedules import next_run, periodic
from app.platform.ai.service import set_provider_override
from tests.analyst_helpers import BASE, ScriptedProvider, good_result, submit

NAIROBI = ZoneInfo("Africa/Nairobi")


@pytest.fixture(autouse=True)
def _no_provider():
    yield
    set_provider_override(None)


def sched(**kw) -> AnalystSchedule:
    base = {"frequency": "daily", "time_of_day": "07:30", "weekday": None, "day_of_month": None, "run_on": None}
    return AnalystSchedule(**{**base, **kw})


def test_next_run_times():
    after = datetime(2026, 12, 9, 6, 0, tzinfo=UTC)  # 09:00 in Nairobi (UTC+3)
    assert next_run(sched(), after, NAIROBI) == datetime(2026, 12, 10, 4, 30, tzinfo=UTC)
    assert next_run(sched(time_of_day="10:00"), after, NAIROBI) == datetime(2026, 12, 9, 7, 0, tzinfo=UTC)
    # Weekly on Monday (9 December 2026 is a Wednesday).
    assert next_run(sched(frequency="weekly", weekday=0), after, NAIROBI).date().isoformat() == "2026-12-14"
    # Monthly: the 5th, and the last day of the month.
    assert next_run(sched(frequency="monthly", day_of_month=5), after, NAIROBI).date().isoformat() == "2027-01-05"
    assert next_run(sched(frequency="monthly", day_of_month=0), after, NAIROBI).astimezone(NAIROBI).date() \
        .isoformat() == "2026-12-31"
    feb = datetime(2027, 2, 1, tzinfo=UTC)
    assert next_run(sched(frequency="monthly", day_of_month=0), feb, NAIROBI).astimezone(NAIROBI).day == 28
    # Once: in the future, or None when past.
    assert next_run(sched(frequency="once", run_on="2026-12-20"), after, NAIROBI) == \
        datetime(2026, 12, 20, 4, 30, tzinfo=UTC)
    assert next_run(sched(frequency="once", run_on="2026-12-01"), after, NAIROBI) is None


def create(client, h, **kw):
    body = {"name": "Monthly performance", "quick_action": "performance", "frequency": "daily",
            "time_of_day": "07:00", "period_rule": "latest", **kw}
    r = client.post(f"{BASE}/schedules", headers=h, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def make_due(db, schedule_id: str, minutes_ago: int = 1) -> datetime:
    due = datetime.now(UTC) - timedelta(minutes=minutes_ago)
    db.execute(text("UPDATE analyst_schedules SET next_run_at = :t WHERE id = :id"), {"t": due, "id": schedule_id})
    db.commit()
    return due


def test_schedule_validation_and_crud(client, fr):
    h = fr["h"]
    bad = [{"frequency": "hourly"}, {"time_of_day": "7:00"}, {"frequency": "weekly"},
           {"frequency": "monthly", "day_of_month": 31}, {"frequency": "once", "run_on": "2020-01-01"},
           {"period_rule": "dataset"}, {"name": ""}]
    for b in bad:
        body = {"name": "x", "quick_action": "risk", "frequency": "daily", "time_of_day": "07:00", **b}
        assert client.post(f"{BASE}/schedules", headers=h, json=body).status_code == 422, b
    s = create(client, h, frequency="weekly", weekday=0, on_unchanged="monitoring_update")
    assert s["enabled"] and s["next_run_at"] and s["description"] == "Every Monday at 07:00"
    assert s["time_zone"] == "Africa/Nairobi" and s["run_as"]
    off = client.post(f"{BASE}/schedules/{s['id']}/enabled", headers=h, json={"enabled": False}).json()
    assert off["enabled"] is False and off["next_run_at"] is None
    on = client.post(f"{BASE}/schedules/{s['id']}/enabled", headers=h, json={"enabled": True}).json()
    assert on["next_run_at"]
    upd = client.put(f"{BASE}/schedules/{s['id']}", headers=h,
                     json={"name": "Renamed", "request": "Board pack", "frequency": "monthly", "day_of_month": 0,
                           "time_of_day": "18:00", "period_rule": "previous_month"}).json()
    assert upd["name"] == "Renamed" and upd["description"] == "Monthly on the last day at 18:00"
    assert client.delete(f"{BASE}/schedules/{s['id']}", headers=h).status_code == 204
    assert client.get(f"{BASE}/schedules", headers=h).json() == []


def test_due_schedule_runs_once_and_never_twice(client, fr, db):
    s = create(client, fr["h"])
    set_provider_override(ScriptedProvider(submit(good_result)))
    make_due(db, s["id"])
    assert periodic(datetime.now(UTC)) == 1
    runs = db.scalars(select(AnalystRun)).all()
    assert len(runs) == 1 and runs[0].trigger == "scheduled" and runs[0].status == "completed"
    after = client.get(f"{BASE}/schedules", headers=fr["h"]).json()[0]
    assert after["last_status"] == "completed" and after["last_run_id"] == str(runs[0].id)
    assert datetime.fromisoformat(after["next_run_at"]) > datetime.now(UTC)
    # Calling the hook again (or from a second scheduler process) queues nothing.
    assert periodic(datetime.now(UTC)) == 0
    # The same occurrence cannot be inserted twice (unique index).
    db.expire_all()
    with pytest.raises(Exception, match="uq_analyst_runs_occurrence"):
        db.execute(text("INSERT INTO analyst_runs (id, organisation_id, run_number, title, request, parameters, "
                        "trigger, schedule_id, scheduled_for, attempt, status, stages, skills, data_used, tool_calls, "
                        "checks, revised, created_at, updated_at) SELECT gen_random_uuid(), organisation_id, 99, title, "
                        "request, parameters, trigger, schedule_id, scheduled_for, attempt, 'queued', stages, skills, "
                        "data_used, tool_calls, checks, revised, now(), now() FROM analyst_runs"))
        db.commit()
    db.rollback()


def test_unchanged_data_is_skipped(client, fr, db):
    s = create(client, fr["h"], on_unchanged="skip")
    set_provider_override(ScriptedProvider(submit(good_result)))
    make_due(db, s["id"])
    periodic(datetime.now(UTC))
    make_due(db, s["id"])
    periodic(datetime.now(UTC))
    runs = db.scalars(select(AnalystRun).order_by(AnalystRun.run_number)).all()
    assert [r.status for r in runs] == ["completed", "skipped"]
    assert "No new data" in runs[1].message and runs[1].input_tokens == 0
    assert client.get(f"{BASE}/schedules", headers=fr["h"]).json()[0]["last_status"] == "skipped"


def test_unchanged_data_monitoring_update(client, fr, db):
    s = create(client, fr["h"], on_unchanged="monitoring_update")
    set_provider_override(ScriptedProvider(submit(good_result)))
    make_due(db, s["id"])
    periodic(datetime.now(UTC))

    def check(messages, tools, force):
        assert "Monitoring update" in messages[0]["content"] and "PREVIOUS RESULT" in messages[0]["content"]
        return submit(good_result)(messages, tools, force)

    set_provider_override(ScriptedProvider(check))
    make_due(db, s["id"])
    periodic(datetime.now(UTC))
    runs = db.scalars(select(AnalystRun).order_by(AnalystRun.run_number)).all()
    assert [r.status for r in runs] == ["completed", "completed"]


def test_new_data_is_analysed_again(client, fr, db):
    from tests import fr_fixtures as fx
    from tests.fr_helpers import upload

    s = create(client, fr["h"], on_unchanged="skip")
    set_provider_override(ScriptedProvider(submit(good_result), submit(good_result)))
    make_due(db, s["id"])
    periodic(datetime.now(UTC))
    # A new import (a re-import of Q1) changes the data fingerprint.
    upload(client, fr["h"], "trial_balance", "tb_q1.xlsx", fx.q1_tb_xlsx(), period_start="2026-01-01",
           period_end="2026-03-31", dataset_kind="actual")
    make_due(db, s["id"])
    periodic(datetime.now(UTC))
    runs = db.scalars(select(AnalystRun).order_by(AnalystRun.run_number)).all()
    assert [r.status for r in runs] == ["completed", "completed"]
    assert runs[0].data_fingerprint != runs[1].data_fingerprint


def test_missed_occurrences_produce_one_catch_up_run(client, fr, db):
    s = create(client, fr["h"])
    set_provider_override(ScriptedProvider(submit(good_result)))
    make_due(db, s["id"], minutes_ago=3 * 24 * 60 + 5)  # the scheduler was down for three days
    assert periodic(datetime.now(UTC)) == 1
    run = db.scalars(select(AnalystRun)).one()
    assert run.status == "completed"
    detail = client.get(f"{BASE}/runs/{run.id}", headers=fr["h"]).json()
    assert detail["trigger"] == "scheduled"
    sched_row = db.get(AnalystSchedule, run.schedule_id)
    assert sched_row.next_run_at > datetime.now(UTC)


def test_provider_failure_schedules_retries_then_gives_up(client, fr, db):
    s = create(client, fr["h"])
    set_provider_override(ScriptedProvider(fail_with="The AI provider is rate-limiting requests."))
    make_due(db, s["id"])
    periodic(datetime.now(UTC))
    row = db.scalars(select(AnalystSchedule)).one()
    assert row.last_status == "failed" and row.retry_at is not None and row.consecutive_failures == 1
    assert "retry is scheduled" in row.last_message
    for attempt in (2, 3):
        db.execute(text("UPDATE analyst_schedules SET retry_at = now() - interval '1 minute'"))
        db.commit()
        assert periodic(datetime.now(UTC)) == 1
        db.expire_all()
    runs = db.scalars(select(AnalystRun).order_by(AnalystRun.run_number)).all()
    assert [r.attempt for r in runs] == [1, 2, 3] and len({r.scheduled_for for r in runs}) == 1
    row = db.scalars(select(AnalystSchedule)).one()
    assert row.retry_at is None and row.consecutive_failures == 3 and row.enabled  # carries on with the next occurrence
    # Success resets the failure count.
    set_provider_override(ScriptedProvider(submit(good_result)))
    make_due(db, s["id"])
    periodic(datetime.now(UTC))
    db.expire_all()
    assert db.scalars(select(AnalystSchedule)).one().consecutive_failures == 0


def test_running_previous_occurrence_is_not_duplicated(client, fr, db):
    s = create(client, fr["h"])
    set_provider_override(ScriptedProvider(submit(good_result)))
    make_due(db, s["id"])
    periodic(datetime.now(UTC))
    run = db.scalars(select(AnalystRun)).one()
    db.execute(text("ALTER TABLE analyst_runs DISABLE TRIGGER analyst_runs_immutable"))
    db.execute(text("UPDATE analyst_runs SET status = 'running' WHERE id = :id"), {"id": run.id})
    db.execute(text("ALTER TABLE analyst_runs ENABLE TRIGGER analyst_runs_immutable"))
    db.commit()
    make_due(db, s["id"])
    assert periodic(datetime.now(UTC)) == 0
    row = db.scalars(select(AnalystSchedule)).one()
    db.refresh(row)
    assert row.last_status == "skipped" and "still running" in row.last_message


def test_disabled_schedule_and_inactive_owner(client, fr, db):
    s = create(client, fr["h"])
    client.post(f"{BASE}/schedules/{s['id']}/enabled", headers=fr["h"], json={"enabled": False})
    db.execute(text("UPDATE analyst_schedules SET next_run_at = now() - interval '1 minute'"))
    db.commit()
    assert periodic(datetime.now(UTC)) == 0  # disabled: never picked up
    client.post(f"{BASE}/schedules/{s['id']}/enabled", headers=fr["h"], json={"enabled": True})
    db.execute(text("UPDATE user_organisations SET is_active = false WHERE user_id = :u"),
               {"u": fr["users"]["member"].id})
    make_due(db, s["id"])
    assert periodic(datetime.now(UTC)) == 0
    row = db.scalars(select(AnalystSchedule)).one()
    db.refresh(row)
    assert row.last_status == "failed" and "no longer active" in row.last_message


def test_one_off_schedule_disables_itself(client, fr, db):
    tomorrow = (datetime.now(NAIROBI) + timedelta(days=1)).date().isoformat()
    s = create(client, fr["h"], frequency="once", run_on=tomorrow)
    set_provider_override(ScriptedProvider(submit(good_result)))
    # Its moment arrives: today, a minute ago.
    now_local = datetime.now(NAIROBI) - timedelta(minutes=1)
    db.execute(text("UPDATE analyst_schedules SET run_on = :d, time_of_day = :t"),
               {"d": now_local.date().isoformat(), "t": now_local.strftime("%H:%M")})
    db.commit()
    make_due(db, s["id"])
    assert periodic(datetime.now(UTC)) == 1
    row = db.scalars(select(AnalystSchedule)).one()
    db.refresh(row)
    assert row.enabled is False and row.next_run_at is None and row.last_status == "completed"


def test_run_now_and_history_filter(client, fr):
    s = create(client, fr["h"])
    set_provider_override(ScriptedProvider(submit(good_result)))
    r = client.post(f"{BASE}/schedules/{s['id']}/run-now", headers=fr["h"])
    assert r.status_code == 202 and r.json()["status"] == "completed"
    hist = client.get(f"{BASE}/runs", headers=fr["h"], params={"schedule_id": s["id"]}).json()
    assert hist["total"] == 1


def test_scheduled_period_rule_without_data_is_skipped(client, fr, db):
    s = create(client, fr["h"], period_rule="previous_month")  # no dataset ends at the end of last month
    set_provider_override(ScriptedProvider())
    make_due(db, s["id"])
    periodic(datetime.now(UTC))
    run = db.scalars(select(AnalystRun)).one()
    assert run.status == "skipped" and "No imported period matches" in run.message
