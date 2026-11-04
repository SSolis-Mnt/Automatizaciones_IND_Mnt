import os
import logging
from typing import List, Set, Tuple
import pandas as pd

logger = logging.getLogger(__name__)

COLUMNAS_FINALES = [
    "id", "pedido", "create_date", "email", "phone", "city", 
    "name", "razon_social", "sucursal", "tipo_cliente", 
    "DISTRIBUCIÓN", "ECOMMERCE", "SSTT", "FACTURACIÓN"
]

def extraer_tickets_sstt_desde_excel(path_excel_sstt: str) -> List[str]:
    """Busca y extrae automáticamente los tickets de la hoja activa del archivo de Fabián."""
    if not os.path.exists(path_excel_sstt):
        logger.warning("No se encontró archivo de SSTT en: %s", path_excel_sstt)
        return []
    
    xls = pd.ExcelFile(path_excel_sstt)
    target_sheet = None
    for sheet in reversed(xls.sheet_names):
        df_head = pd.read_excel(path_excel_sstt, sheet_name=sheet, nrows=5)
        if any("ticket" in str(c).lower() for c in df_head.columns):
            target_sheet = sheet
            break
            
    if not target_sheet:
        target_sheet = xls.sheet_names[-1]
        
    df_sstt = pd.read_excel(path_excel_sstt, sheet_name=target_sheet)
    col_ticket = next((c for c in df_sstt.columns if "ticket" in str(c).lower()), None)
    if not col_ticket:
        return []
        
    tickets = df_sstt[col_ticket].dropna().astype(int).astype(str).str.strip().unique().tolist()
    logger.info("Hoja '%s': %d tickets únicos de SSTT extraídos.", target_sheet, len(tickets))
    return tickets

def extraer_ids_facturacion_cierre(path_cierre: str) -> List[str]:
    """Aplica filtros 'Cliente Plan' y 'FACTURA' sobre el cierre mensual y extrae id_cliente."""
    if not os.path.exists(path_cierre):
        logger.error("No se encontró el archivo de cierre en: %s", path_cierre)
        return []
        
    df_cierre = pd.read_excel(path_cierre)
    df_cierre.columns = [str(c).strip().upper() for c in df_cierre.columns]
    
    col_plan = next((c for c in df_cierre.columns if "PACK/PLAN" in c), None)
    col_doc = next((c for c in df_cierre.columns if "DOCUMENTO" in c), None)
    col_id = next((c for c in df_cierre.columns if "ID_CLIENTE" in c), None)
    
    mask = (
        df_cierre[col_plan].astype(str).str.upper().str.contains("PLAN")
    ) & (
        df_cierre[col_doc].astype(str).str.upper() == "FACTURA"
    )
    
    ids_clientes = df_cierre[mask][col_id].dropna().astype(int).astype(str).str.strip().unique().tolist()
    logger.info("Cierre mensual: %d clientes únicos de Facturación extraídos.", len(ids_clientes))
    return ids_clientes

def cargar_historico_correos(path_historico: str) -> Set[str]:
    """Lee el consolidado para filtrar los correos que ya recibieron la encuesta."""
    if not os.path.exists(path_historico):
        logger.warning("No se encontró histórico previo en %s. Se procesará sin exclusión.", path_historico)
        return set()
        
    df_hist = pd.read_excel(path_historico) if path_historico.endswith('.xlsx') else pd.read_csv(path_historico)
    col_email = next((c for c in df_hist.columns if "email" in str(c).lower() or "correo" in str(c).lower()), None)
    if not col_email:
        return set()
        
    return set(df_hist[col_email].dropna().astype(str).str.strip().str.lower().unique().tolist())

def filtrar_y_consolidar_nps(
    df_general: pd.DataFrame, 
    df_facturacion: pd.DataFrame, 
    correos_historicos: Set[str]
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Consolida las fuentes y descarta duplicados del mes."""
    if df_facturacion is not None and not df_facturacion.empty:
        correos_gen = set(df_general["email"].astype(str).str.strip().str.lower().unique())
        df_fact_nuevos = df_facturacion[~df_facturacion["email"].astype(str).str.strip().str.lower().isin(correos_gen)]
        df_unificado = pd.concat([df_general, df_fact_nuevos], ignore_index=True)
    else:
        df_unificado = df_general.copy()
        
    df_unificado["email_norm"] = df_unificado["email"].astype(str).str.strip().str.lower()
    df_unicos = df_unificado.drop_duplicates(subset=["email_norm"]).copy()
    
    mask_repetidos = df_unicos["email_norm"].isin(correos_historicos)
    df_final = df_unicos[~mask_repetidos][COLUMNAS_FINALES].reset_index(drop=True)
    df_excluidos = df_unicos[mask_repetidos][COLUMNAS_FINALES].reset_index(drop=True)
    
    logger.info("Registros finales: %d para enviar | %d repetidos excluidos.", len(df_final), len(df_excluidos))
    return df_final, df_excluidos

def actualizar_historico_drive(nuevos_correos: List[str], path_historico: str) -> None:
    """Anexa los correos enviados al archivo histórico."""
    if os.path.exists(path_historico):
        df_hist = pd.read_excel(path_historico) if path_historico.endswith('.xlsx') else pd.read_csv(path_historico)
    else:
        df_hist = pd.DataFrame(columns=["email"])
        
    col_email = next((c for c in df_hist.columns if "email" in str(c).lower() or "correo" in str(c).lower()), "email")
    df_nuevos = pd.DataFrame({col_email: nuevos_correos})
    df_consolidado = pd.concat([df_hist, df_nuevos], ignore_index=True).drop_duplicates(subset=[col_email])
    
    if path_historico.endswith('.xlsx'):
        df_consolidado.to_excel(path_historico, index=False)
    else:
        df_consolidado.to_csv(path_historico, index=False)
    logger.info("Consolidado actualizado. Total correos acumulados: %d", len(df_consolidado))