from __future__ import annotations

import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from starlette.requests import Request

from espresso_controller.controller import (
    AccessController,
    HardwareError,
    InvalidSessionDurationError,
    NotAuthorizedError,
    SessionAlreadyActiveError,
)


class AuthenticateRequest(BaseModel):
    pin: str = Field(min_length=1, max_length=32)


class SessionRequest(BaseModel):
    duration_seconds: int


class IssueCertificateRequest(BaseModel):
    common_name: str = Field(min_length=1, max_length=256)
    duration_hours: int = Field(default=8760, ge=1, le=87600)


def create_web_app(
    controller: AccessController,
    authentication_timeout_seconds: int,
    failed_retry_delay_seconds: int,
    admin_token: str = "change-me",
    step_ca_enabled: bool = False,
    step_ca_url: str = "http://127.0.0.1:9000",
    step_ca_provisioner: str = "espresso-admin",
    step_ca_password: str = "",
) -> FastAPI:
    app = FastAPI(title="Espresso Access Controller")
    base_dir = Path(__file__).resolve().parent
    templates = Jinja2Templates(directory=str(base_dir / "templates"))
    app.mount("/static", StaticFiles(directory=str(base_dir / "static")), name="static")

    auth_state = {"next_allowed_attempt": 0.0}

    @app.get("/", response_class=HTMLResponse)
    async def index(request: Request) -> HTMLResponse:
        return templates.TemplateResponse("index.html", {"request": request})

    @app.get("/api/status")
    async def status() -> dict[str, object]:
        current = controller.status()
        state = current["state"]
        current["state"] = state.value if hasattr(state, "value") else str(state)
        return current

    @app.post("/api/authenticate")
    async def authenticate(payload: AuthenticateRequest) -> dict[str, object]:
        now = time.monotonic()
        if now < auth_state["next_allowed_attempt"]:
            raise HTTPException(status_code=429, detail="Authentication temporarily throttled")

        pin = payload.pin
        try:
            identity = controller.authenticate(pin, timeout_seconds=authentication_timeout_seconds)
            auth_state["next_allowed_attempt"] = 0.0
            return {
                "success": True,
                "identity": {
                    "subject": identity.subject,
                    "issuer": identity.issuer,
                    "serial_number": identity.serial_number,
                    "certificate_fingerprint": identity.certificate_fingerprint,
                },
            }
        except NotAuthorizedError:
            auth_state["next_allowed_attempt"] = now + failed_retry_delay_seconds
            raise HTTPException(status_code=401, detail="Authentication failed")
        finally:
            pin = ""
            payload.pin = ""

    @app.post("/api/session/start")
    async def start_session(payload: SessionRequest) -> dict[str, object]:
        try:
            controller.start_session(payload.duration_seconds, source="api")
            return {"success": True}
        except InvalidSessionDurationError:
            raise HTTPException(status_code=422, detail="Invalid session duration")
        except NotAuthorizedError:
            raise HTTPException(status_code=403, detail="Authentication required")
        except SessionAlreadyActiveError:
            raise HTTPException(status_code=409, detail="Session already active")
        except HardwareError:
            raise HTTPException(status_code=500, detail="Hardware error")

    @app.post("/api/session/stop")
    async def stop_session() -> dict[str, object]:
        controller.stop_session(reason="api")
        return {"success": True}

    # ========================================================================
    # Admin endpoints (protected by token)
    # ========================================================================

    def _verify_admin_token(authorization: str | None = Header(None)) -> None:
        if authorization is None or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Unauthorized")
        token = authorization[7:]
        if token != admin_token:
            raise HTTPException(status_code=403, detail="Forbidden")

    @app.post("/api/admin/certificates/issue")
    async def admin_issue_certificate(
        request: IssueCertificateRequest,
        authorization: str | None = Header(None),
    ) -> dict[str, object]:
        _verify_admin_token(authorization)

        if not step_ca_enabled:
            raise HTTPException(status_code=503, detail="Step-CA is not enabled")

        try:
            from espresso_controller.step_ca_client import StepCAConfig, StepCAClient

            ca_config = StepCAConfig(
                url=step_ca_url,
                provisioner_name=step_ca_provisioner,
                provisioner_password=step_ca_password,
            )

            with StepCAClient(ca_config) as client:
                result = client.issue_certificate(
                    common_name=request.common_name,
                    duration_hours=request.duration_hours,
                )

            return {
                "success": True,
                "certificate": result["certificate"],
                "ca_cert": result["ca_cert"],
            }
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Certificate issuance failed: {str(exc)}")

    @app.get("/api/admin/smartcard/info")
    async def admin_smartcard_info(authorization: str | None = Header(None)) -> dict[str, object]:
        """Get detailed smartcard information (admin only)"""
        _verify_admin_token(authorization)

        try:
            from smartcard.System import readers
            from smartcard.util import toHexString
            from smartcard.Exceptions import NoCardException

            card_readers = readers()
            if not card_readers:
                return {"error": "No smartcard reader detected"}

            reader = card_readers[0]

            try:
                connection = reader.createConnection()
                connection.connect()
            except NoCardException:
                return {
                    "card_present": False,
                    "reader": str(reader),
                    "message": "No card in reader",
                }

            # Get card ATR
            atr = connection.getATR()
            atr_hex = toHexString(atr)
            atr_str = atr_hex.replace(" ", "")

            # Identify card type
            if "3B04A213" in atr_str:
                card_type = "SLE4442"
                memory_size = 256
            else:
                card_type = "Unknown"
                memory_size = 0

            # Try to read sample memory
            memory_readable = False
            memory_sample = None

            try:
                apdu = [0x00, 0xB0, 0x00, 0x30, 0x10]
                response, sw1, sw2 = connection.transmit(apdu)
                if sw1 == 0x90 and sw2 == 0x00:
                    memory_readable = True
                    memory_sample = toHexString(response)
            except Exception:
                memory_readable = False

            connection.disconnect()

            return {
                "card_present": True,
                "reader": str(reader),
                "atr": atr_hex,
                "card_type": card_type,
                "memory_bytes": memory_size,
                "memory_readable": memory_readable,
                "memory_sample": memory_sample,
                "admin_tools": {
                    "vsec": "Can inspect card structure",
                    "opensc": "opensc-tool -s -A",
                },
                "next_step": "Use enroll-sle4442.sh to write certificate to card",
            }

        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Smartcard inspection failed: {str(exc)}")

    return app
