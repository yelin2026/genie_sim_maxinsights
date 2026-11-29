# Copyright (c) 2023-2026, AgiBot Inc. All Rights Reserved.
# Author: Genie Sim Team
# License: Mozilla Public License Version 2.0

"""Opt-in mobile-base moves: compiled as one POSE_DELTA chunk, issued whole, encoded as wheels."""

import math

import pytest

from agent2act.adapters.motion.base import BaseMotionExecutor
from agent2act.adapters.planners.motion_context import motion_only_state
from agent2act.adapters.simulators.corobot import encode_result
from agent2act.bootstrap import build_session
from agent2act.domain.models import ContractError, Decision
from agent2act.domain.timing import MotionTiming
from agent2act.execution.motion import MotionCompiler


def base_decision(move, **extra):
    return {
        "mode": "motion",
        "instruction": "drive",
        "reason": "target out of reach",
        "motion": {"frame": "base_link", "waypoints": [{"base_move": move, **extra}]},
    }


def executor(spec, options=None):
    return BaseMotionExecutor(MotionCompiler(spec, MotionTiming()), spec, options or {})


def test_base_move_compiles_to_constant_pose_delta(spec, observation):
    ex = executor(spec)
    chunk = ex.generate(observation, Decision.from_dict(base_decision([1.0, 0.0, 0.0])))
    # 1 m at 0.5 m/s planned speed + 1 s settle = 3 s; dt 0.05 s -> 60 steps.
    assert chunk.steps == 60
    assert all(row == [1.0, 0.0, 0.0] for row in chunk.base)
    n = len(spec.left_joints)
    assert all(row == observation.joints[:n] for row in chunk.left_arm)
    wire = encode_result(chunk, history={}, need_depth=False)["result"]
    assert wire["wheels"] == {"kind": "POSE_DELTA", "values": chunk.base}
    assert ex.describe()["base_control"]["waypoint_field"] == "base_move"
    turn = ex.generate(observation, Decision.from_dict(base_decision([0, 0, -math.pi / 2])))
    assert turn.steps == math.ceil((math.pi / 2 / 0.8 + 1.0) / spec.dt_s - 1e-9)


def test_base_move_rejects_mixed_or_oversized_waypoints(spec, observation):
    ex = executor(spec, {"max_translation_m": 1.0})
    with pytest.raises(ContractError, match="exceeds max_translation_m"):
        ex.generate(observation, Decision.from_dict(base_decision([1.2, 0, 0])))
    with pytest.raises(ContractError, match="accepts only grippers"):
        ex.generate(
            observation,
            Decision.from_dict(base_decision([0.2, 0, 0], right_pose=[0.4, -0.2, 0.5, 0, 0, 0, 1])),
        )
    decision = base_decision([0.2, 0, 0])
    decision["motion"]["waypoints"].append({"duration_s": 0.5})
    with pytest.raises(ContractError, match="only waypoint"):
        ex.generate(observation, Decision.from_dict(decision))
    with pytest.raises(ContractError, match="base_control accepts only"):
        executor(spec, {"speed": 1})


def test_arm_motion_is_delegated_unchanged(spec, observation, motion_decision):
    chunk = executor(spec).generate(observation, Decision.from_dict(motion_decision))
    assert chunk.base == []
    assert "wheels" not in encode_result(chunk, history={}, need_depth=False)["result"]


def test_runtime_issues_base_chunk_whole_and_context_exposes_it(config, request_payload):
    config["execution"]["execute_steps"] = 8
    config["motion_backend"] = {"type": "local_interpolation", "base_control": {}}
    config["planner"]["decisions"] = [base_decision([0.6, 0.2, 0.3])]
    events = []
    with build_session(config, event_sink=events.append) as session:
        reply = session.handle(request_payload)["result"]
        described = session.runtime.router.describe()
    values = reply["wheels"]["values"]
    assert len(values) == len(reply["left_arm"]["values"]) > 8
    assert values[-1] == [0.6, 0.2, 0.3]
    issued = next(e for e in events if e.get("status") == "issued")
    assert issued["issued_endpoint"]["base_move"] == [0.6, 0.2, 0.3]
    assert described["executors"]["motion"]["base_control"]["max_translation_m"] == 1.5
    state = {"states": {}, "context": {"execution": described}}
    assert "base_control" in motion_only_state(state)["context"]["execution"]


def test_without_base_control_base_move_is_rejected(config, request_payload):
    config["planner"]["decisions"] = [base_decision([0.5, 0, 0])]
    config["execution"]["max_replans"] = 0
    with build_session(config) as session:
        with pytest.raises(Exception):
            session.handle(request_payload)
