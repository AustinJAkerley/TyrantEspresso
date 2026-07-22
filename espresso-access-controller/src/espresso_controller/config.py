from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class RelayConfig:
    gpio_pin: int
    active_high: bool


@dataclass(frozen=True)
class OverrideButtonConfig:
    gpio_pin: int
    pull_up: bool
    bounce_seconds: float
    duration_seconds: int


@dataclass(frozen=True)
class SessionConfig:
    allowed_durations: tuple[int, ...]


@dataclass(frozen=True)
class SmartcardConfig:
    enabled: bool
    use_fake: bool
    mode: str  # "pkcs11" or "sle4442"
    pkcs11_module: str
    token_label: str
    certificate_label: str
    private_key_label: str
    ca_bundle: str
    required_eku: str
    required_policy_oid: str
    authentication_timeout_seconds: int
    authentication_validity_seconds: int
    failed_retry_delay_seconds: int
    server_signing_key: str = ""  # Path to server private key for SLE4442 mode


@dataclass(frozen=True)
class ServerConfig:
    host: str
    port: int
    expose_network: bool


@dataclass(frozen=True)
class StepCAConfig:
    enabled: bool
    url: str
    provisioner_name: str
    provisioner_password: str


@dataclass(frozen=True)
class AdminConfig:
    api_token: str


@dataclass(frozen=True)
class AppConfig:
    relay: RelayConfig
    override_button: OverrideButtonConfig
    sessions: SessionConfig
    smartcard: SmartcardConfig
    server: ServerConfig
    step_ca: StepCAConfig
    admin: AdminConfig


_ALLOWED_SESSION_DURATIONS = {180, 300}


def _required(section: dict[str, Any], key: str, section_name: str) -> Any:
    if key not in section:
        raise ConfigError(f"Missing required key '{section_name}.{key}'")
    return section[key]


def _to_tuple_int(values: Any, key: str) -> tuple[int, ...]:
    if not isinstance(values, list) or not values:
        raise ConfigError(f"'{key}' must be a non-empty list of integers")
    out = tuple(int(v) for v in values)
    if any(v not in _ALLOWED_SESSION_DURATIONS for v in out):
        raise ConfigError("Only 180 and 300 second sessions are allowed")
    return out


def load_config(path: str | Path) -> AppConfig:
    config_path = Path(path)
    if not config_path.exists():
        raise ConfigError(f"Configuration file does not exist: {config_path}")

    data = tomllib.loads(config_path.read_text(encoding="utf-8"))
    return config_from_dict(data)


def config_from_dict(data: dict[str, Any]) -> AppConfig:
    relay_section = data.get("relay", {})
    button_section = data.get("override_button", {})
    sessions_section = data.get("sessions", {})
    smartcard_section = data.get("smartcard", {})
    server_section = data.get("server", {})

    relay = RelayConfig(
        gpio_pin=int(_required(relay_section, "gpio_pin", "relay")),
        active_high=bool(_required(relay_section, "active_high", "relay")),
    )

    override_button = OverrideButtonConfig(
        gpio_pin=int(_required(button_section, "gpio_pin", "override_button")),
        pull_up=bool(_required(button_section, "pull_up", "override_button")),
        bounce_seconds=float(_required(button_section, "bounce_seconds", "override_button")),
        duration_seconds=int(_required(button_section, "duration_seconds", "override_button")),
    )

    sessions = SessionConfig(
        allowed_durations=_to_tuple_int(
            _required(sessions_section, "allowed_durations", "sessions"),
            "sessions.allowed_durations",
        ),
    )

    smartcard = SmartcardConfig(
        enabled=bool(smartcard_section.get("enabled", True)),
        use_fake=bool(smartcard_section.get("use_fake", False)),
        mode=str(smartcard_section.get("mode", "pkcs11")),  # "pkcs11" or "sle4442"
        pkcs11_module=str(smartcard_section.get("pkcs11_module", "")),
        token_label=str(smartcard_section.get("token_label", "")),
        certificate_label=str(smartcard_section.get("certificate_label", "")),
        private_key_label=str(smartcard_section.get("private_key_label", "")),
        ca_bundle=str(smartcard_section.get("ca_bundle", "")),
        required_eku=str(smartcard_section.get("required_eku", "")),
        required_policy_oid=str(smartcard_section.get("required_policy_oid", "")),
        authentication_timeout_seconds=int(smartcard_section.get("authentication_timeout_seconds", 15)),
        authentication_validity_seconds=int(smartcard_section.get("authentication_validity_seconds", 30)),
        failed_retry_delay_seconds=int(smartcard_section.get("failed_retry_delay_seconds", 3)),
        server_signing_key=str(smartcard_section.get("server_signing_key", "")),
    )

    if smartcard.enabled and not smartcard.use_fake:
        if smartcard.mode == "pkcs11":
            if not smartcard.pkcs11_module:
                raise ConfigError("smartcard.pkcs11_module is required for PKCS#11 mode")
        elif smartcard.mode == "sle4442":
            if not smartcard.server_signing_key:
                raise ConfigError("smartcard.server_signing_key is required for SLE4442 mode")
        
        if not smartcard.ca_bundle:
            raise ConfigError("smartcard.ca_bundle is required when smartcard is enabled")
        if not smartcard.required_eku and not smartcard.required_policy_oid:
            raise ConfigError("Configure smartcard.required_eku or smartcard.required_policy_oid")

    server = ServerConfig(
        host=str(server_section.get("host", "127.0.0.1")),
        port=int(server_section.get("port", 8080)),
        expose_network=bool(server_section.get("expose_network", False)),
    )

    if not server.expose_network and server.host not in {"127.0.0.1", "localhost"}:
        raise ConfigError("Server host must be localhost unless server.expose_network=true")

    step_ca_section = data.get("step_ca", {})
    step_ca = StepCAConfig(
        enabled=bool(step_ca_section.get("enabled", False)),
        url=str(step_ca_section.get("url", "http://127.0.0.1:9000")),
        provisioner_name=str(step_ca_section.get("provisioner_name", "espresso-admin")),
        provisioner_password=str(step_ca_section.get("provisioner_password", "")),
    )

    admin_section = data.get("admin", {})
    admin = AdminConfig(
        api_token=str(admin_section.get("api_token", "change-me")),
    )

    return AppConfig(
        relay=relay,
        override_button=override_button,
        sessions=sessions,
        smartcard=smartcard,
        server=server,
        step_ca=step_ca,
        admin=admin,
    )
