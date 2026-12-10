"""
Auditoría de solo lectura: usernames y correos repetidos entre empresas.

Antes de imponer un índice único global sobre username/email hay que saber si
la base ya tiene duplicados (el índice actual solo es único por tenant_id).
No modifica nada; imprime cada valor repetido con cuántas cuentas lo usan y
en qué empresas.

Uso (desde backend/):
    python -m scripts.audit_duplicate_identities
"""

import asyncio

from motor.motor_asyncio import AsyncIOMotorClient

from app.infrastructure.core.config import settings


async def _duplicates(users, field: str) -> list[dict]:
    pipeline = [
        {"$match": {field: {"$type": "string"}}},
        {"$group": {
            "_id": {"$toLower": f"${field}"},
            "count": {"$sum": 1},
            "tenants": {"$addToSet": "$tenant_id"},
        }},
        {"$match": {"count": {"$gt": 1}}},
        {"$sort": {"count": -1}},
    ]
    return await users.aggregate(pipeline).to_list(length=None)


async def main() -> None:
    client = AsyncIOMotorClient(settings.MONGODB_URL)
    users = client[settings.MONGODB_DB_NAME]["users"]
    try:
        for field in ("username", "email"):
            rows = await _duplicates(users, field)
            print(f"\n{field}: {len(rows)} valores repetidos")
            for row in rows:
                print(f"  {row['_id']!r}: {row['count']} cuentas, empresas={row['tenants']}")
    finally:
        client.close()


if __name__ == "__main__":
    asyncio.run(main())
