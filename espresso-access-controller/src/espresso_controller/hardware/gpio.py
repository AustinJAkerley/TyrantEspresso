from __future__ import annotations


class GpioRelay:
    def __init__(self, pin: int, active_high: bool = True) -> None:
        try:
            from gpiozero import OutputDevice
        except Exception as exc:  # pragma: no cover
            raise RuntimeError("gpiozero is not available") from exc

        self._device = OutputDevice(pin=pin, active_high=active_high, initial_value=False)

    def turn_on(self) -> None:
        self._device.on()

    def turn_off(self) -> None:
        self._device.off()

    def is_on(self) -> bool:
        return bool(self._device.value)

    def close(self) -> None:
        self._device.close()
