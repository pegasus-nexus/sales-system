"""Migración Fase 1 del módulo contable. Correr ANTES (o justo después) del deploy.

    python run_script.py contabilidad_fase1            # dry-run: solo lee e informa
    python run_script.py contabilidad_fase1 --apply    # aplica

Qué hace:
1. Detecta cuentas duplicadas activas por (tenant_id, codigo). En --apply
   inactiva (soft delete) las copias más nuevas SIN movimientos y conserva la
   más antigua. Si una copia duplicada tiene movimientos, se detiene: requiere
   revisión manual (nunca se borra nada).
2. Verifica los índices contables (el arranque de la API también los crea,
   pero el único de cuentas falla mientras haya duplicados: por eso va
   después del paso 1).
3. Siembra el plan de cuentas base y la configuración contable en TODOS los
   tenants, para que la primera venta no tenga que sembrar dentro del cobro.
4. Informa cuántos asientos anteriores a la Fase 1 ("legado") tiene cada
   tenant. No se migran al mayor: tenían errores conocidos (auditoría C5-C9).
   Regenerarlos desde las operaciones es un script aparte (Fase 1, paso 6).
"""
import asyncio
import sys

from app.application.services.contabilidad.fabrica import plan_cuentas_service
from app.domain.models.contabilidad import AsientoContable, CuentaContable, MayorMovimiento
from app.domain.models.tenant import Tenant
from app.infrastructure.db import get_client, init_db
from app.infrastructure.indices_contables import asegurar_indices_contables

async def _duplicados() -> list[dict]:
    pipeline = [
        {"$match": {"is_active": True}},
        {"$group": {"_id": {"t": "$tenant_id", "c": "$codigo"}, "ids": {"$push": "$_id"}, "n": {"$sum": 1}}},
        {"$match": {"n": {"$gt": 1}}},
    ]
    return await CuentaContable.get_pymongo_collection().aggregate(pipeline).to_list(length=None)


async def main(aplicar: bool) -> int:
    # Sin los índices del arranque: el dry-run no debe escribir nada y --apply
    # crea los contables en el paso 2, después de resolver los duplicados.
    await init_db(crear_indices=False)
    modo = "APLICAR" if aplicar else "DRY-RUN"
    print(f"== Contabilidad Fase 1 — {modo} ==")
    # La URI puede venir de un .env que apunte a producción: mostrar el destino (sin credenciales).
    await get_client().admin.command("ping")
    servidores = ", ".join(sorted({host for host, _ in get_client().nodes}))
    print(f"Base de datos: {CuentaContable.get_pymongo_collection().database.name} en {servidores}")

    # 1. Duplicados
    dups = await _duplicados()
    print(f"Cuentas duplicadas activas: {len(dups)} grupos")
    for g in dups:
        ids = sorted(g["ids"])  # ObjectId ordena por fecha de creación
        conservar, copias = ids[0], ids[1:]
        con_mov = []
        for cid in copias:
            if await MayorMovimiento.find_one({"cuenta_id": str(cid)}) or await AsientoContable.find_one({"lineas.cuenta_id": str(cid)}):
                con_mov.append(cid)
        print(f"  tenant={g['_id']['t']} codigo={g['_id']['c']} conservar={conservar} inactivar={copias} con_movimientos={con_mov}")
        if con_mov:
            print("  !! Copias con movimientos: requiere revisión manual. Migración detenida.")
            return 1
        if aplicar:
            await CuentaContable.get_pymongo_collection().update_many(
                {"_id": {"$in": copias}},
                {"$set": {"is_active": False, "deleted_by": "migracion_contabilidad_fase1"}},
            )

    # 2. Índices contables (incluye el único parcial de cuentas activas)
    if aplicar:
        errores = await asegurar_indices_contables()
        if errores:
            print("  !! No se pudieron crear índices contables:")
            for e in errores:
                print(f"     {e}")
            return 1
        print("Índices contables verificados (únicos de cuentas, idempotencia, secuencias, config).")

    # 3. Siembra por tenant + 4. inventario de asientos legado
    tenants = {str(t.id) for t in await Tenant.find_all().to_list()}
    tenants |= set(await CuentaContable.get_pymongo_collection().distinct("tenant_id"))
    svc = plan_cuentas_service()
    for tenant_id in sorted(tenants):
        legado = await AsientoContable.find({"tenant_id": tenant_id, "gestion": None}).count()
        print(f"  tenant={tenant_id} asientos_legado={legado}", end="")
        if aplicar:
            config = await svc.asegurar_plan(tenant_id)
            print(f" plan={config.version_plan}")
        else:
            print()

    print("Listo." if aplicar else "Dry-run terminado. Ejecuta con --apply para aplicar.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main("--apply" in sys.argv)))
