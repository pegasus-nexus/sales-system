"""
Utilidades centralizadas de manejo de errores.

Principios:
  - DRY: un solo lugar para traducir errores técnicos → mensajes al usuario
  - SRP: solo responsable de clasificar y formatear errores
  - El backend nunca expone stacktraces ni jerga técnica al usuario final
"""
from fastapi import HTTPException
import asyncio
import logging
import random
from typing import Callable, Awaitable, TypeVar

logger = logging.getLogger("ErrorUtils")

T = TypeVar("T")

_MAX_RETRIES = 5          # intentos totales (1 original + 4 reintentos)
_RETRY_DELAY = 0.2        # segundos base entre reintentos


async def retry_on_write_conflict(fn: Callable[[], Awaitable[T]]) -> T:
    """
    Ejecuta la corutina `fn` y la reintenta automáticamente si MongoDB
    lanza WriteConflict (TransientTransactionError).

    Uso:
        result = await retry_on_write_conflict(lambda: SalesService._run_transaction(...))

    - Hasta 5 intentos totales con backoff exponencial.
    - Captura y traduce errores a HTTPException sin causar 500 no manejados.
    - Los HTTPException de negocio (400, 403, 404) nunca se reintentan.
    """
    last_exc: Exception = RuntimeError("No intentos ejecutados")
    for attempt in range(1, _MAX_RETRIES + 1):
        try:
            return await fn()
        except HTTPException:
            raise  # Errores de negocio: no reintentar
        except Exception as exc:
            if is_transient_error(exc):
                last_exc = exc
                if attempt < _MAX_RETRIES:
                    delay = _RETRY_DELAY * (2 ** (attempt - 1)) * random.uniform(0.3, 1.3)
                    logger.warning(
                        f"WriteConflict (intento {attempt}/{_MAX_RETRIES}). "
                        f"Reintentando en {delay:.2f}s..."
                    )
                    await asyncio.sleep(delay)
                    continue
                raise handle_service_error(last_exc, "concurrencia de inventario")
            raise handle_service_error(exc, "operación de base de datos")
    raise handle_service_error(last_exc, "reintento agotado")




class ConflictoTransitorio(Exception):
    """Carrera resoluble repitiendo la transacción (p. ej. upsert concurrente de una secuencia)."""


async def reintentar_transitorio(fn: Callable[[], Awaitable[T]], contexto: str = "operación") -> T:
    """Repite `fn` completa (debe abrir su propia transacción) ante errores transitorios.

    A diferencia de `retry_on_write_conflict`, no traduce otras excepciones:
    los errores de negocio (HTTPException, ContabilidadError...) salen intactos.
    Agotados los intentos, responde 503 para que el usuario reintente.
    """
    for intento in range(1, _MAX_RETRIES + 1):
        try:
            return await fn()
        except HTTPException:
            raise
        except Exception as exc:
            if not is_transient_error(exc):
                raise
            if intento == _MAX_RETRIES:
                raise handle_service_error(exc, f"{contexto}: reintentos agotados")
            # Jitter: sin él, las operaciones que chocaron reintentan a la vez y vuelven a chocar.
            delay = _RETRY_DELAY * (2 ** (intento - 1)) * random.uniform(0.3, 1.3)
            logger.warning(f"[{contexto}] conflicto transitorio (intento {intento}/{_MAX_RETRIES}); reintento en {delay:.2f}s")
            await asyncio.sleep(delay)
    raise RuntimeError("inalcanzable")


# ─── Detección de errores transitorios de MongoDB ────────────────────────────

_TRANSIENT_KEYWORDS = [
    "WriteConflict",
    "write conflict",
    "TransientTransactionError",
    "retryable",
    "connection reset",
    "connection refused",
    "ServerSelectionTimeoutError",
]


def is_transient_error(exc: Exception) -> bool:
    """Devuelve True si el error es temporal (reintentar puede resolverlo)."""
    if isinstance(exc, ConflictoTransitorio):
        return True
    msg = str(exc).lower()
    if any(kw.lower() in msg for kw in _TRANSIENT_KEYWORDS):
        return True
    if hasattr(exc, "has_error_label") and getattr(exc, "has_error_label")("TransientTransactionError"):
        return True
    return False


def handle_service_error(exc: Exception, context: str = "") -> HTTPException:
    """
    Convierte cualquier excepción inesperada en un HTTPException amigable.
    Distingue entre errores transitorios (reintentar) y errores permanentes.

    Uso:
        except HTTPException:
            raise  # Dejar pasar los errores de negocio ya manejados
        except Exception as e:
            raise handle_service_error(e, "al procesar la venta")
    """
    if isinstance(exc, HTTPException):
        return exc

    log_msg = f"[{context}] Error inesperado: {exc}"
    logger.error(log_msg, exc_info=True)

    if is_transient_error(exc):
        return HTTPException(
            status_code=503,
            detail=(
                "El sistema está procesando otra operación al mismo tiempo. "
                "Esperá 2 segundos y volvé a intentarlo."
            )
        )

    return HTTPException(
        status_code=500,
        detail=(
            "Ocurrió un error inesperado en el servidor. "
            f"Contexto: {context}. Si el problema persiste, contactá al soporte."
        )
    )


# ─── Mensajes amigables por módulo ───────────────────────────────────────────

class CajaErrors:
    SESION_YA_ABIERTA      = "Ya hay una caja abierta en esta sucursal. Cerrala antes de abrir una nueva."
    SESION_NO_ENCONTRADA   = "No se encontró la sesión de caja. Es posible que ya haya sido cerrada."
    SESION_YA_CERRADA      = "Esta sesión de caja ya fue cerrada anteriormente."
    SIN_SESION_ACTIVA      = "No hay una caja abierta en este momento. Abrí la caja antes de registrar movimientos."
    SIN_CAJA_PARA_COBRAR   = "No tenés una caja abierta. Abrí tu caja antes de cobrar: cada cajera registra sus ventas en su propia caja."


class VentasErrors:
    @staticmethod
    def stock_insuficiente(producto: str, disponible: int, solicitado: int) -> str:
        return (
            f"Stock insuficiente para '{producto}'. "
            f"Hay {disponible} unidad{'es' if disponible != 1 else ''} disponible{'s' if disponible != 1 else ''}, "
            f"y se solicitaron {solicitado}."
        )

    @staticmethod
    def producto_no_encontrado(producto_id: str) -> str:
        return f"El producto con ID '{producto_id}' no existe en el catálogo de este negocio."

    @staticmethod
    def venta_con_abonos(abonado) -> str:
        return (
            f"No se puede anular: el cliente ya abonó Bs. {abonado:.2f} a esta venta a crédito. "
            "Primero anula el abono desde Créditos y vuelve a intentarlo."
        )

    VENTA_YA_ANULADA       = "Esta venta ya fue anulada anteriormente y no puede modificarse."
    VENTA_NO_ENCONTRADA    = "No se encontró la venta. Es posible que haya sido eliminada."
    SIN_PERMISO_ANULAR     = "Solo podés anular ventas de tu propia sucursal."


class PedidosErrors:
    @staticmethod
    def stock_insuficiente_origen(producto: str, solicitado: int, disponible: int) -> str:
        return (
            f"Stock insuficiente de '{producto}' en la sucursal origen. "
            f"Solicitado: {solicitado}, Disponible: {disponible}."
        )

    @staticmethod
    def producto_no_encontrado(producto_id: str) -> str:
        return f"El producto '{producto_id}' no se encuentra en el catálogo."

    @staticmethod
    def estado_invalido_para(accion: str, estado_actual: str) -> str:
        return f"No se puede {accion} un pedido que está en estado '{estado_actual}'."

    PEDIDO_NO_ENCONTRADO           = "El pedido no fue encontrado. Puede haber sido cancelado."
    SIN_PERMISO_CANCELAR           = "No tenés permiso para cancelar este pedido."
    SIN_PERMISO_DESPACHAR          = "Solo el Administrador de Matriz puede despachar pedidos."
    SIN_PERMISO_RECIBIR            = "No tenés permiso para recibir este pedido en tu sucursal."
    SIN_PERMISO_APROBAR            = "No tenés permiso para aprobar despachos de esta sucursal."
    SUPERVISOR_NO_PUEDE_A_MATRIZ   = "Los Supervisores no pueden solicitar pedidos directos a la Matriz."
    NO_PUEDE_A_OTRA_SUCURSAL       = "Solo podés crear pedidos para tu propia sucursal."


class InventarioErrors:
    SIN_PERMISO                    = "No tenés permisos para realizar ajustes de inventario."
    SIN_SUCURSAL                   = "Tu usuario no tiene una sucursal asignada. Contactá al administrador."
    PRODUCTO_NO_ENCONTRADO         = "El producto no se encontró en el catálogo."
    CANTIDAD_NEGATIVA              = "La cantidad del ajuste debe ser un número positivo o cero."
    TIPO_INVALIDO                  = "Tipo de movimiento inválido. Usá: ENTRADA, SALIDA o AJUSTE."
