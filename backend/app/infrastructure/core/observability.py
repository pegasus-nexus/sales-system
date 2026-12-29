"""Inicialización segura de Sentry."""
from typing import Any


def init_sentry(dsn: str, environment: str) -> None:
    import sentry_sdk

    produccion = environment == "production"
    opciones: dict[str, Any] = {
        "dsn": dsn,
        "environment": environment,
        "traces_sample_rate": 0.2 if produccion else 1.0,
        "profiles_sample_rate": 0.1 if produccion else 1.0,
        "send_default_pii": False,
        # Las variables locales pueden contener API keys (p. ej. cabeceras HTTP) o datos de clientes.
        "include_local_variables": False,
    }
    sentry_sdk.init(**opciones)
