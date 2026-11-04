"""
Módulo de proceso ETL.

Contiene las funciones de alto nivel que orquestan la extracción del
archivo Excel de origen, la extracción de datos desde Odoo, el cruce de
ambas fuentes y la generación del reporte final de auditoría de
relevancias.
"""

import logging
from datetime import datetime
from typing import Tuple

import pandas as pd

from src.transformaciones import extraer_numero_relevancia, sanitizar_rut

logger = logging.getLogger(__name__)


def cargar_y_preparar_excel(path_excel: str) -> Tuple[pd.DataFrame, tuple, str, str]:
    """Carga el archivo Excel de origen y detecta dinámicamente sus columnas.

    El archivo de origen no tiene un formato fijo de columnas, por lo que
    se identifican automáticamente cuál columna corresponde al RUT y
    cuál a la relevancia, basándose en la longitud promedio de los
    caracteres de cada una (el RUT, al ser un texto más largo y variado,
    suele tener mayor longitud promedio que el código de relevancia).

    Args:
        path_excel: Ruta absoluta o relativa al archivo Excel de origen.
            Debe contener al menos dos columnas: una con RUTs y otra con
            códigos de relevancia.

    Returns:
        Una tupla con:
            - df_origen: DataFrame con las columnas originales más
              "RUT_CLEAN" y "RELEVANCIA_ORIGEN" ya normalizadas.
            - ruts_auditoria: Tupla de RUTs únicos normalizados, lista
              para usar en el filtro `IN` de la consulta SQL.
            - col_rut_detectada: Nombre de la columna identificada como RUT.
            - col_relevancia_detectada: Nombre de la columna identificada
              como relevancia.

    Raises:
        ValueError: Si el archivo no contiene al menos dos columnas.
    """
    logger.info("Leyendo archivo Excel desde: %s", path_excel)
    df_excel_raw = pd.read_excel(path_excel)

    if len(df_excel_raw.columns) < 2:
        raise ValueError(
            "El archivo Excel debe contener al menos dos columnas "
            "para realizar la auditoría."
        )

    col_a = df_excel_raw.columns[0]
    col_b = df_excel_raw.columns[1]

    len_promedio_a = df_excel_raw[col_a].astype(str).str.strip().str.len().mean()
    len_promedio_b = df_excel_raw[col_b].astype(str).str.strip().str.len().mean()

    # Asignación dinámica: la columna con textos más largos en promedio
    # se asume como RUT (más caracteres que un código de relevancia).
    if len_promedio_a > len_promedio_b:
        col_rut_detectada = col_a
        col_relevancia_detectada = col_b
    else:
        col_rut_detectada = col_b
        col_relevancia_detectada = col_a

    logger.info(
        "Identificación posicional exitosa -> RUT: '%s' (long. prom: %.1f) | "
        "Relevancia: '%s' (long. prom: %.1f)",
        col_rut_detectada, len_promedio_a, col_relevancia_detectada, len_promedio_b,
    )

    df_origen = (
        df_excel_raw[[col_rut_detectada, col_relevancia_detectada]]
        .dropna(subset=[col_rut_detectada])
        .copy()
    )

    df_origen["RUT_CLEAN"] = df_origen[col_rut_detectada].apply(sanitizar_rut)
    df_origen["RELEVANCIA_ORIGEN"] = df_origen[col_relevancia_detectada].apply(
        extraer_numero_relevancia
    )

    ruts_auditoria = tuple(df_origen["RUT_CLEAN"].unique())

    logger.info(
        "Datos preparados. Registros a auditar: %d | RUTs únicos: %d",
        len(df_origen), len(ruts_auditoria),
    )

    return df_origen, ruts_auditoria, col_rut_detectada, col_relevancia_detectada


def enriquecer_datos_odoo(df_ventas_raw: pd.DataFrame) -> pd.DataFrame:
    """Agrega la columna de relevancia numérica normalizada desde Odoo.

    Args:
        df_ventas_raw: DataFrame con los datos extraídos desde Odoo,
            debe incluir la columna "x_relevancia".

    Returns:
        El mismo DataFrame con una nueva columna "RELEVANCIA_DB" que
        contiene el valor numérico extraído de "x_relevancia".
    """
    df_ventas_raw["RELEVANCIA_DB"] = df_ventas_raw["x_relevancia"].apply(
        extraer_numero_relevancia
    )
    return df_ventas_raw


def construir_reporte_consolidado(
    df_origen: pd.DataFrame,
    df_ventas_raw: pd.DataFrame,
    col_rut_detectada: str,
    col_relevancia_detectada: str,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Cruza el Excel de origen con los datos de Odoo y clasifica resultados.

    Realiza un merge tipo "left" entre el archivo de origen y los datos
    de Odoo, y clasifica los registros en tres grupos:
        1. Actualizar_Relevancias: registros que existen en Odoo pero cuya
           relevancia difiere de la del archivo de origen.
        2. Sin_Import: registros del archivo de origen que no se
           encontraron en Odoo.
        3. Sin_Cambios: registros que existen en Odoo y cuya relevancia
           ya coincide con la del archivo de origen.

    Args:
        df_origen: DataFrame de origen (Excel) ya normalizado, debe
            contener las columnas "RUT_CLEAN" y "RELEVANCIA_ORIGEN".
        df_ventas_raw: DataFrame extraído de Odoo, debe contener las
            columnas "x_rut" y "RELEVANCIA_DB".
        col_rut_detectada: Nombre de la columna original de RUT en
            `df_origen`.
        col_relevancia_detectada: Nombre de la columna original de
            relevancia en `df_origen`.

    Returns:
        Una tupla con tres DataFrames:
            - df_actualizar: registros a actualizar en Odoo, con columnas
              ordenadas ("external_id", "relevancia", ...).
            - df_sin_import: registros del Excel no encontrados en Odoo.
            - df_sin_changes: registros sin diferencias de relevancia.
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
        [col_rut_detectada, col_relevancia_detectada]
    ].copy()

    # Registros que sí existen en Odoo
    df_existentes = df_consolidado[df_consolidado["x_rut"].notna()].copy()

    # Registros con relevancia distinta entre origen y Odoo -> a actualizar
    df_actualizar_raw = df_existentes[
        df_existentes["RELEVANCIA_ORIGEN"] != df_existentes["RELEVANCIA_DB"]
    ].copy()
    df_actualizar_raw = df_actualizar_raw.rename(
        columns={"RELEVANCIA_ORIGEN": "relevancia"}
    )

    columnas_restantes = [
        col
        for col in df_actualizar_raw.columns
        if col not in ["external_id", "relevancia"]
    ]
    orden_columnas_actualizar = ["external_id", "relevancia"] + columnas_restantes
    df_actualizar = df_actualizar_raw[orden_columnas_actualizar].copy()

    # Registros sin diferencias de relevancia
    df_sin_changes = df_existentes[
        df_existentes["RELEVANCIA_ORIGEN"] == df_existentes["RELEVANCIA_DB"]
    ].copy()

    return df_actualizar, df_sin_import, df_sin_changes


def exportar_reporte_excel(
    df_actualizar: pd.DataFrame,
    df_sin_import: pd.DataFrame,
    df_sin_changes: pd.DataFrame,
    carpeta_salida: str,
) -> str:
    """Genera el archivo Excel final de auditoría con tres pestañas.

    Args:
        df_actualizar: Registros a actualizar en Odoo (pestaña 1).
        df_sin_import: Registros sin coincidencia en Odoo (pestaña 2).
        df_sin_changes: Registros sin cambios de relevancia (pestaña 3).
        carpeta_salida: Ruta de la carpeta donde se guardará el archivo.
            El nombre del archivo se genera automáticamente con la fecha
            actual en formato "YYYY_MM_DD_auditoria_relevancias_odoo.xlsx".

    Returns:
        Ruta completa del archivo Excel generado.
    """
    fecha_actual = datetime.now().strftime("%Y_%m_%d")
    nombre_archivo = f"{fecha_actual}_auditoria_relevancias_odoo.xlsx"
    ruta_salida = f"{carpeta_salida.rstrip('/')}/{nombre_archivo}"

    logger.info("Generando archivo Excel en: %s", ruta_salida)

    with pd.ExcelWriter(ruta_salida, engine="openpyxl") as writer:
        # El orden de escritura determina el orden de las pestañas.
        df_actualizar.to_excel(writer, sheet_name="Actualizar_Relevancias", index=False)
        df_sin_import.to_excel(writer, sheet_name="Sin_Import", index=False)
        df_sin_changes.to_excel(writer, sheet_name="Sin_Cambios", index=False)

    logger.info(
        "Reporte generado con éxito:\n"
        "  - Actualizar_Relevancias: %d registros\n"
        "  - Sin_Import: %d registros\n"
        "  - Sin_Cambios: %d registros",
        len(df_actualizar), len(df_sin_import), len(df_sin_changes),
    )

    return ruta_salida
