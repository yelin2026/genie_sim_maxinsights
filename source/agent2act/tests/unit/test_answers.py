# Copyright (c) 2023-2026, AgiBot Inc. All Rights Reserved.
# Author: Genie Sim Team
# License: Mozilla Public License Version 2.0

"""Structured answers: decision field, evaluator file channel, runtime submission and prompt."""

import json
from copy import deepcopy

import pytest

from agent2act.adapters.planners.chat_completions import ChatCompletionsPlanner
from agent2act.adapters.planners.embodied import EmbodiedPlanner
from agent2act.adapters.planners.responses import ResponsesPlanner
from agent2act.application.answers import ENV_VAR, AnswerChannel
from agent2act.bootstrap import build_session
from agent2act.domain.models import ContractError, Decision

SCHEMA = {
    "atom": "CS-TEST",
    "keys": {
        "count": {"type": "number"},
        "task_done": {"type": "bool", "until_true": True, "desc": "declare the task finished"},
        "clarify": {"type": "string", "desc": "clarifying question"},
        "refuse": {"type": "string", "desc": "reason the task cannot be done"},
    },
}


def _hold(**extra):
    return {
        "mode": "motion",
        "instruction": "hold and answer",
        "reason": "the count is visible",
        "motion": {"frame": "base_link", "waypoints": [{"duration_s": 0.1}]},
        **extra,
    }


def _lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def channel(tmp_path):
    (tmp_path / "answer_schema.json").write_text(json.dumps(SCHEMA), encoding="utf-8")
    return AnswerChannel(tmp_path / "answers.jsonl")


def test_decision_accepts_answers_with_any_status():
    assert Decision.from_dict(_hold(answers={"count": 3})).answers == {"count": 3}
    done = Decision.from_dict(
        {"mode": "motion", "instruction": "done", "reason": "all in", "status": "complete", "answers": {"task_done": True}}
    )
    assert done.answers == {"task_done": True}
    # Default and "nothing new" both mean no submission.
    assert Decision.from_dict(_hold()).answers is None
    assert Decision.from_dict(_hold(answers={})).answers is None


@pytest.mark.parametrize("bad", [[["count", 3]], "count=3", {"": 1}, {" ": 1}])
def test_decision_rejects_malformed_answers(bad):
    with pytest.raises(ContractError, match="answer"):
        Decision.from_dict(_hold(answers=bad))


def test_channel_without_schema_offers_no_context(tmp_path):
    channel = AnswerChannel(tmp_path / "answers.jsonl")
    assert channel.context() is None
    (tmp_path / "answer_schema.json").write_text(json.dumps({"keys": {}}), encoding="utf-8")
    assert channel.context() is None


def test_channel_writes_evaluator_format_and_locks_keys(channel):
    result = channel.submit({"count": 3, "clarify": "which one?"})
    assert result["written"] == {"count": 3, "clarify": "which one?"}
    # One JSONL line in the bmk/answers.py multi-key form.
    assert _lines(channel.path) == [{"answers": {"count": 3, "clarify": "which one?"}}]
    again = channel.submit({"count": 4, "colour": "red"})
    assert again["written"] == {}
    assert again["skipped"] == {"count": "already submitted", "colour": "unknown key"}
    assert len(_lines(channel.path)) == 1
    assert channel.context()["submitted"] == {"count": 3, "clarify": "which one?"}


def test_until_true_key_stays_open_until_true(channel):
    channel.submit({"task_done": False})
    channel.submit({"task_done": True})
    assert channel.submit({"task_done": False})["skipped"] == {"task_done": "already submitted"}
    assert _lines(channel.path) == [{"answers": {"task_done": False}}, {"answers": {"task_done": True}}]


def test_channel_rejects_non_json_values(channel):
    with pytest.raises(ContractError, match="plain JSON"):
        channel.submit({"count": float("nan")})
    assert not channel.path.exists()


def test_channel_from_env(monkeypatch, tmp_path):
    monkeypatch.delenv(ENV_VAR, raising=False)
    assert AnswerChannel.from_env() is None
    monkeypatch.setenv(ENV_VAR, str(tmp_path / "a.jsonl"))
    assert AnswerChannel.from_env().path == tmp_path / "a.jsonl"


class _RecordingPlanner:
    def __init__(self, decisions):
        self.decisions = [Decision.from_dict(d) for d in decisions]
        self.contexts = []

    def reset(self):
        pass

    def decide(self, observation, context):
        self.contexts.append(deepcopy(context))
        return self.decisions[len(self.contexts) - 1]

    def close(self):
        pass


def _session(config, monkeypatch, tmp_path, decisions, schema=True):
    if schema:
        (tmp_path / "answer_schema.json").write_text(json.dumps(SCHEMA), encoding="utf-8")
    monkeypatch.setenv(ENV_VAR, str(tmp_path / "answers.jsonl"))
    config["execution"]["execute_steps"] = 2
    config["execution"]["max_replans"] = 1
    config["planner"]["decisions"] = [_hold()]
    session = build_session(config)
    planner = _RecordingPlanner(decisions)
    session.runtime.planner = planner
    events = []
    sink = session.runtime.event_sink
    session.runtime.event_sink = lambda event: (events.append(event), sink(event))
    return session, planner, events


def test_runtime_submits_answers_and_tells_the_model(config, observation, monkeypatch, tmp_path):
    session, planner, events = _session(
        config, monkeypatch, tmp_path, [_hold(answers={"clarify": "which bottle?"}), _hold()]
    )
    with session:
        chunk = session.runtime.step(observation)
        assert chunk.steps >= 1  # answering does not stop the robot from being driven
        session.runtime.step(observation)
    assert _lines(tmp_path / "answers.jsonl") == [{"answers": {"clarify": "which bottle?"}}]
    first, second = planner.contexts
    assert set(first["answers"]["keys"]) == set(SCHEMA["keys"])
    assert first["answers"]["submitted"] == {}
    assert second["answers"]["submitted"] == {"clarify": "which bottle?"}
    submitted = [e for e in events if e.get("status") == "answers_submitted"]
    assert submitted and submitted[0]["written"] == {"clarify": "which bottle?"}


def test_answers_survive_a_rejected_motion(config, observation, monkeypatch, tmp_path):
    bad_motion = _hold(answers={"count": 2})
    bad_motion["motion"] = {"frame": "nowhere", "waypoints": [{}]}
    session, planner, _ = _session(config, monkeypatch, tmp_path, [bad_motion, _hold()])
    with session:
        session.runtime.step(observation)
    # The decision was rejected after the answer was formed; the answer still counts once.
    assert _lines(tmp_path / "answers.jsonl") == [{"answers": {"count": 2}}]


def test_runtime_without_schema_leaves_context_unchanged(config, observation, monkeypatch, tmp_path):
    session, planner, _ = _session(config, monkeypatch, tmp_path, [_hold()], schema=False)
    with session:
        session.runtime.step(observation)
    assert "answers" not in planner.contexts[0]


def test_runtime_without_channel(config, observation, monkeypatch):
    monkeypatch.delenv(ENV_VAR, raising=False)
    config["planner"]["decisions"] = [_hold(answers={"count": 1})]
    with build_session(config) as session:
        assert session.runtime.answers is None
        session.runtime.step(observation)  # answers are dropped (logged), the motion still runs


@pytest.mark.parametrize("planner_type", [ResponsesPlanner, ChatCompletionsPlanner, EmbodiedPlanner])
def test_prompt_and_wire_state_include_answers_only_when_offered(planner_type, observation, motion_decision):
    calls = []
    decision = {**motion_decision, "answers": {"count": 3}}

    def post(body):
        calls.append(body)
        text = json.dumps(decision)
        if "messages" in body:
            return {"choices": [{"finish_reason": "stop", "message": {"content": text}}]}
        return {"output": [{"type": "message", "content": [{"type": "output_text", "text": text}]}]}

    context = {
        "sequence": 1,
        "planning_attempt": 0,
        "robot": {"dt_s": 0.02, "gripper_bounds": [[-1, 0]] * 2},
        "execution": {"mode": "motion", "allowed_modes": ["motion"], "execute_steps": 20, "motion_frame": "base_link"},
        "gripper_commands": [0, 0],
        "recent_events": [],
    }
    planner = planner_type(model="test", post=post, compact_motion_context=True)
    try:
        planner.decide(observation, context)
        offered = {**context, "answers": {"keys": SCHEMA["keys"], "submitted": {}}}
        result = planner.decide(observation, offered)
        assert result.answers == {"count": 3}
    finally:
        planner.close()

    def text(body):
        if "messages" in body:
            system = body["messages"][0]["content"]
            user = body["messages"][1]["content"][0]["text"]
        else:
            system = "\n".join(p["text"] for m in body["input"] if m["role"] == "developer" for p in m["content"])
            user = body["input"][0]["content"][0]["text"]
        return system, json.loads(user)

    plain_system, plain_state = text(calls[0])
    system, state = text(calls[1])
    assert "STRUCTURED ANSWERS" not in plain_system and "answers" not in plain_state
    assert "STRUCTURED ANSWERS" in system
    assert state["answers"]["keys"]["task_done"]["until_true"] is True
