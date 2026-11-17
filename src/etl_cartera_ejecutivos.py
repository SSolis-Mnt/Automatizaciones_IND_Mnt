"""
Módulo de proceso ETL — Auditoría de Cartera de Asignación de Ejecutivos.

Análogo a `etl.py` y `etl_ocasion_giro.py`, pero orientado a comparar el
**Ejecutivo Comercial** asignado a cada cliente entre un archivo Excel de
referencia ("Cartera de Asignación") y los datos vigentes en Odoo.

Diferencias clave respecto a los otros procesos:
    - El archivo de origen trae una columna de "Ejecutivos" cuyos valores
      deben validarse como nombres de persona completos (al menos nombre
      y apellido, es decir 2+ palabras). Registros que no cumplan esta
      regla se reportan aparte como inválidos en lugar de auditarse.
    - Los nombres pueden venir con saltos de línea, espacios extra o
      variaciones de mayúsculas/minúsculas entre el Excel y Odoo; se
      normalizan (limpieza de espacios + minúsculas) antes de comparar.
"""

import logging
from datetime import datetime
from typing import Tuple
from pathlib import Path
import pandas as pd

from src.deteccion_columnas import (
    _normalizar_texto,
    detectar_columna,
    es_nombre_completo_valido,
    limpiar_nombre_ejecutivo,
)
from src.transformaciones import sanitizar_rut

logger = logging.getLogger(__name__)


# Alias aceptados para cada columna del archivo de origen.
ALIAS_RUT = ["rut", "r u t", "rut cliente", "rut empresa"]
ALIAS_EJECUTIVO = [
    "ejecutivos",
    "ejecutivo",
    "ejecutivo comercial",
    "ejecutivo asignado",
    "executive",
]


def cargar_y_preparar_excel_cartera(path_excel: str) -> Tuple[pd.DataFrame, pd.DataFrame, tuple, str, str]:
    """Carga el Excel de Cartera de Asignación de Ejecutivos y normaliza columnas.

    Las columnas se identifican por nombre (con tolerancia a variaciones),
    igual que en el proceso de Ocasión de Consumo / Giro. Además, valida
    que cada valor de la columna de Ejecutivo corresponda a un nombre
    completo (al menos 2 palabras); los registros que no cumplan esta
    regla se separan en un DataFrame distinto para revisión manual y no
    entran al cruce contra Odoo.

    Args:
        path_excel: Ruta al archivo Excel de origen. Debe contener
            columnas equivalentes a "Rut" y "Ejecutivos" (los nombres
            exactos pueden variar levemente). Puede incluir columnas
            adicionales (ej. "Zona"), las cuales se preservan en el
            DataFrame de salida pero no participan en la comparación.

    Returns:
        Una tupla con:
            - df_origen: DataFrame con los registros válidos (Ejecutivo
              con nombre y apellido), incluyendo las columnas
              "RUT_CLEAN" y "EJECUTIVO_ORIGEN" (texto normalizado).
            - df_ejecutivo_invalido: DataFrame con los registros cuyo
              valor de Ejecutivo no es un nombre completo válido.
            - ruts_auditoria: Tupla de RUTs únicos normalizados (solo de
              los registros válidos), lista para el filtro `IN` SQL.
            - col_rut: Nombre original de la columna de RUT detectada.
            - col_ejecutivo: Nombre original de la columna de Ejecutivo
              detectada.

    Raises:
        ValueError: Si no se logra identificar la columna de RUT o de
            Ejecutivo.
    """
    logger.info("Leyendo archivo Excel desde: %s", path_excel)
    df_excel_raw = pd.read_excel(path_excel)

    col_rut = detectar_columna(df_excel_raw, ALIAS_RUT, "Rut")
    col_ejecutivo = detectar_columna(df_excel_raw, ALIAS_EJECUTIVO, "Ejecutivo")

    logger.info(
        "Columnas detectadas -> RUT: '%s' | Ejecutivo: '%s'", col_rut, col_ejecutivo
    )

    df_excel = df_excel_raw.dropna(subset=[col_rut]).copy()

    # Validación: el valor de Ejecutivo debe ser un nombre completo
    # (al menos nombre y apellido). Los inválidos se separan aparte.
    mask_valido = df_excel[col_ejecutivo].apply(es_nombre_completo_valido)

    df_ejecutivo_invalido = df_excel[~mask_valido].copy()
    df_origen = df_excel[mask_valido].copy()

    if not df_ejecutivo_invalido.empty:
        logger.warning(
            "Se encontraron %d registros con un valor de Ejecutivo inválido "
            "(se requiere al menos nombre y apellido). Se excluyen de la "
            "auditoría y se reportan por separado.",
            len(df_ejecutivo_invalido),
        )

    df_origen["RUT_CLEAN"] = df_origen[col_rut].apply(sanitizar_rut)
    df_origen["EJECUTIVO_ORIGEN"] = (
        df_origen[col_ejecutivo].apply(limpiar_nombre_ejecutivo).apply(_normalizar_texto)
    )

    ruts_auditoria = tuple(df_origen["RUT_CLEAN"].unique())

    logger.info(
        "Datos preparados. Registros válidos a auditar: %d | RUTs únicos: %d | "
        "Registros con Ejecutivo inválido: %d",
        len(df_origen), len(ruts_auditoria), len(df_ejecutivo_invalido),
    )

    return df_origen, df_ejecutivo_invalido, ruts_auditoria, col_rut, col_ejecutivo


def enriquecer_datos_odoo_cartera(df_ventas_raw: pd.DataFrame) -> pd.DataFrame:
    """Agrega la columna de texto normalizado para el Ejecutivo Comercial desde Odoo.

    Args:
        df_ventas_raw: DataFrame extraído desde Odoo, debe incluir la
            columna "x_ejecutivo_comercial".

    Returns:
        El mismo DataFrame con una nueva columna "EJECUTIVO_DB" con el
        texto normalizado de "x_ejecutivo_comercial".
    """
    df_ventas_raw["EJECUTIVO_DB"] = (
        df_ventas_raw["x_ejecutivo_comercial"].apply(limpiar_nombre_ejecutivo).apply(_normalizar_texto)
    )
    return df_ventas_raw


def construir_reporte_cartera(
    df_origen: pd.DataFrame,
    df_ventas_raw: pd.DataFrame,
    col_rut: str,
    col_ejecutivo: str,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Cruza el Excel de Cartera con Odoo y clasifica diferencias de Ejecutivo.

    Realiza un merge tipo "left" entre el archivo de origen (ya validado,
    sin los registros de Ejecutivo inválido) y los datos de Odoo, y
    clasifica los registros en tres grupos:
        1. Actualizar_Ejecutivo: registros que existen en Odoo pero cuyo
           Ejecutivo Comercial difiere del archivo de origen.
        2. Sin_Import: registros del archivo de origen que no se
           encontraron en Odoo.
        3. Sin_Cambios: registros cuyo Ejecutivo ya coincide con el
           archivo de origen.

    La comparación se realiza sobre texto normalizado (limpieza de
    espacios/saltos de línea + minúsculas sin tildes) para evitar falsos
    positivos por diferencias de formato entre el Excel y Odoo.

    Args:
        df_origen: DataFrame de origen ya validado y normalizado (ver
            `cargar_y_preparar_excel_cartera`).
        df_ventas_raw: DataFrame extraído de Odoo, ya enriquecido (ver
            `enriquecer_datos_odoo_cartera`).
        col_rut: Nombre original de la columna de RUT en `df_origen`.
        col_ejecutivo: Nombre original de la columna de Ejecutivo en
            `df_origen`.

    Returns:
        Una tupla con tres DataFrames:
            - df_actualizar: registros con diferencia de Ejecutivo, con
              columnas ordenadas ("external_id", "ejecutivo_comercial", ...).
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
        [col_rut, col_ejecutivo]
    ].copy()

    # Registros que sí existen en Odoo
    df_existentes = df_consolidado[df_consolidado["x_rut"].notna()].copy()

    # Diferencia de Ejecutivo Comercial -> a actualizar
    mask_actualizar = df_existentes["EJECUTIVO_ORIGEN"] != df_existentes["EJECUTIVO_DB"]

    df_actualizar_raw = df_existentes[mask_actualizar].copy()
    df_actualizar_raw = df_actualizar_raw.rename(
        columns={col_ejecutivo: "ejecutivo_comercial"}
    )

    columnas_restantes = [
        col
        for col in df_actualizar_raw.columns
        if col not in ["external_id", "ejecutivo_comercial"]
    ]
    orden_columnas_actualizar = ["external_id", "ejecutivo_comercial"] + columnas_restantes
    df_actualizar = df_actualizar_raw[orden_columnas_actualizar].copy()

    # Sin diferencias
    df_sin_changes = df_existentes[~mask_actualizar].copy()

    return df_actualizar, df_sin_import, df_sin_changes


def exportar_reporte_excel_cartera(
    df_actualizar: pd.DataFrame,
    df_sin_import: pd.DataFrame,
    df_sin_changes: pd.DataFrame,
    df_ejecutivo_invalido: pd.DataFrame,
    carpeta_salida: str,
) -> str:
    """Genera el archivo Excel final de auditoría de Cartera de Ejecutivos.

    Args:
        df_actualizar: Registros con diferencia de Ejecutivo (pestaña 1).
        df_sin_import: Registros sin coincidencia en Odoo (pestaña 2).
        df_sin_changes: Registros sin cambios (pestaña 3).
        df_ejecutivo_invalido: Registros excluidos por tener un valor de
            Ejecutivo no válido, es decir que no contiene al menos
            nombre y apellido (pestaña 4).
        carpeta_salida: Ruta de la carpeta donde se guardará el archivo.
            El nombre del archivo se genera automáticamente con la fecha
            actual en formato
            "YYYY_MM_DD_auditoria_cartera_ejecutivos_odoo.xlsx".

    Returns:
        Ruta completa del archivo Excel generado.
    """
    fecha_actual = datetime.now().strftime("%Y_%m_%d")
    nombre_archivo = f"{fecha_actual}_auditoria_cartera_ejecutivos_odoo.xlsx"
    carpeta = Path(carpeta_salida)
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta_salida = carpeta / nombre_archivo

    logger.info("Generando archivo Excel en: %s", ruta_salida)

    with pd.ExcelWriter(ruta_salida, engine="openpyxl") as writer:
        df_actualizar.to_excel(writer, sheet_name="Actualizar_Ejecutivo", index=False)
        df_sin_import.to_excel(writer, sheet_name="Sin_Import", index=False)
        df_sin_changes.to_excel(writer, sheet_name="Sin_Cambios", index=False)
        df_ejecutivo_invalido.to_excel(writer, sheet_name="Ejecutivo_Invalido", index=False)

    logger.info(
        "Reporte generado con éxito:\n"
        "  - Actualizar_Ejecutivo: %d registros\n"
        "  - Sin_Import: %d registros\n"
        "  - Sin_Cambios: %d registros\n"
        "  - Ejecutivo_Invalido: %d registros",
        len(df_actualizar), len(df_sin_import), len(df_sin_changes), len(df_ejecutivo_invalido),
    )

    return ruta_salida
