import motor.motor_asyncio
from beanie import init_beanie
from app.domain.models.user import User
from app.domain.models.tenant import Tenant
from app.domain.models.sucursal import Sucursal
from app.domain.models.product import Product
from app.domain.models.inventario import Inventario, InventoryLog
from app.domain.models.pedido_interno import PedidoInterno
from app.domain.models.web_collection import WebCollection
from app.domain.models.web_config import WebConfig
from app.domain.models.sale import Sale
from app.domain.models.category import Category
from app.domain.models.audit import AuditLog
from app.domain.models.descuento import Descuento
from app.domain.models.caja import CajaMovimiento, CajaSesion, CajaGastoCategoria
from app.domain.models.plan import Plan
from app.domain.models.cost_history import ProductCostHistory
from app.domain.models.price_request import PriceChangeRequest
from app.domain.models.plan_feature import PlanFeatureDocument
from app.domain.models.cliente import Cliente
from app.domain.models.price_list import ListaPrecio, ListaPrecioItem
from app.domain.models.credito import CuentaCredito, Deuda, TransaccionCredito
from app.domain.models.b2b import NotaDevolucionMerma, NotaTraspaso, InventarioMovil
from app.domain.models.comunidad import ComunidadUser, VisitaRegistro
from app.domain.models.traslado import TrasladoInventario
from app.domain.models.etiqueta import Etiqueta
from app.domain.models.conteo_fisico import ConteoFisico
from app.domain.models.almacen import Almacen
from app.domain.models.recipe import Recipe
from app.domain.models.recipe_ingredient import RecipeIngredient
from app.domain.models.meal_plan_template import MealPlanTemplate
from app.domain.models.client_meal_plan import ClientMealPlan
from app.domain.models.meal_schedule import MealSchedule
from app.domain.models.proveedor import Proveedor
from app.domain.models.client_wallet import ClientWallet
from app.domain.models.compra import PurchaseOrder, PurchaseReception
from app.domain.models.cuenta_por_pagar import CuentaPorPagar
from app.domain.models.branch_operating_hours import BranchOperatingHours
from app.domain.models.contabilidad import (
    AsientoContable,
    ConfigContable,
    CuentaContable,
    MayorMovimiento,
    SecuenciaContable,
)
from app.domain.models.lote import LoteInventario
from app.domain.models.cotizacion import Cotizacion
from app.domain.models.service_monitor import ServiceHealthCheck, ServiceIncidentAlert, AdminPasswordSetupToken
from app.domain.models.account_token import AccountToken
from app.domain.models.whatsapp_template import WhatsAppTemplate
from app.domain.models.marketing import (
    MarketingBrand,
    MarketingClip,
    MarketingUsage,
    MarketingVideo,
)
from app.domain.models.whatsapp_log import WhatsAppLog
from app.domain.models.momentos_taboada import (
    PremioMomentosTaboada,
    CanjeMomentosTaboada,
    MovimientoCajaChicaTaboada,
    MovimientoStockPremio,
    ConfiguracionCampanaTaboada,
)
from app.domain.models.recordatorio import Recordatorio, CategoriaRecordatorio

from app.domain.models.catalogo import CatalogoConfig, CatalogoProducto
from app.infrastructure.core.config import settings

class ClientWrapper:
    def __init__(self, client):
        self._client = client
    def __getattr__(self, name):
        if name == "append_metadata":
            return lambda *args, **kwargs: None
        return getattr(self._client, name)

class BeanieFixWrapper:
    def __init__(self, db):
        self._db = db
    def __getitem__(self, item):
        return self._db[item]
    def __getattr__(self, name):
        if name == "client":
            return ClientWrapper(self._db.client)
        return getattr(self._db, name)

_client = None

async def init_db():
    global _client
    kwargs = {}
    if "mongodb+srv" in settings.MONGODB_URL:
        try:
            import certifi
            kwargs["tlsCAFile"] = certifi.where()
        except ImportError:
            pass
    _client = motor.motor_asyncio.AsyncIOMotorClient(settings.MONGODB_URL, **kwargs)
    
    # Resolver dinámicamente la base de datos por defecto de la URI (evita problemas de permisos en Atlas)
    try:
        database = _client.get_default_database()
        if database.name == "admin" or not database.name:
            database = _client[settings.MONGODB_DB_NAME]
    except Exception:
        database = _client[settings.MONGODB_DB_NAME]

    await init_beanie(
        database=BeanieFixWrapper(database),
        document_models=[
            User,
            Tenant,
            Sucursal,
            Product,
            Inventario,
            InventoryLog,
            PedidoInterno,
            Sale,
            Category,
            AuditLog,
            Descuento,
            CajaMovimiento,
            CajaSesion,
            CajaGastoCategoria,
            Plan,
                ProductCostHistory,
            PriceChangeRequest,
            PlanFeatureDocument,
                Cliente,
            Proveedor,
            ListaPrecio,
            ListaPrecioItem,
            CuentaCredito,
            Deuda,
            TransaccionCredito,
            NotaDevolucionMerma,
            NotaTraspaso,
            InventarioMovil,
            ComunidadUser,
            VisitaRegistro,
            TrasladoInventario,
            Etiqueta,
            ConteoFisico,
            Almacen,
            Recipe,
            RecipeIngredient,
            MealPlanTemplate,
            ClientMealPlan,
            MealSchedule,
            ClientWallet,
            PurchaseOrder,
            PurchaseReception,
            CuentaPorPagar,
            BranchOperatingHours,
            CuentaContable,
            AsientoContable,
            MayorMovimiento,
            SecuenciaContable,
            ConfigContable,
            LoteInventario,
            Cotizacion,
            ServiceHealthCheck,
            ServiceIncidentAlert,
            AdminPasswordSetupToken,
            AccountToken,
            WhatsAppTemplate,
            MarketingBrand,
            MarketingVideo,
            MarketingClip,
            MarketingUsage,
            WhatsAppLog,
            PremioMomentosTaboada,
            CanjeMomentosTaboada,
            MovimientoCajaChicaTaboada,
            MovimientoStockPremio,
            ConfiguracionCampanaTaboada,
            Sucursal, WebCollection, WebConfig,
            CatalogoConfig, CatalogoProducto,
            Recordatorio, CategoriaRecordatorio
        ],
        skip_indexes=True
    )
    # Los índices únicos contables son garantías del libro: se crean siempre.
    from app.infrastructure.indices_contables import asegurar_indices_contables
    await asegurar_indices_contables()
    # Crear índices optimizados para ventas_historicas_crudas y sales
    # Crear índices optimizados para ventas_historicas_crudas y sales
    from pymongo import ASCENDING, DESCENDING
    
    col_hist = database["ventas_historicas_crudas"]
    for idx_spec, idx_name in [
        ([("fecha_transaccion", DESCENDING), ("sucursal", ASCENDING)], "fecha_sucursal_opt"),
        ([("fecha_transaccion", ASCENDING)], "fecha_asc_opt"),
        ([("nombre_producto", ASCENDING), ("fecha_transaccion", DESCENDING)], "producto_fecha_opt")
    ]:
        try:
            await col_hist.create_index(idx_spec, name=idx_name, background=True)
        except Exception as e:
            print(f"Skipping index {idx_name} creation: {e}", flush=True)

    col_sales = database["sales"]
    for idx_spec, idx_name in [
        ([("created_at", DESCENDING), ("sucursal_id", ASCENDING)], "created_sucursal_opt"),
        ([("created_at", ASCENDING)], "created_asc_opt"),
        ([("tenant_id", ASCENDING), ("fecha", DESCENDING)], "tenant_fecha_opt"),
        ([("tenant_id", ASCENDING), ("sucursal_id", ASCENDING), ("fecha", DESCENDING)], "tenant_suc_fecha_opt")
    ]:
        try:
            await col_sales.create_index(idx_spec, name=idx_name, background=True)
        except Exception as e:
            print(f"Skipping index {idx_name} creation: {e}", flush=True)

    # Índices optimizados para BI (products, inventario, descuentos, audit_logs)
    col_prods = database["products"]
    try:
        await col_prods.create_index([("tenant_id", ASCENDING), ("is_active", ASCENDING)], name="tenant_active_prods_opt", background=True)
    except Exception:
        pass

    col_inv = database["inventario"]
    try:
        await col_inv.create_index([("tenant_id", ASCENDING), ("sucursal_id", ASCENDING)], name="tenant_suc_inv_opt", background=True)
    except Exception:
        pass

    col_desc = database["descuentos"]
    try:
        await col_desc.create_index([("tenant_id", ASCENDING), ("is_active", ASCENDING)], name="tenant_active_desc_opt", background=True)
    except Exception:
        pass

    col_audit = database["audit_logs"]
    try:
        await col_audit.create_index([("tenant_id", ASCENDING), ("created_at", DESCENDING)], name="tenant_created_audit_opt", background=True)
    except Exception:
        pass

    # Enlaces del catálogo: el índice único impide que dos comercios obtengan el mismo a la vez
    col_catalogos = database["catalogo_configs"]
    for idx_field, idx_unique in [("slug", True), ("previous_slugs", False)]:
        try:
            await col_catalogos.create_index([(idx_field, ASCENDING)], unique=idx_unique)
        except Exception as e:
            print(f"Skipping index catalogo_configs.{idx_field} creation: {e}", flush=True)

    # Índices optimizados para POS, Caja, Clientes y Logística
    col_clientes = database["clientes"]
    try:
        await col_clientes.create_index([("tenant_id", ASCENDING), ("ci_nit", ASCENDING)], name="tenant_nit_lookup_opt", background=True)
        await col_clientes.create_index([("tenant_id", ASCENDING), ("is_active", ASCENDING)], name="tenant_active_clientes_opt", background=True)
    except Exception:
        pass

    col_caja_sesiones = database["caja_sesiones"]
    try:
        await col_caja_sesiones.create_index([("tenant_id", ASCENDING), ("sucursal_id", ASCENDING), ("estado", ASCENDING)], name="tenant_suc_estado_caja_opt", background=True)
    except Exception:
        pass

    col_caja_movs = database["caja_movimientos"]
    try:
        await col_caja_movs.create_index([("tenant_id", ASCENDING), ("sesion_id", ASCENDING)], name="tenant_sesion_movs_opt", background=True)
    except Exception:
        pass

    col_traslados = database["traslados"]
    try:
        await col_traslados.create_index([("tenant_id", ASCENDING), ("estado", ASCENDING), ("created_at", DESCENDING)], name="tenant_estado_traslados_opt", background=True)
    except Exception:
        pass

    print("Optimized indexes setup completed.", flush=True)

def get_client() -> motor.motor_asyncio.AsyncIOMotorClient:
    """
    Retorna el cliente asíncrono de MongoDB conectado.
    Sigue el principio DRY para no tener que extraer el cliente
    desde los Modelos individualmente en cada servicio.
    """
    global _client
    if _client is None:
        raise RuntimeError("Database not initialized")
    return _client


