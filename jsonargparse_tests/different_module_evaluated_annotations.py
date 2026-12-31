"""Must not have ``from __future__ import annotations``, so that ``None`` annotations are not strings."""

from typing import Protocol


class EvaluatedNoneInterface(Protocol):
    def run(self, a: int) -> None: ...


class EvaluatedNoneImplements:
    def run(self, a: int) -> None: ...


class EvaluatedNoneParam:
    def run(self, a: None) -> int:
        return 0  # pragma: no cover


def evaluated_none_function(a: int) -> None: ...
