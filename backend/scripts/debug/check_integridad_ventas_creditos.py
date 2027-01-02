"""
Diagnóstico de SOLO LECTURA. No crea, modifica ni borra nada.

1. ¿Existe el índice único que impide ventas duplicadas?
2. ¿Hay ventas repetidas que impedirían crearlo?
3. ¿Qué cuentas de crédito no coinciden con la suma de sus deudas?

Uso: python run_script.py check_integridad_ventas_creditos
"""
import asyncio

from bson import Decimal128
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo.errors import ConfigurationError

from app.infrastructure.core.config import settings

TOLERANCIA = 0.01


def _num(v) -> float:
    if v is None:
        return 0.0
    return float(v.to_decimal()) if isinstance(v, Decimal128) else float(v)


async def diagnosticar(db) -> dict:
    indices = await db.sales.index_information()
    tiene_indice = any(
        i.get("unique") and [k for k, _ in i["key"]] == ["tenant_id", "idempotency_key"] for i in indices.values()
    )
    repetidas = await db.sales.aggregate([
        {"$match": {"idempotency_key": {"$type": "string"}}},
        {"$group": {"_id": {"t": "$tenant_id", "k": "$idempotency_key"}, "ventas": {"$push": "$_id"}, "n": {"$sum": 1}}},
        {"$match": {"n": {"$gt": 1}}},
    ], allowDiskUse=True).to_list(None)

    deuda_por_cuenta: dict[str, float] = {}
    async for d in db.deudas.find({"estado": {"$ne": "ANULADA"}}, {"cuenta_id": 1, "saldo_pendiente": 1}):
        deuda_por_cuenta[d["cuenta_id"]] = deuda_por_cuenta.get(d["cuenta_id"], 0.0) + _num(d.get("saldo_pendiente"))
    descuadradas = []
    async for c in db.cuentas_credito.find({}, {"saldo_total": 1, "cliente_nombre": 1}):
        saldo, deuda = _num(c.get("saldo_total")), deuda_por_cuenta.get(str(c["_id"]), 0.0)
        if abs(saldo - deuda) > TOLERANCIA:
            descuadradas.append({
                "cuenta": str(c["_id"]), "cliente": c.get("cliente_nombre"),
                "saldo": round(saldo, 2), "suma_deudas": round(deuda, 2),
            })
    return {"tiene_indice": tiene_indice, "repetidas": repetidas, "descuadradas": descuadradas}


async def main():
    client = AsyncIOMotorClient(settings.MONGODB_URL)
    try:
        db = client.get_default_database()
    except ConfigurationError:
        db = client[settings.MONGODB_DB_NAME]
    r = await diagnosticar(db)
    print(f"Índice único contra ventas duplicadas: {'SÍ existe' if r['tiene_indice'] else 'NO existe'}")
    print(f"\nVentas con clave repetida: {len(r['repetidas'])}")
    for g in r["repetidas"]:
        print("  -", ", ".join(str(v) for v in g["ventas"]))
    print(f"\nCuentas de crédito descuadradas: {len(r['descuadradas'])}")
    for c in r["descuadradas"]:
        print(f"  - {c['cliente']}: la cuenta dice {c['saldo']:.2f} y sus deudas suman {c['suma_deudas']:.2f} ({c['cuenta']})")
    client.close()


if __name__ == "__main__":
    asyncio.run(main())
