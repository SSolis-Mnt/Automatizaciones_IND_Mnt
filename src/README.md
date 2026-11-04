# src/

Módulos Python compartidos por los notebooks de `../notebooks/`. Nada aquí
se ejecuta directamente: son funciones que los notebooks importan.

| Módulo | Responsabilidad |
|---|---|
| `config.py` | Carga credenciales y rutas desde `.env` (Odoo, Data Warehouse, rutas de Excel de entrada/salida). Lanza error claro si falta una variable requerida. |
| `db_engine.py` | Motor de conexiones a Odoo (PostgreSQL, solo lectura) y al Data Warehouse (SQL Server). |
| `queries.py` | `build_query_partner_completo`: query maestra única sobre `res_partner`, usada por Relevancias, Ocasión/Giro y Cartera de Ejecutivos (evita triplicar SQL). |
| `transformaciones.py` | Limpieza y normalización (RUT, relevancia). |
| `deteccion_columnas.py` | Detección flexible de columnas en el Excel de origen (tolera variaciones de mayúsculas/tildes/espacios) y normalización de texto. |
| `etl.py` | Lógica del proceso de **Relevancias**. |
| `etl_ocasion_giro.py` | Lógica del proceso de **Ocasión de Consumo y Giro**. |
| `etl_cartera_ejecutivos.py` | Lógica del proceso de **Cartera de Asignación de Ejecutivos**. |
| `etl_estado_comercial.py` | Lógica del proceso de **Estado Comercial** (RS → Facturación → Despacho en cascada). Es el único que no comparte `queries.py`, ya que su input es solo una lista de RUTs de Razón Social, no un cruce campo a campo. |

`__pycache__/` y `.ipynb_checkpoints/` son caché de Python/Jupyter, no se
versionan (ver `.gitignore`).
