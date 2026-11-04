# notebooks/

Un notebook por proceso de auditoría. Cada uno se ejecuta de principio a
fin (no requieren parámetros por línea de comandos): leen su archivo
Excel de entrada desde `data/input/` (ruta definida en `.env`), consultan
Odoo/Data Warehouse a través de `src/`, y escriben el reporte de salida en
`data/output/`.

| Notebook | Proceso | Excel de entrada esperado |
|---|---|---|
| `Auto_Actualizacion_Relevancias.ipynb` | Relevancia asignada al cliente | `data/input/relevancias.xlsx` |
| `Auto_Actualizacion_OcasionConsumo_Giro.ipynb` | Ocasión de Consumo y Giro | `data/input/ocasiones_de_consumo.xlsx` (nombre configurable) |
| `Auto_Actualizacion_Cartera_Ejecutivos.ipynb` | Ejecutivo Comercial asignado | `data/input/cartera_asignacion_ejecutivos.xlsx` |
| `Auto_Actualizacion_Estado_Comercial.ipynb` | Estado Comercial (RS/F/D) | `data/input/estado_comercial.xlsx` |

El nombre real del archivo de entrada lo define la variable correspondiente
en `.env` (`PATH_EXCEL_ORIGEN`, `PATH_EXCEL_OCASION_GIRO`,
`PATH_EXCEL_CARTERA_EJECUTIVOS`, `PATH_EXCEL_ESTADO_COMERCIAL`) — los
nombres de la tabla son solo la convención recomendada en `.env.example`.

Ver el README principal del proyecto (`../README.md`) para el detalle de
qué compara cada proceso y qué pestañas trae su reporte de salida.

`.ipynb_checkpoints/` es la carpeta de autoguardado de Jupyter; no se
versiona (ver `.gitignore`).
