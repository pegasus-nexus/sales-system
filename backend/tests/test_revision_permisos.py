"""Permisos del catálogo, cuentas únicas y datos que la API no debe exponer. Requiere MongoDB."""
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio

import tests.conftest as tc
from app.domain.models.catalogo import CatalogoConfig
from app.domain.models.tenant import PlanType, Tenant
from app.domain.models.user import User, UserRole
from app.infrastructure.auth import create_access_token
from app.main import app

CLAVE = "Clave-Segura-1!"


@pytest_asyncio.fixture
async def http():
    if not tc.MONGODB_AVAILABLE:
        pytest.skip("MongoDB no disponible")
    transporte = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transporte, base_url="http://test/api/v1") as cliente:
        yield cliente
    await User.find({"username": {"$regex": "^rev_"}}).delete()
    async for tenant in Tenant.find({"name": {"$regex": "^rev_"}}):
        await CatalogoConfig.find({"tenant_id": str(tenant.id)}).delete()
        await tenant.delete()


@pytest_asyncio.fixture
async def tenant_id(http):
    tenant = Tenant(
        name=f"rev_{uuid4().hex[:10]}", plan=PlanType.PERSONALIZADO, modulos_activos=["INVENTARIO", "POS", "CATALOGO"]
    )
    await tenant.insert()
    return str(tenant.id)


async def _crear(role: UserRole, tenant_id: str | None = None, **datos) -> User:
    nombre = f"rev_{uuid4().hex[:10]}"
    campos = {"username": nombre, "email": f"{nombre}@example.com", "hashed_password": "hash-secreto", **datos}
    user = User(role=role, tenant_id=tenant_id, password_history=["hash-viejo"], **campos)
    await user.insert()
    return user


def _sesion(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token({'sub': str(user.id)})}"}


def _empleado(**datos) -> dict:
    nombre = f"rev_{uuid4().hex[:10]}"
    return {"username": nombre, "email": f"{nombre}@example.com", "password": CLAVE, "full_name": "Ana Paz", **datos}


@pytest.mark.parametrize("rol", [
    UserRole.CAJERO, UserRole.VENDEDOR, UserRole.SUPERVISOR, UserRole.FACTURADOR, UserRole.ADMIN_SUCURSAL,
])
async def test_personal_no_gestiona_el_catalogo(http, tenant_id, rol):
    sesion = _sesion(await _crear(rol, tenant_id))
    producto = {"title": "Torta", "price": 10}
    for metodo, ruta, cuerpo in [
        ("GET", "/catalogo/config", None),
        ("PUT", "/catalogo/config", {"whatsapp_number": "70000000"}),
        ("GET", "/catalogo/slug/check?text=otro", None),
        ("PUT", "/catalogo/slug", {"slug": "otro-enlace"}),
        ("GET", "/catalogo/productos", None),
        ("POST", "/catalogo/productos", producto),
        ("PUT", "/catalogo/productos/650000000000000000000000", producto),
        ("DELETE", "/catalogo/productos/650000000000000000000000", None),
    ]:
        res = await http.request(metodo, ruta, headers=sesion, json=cuerpo)
        assert res.status_code == 403, (metodo, ruta)


@pytest.mark.parametrize("rol", [UserRole.ADMIN_MATRIZ, UserRole.CATALOGO_MERCHANT])
async def test_dueno_gestiona_su_catalogo(http, tenant_id, rol):
    sesion = _sesion(await _crear(rol, tenant_id))
    assert (await http.get("/catalogo/config", headers=sesion)).status_code == 200
    res = await http.put("/catalogo/config", headers=sesion, json={"whatsapp_number": "70000000"})
    assert res.json()["whatsapp_number"] == "+59170000000"


async def test_empleado_no_puede_usar_el_correo_o_usuario_de_otro(http, tenant_id):
    sesion, otro = _sesion(await _crear(UserRole.ADMIN_MATRIZ, tenant_id)), await _crear(UserRole.SUPERADMIN)
    # Admin de sucursal: entra con un correo que solo está guardado como usuario
    correo = f"rev_{uuid4().hex[:10]}@example.com"
    await _crear(UserRole.ADMIN_SUCURSAL, tenant_id, username=correo, email=None)

    for datos in ({"username": otro.email.upper()}, {"email": correo}):
        res = await http.post("/users/employee", headers=sesion, json=_empleado(**datos))
        assert res.status_code == 400, datos

    empleado = (await http.post("/users/employee", headers=sesion, json=_empleado())).json()
    ruta = f"/users/{empleado['_id']}"
    for datos in ({"username": otro.email}, {"email": correo}):
        assert (await http.put(ruta, headers=sesion, json=datos)).status_code == 400, datos
    # Usar el propio correo como usuario sí se permite
    assert (await http.put(ruta, headers=sesion, json={"username": empleado["email"]})).status_code == 200


async def test_sucursal_y_empresa_rechazan_usuario_que_es_correo_de_otro(http, tenant_id):
    otro = await _crear(UserRole.CAJERO, tenant_id)
    acceso = {"admin_username": otro.email, "admin_password": CLAVE}
    res = await http.post(
        "/sucursales", headers=_sesion(await _crear(UserRole.ADMIN_MATRIZ, tenant_id)),
        json={"nombre": "Norte", "ciudad": "La Paz", "direccion": "Calle 1", **acceso},
    )
    assert res.status_code == 400
    res = await http.post(
        "/tenants", headers=_sesion(await _crear(UserRole.SUPERADMIN)),
        json={"name": f"rev_{uuid4().hex[:10]}", "plan": "PERSONALIZADO", **acceso},
    )
    assert res.status_code == 400


async def test_colaborador_no_puede_tomar_un_correo_en_uso(http, tenant_id):
    sesion, staff = _sesion(await _crear(UserRole.SUPERADMIN)), await _crear(UserRole.SUPERADMIN_STAFF)
    otro = await _crear(UserRole.CAJERO, tenant_id)
    res = await http.put(f"/saas-staff/{staff.id}", headers=sesion, json={"email": otro.email})
    assert res.status_code == 400
    res = await http.put(f"/saas-staff/{staff.id}", headers=sesion, json={"email": staff.email, "full_name": "Eva"})
    assert res.status_code == 200


async def test_registro_rechaza_correo_que_ya_es_usuario_de_otra_cuenta(http, tenant_id):
    correo = f"rev_{uuid4().hex[:10]}@example.com"
    await _crear(UserRole.ADMIN_SUCURSAL, tenant_id, username=correo, email=None)
    res = await http.post(
        "/auth/request-activation", json={"email": correo, "full_name": "Ana Paz", "business_name": "Tienda"}
    )
    assert res.status_code == 400
    assert "ya se usa" in res.json()["detail"]


async def test_vista_previa_social_escapa_el_enlace(http):
    res = await http.get('/catalogo/og/x");alert(1);("<b>')
    assert res.status_code == 200
    assert "alert%281%29" in res.text  # sigue en la dirección, pero codificado
    assert '");alert' not in res.text
    assert "<b>" not in res.text


async def test_las_respuestas_no_incluyen_claves_cifradas(http, tenant_id):
    admin = await _crear(UserRole.ADMIN_MATRIZ, tenant_id)
    sesion = _sesion(admin)
    creado = await http.post("/users/employee", headers=sesion, json=_empleado())
    respuestas = [
        creado,
        await http.post("/employees", headers=sesion, json=_empleado()),
        await http.put(f"/users/{creado.json()['_id']}", headers=sesion, json={"full_name": "Eva"}),
        await http.get("/employees", headers=sesion),
        await http.get("/users/me", headers=sesion),
    ]
    for res in respuestas:
        assert res.status_code == 200, res.text
        assert "password" not in res.text and "hash" not in res.text
    assert respuestas[-1].json()["username"] == admin.username
