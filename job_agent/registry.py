"""Step registry: step name -> step implementation.

The orchestrator never imports a step module; it looks names up here. That
keeps the loop closed for modification: Phase 2 can add CV tailoring,
Phase 3 an email drafter and Phase 4 browser form filling by registering
them, with the PEV loop and its tests untouched.
"""
from __future__ import annotations

from typing import Protocol

from .models import StepContext, StepResult, Validation


class Step(Protocol):
    """One unit of work in an application run."""

    name: str

    def execute(self, ctx: StepContext) -> StepResult:
        """Do the work. May hand off to the person and return 'waiting'."""
        ...

    def validate(self, ctx: StepContext, result: StepResult) -> Validation:
        """Check the outcome independently of execute()."""
        ...


class StepRegistry:
    """Mutable name -> step map; one instance per orchestrator."""

    def __init__(self) -> None:
        self._steps: dict[str, Step] = {}

    def register(self, step: Step, *, replace: bool = False) -> Step:
        if step.name in self._steps and not replace:
            raise ValueError(
                f"Step {step.name!r} already registered; pass replace=True")
        self._steps[step.name] = step
        return step

    def get(self, name: str) -> Step:
        try:
            return self._steps[name]
        except KeyError:
            raise KeyError(
                f"Unknown step {name!r}; registered: {sorted(self._steps)}"
            ) from None

    def has(self, name: str) -> bool:
        return name in self._steps

    def names(self) -> list[str]:
        return sorted(self._steps)
