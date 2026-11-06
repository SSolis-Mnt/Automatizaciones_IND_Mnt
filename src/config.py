"""
Módulo de configuración.

Carga las credenciales y rutas del proyecto desde variables de entorno
(usando un archivo .env local, NUNCA versionado en el repositorio) para
evitar exponer información sensible en el código fuente.

Requiere el paquete `python-dotenv` (ver requirements.txt).
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Carga las variables definidas en el archivo .env ubicado en la raíz del proyecto
load_dotenv()


def _get_env(var_name: str, required: bool = True, default: str = None) -> str:
    """Obtiene una variable de entorno con validación opcional."""
    value = os.getenv(var_name, default)
    if required and value is None:
        raise EnvironmentError(
            f"Falta la variable de entorno requerida: '{var_name}'. "
            "Revisa tu archivo .env (puedes usar .env.example como guía)."
        )
    return value


# ---------------------------------------------------------------------------
# Credenciales de Odoo (origen - acceso de solo lectura)
# ---------------------------------------------------------------------------
DB_CONFIG_ODOO = {
    "user": _get_env("ODOO_DB_USER"),
    "pass": _get_env("ODOO_DB_PASSWORD"),
    "host": _get_env("ODOO_DB_HOST"),
    "port": _get_env("ODOO_DB_PORT"),
    "db": _get_env("ODOO_DB_NAME"),
}

# ---------------------------------------------------------------------------
# Credenciales del Data Warehouse (destino - SQL Server)
# ---------------------------------------------------------------------------
DB_CONFIG_DW = {
    "user": _get_env("DW_DB_USER"),
    "pass": _get_env("DW_DB_PASSWORD"),
    "host": _get_env("DW_DB_HOST"),
    "db": _get_env("DW_DB_NAME"),
    "driver": _get_env("DW_DB_DRIVER", required=False, default="ODBC Driver 17 for SQL Server"),
}

# ---------------------------------------------------------------------------
# Rutas de archivos de entrada/salida
# ---------------------------------------------------------------------------
# Carpetas base
PATH_CARPETA_ENTRADA = Path(_get_env("PATH_CARPETA_ENTRADA", required=False, default="./data/input"))
PATH_CARPETA_SALIDA = Path(_get_env("PATH_CARPETA_SALIDA", required=False, default="./data/output"))

# Rutas de entrada individuales para los distintos procesos
PATH_EXCEL_ORIGEN = _get_env("PATH_EXCEL_ORIGEN", required=False)
PATH_EXCEL_OCASION_GIRO = _get_env("PATH_EXCEL_OCASION_GIRO", required=False)
PATH_EXCEL_CARTERA_EJECUTIVOS = _get_env("PATH_EXCEL_CARTERA_EJECUTIVOS", required=False)
PATH_EXCEL_ESTADO_COMERCIAL = _get_env("PATH_EXCEL_ESTADO_COMERCIAL", required=False)
PATH_EXCEL_CRECCU = _get_env("PATH_EXCEL_CRECCU", required=False)

# --- Proceso: Informe de Consumo Facturación ---
EXCEL_INFORME_CONSUMO_INPUT = Path(
    _get_env("PATH_EXCEL_INFORME_CONSUMO", required=False, default=str(PATH_CARPETA_ENTRADA / "informe_consumo_input.xlsx"))
)
EXCEL_INFORME_CONSUMO_OUTPUT = PATH_CARPETA_SALIDA / "Auditoria_Actualizacion_Informe_Consumo.xlsx"

# ---------------------------------------------------------------------------
# Configuración de Correo Corporativo (Gmail / SMTP)
# ---------------------------------------------------------------------------
MAIL_USER = _get_env("MAIL_USER", required=False, default="")
MAIL_NAME = _get_env("MAIL_NAME", required=False, default="Administrador BI")
MAIL_PASSWORD = _get_env("MAIL_PASSWORD", required=False, default="")


