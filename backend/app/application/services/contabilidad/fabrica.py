"""Composición de dependencias del módulo contable (Factory simple).

Los servicios dependen de interfaces de repositorio; aquí se eligen las
implementaciones MongoDB. Los tests pueden construir los servicios con
repositorios falsos sin tocar este archivo.
"""
from app.application.services.contabilidad.apertura_service import (
    AperturaService,
    FondosService,
)
from app.application.services.contabilidad.auxiliares_service import (
    AuxiliaresService,
)
from app.application.services.contabilidad.libro_diario_service import (
    LibroDiarioService,
)
from app.application.services.contabilidad.monitor_service import (
    MonitorContableService,
)
from app.application.services.contabilidad.plan_cuentas_service import (
    PlanCuentasService,
)
from app.application.services.contabilidad.posting_service import PostingService
from app.application.services.contabilidad.reportes_contables_service import (
    ReportesContablesService,
)
from app.infrastructure.repositories.mongo_contabilidad_repository import (
    MongoAsientoContableRepository,
    MongoConfigContableRepository,
    MongoCuentaContableRepository,
    MongoSecuenciaContableRepository,
)
from app.infrastructure.repositories.mongo_control_contable_repository import (
    MongoControlContableRepository,
)
from app.infrastructure.uow.mongo_uow import MongoUnitOfWork


def repositorio_asientos() -> MongoAsientoContableRepository:
    return MongoAsientoContableRepository()


def plan_cuentas_service() -> PlanCuentasService:
    return PlanCuentasService(MongoCuentaContableRepository(), MongoConfigContableRepository(), MongoUnitOfWork)


def libro_diario_service() -> LibroDiarioService:
    return LibroDiarioService(repositorio_asientos(), posting_service(), MongoUnitOfWork)


def posting_service() -> PostingService:
    return PostingService(
        cuentas=MongoCuentaContableRepository(),
        asientos=repositorio_asientos(),
        secuencias=MongoSecuenciaContableRepository(),
        plan=plan_cuentas_service(),
    )


def reportes_contables_service() -> ReportesContablesService:
    return ReportesContablesService(MongoCuentaContableRepository(), repositorio_asientos())


def monitor_contable_service() -> MonitorContableService:
    return MonitorContableService(
        MongoCuentaContableRepository(), MongoConfigContableRepository(), repositorio_asientos(),
        posting_service(), MongoControlContableRepository(), MongoUnitOfWork,
    )


def apertura_service() -> AperturaService:
    return AperturaService(
        MongoCuentaContableRepository(), repositorio_asientos(), plan_cuentas_service(), posting_service(),
        MongoControlContableRepository(), MongoUnitOfWork,
    )


def fondos_service() -> FondosService:
    return FondosService(plan_cuentas_service(), libro_diario_service())


def auxiliares_service() -> AuxiliaresService:
    return AuxiliaresService(plan_cuentas_service(), MongoCuentaContableRepository(), MongoControlContableRepository())
