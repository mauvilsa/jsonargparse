"""Without ``from __future__ import annotations``, so that annotations are not strings."""

from typing import Protocol


class EvaluatedNoneInterface(Protocol):
    def run(self, a: int) -> None: ...


class EvaluatedNoneImplements:
    def run(self, a: int) -> None: ...


def evaluated_none_function(a: int) -> None: ...
