"""
Módulo de configuración.

Carga las credenciales y rutas del proyecto desde variables de entorno
(usando un archivo .env local, NUNCA versionado en el repositorio) para
evitar exponer información sensible en el código fuente.

Requiere el paquete `python-dotenv` (ver requirements.txt).
"""

import os

from dotenv import load_dotenv

# Carga las variables definidas en el archivo .env ubicado en la raíz
# del proyecto. Si el archivo no existe, simplemente no hace nada y 
# se intentará leer desde las variables de entorno del sistema.
load_dotenv()


def _get_env(var_name: str, required: bool = True, default: str = None) -> str:
    """Obtiene una variable de entorno con validación opcional.

    Args:
        var_name: Nombre de la variable de entorno.
        required: Si es True, lanza un error cuando la variable no existe.
        default: Valor por defecto si la variable no es requerida.

    Returns:
        Valor de la variable de entorno.

    Raises:
        EnvironmentError: Si la variable es requerida y no está definida.
    """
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
PATH_EXCEL_ORIGEN = _get_env("PATH_EXCEL_ORIGEN")

# Archivo de origen para el proceso de Ocasion de Consumo y Giro.
# No es requerido si solo se ejecuta el proceso de Relevancias.
PATH_EXCEL_OCASION_GIRO = _get_env("PATH_EXCEL_OCASION_GIRO", required=False)

# Archivo de origen para el proceso de Cartera de Asignacion de Ejecutivos.
# No es requerido si no se ejecuta ese proceso.
PATH_EXCEL_CARTERA_EJECUTIVOS = _get_env("PATH_EXCEL_CARTERA_EJECUTIVOS", required=False)

# Archivo de origen para el proceso de Estado Comercial (RS/F/D).
# Debe contener una columna de RUTs de Razon Social.
# No es requerido si no se ejecuta ese proceso.
PATH_EXCEL_ESTADO_COMERCIAL = _get_env("PATH_EXCEL_ESTADO_COMERCIAL", required=False)

# Archivo de origen para el proceso de Asignacion CRECCU
# (Cobranza, Grupo y Analista). No es requerido si no se ejecuta.
PATH_EXCEL_CRECCU = _get_env("PATH_EXCEL_CRECCU", required=False)

PATH_CARPETA_SALIDA = _get_env(
    "PATH_CARPETA_SALIDA", required=False, default="./data/output"
)
# Archivo de origen para el proceso de Reajuste Frecuencia (Facturación)
PATH_EXCEL_REAJUSTE = _get_env("PATH_EXCEL_REAJUSTE", required=False, default="../data/input/reajuste_frecuencia.xlsx")

# Archivo de origen para el proceso de Plazos de Pago (Facturación)
PATH_EXCEL_PLAZO_PAGO = _get_env(
    "PATH_EXCEL_PLAZO_PAGO", required=False, default="../data/input/plazos_de_pago.xlsx"
)

# --- Configuración de Correo Corporativo ---
MAIL_USER = _get_env("MAIL_USER", required=False, default="")
MAIL_NAME = _get_env("MAIL_NAME", required=False, default="Administrador BI")
MAIL_PASSWORD = _get_env("MAIL_PASSWORD", required=False, default="")
