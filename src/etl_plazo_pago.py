import logging
from datetime import datetime
from typing import Tuple
import pandas as pd
from src.deteccion_columnas import _normalizar_texto, detectar_columna
from src.transformaciones import sanitizar_rut

logger = logging.getLogger(__name__)

# Alias tolerantes para el archivo Excel de entrada
ALIAS_RUT = ["rut", "r u t", "rut cliente", "vat"]
ALIAS_PLAZO = [
    "plazo de pago de cliente",
    "plazos de pago de cliente",
    "plazo de pago",
    "plazos de pago",
    "plazo",
    "payment term",
    "condicion de pago"
]

def cargar_y_preparar_excel_plazo_pago(path_excel: str) -> Tuple[pd.DataFrame, tuple, str, str]:
    """Carga el Excel de origen y normaliza RUT y Plazo de Pago."""
    logger.info("Leyendo archivo Excel desde: %s", path_excel)
    df_excel_raw = pd.read_excel(path_excel)
    
    col_rut = detectar_columna(df_excel_raw, ALIAS_RUT, "Rut")
    col_plazo = detectar_columna(df_excel_raw, ALIAS_PLAZO, "Plazo de Pago")
    
    logger.info("Columnas detectadas -> RUT: '%s' | Plazo: '%s'", col_rut, col_plazo)
    
    df_origen = df_excel_raw[[col_rut, col_plazo]].dropna(subset=[col_rut]).copy()
    
    # Sanitizar RUT y normalizar texto para comparación
    df_origen["RUT_CLEAN"] = df_origen[col_rut].apply(sanitizar_rut)
    df_origen["PLAZO_PAGO_ORIGEN_NORM"] = df_origen[col_plazo].apply(_normalizar_texto)
    df_origen["PLAZO_PAGO_VALOR"] = df_origen[col_plazo].astype(str).str.strip()
    
    df_origen = df_origen[df_origen["RUT_CLEAN"] != ""].copy()
    ruts_auditoria = tuple(df_origen["RUT_CLEAN"].unique())
    
    logger.info("Datos preparados. RUTs únicos a procesar: %d", len(ruts_auditoria))
    return df_origen, ruts_auditoria, col_rut, col_plazo

def construir_reporte_plazo_pago(
    df_origen: pd.DataFrame,
    df_odoo: pd.DataFrame,
    col_rut: str,
    col_plazo: str
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Compara los plazos de pago solicitados contra los vigentes en Odoo."""
    
    # Normalizar valores actuales de Odoo
    df_odoo["plazo_pago_actual_clean"] = df_odoo["plazo_pago_actual"].fillna("").astype(str).str.strip()
    df_odoo["PLAZO_PAGO_DB_NORM"] = df_odoo["plazo_pago_actual"].fillna("").apply(_normalizar_texto)

    # Cruce por RUT
    df_consolidado = pd.merge(
        df_origen,
        df_odoo,
        left_on="RUT_CLEAN",
        right_on="vat",
        how="left"
    )

    # 1. Sin Import: RUTs del Excel no encontrados en Odoo a nivel facturación
    mask_sin_import = df_consolidado["vat"].isna()
    df_sin_import = df_consolidado[mask_sin_import][[col_rut, col_plazo]].copy()

    # 2. Existentes
    df_existentes = df_consolidado[~mask_sin_import].copy()

    # Comparación sobre texto normalizado (evita falsos positivos por mayúsculas/espacios)
    mask_actualizar = df_existentes["PLAZO_PAGO_ORIGEN_NORM"] != df_existentes["PLAZO_PAGO_DB_NORM"]

    # 3. Pestaña Actualizar: Formato exacto requerido por Odoo Import
    df_actualizar_raw = df_existentes[mask_actualizar].copy()
    df_actualizar_raw["External ID"] = df_actualizar_raw["external_id"]
    df_actualizar_raw["Plazo de pago de cliente/Plazos de pago"] = df_actualizar_raw["PLAZO_PAGO_VALOR"]

    orden_actualizar = [
        "External ID",
        "Plazo de pago de cliente/Plazos de pago",
        "vat",
        "nombre",
        "plazo_pago_actual"
    ]
    df_actualizar = df_actualizar_raw[orden_actualizar].reset_index(drop=True)

    # 4. Pestaña Sin Cambios
    orden_sin_cambios = ["external_id", "vat", "nombre", "plazo_pago_actual"]
    df_sin_changes = df_existentes[~mask_actualizar][orden_sin_cambios].reset_index(drop=True)

    logger.info(
        "Clasificación finalizada: Actualizar (%d) | Sin Import (%d) | Sin Cambios (%d)",
        len(df_actualizar), len(df_sin_import), len(df_sin_changes)
    )
    return df_actualizar, df_sin_import, df_sin_changes

def exportar_reporte_excel_plazo_pago(
    df_actualizar: pd.DataFrame,
    df_sin_import: pd.DataFrame,
    df_sin_changes: pd.DataFrame,
    carpeta_salida: str
) -> str:
    """Genera el Excel final con las tres pestañas de auditoría."""
    timestamp_actual = datetime.now().strftime("%Y_%m_%d_%H%M%S")
    ruta_salida = f"{carpeta_salida.rstrip('/')}/{timestamp_actual}_auditoria_plazos_pago_odoo.xlsx"
    
    logger.info("Generando archivo en: %s", ruta_salida)
    with pd.ExcelWriter(ruta_salida, engine="openpyxl") as writer:
        df_actualizar.to_excel(writer, sheet_name="Actualizar_PlazoPago", index=False)
        df_sin_import.to_excel(writer, sheet_name="Sin_Import", index=False)
        df_sin_changes.to_excel(writer, sheet_name="Sin_Cambios", index=False)
        
    logger.info("Reporte exportado exitosamente a: %s", ruta_salida)
    return ruta_salida