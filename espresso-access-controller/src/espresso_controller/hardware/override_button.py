from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Callable, Protocol


class OverrideButton(Protocol):
    def close(self) -> None: ...


@dataclass
class FakeOverrideButton:
    on_press: Callable[[], None]

    def press(self) -> None:
        self.on_press()

    def close(self) -> None:
        return None


class GpioOverrideButton:
    def __init__(
        self,
        pin: int,
        pull_up: bool,
        bounce_seconds: float,
        on_press: Callable[[], None],
        logger: logging.Logger | None = None,
    ) -> None:
        try:
            from gpiozero import Button
        except Exception as exc:  # pragma: no cover
            raise RuntimeError("gpiozero is not available") from exc

        self._logger = logger or logging.getLogger(__name__)
        self._on_press = on_press
        self._button = Button(pin=pin, pull_up=pull_up, bounce_time=bounce_seconds)
        self._button.when_pressed = self._handle_pressed

    def _handle_pressed(self) -> None:
        try:
            self._on_press()
        except Exception:
            self._logger.exception(
                "Override button callback failed",
                extra={"event_type": "hardware_error", "details": {"component": "override_button"}},
            )

    def close(self) -> None:
        self._button.close()
