# Copyright (c) 2023-2026, AgiBot Inc. All Rights Reserved.
# Author: Genie Sim Team
# License: Mozilla Public License Version 2.0

"""Mobile-base moves for motion decisions (opt-in ``motion_backend.base_control``).

A waypoint ``base_move: [forward_m, left_m, yaw_rad]`` is a pose delta relative to the base pose
when the chunk starts, expressed in that base frame. The simulator (CoRobot ``wheels`` POSE_DELTA)
servoes the base to that target in closed loop and keeps holding it afterwards; this adapter only
issues the command. Arms hold their measured joints and ride with the base."""

import math
from copy import deepcopy
from typing import Any

from agent2act.adapters.telemetry import record_artifact
from agent2act.domain.actions import hold_chunk
from agent2act.domain.models import (
    ActionChunk,
    ContractError,
    Decision,
    Observation,
    RobotSpec,
    number,
    vector,
)
from agent2act.domain.ports import ActionExecutor
from agent2act.domain.validation import ActionValidator

_DEFAULTS = {
    "max_translation_m": 1.5,
    "max_rotation_rad": math.pi,
    "linear_speed_m_s": 0.5,
    "angular_speed_rad_s": 0.8,
    "min_duration_s": 1.0,
    # Extra deadline so a 1 m drive is at rest before the next observation (simulator settle wait is 2 s).
    "settle_s": 1.0,
}


def base_options(options: Any) -> dict[str, float]:
    if options is True or options == {}:
        options = {}
    if not isinstance(options, dict) or set(options) - set(_DEFAULTS):
        raise ContractError(f"base_control accepts only {sorted(_DEFAULTS)}")
    result = dict(_DEFAULTS)
    for key, value in options.items():
        result[key] = number(value, f"base_control.{key}")
        if result[key] < 0 or (result[key] == 0 and key != "settle_s"):
            raise ContractError(f"base_control.{key} must be positive")
    if result["max_rotation_rad"] > math.pi + 1e-9:
        raise ContractError("base_control.max_rotation_rad must not exceed pi")
    return result


class BaseMotionExecutor:
    """Compile ``base_move`` waypoints; delegate every other motion to the wrapped compiler."""

    mode = "motion"

    def __init__(self, executor: ActionExecutor, spec: RobotSpec, options: Any) -> None:
        try:
            self.options = base_options(options)
        except ContractError:
            executor.close()
            raise
        self.executor = executor
        self.spec = spec
        self.validator = ActionValidator(spec)
        self.closed = False

    def describe(self) -> dict[str, Any]:
        o = self.options
        return {
            **self.executor.describe(),
            "base_control": {
                "waypoint_field": "base_move",
                "units": "[forward_m, left_m, yaw_rad]",
                "frame": "current base_link at the start of the move (x forward, y left, z up)",
                "positive_yaw": "counterclockwise seen from above (turn left); negative turns right",
                "max_translation_m": o["max_translation_m"],
                "max_rotation_rad": o["max_rotation_rad"],
                "planned_speeds": {
                    "linear_m_s": o["linear_speed_m_s"],
                    "angular_rad_s": o["angular_speed_rad_s"],
                },
                "min_duration_s": o["min_duration_s"],
                "settle_s": o["settle_s"],
                "world_pose_observed": False,
                "meaning": "Relative base pose target. The simulator servoes the base to it in closed loop, holds it "
                "while later arm actions run, and waits for the base to settle before the next observation. "
                "No world base pose is reported; confirm the new position from the next images.",
            },
        }

    def generate(self, observation: Observation, decision: Decision) -> ActionChunk:
        if self.closed:
            raise RuntimeError("base motion executor is closed")
        motion = decision.motion
        waypoints = motion.get("waypoints") if isinstance(motion, dict) else None
        if not isinstance(waypoints, list) or not any(
            isinstance(w, dict) and "base_move" in w for w in waypoints
        ):
            return self.executor.generate(observation, decision)
        if len(waypoints) != 1:
            raise ContractError("base_move must be the only waypoint of its decision")
        waypoint = waypoints[0]
        extra = set(waypoint) - {"base_move", "grippers", "duration_s"}
        if extra:
            raise ContractError(
                f"a base_move waypoint accepts only grippers and duration_s besides base_move, not {sorted(extra)}; "
                "arms keep their joint angles and ride with the base. Move arms or waist in a separate decision."
            )
        dx, dy, dyaw = vector(waypoint["base_move"], 3, "base_move")
        distance = math.hypot(dx, dy)
        o = self.options
        if distance > o["max_translation_m"] + 1e-9:
            raise ContractError(
                f"base_move translation {distance:.3f} m exceeds max_translation_m {o['max_translation_m']}; split the move"
            )
        if abs(dyaw) > o["max_rotation_rad"] + 1e-9:
            raise ContractError(
                f"base_move yaw {dyaw:.3f} rad exceeds max_rotation_rad {o['max_rotation_rad']:.3f}; split the turn"
            )
        duration = max(
            o["min_duration_s"],
            distance / o["linear_speed_m_s"] + abs(dyaw) / o["angular_speed_rad_s"] + o["settle_s"],
            number(waypoint.get("duration_s", 0.0), "waypoint duration_s"),
        )
        steps = math.ceil(duration / self.spec.dt_s - 1e-9)
        if steps > self.spec.max_chunk_steps:
            raise ContractError("base_move duration exceeds robot max_chunk_steps; split the move")
        chunk = hold_chunk(observation, self.spec, steps=steps)
        if "grippers" in waypoint and waypoint["grippers"] is not None:
            grippers = vector(waypoint["grippers"], 2, "waypoint grippers")
            chunk.grippers = [list(grippers) for _ in range(steps)]
        target = [dx, dy, dyaw]
        chunk.base = [list(target) for _ in range(steps)]
        chunk.metadata.update(
            compiler="base_move",
            motion_steps=steps,
            target_hold_steps=0,
            base_motion={
                "commanded_delta": target,
                "duration_s": steps * self.spec.dt_s,
                "meaning": "Commanded base pose delta; the simulator servoes it in closed loop. Actual arrival must "
                "be checked in the next observation.",
            },
        )
        self.validator.validate(chunk, observation)
        record_artifact(
            "motion-base-move", {"base_move": target, "steps": steps, "waypoint": deepcopy(waypoint)}
        )
        return chunk

    def reset(self) -> None:
        self.executor.reset()

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            self.executor.close()
