import re
import pandas as pd
from src.config import DB_CONFIG_ODOO, DB_CONFIG_DW
from src.db_engine import ManantialPipelineEngine
from src.deteccion_columnas import detectar_columna
from src.transformaciones import sanitizar_rut
from src.queries import get_clientes_informe_consumo_by_ruts


def normalizar_cadena_correos(cadena_correos: str) -> str:
    """Limpia y concatena correos con el delimitador estándar de Odoo: '; '."""
    if pd.isna(cadena_correos) or not str(cadena_correos).strip():
        return ""
    
    # Separar por comas, punto y coma, saltos de línea o barras
    correos = re.split(r'[;,\n\r/]+', str(cadena_correos))
    
    # Limpiar espacios, pasar a minúsculas y descartar vacíos
    correos_limpios = [c.strip().lower() for c in correos if c.strip()]
    
    # Unir con punto y coma seguido de espacio
    return "; ".join(correos_limpios)


def procesar_informe_consumo(df_input: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Procesa la actualización masiva de parámetros de Informe de Consumo en Odoo v12.
    
    Devuelve: (df_actualizar, df_sin_import, df_sin_cambios)
    """
    # 1. Detección flexible de columnas con argumento 'descripcion'
    col_rut = detectar_columna(
        df_input, 
        ['rut', 'rut_cliente', 'r.u.t', 'rut factura', 'rut_empresa'], 
        "RUT"
    )
    col_mail = detectar_columna(
        df_input, 
        ['correo', 'correos', 'email', 'emails', 'correo_informe', 'requires_report_mail', 'mail'], 
        "Correo Informe"
    )
    
    col_req = None
    try:
        col_req = detectar_columna(
            df_input, 
            ['req_informe', 'requiere_informe', 'requires_report_ok', 'check', 'informe'], 
            "Requiere Informe"
        )
    except Exception:
        pass

    # 2. Sanitización y transformación
    df_excel = df_input.copy()
    df_excel['rut_limpio'] = df_excel[col_rut].apply(sanitizar_rut)
    df_excel['correo_nuevo'] = df_excel[col_mail].apply(normalizar_cadena_correos)
    
    if col_req:
        df_excel['req_nuevo'] = df_excel[col_req].fillna(False).astype(bool)
    else:
        df_excel['req_nuevo'] = df_excel['correo_nuevo'].apply(lambda x: True if len(x) > 0 else False)

    df_excel = df_excel[df_excel['rut_limpio'].str.len() > 0]
    ruts_unicos = df_excel['rut_limpio'].dropna().unique().tolist()

    if not ruts_unicos:
        cols_act = ['id', 'requires_report_ok', 'requires_report_mail', 'rut']
        return pd.DataFrame(columns=cols_act), df_excel, pd.DataFrame()

    # 3. Consulta a Odoo PostgreSQL usando ManantialPipelineEngine
    engine = ManantialPipelineEngine(config_odoo=DB_CONFIG_ODOO, config_dw=DB_CONFIG_DW)
    engine.connect_odoo()
    
    query = get_clientes_informe_consumo_by_ruts(ruts_unicos)
    df_odoo = engine.extract_data(query)

    # Normalizar correos de Odoo para la comparativa
    df_odoo['requires_report_mail_odoo_norm'] = df_odoo['requires_report_mail_odoo'].apply(normalizar_cadena_correos)

    # 4. Merge y clasificación estricta por External ID
    df_merged = pd.merge(
        df_excel,
        df_odoo,
        left_on='rut_limpio',
        right_on='rut',
        how='left'
    )

    # Validaciones de existencia en Odoo y presencia de external_id real
    tiene_partner = df_merged['partner_id'].notna()
    tiene_external_id = (
        df_merged['external_id'].notna() & 
        (df_merged['external_id'].astype(str).str.strip() != '')
    )

    # A) Sin Import: 
    # 1. No encontrados en Odoo como type='invoice'
    # 2. Encontrados en Odoo pero SIN external_id en ir_model_data
    df_no_encontrados = df_merged[~tiene_partner].copy()
    df_no_encontrados['motivo_sin_import'] = 'RUT no encontrado en Odoo (Facturación)'

    df_sin_ext_id = df_merged[tiene_partner & ~tiene_external_id].copy()
    df_sin_ext_id['motivo_sin_import'] = 'Cliente en Odoo sin External ID (Requiere export manual)'

    df_sin_import = pd.concat([df_no_encontrados, df_sin_ext_id], ignore_index=True)

    # B) Registros válidos con External ID real
    df_con_id_valido = df_merged[tiene_partner & tiene_external_id].copy()

    # Comparación de valores
    difiere_check = df_con_id_valido['req_nuevo'] != df_con_id_valido['requires_report_ok_odoo']
    difiere_mail = df_con_id_valido['correo_nuevo'] != df_con_id_valido['requires_report_mail_odoo_norm']
    hay_cambio = difiere_check | difiere_mail

    # C) Actualizar: Únicamente registros con External ID real y cambios pendientes
    df_actualizar = df_con_id_valido[hay_cambio].copy()
    df_actualizar['id'] = df_actualizar['external_id'].astype(str).str.strip()
    df_actualizar['requires_report_ok'] = df_actualizar['req_nuevo']
    df_actualizar['requires_report_mail'] = df_actualizar['correo_nuevo']

    cols_import = ['id', 'requires_report_ok', 'requires_report_mail', 'rut_limpio']
    df_actualizar = df_actualizar[cols_import].rename(columns={'rut_limpio': 'rut'})

    # D) Sin Cambios: Tienen External ID pero la información ya es idéntica en Odoo
    df_sin_cambios = df_con_id_valido[~hay_cambio].copy()

    return df_actualizar, df_sin_import, df_sin_cambios