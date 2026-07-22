from __future__ import annotations

import argparse
import logging
import os

import uvicorn

from espresso_controller.config import AppConfig, load_config
from espresso_controller.controller import AccessController
from espresso_controller.hardware.override_button import FakeOverrideButton, OverrideButton
from espresso_controller.hardware.relay import FakeRelay, Relay
from espresso_controller.logging_config import configure_logging
from espresso_controller.session import SessionManager
from espresso_controller.smartcard.certificate import CertificateValidator
from espresso_controller.smartcard.challenge import Pkcs11ChallengeSigner
from espresso_controller.smartcard.reader import SmartcardReader
from espresso_controller.smartcard.verifier import (
    FakeSmartcardVerifier,
    Pkcs11SmartcardVerifier,
    Sle4442SmartcardVerifier,
    SmartcardVerifier,
)
from espresso_controller.web.app import create_web_app


def _build_relay(config: AppConfig, use_fake_hardware: bool) -> Relay:
    if use_fake_hardware:
        return FakeRelay()

    try:
        from espresso_controller.hardware.gpio import GpioRelay
    except Exception as exc:
        raise RuntimeError("GPIO relay unavailable; enable fake hardware for development") from exc

    return GpioRelay(pin=config.relay.gpio_pin, active_high=config.relay.active_high)


def _build_verifier(config: AppConfig) -> SmartcardVerifier:
    if not config.smartcard.enabled:
        return FakeSmartcardVerifier(card_present=False)

    if config.smartcard.use_fake:
        return FakeSmartcardVerifier(card_present=True, accepted_pin="1234")

    reader = SmartcardReader()
    validator = CertificateValidator(
        ca_bundle_path=config.smartcard.ca_bundle,
        required_eku=config.smartcard.required_eku,
        required_policy_oid=config.smartcard.required_policy_oid,
    )
    
    # Choose verifier based on mode
    if config.smartcard.mode == "sle4442":
        return Sle4442SmartcardVerifier(
            reader=reader,
            certificate_validator=validator,
            server_signing_key_path=config.smartcard.server_signing_key,
        )
    else:  # Default to PKCS#11 mode
        signer = Pkcs11ChallengeSigner(
            module_path=config.smartcard.pkcs11_module,
            token_label=config.smartcard.token_label,
            certificate_label=config.smartcard.certificate_label,
            private_key_label=config.smartcard.private_key_label,
        )
        return Pkcs11SmartcardVerifier(reader=reader, certificate_validator=validator, challenge_signer=signer)


def _build_override_button(
    config: AppConfig,
    use_fake_hardware: bool,
    on_press,
    logger: logging.Logger,
) -> OverrideButton:
    if use_fake_hardware:
        return FakeOverrideButton(on_press=on_press)

    try:
        from espresso_controller.hardware.override_button import GpioOverrideButton
    except Exception as exc:
        raise RuntimeError("GPIO button unavailable; enable fake hardware for development") from exc

    return GpioOverrideButton(
        pin=config.override_button.gpio_pin,
        pull_up=config.override_button.pull_up,
        bounce_seconds=config.override_button.bounce_seconds,
        on_press=on_press,
        logger=logger,
    )


def run() -> None:
    parser = argparse.ArgumentParser(description="Espresso access controller")
    parser.add_argument(
        "--config",
        default=os.environ.get("ESPRESSO_CONTROLLER_CONFIG", "/etc/espresso-controller/config.toml"),
    )
    parser.add_argument("--fake-hardware", action="store_true")
    args = parser.parse_args()

    configure_logging()
    logger = logging.getLogger("espresso_controller")

    config = load_config(args.config)
    use_fake_hardware = args.fake_hardware or bool(os.environ.get("ESPRESSO_FAKE_HARDWARE"))

    relay = _build_relay(config, use_fake_hardware=use_fake_hardware)
    verifier = _build_verifier(config)

    controller = AccessController(
        relay=relay,
        session_manager=SessionManager(config.sessions.allowed_durations),
        smartcard_verifier=verifier,
        override_duration_seconds=config.override_button.duration_seconds,
        authentication_validity_seconds=config.smartcard.authentication_validity_seconds,
        logger=logger,
    )
    controller.startup()

    button = _build_override_button(
        config=config,
        use_fake_hardware=use_fake_hardware,
        on_press=controller.handle_override_press,
        logger=logger,
    )

    app = create_web_app(
        controller=controller,
        authentication_timeout_seconds=config.smartcard.authentication_timeout_seconds,
        failed_retry_delay_seconds=config.smartcard.failed_retry_delay_seconds,
        admin_token=config.admin.api_token,
        step_ca_enabled=config.step_ca.enabled,
        step_ca_url=config.step_ca.url,
        step_ca_provisioner=config.step_ca.provisioner_name,
        step_ca_password=config.step_ca.provisioner_password,
    )

    @app.on_event("shutdown")
    async def _shutdown() -> None:
        button.close()
        controller.shutdown()

    uvicorn.run(app, host=config.server.host, port=config.server.port, log_config=None)


if __name__ == "__main__":
    run()
