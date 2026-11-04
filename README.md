# 🌊 Proyecto Manantial — Auditoría y Actualización de Parametría RS

Conjunto de pipelines de **ETL (Extract, Transform, Load)** que automatizan
la auditoría de distintos atributos de clientes (Relevancia, Ocasión de
Consumo, Giro, Ejecutivo Comercial) registrados en Odoo v12, comparándolos
contra archivos Excel de referencia (origen) enviados periódicamente, y
generando reportes listos para ejecutar la actualización correspondiente.

## 📋 Descripción general

Este repositorio contiene **cuatro procesos de auditoría** que comparan un
archivo Excel de referencia (enviado periódicamente) contra los datos
vigentes en Odoo, y generan un reporte con los registros a actualizar.
Los tres primeros comparten la misma query base sobre `res_partner` (ver
`src/queries.py` → `build_query_partner_completo`), evitando duplicar SQL.
El cuarto (Estado Comercial) usa una lógica distinta, explicada en su
propia sección.

### 1. Auditoría de Relevancias
Compara la **Relevancia** asignada a cada cliente.

| Pestaña | Contenido |
|---|---|
| **Actualizar_Relevancias** | Clientes cuya relevancia en Odoo difiere de la del Excel de origen. Incluye el `external_id` necesario para la actualización masiva en Odoo. |
| **Sin_Import** | RUTs del Excel de origen que no fueron encontrados en Odoo. |
| **Sin_Cambios** | Clientes cuya relevancia ya coincide entre ambas fuentes. |

Notebook: `notebooks/Auto_Actualizacion_Relevancias.ipynb`

### 2. Auditoría de Ocasión de Consumo y Giro
Compara el **Giro** (actividad económica) y la **Ocasión de Consumo**
asignados a cada cliente.

| Pestaña | Contenido |
|---|---|
| **Actualizar_OcasionGiro** | Clientes cuyo Giro y/o Ocasión de Consumo en Odoo difiere del Excel de origen. Incluye el `external_id` para la actualización masiva. |
| **Sin_Import** | RUTs del Excel de origen que no fueron encontrados en Odoo. |
| **Sin_Cambios** | Clientes cuyo Giro y Ocasión de Consumo ya coinciden entre ambas fuentes. |

Notebook: `notebooks/Auto_Actualizacion_OcasionConsumo_Giro.ipynb`

> El archivo de origen para este proceso trae columnas con nombres
> explícitos (`Rut`, `Giro`, `Ocasión de Consumo`), pero estos pueden
> variar levemente entre envíos (mayúsculas, tildes, espacios). La
> detección de columnas es tolerante a estas variaciones (ver
> `src/deteccion_columnas.py`), y la comparación de valores se hace sobre
> texto normalizado para evitar falsos positivos por formato.

### 3. Auditoría de Cartera de Asignación de Ejecutivos
Compara el **Ejecutivo Comercial** asignado a cada cliente.

| Pestaña | Contenido |
|---|---|
| **Actualizar_Ejecutivo** | Clientes cuyo Ejecutivo en Odoo difiere del Excel de origen. Incluye el `external_id` para la actualización masiva. |
| **Sin_Import** | RUTs del Excel de origen que no fueron encontrados en Odoo. |
| **Sin_Cambios** | Clientes cuyo Ejecutivo ya coincide con el Excel de origen. |
| **Ejecutivo_Invalido** | Registros excluidos de la auditoría porque el valor de la columna Ejecutivo no es un nombre completo (se exige al menos nombre y apellido, es decir 2 o más palabras). |

Notebook: `notebooks/Auto_Actualizacion_Cartera_Ejecutivos.ipynb`

> El archivo de origen trae columnas `Rut` y `Ejecutivos` (puede incluir
> columnas adicionales como `Zona`, que se ignoran). Los nombres de
> ejecutivo se limpian (espacios, saltos de línea) y se valida que
> tengan al menos 2 palabras antes de auditarlos contra Odoo.

### 4. Auditoría de Estado Comercial (RS / Facturación / Despacho)
A diferencia de los tres anteriores, este proceso no compara campo a
campo: el input es una lista de RUTs de **Razón Social (RS)** a los que se
quiere aplicar un cambio de estado (ej. `RETIRO`). A partir de cada RS se
traen en cascada sus niveles de **Facturación (F)** y **Despacho (D)**.

| Pestaña | Contenido |
|---|---|
| **Actualizar_Estado** | Registros (RS/F/D) cuyo estado comercial actual difiere del objetivo definido en el notebook. |
| **Sin_Import** | RUTs del Excel de origen que no fueron encontrados en Odoo (ni siquiera a nivel RS). |
| **Sin_Cambios** | Registros cuyo estado ya coincide con el objetivo. |

Notebook: `notebooks/Auto_Actualizacion_Estado_Comercial.ipynb`

> El archivo de origen solo necesita una columna de RUT. El estado
> objetivo (ej. "RETIRO") se define directamente en el notebook, no en el
> Excel. El nombre del archivo de salida incluye ese estado:
> `YYYY_MM_DD_auditoria_estado_<estado>_odoo.xlsx`.

En los cuatro procesos, los RUTs se normalizan (sin puntos, con guión, letra
K en mayúscula) antes de comparar.

## 🏗️ Arquitectura del proyecto

```
actualizacion_parametria/
├── notebooks/
│   ├── Auto_Actualizacion_Relevancias.ipynb           # ETL: Relevancias
│   ├── Auto_Actualizacion_OcasionConsumo_Giro.ipynb    # ETL: Ocasión de Consumo y Giro
│   ├── Auto_Actualizacion_Cartera_Ejecutivos.ipynb     # ETL: Cartera de Ejecutivos
│   └── Auto_Actualizacion_Estado_Comercial.ipynb       # ETL: Estado Comercial (RS/F/D)
├── src/
│   ├── config.py                  # Carga de configuración y credenciales (.env)
│   ├── db_engine.py                # Motor de conexiones (Odoo + Data Warehouse)
│   ├── queries.py                  # Query maestra única (build_query_partner_completo) + alias por proceso
│   ├── transformaciones.py         # Funciones de limpieza (RUT, relevancia)
│   ├── deteccion_columnas.py       # Detección flexible de columnas + validación de nombres
│   ├── etl.py                      # ETL: Relevancias
│   ├── etl_ocasion_giro.py         # ETL: Ocasión de Consumo y Giro
│   ├── etl_cartera_ejecutivos.py   # ETL: Cartera de Ejecutivos
│   └── etl_estado_comercial.py     # ETL: Estado Comercial (RS/F/D)
├── data/
│   ├── input/                 # Archivos Excel de origen (versionados, ver data/input/README.md)
│   └── output/                # Reportes de auditoría generados (versionados, ver data/output/README.md)
├── .env.example               # Plantilla de variables de entorno
├── .gitignore
├── requirements.txt
└── README.md
```

## 🛠️ Tecnologías utilizadas

- **Python 3.10+**
- **Pandas** — manipulación y análisis de datos
- **SQLAlchemy** — capa de abstracción de conexión a bases de datos
- **psycopg2-binary** — driver de conexión a PostgreSQL (Odoo)
- **pyodbc** — driver de conexión a SQL Server (Data Warehouse)
- **python-dotenv** — gestión de credenciales mediante variables de entorno
- **openpyxl** — lectura y escritura de archivos Excel

## ⚙️ Instalación

1. Clonar el repositorio:

   ```bash
   git clone https://github.com/<tu-usuario>/proyecto-manantial.git
   cd proyecto-manantial
   ```

2. Crear un entorno virtual e instalar las dependencias:

   ```bash
   python -m venv venv
   source venv/bin/activate    # En Windows: venv\Scripts\activate
   pip install -r requirements.txt
   ```

3. Configurar las credenciales:

   ```bash
   cp .env.example .env
   ```

   Edita el archivo `.env` con las credenciales reales de tu entorno
   (conexión a Odoo, Data Warehouse y rutas de archivos). **Este archivo
   nunca debe subirse al repositorio.**

## ▶️ Uso

### Auditoría de Relevancias
1. Coloca el archivo Excel de origen (RUTs + relevancias objetivo) en la
   ruta indicada por `PATH_EXCEL_ORIGEN` en tu `.env`.
2. Abre y ejecuta el notebook `notebooks/Auto_Actualizacion_Relevancias.ipynb`
   de principio a fin.
3. El reporte de auditoría se generará automáticamente en la carpeta
   definida por `PATH_CARPETA_SALIDA`, con el nombre
   `YYYY_MM_DD_auditoria_relevancias_odoo.xlsx`.

### Auditoría de Ocasión de Consumo y Giro
1. Coloca el archivo Excel de origen (Rut, Giro, Ocasión de Consumo) en la
   ruta indicada por `PATH_EXCEL_OCASION_GIRO` en tu `.env`.
2. Abre y ejecuta el notebook
   `notebooks/Auto_Actualizacion_OcasionConsumo_Giro.ipynb` de principio a fin.
3. El reporte se generará en `PATH_CARPETA_SALIDA`, con el nombre
   `YYYY_MM_DD_auditoria_ocasion_consumo_giro_odoo.xlsx`.

### Auditoría de Cartera de Asignación de Ejecutivos
1. Coloca el archivo Excel de origen (Rut, Ejecutivos) en la ruta indicada
   por `PATH_EXCEL_CARTERA_EJECUTIVOS` en tu `.env`.
2. Abre y ejecuta el notebook
   `notebooks/Auto_Actualizacion_Cartera_Ejecutivos.ipynb` de principio a fin.
3. El reporte se generará en `PATH_CARPETA_SALIDA`, con el nombre
   `YYYY_MM_DD_auditoria_cartera_ejecutivos_odoo.xlsx`.

### Auditoría de Estado Comercial
1. Coloca el archivo Excel de origen (solo columna Rut) en la ruta
   indicada por `PATH_EXCEL_ESTADO_COMERCIAL` en tu `.env`.
2. Define el estado objetivo (ej. `"RETIRO"`) dentro del notebook.
3. Abre y ejecuta el notebook
   `notebooks/Auto_Actualizacion_Estado_Comercial.ipynb` de principio a fin.
4. El reporte se generará en `PATH_CARPETA_SALIDA`, con el nombre
   `YYYY_MM_DD_auditoria_estado_<estado>_odoo.xlsx`.

## 🔐 Seguridad de credenciales

- Todas las credenciales de conexión se gestionan mediante variables de
  entorno (`.env`), **nunca hardcodeadas** en el código.
- El archivo `.env` está incluido en `.gitignore` y no debe compartirse ni
  subirse a control de versiones.
- El usuario de Odoo configurado (`ODOO_DB_USER`) debe tener **permisos de
  solo lectura**.

## 🗺️ Roadmap

- [x] Modularización del pipeline (configuración, conexiones, ETL, queries).
- [x] Migración de credenciales a variables de entorno.
- [ ] **Integración con SharePoint**: lectura del archivo de origen y
      escritura del reporte de auditoría directamente desde/hacia una
      biblioteca de documentos de SharePoint (vía Microsoft Graph API),
      eliminando la dependencia de rutas locales.
- [x] Consolidación de las queries SQL en una única fuente (`build_query_partner_completo`).
- [ ] Carga automática de los reportes `Actualizar_*` directamente en
      Odoo (vía XML-RPC o módulo de import).
- [ ] Programación del pipeline como tarea automatizada (scheduler).

## 📄 Licencia

Uso interno — Proyecto Manantial.
