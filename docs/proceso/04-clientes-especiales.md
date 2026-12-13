# 4. Clientes especiales y personalización

El riesgo más grande de un SaaS que crece con clientes a medida es terminar con **un sistema distinto por cliente**. Cada copia multiplica los bugs, las migraciones y el costo de mantenimiento. Las empresas grandes (Salesforce, Shopify, Odoo) lo resuelven con una **escalera de personalización**: siempre se usa el peldaño más bajo que resuelva el pedido.

## 4.1 La escalera de personalización

| Nivel | Qué es | Ejemplos | Quién decide |
|---|---|---|---|
| **0. Configuración** | El cliente o el admin cambia datos, sin código | Logo, colores, nombre comercial, impuestos, formato de factura, plan de cuentas, roles | Soporte / admin del tenant |
| **1. Módulo activable** | Una función del producto que se enciende por tenant | `modulos_activos`: contabilidad, BI, catálogo, CRM | Producto |
| **2. Punto de extensión** | El producto expone un "enchufe" y cada cliente trae su variante | Estrategias de costeo (FIFO o promedio), plantillas de reportes, reglas de descuento, proveedor de WhatsApp | RFC (tamaño L) |
| **3. Módulo a medida** | Código exclusivo de un cliente, **aislado** y activado por flag | `momentos_taboada` (programa de canjes de Taboada) | RFC + acuerdo comercial en Drive |
| ~~4. Fork~~ | ~~Copia del sistema para un cliente~~ | — | **Prohibido** |

Preguntas para elegir el peldaño:
1. ¿Se resuelve con configuración? → Nivel 0.
2. ¿Le serviría a más de un cliente? → Nivel 1 o 2: se construye como **producto**, no como pedido especial.
3. Solo si es realmente único de ese cliente → Nivel 3.

## 4.2 Reglas no negociables

1. **Nunca** `if tenant_id == "taboada"` (ni por nombre, ni por slug) en el código del producto. La diferencia se expresa con configuración o con un flag en `modulos_activos`.
2. Un módulo a medida vive en **su propia carpeta** (backend: su endpoint, servicio y repositorio; frontend: su página) y **el núcleo no lo importa**. Si el módulo se apaga o se borra, el resto del sistema sigue funcionando.
3. Un módulo a medida **respeta las mismas reglas** que el resto: `tenant_id`, permisos, `DecimalMoney`, tests.
4. Cada módulo a medida tiene un **responsable** y una **fecha de revisión**: ¿lo convertimos en función de producto, lo mantenemos o lo retiramos?
5. Si dos clientes piden algo parecido, el segundo pedido es la señal para **subirlo a producto** (Nivel 1 o 2).

## 4.3 Diseño visual para clientes especiales

- El diseño se hace en **Figma** (o la herramienta acordada) y vive en Drive o en Figma, **no en el repo**. El issue enlaza al diseño.
- Lo visual personalizable (colores, logo, tipografía) se implementa como **tema del tenant** (Nivel 0): variables de diseño que se leen de la configuración, nunca hojas de estilo copiadas por cliente.
- Pantallas o flujos exclusivos siguen la escalera: si es una pantalla nueva solo para un cliente, es Nivel 3 y lleva RFC.
- El cliente **aprueba el diseño por escrito** (correo o comentario en Figma) antes de programar; esa aprobación se guarda en su carpeta de Drive.

## 4.4 Flujo de un pedido de cliente

```
Pedido del cliente ─► Ficha en Drive (Clientes/<cliente>/Pedidos) ─► ¿Qué peldaño?
   ├─ Nivel 0 ─► Se configura. Fin.
   ├─ Nivel 1-2 ─► Issue de producto (le sirve a todos) ─► flujo normal
   └─ Nivel 3 ─► Acuerdo de alcance y costo (Drive) ─► RFC ─► rama cliente/<cliente>-<tema> ─► flujo normal
```
