"""
Módulo de proceso ETL — Auditoría de Asignación CRECCU.

Compara los tres parámetros de cobranza que el equipo de Crédito y
Cobranza (CRECCU) solicita actualizar periódicamente, entre un archivo
Excel de referencia y los datos vigentes en Odoo:

    Columna Excel | Campo Odoo               | Tabla origen
    --------------|--------------------------|---------------------------
    Cobranza      | x_tipo_cobranza          | partner_collection_type
    Grupo         | x_grupo_cobranza         | partner_collection_group
    Analista      | x_analista_cobranza      | partner_collection_user

Al igual que los demás procesos del proyecto:
    - Los nombres de columna del archivo se detectan de forma flexible,
      tolerando variaciones (mayúsculas, tildes, espacios sobrantes).
      Esto es especialmente relevante aquí: el archivo de origen suele
      traer la columna "Grupo " con un espacio al final.
    - La comparación de valores se hace sobre texto normalizado (sin
      tildes, en minúsculas, sin espacios extra) para evitar falsos
      positivos por diferencias de formato entre el Excel y Odoo. Los
      analistas vienen escritos de forma inconsistente en el archivo
      (ej. "IVAN ORREGO" vs "Carolina Jahnsen").
    - El proceso opera únicamente a nivel de Razón Social
      (`rp.parent_id IS NULL`), como el resto de la parametría RS.
"""

import logging
from datetime import datetime
from typing import Tuple

import pandas as pd

from src.deteccion_columnas import _normalizar_texto, detectar_columna
from src.transformaciones import sanitizar_rut

logger = logging.getLogger(__name__)


# Alias aceptados para cada columna del archivo de origen.
ALIAS_RUT = ["rut", "r u t", "rut cliente", "rut empresa", "vat"]
ALIAS_COBRANZA = [
    "cobranza",
    "tipo de cobranza",
    "tipo cobranza",
    "tipocobranza",
]
ALIAS_GRUPO = [
    "grupo",
    "grupo cobranza",
    "grupo de cobranza",
    "grupocobranza",
]
ALIAS_ANALISTA = [
    "analista",
    "analista cobranza",
    "ejecutivo cobranza",
    "ejecutivocobranza",
    "ejecutivo de cobranza",
]

# Mapeo entre la columna del Excel de origen y la columna extraída de Odoo.
# Se usa para construir dinámicamente la comparación de los tres campos.
CAMPOS_CRECCU = [
    ("COBRANZA", "x_tipo_cobranza", "cobranza"),
    ("GRUPO", "x_grupo_cobranza", "grupo"),
    ("ANALISTA", "x_analista_cobranza", "analista"),
]


def cargar_y_preparar_excel_creccu(path_excel: str) -> Tuple[pd.DataFrame, tuple, dict]:
    """Carga el archivo Excel de asignación CRECCU y normaliza sus columnas.

    Detecta de forma flexible las columnas de RUT, Cobranza, Grupo y
    Analista, y genera para cada una su versión normalizada
    (`*_ORIGEN`) que se usará en la comparación contra Odoo.

    Args:
        path_excel: Ruta al archivo Excel de origen. Debe contener
            columnas equivalentes a "Rut", "Cobranza", "Grupo" y
            "Analista" (los nombres exactos pueden variar levemente).

    Returns:
        Una tupla con:
            - df_origen: DataFrame con las columnas originales más
              "RUT_CLEAN", "COBRANZA_ORIGEN", "GRUPO_ORIGEN" y
              "ANALISTA_ORIGEN" (texto normalizado para comparación).
            - ruts_auditoria: Tupla de RUTs únicos normalizados, lista
              para el filtro `IN` de la consulta SQL.
            - cols_detectadas: Diccionario con los nombres originales de
              las columnas detectadas, con claves "rut", "cobranza",
              "grupo" y "analista".

    Raises:
        ValueError: Si no se logra identificar alguna de las columnas
            requeridas.
    """
    logger.info("Leyendo archivo Excel desde: %s", path_excel)
    df_excel_raw = pd.read_excel(path_excel)

    col_rut = detectar_columna(df_excel_raw, ALIAS_RUT, "Rut")
    col_cobranza = detectar_columna(df_excel_raw, ALIAS_COBRANZA, "Cobranza")
    col_grupo = detectar_columna(df_excel_raw, ALIAS_GRUPO, "Grupo")
    col_analista = detectar_columna(df_excel_raw, ALIAS_ANALISTA, "Analista")

    cols_detectadas = {
        "rut": col_rut,
        "cobranza": col_cobranza,
        "grupo": col_grupo,
        "analista": col_analista,
    }

    logger.info(
        "Columnas detectadas -> RUT: '%s' | Cobranza: '%s' | Grupo: '%s' | Analista: '%s'",
        col_rut, col_cobranza, col_grupo, col_analista,
    )

    df_origen = (
        df_excel_raw[[col_rut, col_cobranza, col_grupo, col_analista]]
        .dropna(subset=[col_rut])
        .copy()
    )

    df_origen["RUT_CLEAN"] = df_origen[col_rut].apply(sanitizar_rut)
    df_origen = df_origen[df_origen["RUT_CLEAN"] != ""].copy()

    df_origen["COBRANZA_ORIGEN"] = df_origen[col_cobranza].apply(_normalizar_texto)
    df_origen["GRUPO_ORIGEN"] = df_origen[col_grupo].apply(_normalizar_texto)
    df_origen["ANALISTA_ORIGEN"] = df_origen[col_analista].apply(_normalizar_texto)

    ruts_auditoria = tuple(df_origen["RUT_CLEAN"].unique())

    logger.info(
        "Datos preparados. Registros a auditar: %d | RUTs únicos: %d",
        len(df_origen), len(ruts_auditoria),
    )

    return df_origen, ruts_auditoria, cols_detectadas


def enriquecer_datos_odoo_creccu(df_odoo_raw: pd.DataFrame) -> pd.DataFrame:
    """Agrega columnas de texto normalizado para los tres campos CRECCU.

    Args:
        df_odoo_raw: DataFrame extraído desde Odoo. Debe incluir las
            columnas "x_tipo_cobranza", "x_grupo_cobranza" y
            "x_analista_cobranza".

    Returns:
        El mismo DataFrame con tres nuevas columnas normalizadas:
        "COBRANZA_DB", "GRUPO_DB" y "ANALISTA_DB".
    """
    df_odoo_raw["COBRANZA_DB"] = df_odoo_raw["x_tipo_cobranza"].apply(_normalizar_texto)
    df_odoo_raw["GRUPO_DB"] = df_odoo_raw["x_grupo_cobranza"].apply(_normalizar_texto)
    df_odoo_raw["ANALISTA_DB"] = df_odoo_raw["x_analista_cobranza"].apply(_normalizar_texto)
    return df_odoo_raw


def construir_reporte_creccu(
    df_origen: pd.DataFrame,
    df_odoo: pd.DataFrame,
    cols_detectadas: dict,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Cruza el Excel CRECCU con Odoo y clasifica los registros.

    Realiza un merge tipo "left" entre el archivo de origen y los datos
    de Odoo, y clasifica los registros en tres grupos:
        1. Actualizar_CRECCU: registros que existen en Odoo pero donde al
           menos uno de los tres campos (Cobranza, Grupo o Analista)
           difiere respecto al archivo de origen.
        2. Sin_Import: registros del archivo de origen no encontrados en
           Odoo.
        3. Sin_Cambios: registros donde los tres campos ya coinciden.

    El reporte de actualización incluye una columna `campos_a_actualizar`
    que indica cuáles de los tres parámetros están desalineados, para
    que el equipo CRECCU pueda revisar el detalle antes de importar.

    Args:
        df_origen: DataFrame de origen ya normalizado (ver
            `cargar_y_preparar_excel_creccu`).
        df_odoo: DataFrame extraído de Odoo, ya enriquecido (ver
            `enriquecer_datos_odoo_creccu`).
        cols_detectadas: Diccionario de nombres originales de columnas
            devuelto por `cargar_y_preparar_excel_creccu`.

    Returns:
        Una tupla con tres DataFrames:
            - df_actualizar: registros a actualizar, con columnas
              ordenadas ["external_id", "cobranza", "grupo", "analista", ...]
              listas para la importación masiva en Odoo.
            - df_sin_import: registros del Excel no encontrados en Odoo.
            - df_sin_changes: registros sin diferencias.
    """
    col_rut = cols_detectadas["rut"]
    col_cobranza = cols_detectadas["cobranza"]
    col_grupo = cols_detectadas["grupo"]
    col_analista = cols_detectadas["analista"]

    df_consolidado = pd.merge(
        df_origen,
        df_odoo,
        left_on="RUT_CLEAN",
        right_on="x_rut",
        how="left",
    )

    # Registros del Excel que no existen en Odoo
    df_sin_import = df_consolidado[df_consolidado["x_rut"].isna()][
        [col_rut, col_cobranza, col_grupo, col_analista]
    ].copy()

    # Registros que sí existen en Odoo
    df_existentes = df_consolidado[df_consolidado["x_rut"].notna()].copy()

    # Comparación campo a campo sobre texto normalizado
    difiere_cobranza = df_existentes["COBRANZA_ORIGEN"] != df_existentes["COBRANZA_DB"]
    difiere_grupo = df_existentes["GRUPO_ORIGEN"] != df_existentes["GRUPO_DB"]
    difiere_analista = df_existentes["ANALISTA_ORIGEN"] != df_existentes["ANALISTA_DB"]

    mask_actualizar = difiere_cobranza | difiere_grupo | difiere_analista

    df_actualizar_raw = df_existentes[mask_actualizar].copy()

    # Detalle de qué campos están desalineados en cada registro
    if not df_actualizar_raw.empty:
        detalle = []
        for _, fila in df_actualizar_raw.iterrows():
            campos = []
            if fila["COBRANZA_ORIGEN"] != fila["COBRANZA_DB"]:
                campos.append("Cobranza")
            if fila["GRUPO_ORIGEN"] != fila["GRUPO_DB"]:
                campos.append("Grupo")
            if fila["ANALISTA_ORIGEN"] != fila["ANALISTA_DB"]:
                campos.append("Analista")
            detalle.append(" + ".join(campos))
        df_actualizar_raw["campos_a_actualizar"] = detalle
    else:
        df_actualizar_raw["campos_a_actualizar"] = pd.Series(dtype="object")

    # Renombrar las columnas de origen a los nombres de salida esperados
    df_actualizar_raw = df_actualizar_raw.rename(
        columns={
            col_cobranza: "cobranza",
            col_grupo: "grupo",
            col_analista: "analista",
        }
    )

    columnas_restantes = [
        col
        for col in df_actualizar_raw.columns
        if col not in ["external_id", "cobranza", "grupo", "analista"]
    ]
    orden_columnas = ["external_id", "cobranza", "grupo", "analista"] + columnas_restantes
    df_actualizar = df_actualizar_raw[orden_columnas].copy()

    # Sin diferencias en ninguno de los tres campos
    df_sin_changes = df_existentes[~mask_actualizar].copy()

    logger.info(
        "Clasificación completada:\n"
        "  - Actualizar_CRECCU : %d registros\n"
        "  - Sin_Import        : %d registros\n"
        "  - Sin_Cambios       : %d registros",
        len(df_actualizar), len(df_sin_import), len(df_sin_changes),
    )

    return df_actualizar, df_sin_import, df_sin_changes


def exportar_reporte_excel_creccu(
    df_actualizar: pd.DataFrame,
    df_sin_import: pd.DataFrame,
    df_sin_changes: pd.DataFrame,
    carpeta_salida: str,
) -> str:
    """Genera el archivo Excel final de auditoría de Asignación CRECCU.

    Args:
        df_actualizar: Registros con diferencias en Cobranza, Grupo y/o
            Analista (pestaña 1).
        df_sin_import: Registros sin coincidencia en Odoo (pestaña 2).
        df_sin_changes: Registros sin cambios (pestaña 3).
        carpeta_salida: Ruta de la carpeta donde se guardará el archivo.
            El nombre se genera automáticamente con la fecha actual en
            formato "YYYY_MM_DD_auditoria_creccu_odoo.xlsx".

    Returns:
        Ruta completa del archivo Excel generado.
    """
    fecha_actual = datetime.now().strftime("%Y_%m_%d")
    nombre_archivo = f"{fecha_actual}_auditoria_creccu_odoo.xlsx"
    ruta_salida = f"{carpeta_salida.rstrip('/')}/{nombre_archivo}"

    logger.info("Generando archivo Excel en: %s", ruta_salida)

    with pd.ExcelWriter(ruta_salida, engine="openpyxl") as writer:
        df_actualizar.to_excel(writer, sheet_name="Actualizar_CRECCU", index=False)
        df_sin_import.to_excel(writer, sheet_name="Sin_Import", index=False)
        df_sin_changes.to_excel(writer, sheet_name="Sin_Cambios", index=False)

    logger.info(
        "Reporte generado con éxito:\n"
        "  - Actualizar_CRECCU: %d registros\n"
        "  - Sin_Import       : %d registros\n"
        "  - Sin_Cambios      : %d registros",
        len(df_actualizar), len(df_sin_import), len(df_sin_changes),
    )

    return ruta_salida
