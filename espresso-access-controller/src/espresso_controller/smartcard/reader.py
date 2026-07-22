from __future__ import annotations

from dataclasses import dataclass


@dataclass
class SmartcardReader:
    reader_name_hint: str | None = None

    def _get_reader(self):
        try:
            from smartcard.System import readers  # type: ignore[import-not-found]
        except Exception as exc:  # pragma: no cover
            raise RuntimeError("pyscard is not available") from exc

        available = readers()
        if not available:
            return None
        if self.reader_name_hint is None:
            return available[0]
        for candidate in available:
            if self.reader_name_hint in str(candidate):
                return candidate
        return None

    def is_card_present(self) -> bool:
        reader = self._get_reader()
        if reader is None:
            return False
        try:
            connection = reader.createConnection()
            connection.connect()
            return True
        except Exception:
            return False

    def wait_for_card(self, timeout_seconds: int) -> bool:
        # TODO: For strict reader selection and richer insertion/removal events,
        # integrate with CardRequest and CardMonitor for the exact card model.
        if timeout_seconds <= 0:
            return self.is_card_present()

        import time

        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            if self.is_card_present():
                return True
            time.sleep(0.1)
        return False
