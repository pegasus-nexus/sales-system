"""El dry-run de la migración contable no debe escribir nada en la base.

Corre el script real en un proceso aparte, contra una base desechable.
"""
import asyncio
import os
import subprocess
import sys
import uuid
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture
async def base():
    import tests.conftest as tc

    if not tc.MONGODB_AVAILABLE:
        pytest.skip("MongoDB no disponible en este entorno")
    from app.infrastructure.db import get_client

    db = get_client()[f"migracion_{uuid.uuid4().hex[:8]}"]
    yield db
    await get_client().drop_database(db.name)


async def _migrar(db, *args) -> subprocess.CompletedProcess:
    import tests.conftest as tc

    url = urlunsplit(urlsplit(tc.test_db_url)._replace(path=f"/{db.name}"))
    env = {**os.environ, "MONGODB_URL": url, "MONGODB_DB_NAME": db.name, "PYTHONPATH": str(BACKEND)}
    return await asyncio.to_thread(
        subprocess.run,
        [sys.executable, "run_script.py", "contabilidad_fase1", *args],
        cwd=BACKEND, env=env, capture_output=True, text=True, encoding="utf-8", timeout=90,
    )


async def _foto(db) -> dict:
    return {
        c: (sorted(await db[c].index_information()), await db[c].find().sort("_id", 1).to_list(None))
        for c in sorted(await db.list_collection_names())
    }


async def test_dry_run_no_escribe_y_apply_si(base):
    await base["tenants"].insert_one({"name": "Prueba", "is_active": True})
    cuenta = {"tenant_id": "t1", "codigo": "1.1.1", "nombre": "Caja", "tipo": "ACTIVO",
              "naturaleza": "DEUDORA", "nivel": 3, "is_active": True}
    await base["cuentas_contables"].insert_many([dict(cuenta), dict(cuenta)])
    antes = await _foto(base)

    r = await _migrar(base)
    assert r.returncode == 0, r.stdout + r.stderr
    assert f"Base de datos: {base.name}" in r.stdout
    assert "Cuentas duplicadas activas: 1 grupos" in r.stdout
    assert await _foto(base) == antes

    r = await _migrar(base, "--apply")
    assert r.returncode == 0, r.stdout + r.stderr
    activas = {"tenant_id": "t1", "codigo": "1.1.1", "is_active": True}
    assert await base["cuentas_contables"].count_documents(activas) == 1
    assert len(await base["cuentas_contables"].index_information()) > 1
