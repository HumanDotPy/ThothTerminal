from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from thoth_terminal import renewable_goals as goals
from thoth_terminal.models import Base, CloudGoalEvent
from thoth_terminal.renewable_goals import Command, GoalLoop


@pytest.fixture
def loop(tmp_path, monkeypatch):
    engine = create_engine("sqlite:///" + (tmp_path / "goals.db").as_posix())
    Base.metadata.create_all(engine)
    monkeypatch.setattr(goals, "evidence", lambda db, query: [{"id": 9, "title": "a test document"}])
    yield GoalLoop(sessionmaker(engine), answer, "deepseek", "test")
    engine.dispose()


def answer(prompt, cancel):
    return dict(summary="Evidence recorded", query="follow up", sources=[9], complete=False)


def start(loop, calls=2):
    return loop.command(Command(action="start", instruction="/goal Monitor research", calls=calls))


def status(loop):
    return loop.command(Command(action="status"))


def test_deepseek_transport_metadata_does_not_break_checkpoint(loop, monkeypatch):
    import json
    from unittest.mock import Mock

    import requests
    from thoth_terminal.web import goal_api

    response = Mock(status_code=200)
    response.json.return_value = {
        "choices": [{"message": {"content": json.dumps(answer("", None))}}],
        "usage": {"total_tokens": 114},
    }
    monkeypatch.setattr(requests, "post", Mock(return_value=response))
    monkeypatch.setattr(goal_api.settings, "deepseek_api_key", "fixture")
    loop.infer = goal_api.deepseek
    start(loop, calls=1)
    loop.step()
    assert status(loop)["checkpoint"] == answer("", None)


def test_budget_recovery_and_completion(loop):
    start(loop, calls=1)
    loop.step()
    first = status(loop)
    assert first["status"] == "paused" and first["remaining"] == 0
    assert first["objective"] == "Monitor research"
    with pytest.raises(ValueError, match="Renew"):
        loop.command(Command(action="resume", goal_id=first["id"]))

    def next_turn(prompt, cancel):
        assert "Evidence recorded" in prompt and "follow up" in prompt
        assert "Check the date" in prompt
        return dict(answer(prompt, cancel), complete=True)

    recovered = GoalLoop(loop.factory, next_turn, "deepseek", "test")
    recovered.command(Command(action="steer", goal_id=first["id"], instruction="Check the date"))
    recovered.command(Command(action="renew", goal_id=first["id"], calls=3))
    recovered.step()
    assert status(loop)["status"] == "complete"
    assert status(loop)["calls"] == 2
    assert loop.step() is None
    with loop.factory() as db:
        assert db.query(CloudGoalEvent).filter_by(event_kind="checkpoint").count() == 2


@pytest.mark.parametrize("action", ["pause", "stop", "steer"])
def test_control_fences_late_reply_and_prevents_double_claim(loop, action):
    goal = start(loop)

    def late(prompt, cancel):
        other = GoalLoop(loop.factory, answer, "deepseek", "test")
        assert (other.step() or 0) > 0
        loop.command(Command(action=action, goal_id=goal["id"], instruction="New direction"))
        assert cancel.is_set()
        return answer(prompt, cancel)

    loop.infer = late
    loop.step()
    state = status(loop)
    assert state["checkpoint"] == {} and state["remaining"] == 1
    assert state["status"] == {"stop": "stopped", "pause": "paused", "steer": "running"}[action]


def test_recover_expired_lease_without_refunding_failed_call(loop, monkeypatch):
    start(loop)
    now = goals.time.time()

    def crash(prompt, cancel):
        raise SystemExit

    loop.infer = crash
    with pytest.raises(SystemExit):
        loop.step()
    recovered = GoalLoop(loop.factory, answer, "deepseek", "test")
    assert (recovered.step() or 0) > 0
    monkeypatch.setattr(goals.time, "time", lambda: now + 200)
    recovered.step()
    assert status(loop)["calls"] == 2
    assert status(loop)["status"] == "paused"


def test_bad_citation_cannot_replace_last_checkpoint(loop, monkeypatch):
    start(loop)
    loop.step()
    assert (loop.step() or 0) > 0
    now = goals.time.time()
    monkeypatch.setattr(goals.time, "time", lambda: now + 350)
    loop.infer = lambda *_: dict(summary="unsupported", query="", sources=[55], complete=True)
    loop.step()
    state = status(loop)
    assert state["error"] and state["status"] == "paused"
    assert state["checkpoint"]["summary"] == "Evidence recorded"


def test_opt_in_daily_renewal_never_accumulates_missed_days(loop, monkeypatch):
    now = goals.time.time()
    goal = loop.command(Command(action="start", instruction="Monitor", calls=1, daily=True))
    loop.step()
    assert status(loop)["remaining"] == 0 and status(loop)["daily"]
    monkeypatch.setattr(goals.time, "time", lambda: now + 3600)
    assert (loop.step() or 0) > 80000
    monkeypatch.setattr(goals.time, "time", lambda: now + 3 * 86400)
    loop.step()
    assert status(loop)["remaining"] == 0 and status(loop)["calls"] == 2
    loop.command(Command(action="stop", goal_id=goal["id"]))
    monkeypatch.setattr(goals.time, "time", lambda: now + 5 * 86400)
    assert loop.step() is None
