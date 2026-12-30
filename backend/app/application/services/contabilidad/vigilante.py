"""Tarea de fondo: una revisión contable por empresa y por día (ver monitor_service)."""
import asyncio
import logging

from app.application.services.contabilidad.fabrica import monitor_contable_service
from app.domain.models.contabilidad import SeveridadHallazgo
from app.infrastructure.monitoring.composite_notifier import CompositeAlertNotifier

logger = logging.getLogger("contabilidad.vigilante")

ESPERA_INICIAL = 120  # deja que el servidor arranque y atienda primero
INTERVALO = 1800


async def _avisar(revision) -> None:
    """Aviso por los canales de alerta ya configurados. Sin montos ni nombres de clientes."""
    criticos = [h for h in revision.hallazgos if h.severidad == SeveridadHallazgo.CRITICO]
    if not criticos:
        return
    await CompositeAlertNotifier().notify(
        title="Contabilidad: hay problemas críticos",
        message=f"La revisión del {revision.dia} encontró: " + ", ".join(sorted({h.codigo for h in criticos}))
        + ". Revisa Contabilidad → Control.",
        level="ERROR",
    )


async def vigilar_contabilidad() -> None:
    await asyncio.sleep(ESPERA_INICIAL)
    while True:
        try:
            for revision in await monitor_contable_service().revisar_todas():
                await _avisar(revision)
        except Exception:
            logger.exception("Falló el ciclo del monitor contable")
        await asyncio.sleep(INTERVALO)
