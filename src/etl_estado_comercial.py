"""
Módulo de proceso ETL — Auditoría de Estado Comercial (RS / Facturación / Despacho).

A diferencia de los procesos anteriores (Relevancias, Ocasión de Consumo,
Ejecutivos), este proceso no compara dos fuentes campo a campo: el input
es simplemente una lista de RUTs de Razón Social a los que se desea aplicar
un cambio de Estado Comercial (ej. RETIRO). A partir de cada RS se traen
en cascada todos sus niveles de Facturación y Despacho.

La lógica de clasificación compara el estado actual en Odoo contra el
estado objetivo definido en el notebook, separando:
    - Registros cuyo estado actual ya coincide con el objetivo (Sin_Cambios).
    - Registros que sí requieren actualización (Actualizar_Estado).
    - RUTs del input no encontrados en ningún nivel (Sin_Import).

Jerarquía de res_partner según DRF sección 4.2:
    RS  (Razón Social) : parent_id IS NULL, type = 'contact'
    F   (Facturación)  : parent_id → RS,   type = 'invoice'
    D   (Despacho)     : parent_id → F,    type = 'delivery'
"""

import logging
from datetime import datetime
from typing import Tuple

import pandas as pd

from src.deteccion_columnas import _normalizar_texto, detectar_columna
from src.transformaciones import sanitizar_rut

logger = logging.getLogger(__name__)

# Alias aceptados para la columna de RUT en el archivo de origen.
ALIAS_RUT = ["rut", "r u t", "rut cliente", "rut empresa", "vat"]

# Orden de visualización de tipo_registro en el reporte de salida.
ORDEN_TIPO = {"rs": 0, "f": 1, "d": 2}


def cargar_y_preparar_excel_estado(path_excel: str) -> Tuple[pd.DataFrame, tuple, str]:
    """Carga el archivo Excel de RUTs objetivo y normaliza la columna de RUT.

    El archivo de origen contiene únicamente RUTs de Razón Social. La
    columna se detecta de forma flexible (tolerando variaciones de nombre)
    igual que en los demás procesos del proyecto.

    Args:
        path_excel: Ruta al archivo Excel de origen. Debe contener al
            menos una columna equivalente a "Rut".

    Returns:
        Una tupla con:
            - df_origen: DataFrame con la columna original más "RUT_CLEAN"
              (normalizado).
            - ruts_auditoria: Tupla de RUTs únicos normalizados, lista
              para el filtro `IN` de la consulta SQL.
            - col_rut: Nombre original de la columna de RUT detectada.

    Raises:
        ValueError: Si no se logra identificar la columna de RUT.
    """
    logger.info("Leyendo archivo Excel desde: %s", path_excel)
    df_excel_raw = pd.read_excel(path_excel)

    col_rut = detectar_columna(df_excel_raw, ALIAS_RUT, "Rut")
    logger.info("Columna de RUT detectada: '%s'", col_rut)

    df_origen = df_excel_raw[[col_rut]].dropna(subset=[col_rut]).copy()
    df_origen["RUT_CLEAN"] = df_origen[col_rut].apply(sanitizar_rut)
    df_origen = df_origen[df_origen["RUT_CLEAN"] != ""].copy()

    ruts_auditoria = tuple(df_origen["RUT_CLEAN"].unique())

    logger.info(
        "Datos preparados. RUTs únicos a procesar: %d", len(ruts_auditoria)
    )

    return df_origen, ruts_auditoria, col_rut


def enriquecer_datos_odoo_estado(df_odoo_raw: pd.DataFrame) -> pd.DataFrame:
    """Normaliza el estado comercial extraído de Odoo para comparación.

    Args:
        df_odoo_raw: DataFrame extraído desde Odoo con la query de estado
            comercial. Debe incluir la columna "estado_comercial_actual".

    Returns:
        El mismo DataFrame con la columna "ESTADO_COMERCIAL_NORM" con el
        texto normalizado (sin tildes, minúsculas) de "estado_comercial_actual".
    """
    df_odoo_raw["ESTADO_COMERCIAL_NORM"] = df_odoo_raw["estado_comercial_actual"].apply(
        _normalizar_texto
    )
    return df_odoo_raw


def construir_reporte_estado(
    df_origen: pd.DataFrame,
    df_odoo: pd.DataFrame,
    col_rut: str,
    estado_objetivo: str,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Clasifica los registros según si requieren o no cambio de estado comercial.

    Cruza los RUTs del input contra los registros de Odoo (que incluyen
    los 3 niveles RS/F/D expandidos en cascada) y los separa en:
        1. Actualizar_Estado: registros cuyo estado actual ≠ estado objetivo.
        2. Sin_Import: RUTs del Excel de origen no encontrados en Odoo
           (ni siquiera a nivel de RS).
        3. Sin_Cambios: registros donde el estado actual ya es el objetivo.

    La columna "estado_comercial" del reporte de actualización contiene el
    estado objetivo a subir (listo para importación masiva en Odoo).

    Args:
        df_origen: DataFrame con los RUTs del input, columna "RUT_CLEAN".
        df_odoo: DataFrame extraído de Odoo ya enriquecido (ver
            `enriquecer_datos_odoo_estado`). Contiene columnas:
            external_id, id_registro, vat, vat_rs, tipo_registro, nombre,
            estado_comercial_actual, ESTADO_COMERCIAL_NORM.
        col_rut: Nombre original de la columna de RUT en `df_origen`.
        estado_objetivo: Estado comercial a aplicar (ej: "RETIRO").
            La comparación se hace sobre texto normalizado.

    Returns:
        Una tupla con tres DataFrames:
            - df_actualizar: registros a actualizar, columnas ordenadas:
              ["external_id", "id_registro", "vat_rs", "vat", "tipo_registro",
               "nombre", "estado_comercial_actual", "estado_comercial"].
              La columna "estado_comercial" contiene el valor objetivo a subir.
            - df_sin_import: RUTs del Excel no encontrados en Odoo.
            - df_sin_changes: registros cuyo estado ya es el objetivo.
    """
    estado_objetivo_norm = _normalizar_texto(estado_objetivo)

    # RUTs del input que sí encontramos en Odoo (a nivel RS como vat_rs)
    ruts_encontrados_en_odoo = set(df_odoo["vat_rs"].unique())
    ruts_input = set(df_origen["RUT_CLEAN"].unique())

    # Sin Import: RUTs del Excel que no tienen ningún registro en Odoo
    ruts_sin_import = ruts_input - ruts_encontrados_en_odoo
    df_sin_import = df_origen[df_origen["RUT_CLEAN"].isin(ruts_sin_import)][
        [col_rut, "RUT_CLEAN"]
    ].copy()

    # Filtrar solo registros de RUTs que sí existen
    df_existentes = df_odoo[df_odoo["vat_rs"].isin(ruts_input)].copy()

    # Comparar estado actual vs objetivo (normalizado)
    mask_actualizar = df_existentes["ESTADO_COMERCIAL_NORM"] != estado_objetivo_norm

    # Registros a actualizar
    df_actualizar = df_existentes[mask_actualizar].copy()
    df_actualizar["estado_comercial"] = estado_objetivo  # valor a subir

    columnas_salida = [
        "external_id", "id_registro", "vat_rs", "vat",
        "tipo_registro", "nombre", "estado_comercial_actual", "estado_comercial",
    ]
    df_actualizar = (
        df_actualizar[columnas_salida]
        .assign(_orden=df_actualizar["tipo_registro"].map(ORDEN_TIPO))
        .sort_values(["vat_rs", "_orden"])
        .drop(columns="_orden")
        .reset_index(drop=True)
    )

    # Sin cambios: estado ya coincide con el objetivo
    df_sin_changes = df_existentes[~mask_actualizar][columnas_salida[:-1]].copy()
    df_sin_changes = (
        df_sin_changes
        .assign(_orden=df_sin_changes["tipo_registro"].map(ORDEN_TIPO))
        .sort_values(["vat_rs", "_orden"])
        .drop(columns="_orden")
        .reset_index(drop=True)
    )

    logger.info(
        "Clasificación completada:\n"
        "  - Actualizar_Estado : %d registros\n"
        "  - Sin_Import        : %d RUTs\n"
        "  - Sin_Cambios       : %d registros",
        len(df_actualizar), len(df_sin_import), len(df_sin_changes),
    )

    return df_actualizar, df_sin_import, df_sin_changes


def exportar_reporte_excel_estado(
    df_actualizar: pd.DataFrame,
    df_sin_import: pd.DataFrame,
    df_sin_changes: pd.DataFrame,
    estado_objetivo: str,
    carpeta_salida: str,
) -> str:
    """Genera el archivo Excel final de auditoría de Estado Comercial.

    El nombre del archivo incluye la fecha y el estado objetivo aplicado,
    para facilitar su trazabilidad cuando se ejecutan cambios a distintos
    estados en el mismo mes.

    Args:
        df_actualizar: Registros con cambio requerido (pestaña 1).
        df_sin_import: RUTs no encontrados en Odoo (pestaña 2).
        df_sin_changes: Registros sin cambios necesarios (pestaña 3).
        estado_objetivo: Estado comercial objetivo (ej: "RETIRO"), incluido
            en el nombre del archivo de salida.
        carpeta_salida: Ruta de la carpeta donde se guardará el archivo.

    Returns:
        Ruta completa del archivo Excel generado.
    """
    fecha_actual = datetime.now().strftime("%Y_%m_%d")
    estado_slug = estado_objetivo.lower().replace(" ", "_")
    nombre_archivo = f"{fecha_actual}_auditoria_estado_{estado_slug}_odoo.xlsx"
    ruta_salida = f"{carpeta_salida.rstrip('/')}/{nombre_archivo}"

    logger.info("Generando archivo Excel en: %s", ruta_salida)

    with pd.ExcelWriter(ruta_salida, engine="openpyxl") as writer:
        df_actualizar.to_excel(writer, sheet_name="Actualizar_Estado", index=False)
        df_sin_import.to_excel(writer, sheet_name="Sin_Import", index=False)
        df_sin_changes.to_excel(writer, sheet_name="Sin_Cambios", index=False)

    logger.info(
        "Reporte generado con éxito:\n"
        "  - Actualizar_Estado: %d registros\n"
        "  - Sin_Import       : %d registros\n"
        "  - Sin_Cambios      : %d registros",
        len(df_actualizar), len(df_sin_import), len(df_sin_changes),
    )

    return ruta_salida
