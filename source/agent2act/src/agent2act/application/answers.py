# Copyright (c) 2023-2026, AgiBot Inc. All Rights Reserved.
# Author: Genie Sim Team
# License: Mozilla Public License Version 2.0

"""Structured-answer channel to an external evaluator.

Some tasks are scored on information the robot reports (a count, a clarifying question, a refusal,
a completion claim, a remembered fact) rather than only on scene state. The evaluator writes an
``answer_schema.json`` next to the answer file at episode start:
    {"keys": {"<key>": {"type": ..., "desc": ..., "until_true"?: true}, ...}, ...}
and reads the answer file, a JSONL file with one ``{"answers": {"<key>": <value>, ...}}`` per line.
Each key counts only on its first submission; a key marked ``until_true`` stays open until it is
submitted as ``true``. This mirrors the evaluator so the model is told what is already recorded.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from agent2act.domain.errors import ContractError

ENV_VAR = "AGENT2ACT_ANSWER_FILE"
SCHEMA_NAME = "answer_schema.json"


class AnswerChannel:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.submitted: dict[str, Any] = {}

    @classmethod
    def from_env(cls) -> AnswerChannel | None:
        path = os.environ.get(ENV_VAR, "").strip()
        return cls(path) if path else None

    def reset(self) -> None:
        self.submitted.clear()

    def schema(self) -> dict[str, Any] | None:
        """Accepted keys from the evaluator; None until it has written them (or for a task without answers)."""
        try:
            data = json.loads(self.path.with_name(SCHEMA_NAME).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        keys = data.get("keys") if isinstance(data, dict) else None
        return keys if isinstance(keys, dict) and keys else None

    def _locked(self, key: str, keys: dict[str, Any] | None) -> bool:
        if key not in self.submitted:
            return False
        spec = (keys or {}).get(key)
        until_true = isinstance(spec, dict) and spec.get("until_true")
        return not until_true or self.submitted[key] is True

    def context(self) -> dict[str, Any] | None:
        """Model-facing description, or None when this episode takes no answers."""
        keys = self.schema()
        if keys is None:
            return None
        return {
            "keys": keys,
            "submitted": dict(self.submitted),
            "meaning": "Structured answers scored by the environment; see STRUCTURED ANSWERS.",
        }

    def submit(self, answers: dict[str, Any]) -> dict[str, Any]:
        """Append the not-yet-recorded answers as one line; returns what was written and what was skipped."""
        keys = self.schema()
        written: dict[str, Any] = {}
        skipped: dict[str, str] = {}
        for key, value in answers.items():
            if keys is not None and key not in keys:
                skipped[key] = "unknown key"
            elif self._locked(key, keys):
                skipped[key] = "already submitted"
            else:
                written[key] = value
        if not written:
            return {"file": str(self.path), "written": written, "skipped": skipped}
        try:
            line = json.dumps({"answers": written}, ensure_ascii=False, allow_nan=False) + "\n"
        except (TypeError, ValueError) as exc:
            raise ContractError(f"answer values must be plain JSON: {exc}") from exc
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(line)
                f.flush()
                os.fsync(f.fileno())
        except OSError as exc:
            # The robot keeps running; the failure is reported in the event log and to the model.
            return {"file": str(self.path), "written": {}, "skipped": {k: f"write failed: {exc}" for k in written}}
        self.submitted.update(written)
        return {"file": str(self.path), "written": written, "skipped": skipped}
