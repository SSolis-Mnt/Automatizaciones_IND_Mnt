"""
Módulo de proceso ETL — Auditoría de Ocasión de Consumo y Giro.

Análogo a `etl.py` (proceso de Relevancias), pero orientado a comparar
la **Ocasión de Consumo** y el **Giro** de cada cliente entre un archivo
Excel de referencia y los datos vigentes en Odoo.

Diferencias clave respecto al proceso de Relevancias:
    - El archivo de origen trae columnas con nombres explícitos (Rut,
      Giro, Ocasión de Consumo), pero estos nombres pueden variar
      levemente entre envíos (mayúsculas, tildes, espacios). Se usa
      `detectar_columna` para encontrarlas de forma robusta.
    - La comparación de valores (Giro y Ocasión de Consumo) es de texto,
      no numérica como en Relevancias. Se normaliza el texto (tildes,
      mayúsculas, espacios) antes de comparar para evitar falsos
      positivos por diferencias de formato.
"""

import logging
from datetime import datetime
from typing import Tuple

import pandas as pd

from src.deteccion_columnas import _normalizar_texto, detectar_columna
from src.transformaciones import sanitizar_rut

logger = logging.getLogger(__name__)


# Alias aceptados para cada columna del archivo de origen.
ALIAS_RUT = ["rut", "r u t", "rut cliente", "rut empresa"]
ALIAS_GIRO = ["giro", "giro empresa", "actividad", "actividad economica"]
ALIAS_OCASION_CONSUMO = [
    "ocasion de consumo",
    "ocasion consumo",
    "ocasion",
    "consumption occasion",
]


def cargar_y_preparar_excel_ocasion_giro(path_excel: str) -> Tuple[pd.DataFrame, tuple]:
    """Carga el Excel de origen de Ocasión de Consumo / Giro y normaliza columnas.

    A diferencia del proceso de Relevancias, las columnas se identifican
    por nombre (con tolerancia a variaciones), no por longitud de
    contenido.

    Args:
        path_excel: Ruta al archivo Excel de origen. Debe contener
            columnas equivalentes a "Rut", "Giro" y "Ocasión de Consumo"
            (los nombres exactos pueden variar levemente).

    Returns:
        Una tupla con:
            - df_origen: DataFrame con las columnas originales más
              "RUT_CLEAN", "GIRO_ORIGEN" y "OCASION_CONSUMO_ORIGEN"
              (estas dos últimas como texto normalizado para comparación).
            - ruts_auditoria: Tupla de RUTs únicos normalizados, lista
              para usar en el filtro `IN` de la consulta SQL.

    Raises:
        ValueError: Si no se logra identificar alguna de las columnas
            requeridas (Rut, Giro, Ocasión de Consumo).
    """
    logger.info("Leyendo archivo Excel desde: %s", path_excel)
    df_excel_raw = pd.read_excel(path_excel)

    col_rut = detectar_columna(df_excel_raw, ALIAS_RUT, "Rut")
    col_giro = detectar_columna(df_excel_raw, ALIAS_GIRO, "Giro")
    col_ocasion = detectar_columna(df_excel_raw, ALIAS_OCASION_CONSUMO, "Ocasión de Consumo")

    logger.info(
        "Columnas detectadas -> RUT: '%s' | Giro: '%s' | Ocasión de Consumo: '%s'",
        col_rut, col_giro, col_ocasion,
    )

    df_origen = (
        df_excel_raw[[col_rut, col_giro, col_ocasion]]
        .dropna(subset=[col_rut])
        .copy()
    )

    df_origen["RUT_CLEAN"] = df_origen[col_rut].apply(sanitizar_rut)
    df_origen["GIRO_ORIGEN"] = df_origen[col_giro].apply(_normalizar_texto)
    df_origen["OCASION_CONSUMO_ORIGEN"] = df_origen[col_ocasion].apply(_normalizar_texto)

    ruts_auditoria = tuple(df_origen["RUT_CLEAN"].unique())

    logger.info(
        "Datos preparados. Registros a auditar: %d | RUTs únicos: %d",
        len(df_origen), len(ruts_auditoria),
    )

    return df_origen, ruts_auditoria, col_rut, col_giro, col_ocasion


def enriquecer_datos_odoo_ocasion_giro(df_ventas_raw: pd.DataFrame) -> pd.DataFrame:
    """Agrega columnas de texto normalizado para Giro y Ocasión de Consumo desde Odoo.

    Args:
        df_ventas_raw: DataFrame extraído desde Odoo, debe incluir las
            columnas "x_giro" y "x_ocasion_consumo_name".

    Returns:
        El mismo DataFrame con dos nuevas columnas:
            - "GIRO_DB": texto normalizado de "x_giro".
            - "OCASION_CONSUMO_DB": texto normalizado de
              "x_ocasion_consumo_name".
    """
    df_ventas_raw["GIRO_DB"] = df_ventas_raw["x_giro"].apply(_normalizar_texto)
    df_ventas_raw["OCASION_CONSUMO_DB"] = df_ventas_raw["x_ocasion_consumo_name"].apply(
        _normalizar_texto
    )
    return df_ventas_raw


def construir_reporte_ocasion_giro(
    df_origen: pd.DataFrame,
    df_ventas_raw: pd.DataFrame,
    col_rut: str,
    col_giro: str,
    col_ocasion: str,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Cruza el Excel de origen con Odoo y clasifica diferencias de Giro/Ocasión.

    Realiza un merge tipo "left" entre el archivo de origen y los datos
    de Odoo, y clasifica los registros en tres grupos:
        1. Actualizar_OcasionGiro: registros que existen en Odoo pero cuyo
           Giro y/o Ocasión de Consumo difieren respecto al archivo de
           origen.
        2. Sin_Import: registros del archivo de origen que no se
           encontraron en Odoo.
        3. Sin_Cambios: registros que existen en Odoo y cuyo Giro y
           Ocasión de Consumo ya coinciden con el archivo de origen.

    La comparación se realiza sobre texto normalizado (sin tildes, en
    minúsculas, sin espacios extra) para evitar falsos positivos por
    diferencias de formato entre el Excel y Odoo.

    Args:
        df_origen: DataFrame de origen ya normalizado (ver
            `cargar_y_preparar_excel_ocasion_giro`).
        df_ventas_raw: DataFrame extraído de Odoo, ya enriquecido (ver
            `enriquecer_datos_odoo_ocasion_giro`).
        col_rut: Nombre original de la columna de RUT en `df_origen`.
        col_giro: Nombre original de la columna de Giro en `df_origen`.
        col_ocasion: Nombre original de la columna de Ocasión de Consumo
            en `df_origen`.

    Returns:
        Una tupla con tres DataFrames:
            - df_actualizar: registros con diferencias en Giro y/o
              Ocasión de Consumo, con columnas ordenadas
              ("external_id", "giro", "ocasion_consumo", ...).
            - df_sin_import: registros del Excel no encontrados en Odoo.
            - df_sin_changes: registros sin diferencias.
    """
    df_consolidado = pd.merge(
        df_origen,
        df_ventas_raw,
        left_on="RUT_CLEAN",
        right_on="x_rut",
        how="left",
    )

    # Registros del Excel que no existen en Odoo
    df_sin_import = df_consolidado[df_consolidado["x_rut"].isna()][
        [col_rut, col_giro, col_ocasion]
    ].copy()

    # Registros que sí existen en Odoo
    df_existentes = df_consolidado[df_consolidado["x_rut"].notna()].copy()

    # Diferencia en Giro y/o en Ocasión de Consumo -> a actualizar
    difiere_giro = df_existentes["GIRO_ORIGEN"] != df_existentes["GIRO_DB"]
    difiere_ocasion = (
        df_existentes["OCASION_CONSUMO_ORIGEN"] != df_existentes["OCASION_CONSUMO_DB"]
    )
    mask_actualizar = difiere_giro | difiere_ocasion

    df_actualizar_raw = df_existentes[mask_actualizar].copy()

    # Renombrar las columnas de origen a los nombres esperados de salida
    df_actualizar_raw = df_actualizar_raw.rename(
        columns={col_giro: "giro", col_ocasion: "ocasion_consumo"}
    )

    columnas_restantes = [
        col
        for col in df_actualizar_raw.columns
        if col not in ["external_id", "giro", "ocasion_consumo"]
    ]
    orden_columnas_actualizar = ["external_id", "giro", "ocasion_consumo"] + columnas_restantes
    df_actualizar = df_actualizar_raw[orden_columnas_actualizar].copy()

    # Sin diferencias
    df_sin_changes = df_existentes[~mask_actualizar].copy()

    return df_actualizar, df_sin_import, df_sin_changes


def exportar_reporte_excel_ocasion_giro(
    df_actualizar: pd.DataFrame,
    df_sin_import: pd.DataFrame,
    df_sin_changes: pd.DataFrame,
    carpeta_salida: str,
) -> str:
    """Genera el archivo Excel final de auditoría de Ocasión de Consumo y Giro.

    Args:
        df_actualizar: Registros con diferencias en Giro y/o Ocasión de
            Consumo (pestaña 1).
        df_sin_import: Registros sin coincidencia en Odoo (pestaña 2).
        df_sin_changes: Registros sin cambios (pestaña 3).
        carpeta_salida: Ruta de la carpeta donde se guardará el archivo.
            El nombre del archivo se genera automáticamente con la fecha
            actual en formato
            "YYYY_MM_DD_auditoria_ocasion_consumo_giro_odoo.xlsx".

    Returns:
        Ruta completa del archivo Excel generado.
    """
    fecha_actual = datetime.now().strftime("%Y_%m_%d")
    nombre_archivo = f"{fecha_actual}_auditoria_ocasion_consumo_giro_odoo.xlsx"
    ruta_salida = f"{carpeta_salida.rstrip('/')}/{nombre_archivo}"

    logger.info("Generando archivo Excel en: %s", ruta_salida)

    with pd.ExcelWriter(ruta_salida, engine="openpyxl") as writer:
        df_actualizar.to_excel(writer, sheet_name="Actualizar_OcasionGiro", index=False)
        df_sin_import.to_excel(writer, sheet_name="Sin_Import", index=False)
        df_sin_changes.to_excel(writer, sheet_name="Sin_Cambios", index=False)

    logger.info(
        "Reporte generado con éxito:\n"
        "  - Actualizar_OcasionGiro: %d registros\n"
        "  - Sin_Import: %d registros\n"
        "  - Sin_Cambios: %d registros",
        len(df_actualizar), len(df_sin_import), len(df_sin_changes),
    )

    return ruta_salida
