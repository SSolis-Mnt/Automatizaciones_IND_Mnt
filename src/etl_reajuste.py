import logging
from datetime import datetime
from typing import Tuple
import pandas as pd
from src.deteccion_columnas import _normalizar_texto, detectar_columna
from src.transformaciones import sanitizar_rut

logger = logging.getLogger(__name__)

# Alias para la detección flexible de columnas
ALIAS_RUT = ["rut", "r u t", "rut cliente", "vat"]
ALIAS_FECHA = ["fecha", "fecha reajuste", "proximo reajuste", "date_start"]
ALIAS_FRECUENCIA = ["frecuencia", "frecuencia reajuste", "readjustment_frequency", "meses"]

def limpiar_frecuencia(valor) -> str:
    """Extrae el número de la frecuencia (ej: '12 Meses' -> '12')."""
    if pd.isna(valor):
        return ""
    digitos = ''.join(filter(str.isdigit, str(valor)))
    return digitos

def formatear_fecha_odoo(valor) -> str:
    """Intenta parsear una fecha del Excel y la devuelve en formato YYYY-MM-DD."""
    if pd.isna(valor) or str(valor).strip() == "":
        return ""
    try:
        if isinstance(valor, (datetime, pd.Timestamp)):
            return valor.strftime("%Y-%m-%d")
        
        fecha_pd = pd.to_datetime(valor, errors='coerce')
        if pd.notna(fecha_pd):
            return fecha_pd.strftime("%Y-%m-%d")
        return str(valor).strip()
    except Exception:
        return str(valor).strip()

def cargar_y_preparar_excel_reajuste(path_excel: str) -> Tuple[pd.DataFrame, tuple, str, str, str]:
    """Carga el Excel y normaliza RUT, Fecha y Frecuencia."""
    logger.info("Leyendo archivo Excel desde: %s", path_excel)
    df_excel_raw = pd.read_excel(path_excel)
    
    col_rut = detectar_columna(df_excel_raw, ALIAS_RUT, "Rut")
    col_fecha = detectar_columna(df_excel_raw, ALIAS_FECHA, "Fecha Reajuste")
    col_frecuencia = detectar_columna(df_excel_raw, ALIAS_FRECUENCIA, "Frecuencia")
    
    logger.info("Columnas -> RUT: '%s' | Fecha: '%s' | Frecuencia: '%s'", col_rut, col_fecha, col_frecuencia)
    
    df_origen = df_excel_raw[[col_rut, col_fecha, col_frecuencia]].dropna(subset=[col_rut]).copy()
    
    df_origen["RUT_CLEAN"] = df_origen[col_rut].apply(sanitizar_rut)
    df_origen["FECHA_OBJETIVO"] = df_origen[col_fecha].apply(formatear_fecha_odoo)
    df_origen["FRECUENCIA_OBJETIVO"] = df_origen[col_frecuencia].apply(limpiar_frecuencia)
    
    df_origen = df_origen[df_origen["RUT_CLEAN"] != ""].copy()
    ruts_auditoria = tuple(df_origen["RUT_CLEAN"].unique())
    
    logger.info("Datos preparados. RUTs únicos a procesar: %d", len(ruts_auditoria))
    return df_origen, ruts_auditoria, col_rut, col_fecha, col_frecuencia

def construir_reporte_reajuste(
    df_origen: pd.DataFrame,
    df_odoo: pd.DataFrame,
    col_rut: str,
    col_fecha: str,
    col_frecuencia: str
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Compara las fechas y frecuencias de origen contra Odoo."""
    
    # Normalizar valores de Odoo para la comparación
    df_odoo["fecha_reajuste_actual_str"] = df_odoo["fecha_reajuste_actual"].apply(formatear_fecha_odoo)
    df_odoo["frecuencia_reajuste_actual_str"] = df_odoo["frecuencia_reajuste_actual"].apply(limpiar_frecuencia)

    df_consolidado = pd.merge(
        df_origen,
        df_odoo,
        left_on="RUT_CLEAN",
        right_on="vat",
        how="left"
    )

    # 1. Sin Import
    mask_sin_import = df_consolidado["vat"].isna()
    df_sin_import = df_consolidado[mask_sin_import][[col_rut, col_fecha, col_frecuencia]].copy()

    # 2. Existentes
    df_existentes = df_consolidado[~mask_sin_import].copy()

    # Renombrar columnas de origen a nombres de campo Odoo
    df_existentes = df_existentes.rename(columns={
        "FECHA_OBJETIVO": "date_start",
        "FRECUENCIA_OBJETIVO": "readjustment_frequency"
    })

    # Evaluar diferencias
    difiere_fecha = df_existentes["date_start"] != df_existentes["fecha_reajuste_actual_str"]
    difiere_frecuencia = (df_existentes["readjustment_frequency"] != "") & (
        df_existentes["readjustment_frequency"] != df_existentes["frecuencia_reajuste_actual_str"]
    )
    
    mask_actualizar = difiere_fecha | difiere_frecuencia

    # 3. Actualizar
    orden_cols_actualizar = [
        "external_id", "vat", "nombre", 
        "fecha_reajuste_actual", "date_start", 
        "frecuencia_reajuste_actual", "readjustment_frequency"
    ]
    df_actualizar = df_existentes[mask_actualizar][orden_cols_actualizar].reset_index(drop=True)

    # 4. Sin Cambios
    orden_cols_sin_cambios = [
        "external_id", "vat", "nombre", 
        "fecha_reajuste_actual", "frecuencia_reajuste_actual"
    ]
    df_sin_changes = df_existentes[~mask_actualizar][orden_cols_sin_cambios].reset_index(drop=True)

    return df_actualizar, df_sin_import, df_sin_changes

def exportar_reporte_excel_reajuste(
    df_actualizar: pd.DataFrame,
    df_sin_import: pd.DataFrame,
    df_sin_changes: pd.DataFrame,
    carpeta_salida: str
) -> str:
    """Guarda el archivo Excel con las tres pestañas."""
    fecha_actual = datetime.now().strftime("%Y_%m_%d")
    ruta_salida = f"{carpeta_salida.rstrip('/')}/{fecha_actual}_auditoria_reajuste_facturacion_odoo.xlsx"
    
    logger.info("Generando archivo en: %s", ruta_salida)
    with pd.ExcelWriter(ruta_salida, engine="openpyxl") as writer:
        df_actualizar.to_excel(writer, sheet_name="Actualizar_Reajuste", index=False)
        df_sin_import.to_excel(writer, sheet_name="Sin_Import", index=False)
        df_sin_changes.to_excel(writer, sheet_name="Sin_Cambios", index=False)
        
    logger.info(
        "Reporte generado: Actualizar (%d) | Sin Import (%d) | Sin Cambios (%d)",
        len(df_actualizar), len(df_sin_import), len(df_sin_changes)
    )
    return ruta_salida