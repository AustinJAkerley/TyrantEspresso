from __future__ import annotations

from typing import Protocol


class Relay(Protocol):
    def turn_on(self) -> None: ...

    def turn_off(self) -> None: ...

    def is_on(self) -> bool: ...


class FakeRelay:
    def __init__(self, initially_on: bool = False, fail_on_on: bool = False, fail_on_off: bool = False) -> None:
        self._on = initially_on
        self._fail_on_on = fail_on_on
        self._fail_on_off = fail_on_off

    def turn_on(self) -> None:
        if self._fail_on_on:
            raise OSError("Simulated relay turn_on failure")
        self._on = True

    def turn_off(self) -> None:
        if self._fail_on_off:
            raise OSError("Simulated relay turn_off failure")
        self._on = False

    def is_on(self) -> bool:
        return self._on
