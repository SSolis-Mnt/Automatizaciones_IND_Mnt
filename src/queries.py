"""
Módulo de consultas SQL.

Centraliza las queries utilizadas por el pipeline para facilitar su
mantenimiento, lectura y reutilización.
"""

from typing import Sequence

from sqlalchemy import text
from sqlalchemy.sql.elements import TextClause


def build_query_partner_completo(ruts: Sequence[str]) -> TextClause:
    """Construye la consulta maestra de datos del partner (cliente) en Odoo.

    Es la **única fuente de verdad** para los campos de res_partner que
    auditan los distintos procesos de Parametría RS (Relevancias, Ocasión
    de Consumo y Giro, Cartera de Ejecutivos, Asignación CRECCU).
    Centralizarla evita mantener múltiples copias casi idénticas de la
    misma query SQL.

    Recupera, para cada RUT entregado: external_id, RUT, nombre, estado
    comercial, relevancia, ocasión de consumo, giro (actividad económica),
    ejecutivo comercial, parámetros de cobranza CRECCU (tipo de cobranza,
    grupo de cobranza y analista/ejecutivo de cobranza), y
    frecuencia/fecha de reajuste.

    Nota sobre los JOIN de estado comercial: se usa LEFT JOIN (no INNER)
    de forma intencional. Un INNER JOIN descartaría silenciosamente a los
    partners sin estado comercial asignado, haciéndolos aparecer como
    "Sin_Import" en los reportes cuando en realidad sí existen en Odoo.

    Args:
        ruts: Colección de RUTs normalizados (formato "XXXXXXXX-X") a
            incluir en el filtro `IN`.

    Returns:
        Objeto `TextClause` de SQLAlchemy listo para ejecutar con
        `pipeline_engine.extract_data()`. El uso de `text()` evita que
        SQLAlchemy interprete el carácter '%' como un parámetro.
    """
    ruts_formateados = ", ".join(f"'{rut}'" for rut in ruts)

    query = f"""
    SELECT
        imd.module || '.' || imd.name AS external_id,
        rp.id                         AS id_registro,
        rp.vat                        AS x_rut,
        rp.name                       AS x_name,
        rpcs.name                     AS x_estado_comercial,
        rpr.name                      AS x_relevancia,
        rp.consumption_occasion       AS x_ocasion_consumo_id,
        rpco.name                     AS x_ocasion_consumo_name,
        rp.activity_description       AS x_giro,
        ecu.name                      AS x_ejecutivo_comercial,
        pct.name                      AS x_tipo_cobranza,
        pcg.name                      AS x_grupo_cobranza,
        pcu.name                      AS x_analista_cobranza,
        rp.readjustment_frequency     AS x_frecuencia_reajuste,
        rp.date_start                 AS x_fecha_reajuste
    FROM res_partner rp
    INNER JOIN ir_model_data imd
        ON (rp.id = imd.res_id AND imd.model = 'res.partner')
    LEFT JOIN res_partner_commercial_state rpcs
        ON rp.commercial_state = rpcs.id
    LEFT JOIN res_partner_relevance rpr
        ON rp.relevance = rpr.id
    LEFT JOIN res_partner_consumption_occasion rpco
        ON rp.consumption_occasion = rpco.id
    LEFT JOIN executive_collection_user ecu
        ON rp.executive_collection = ecu.id
    LEFT JOIN partner_collection_type pct
        ON rp.partner_collection_type = pct.id
    LEFT JOIN partner_collection_group pcg
        ON rp.group_collection = pcg.id
    LEFT JOIN partner_collection_user pcu
        ON rp.partner_collection = pcu.id
    WHERE
        rp.parent_id IS NULL
        AND (imd.module || '.' || imd.name LIKE '__import__.%'
             OR imd.module || '.' || imd.name LIKE '__export__.res_partner%%')
        AND imd.name NOT LIKE '%fij'
        AND imd.name NOT LIKE '%var'
        AND rp.vat IN ({ruts_formateados});
    """

    return text(query)


def build_query_relevancias(ruts: Sequence[str]) -> TextClause:
    """Construye la consulta de auditoría de Relevancias en Odoo.

    Alias de compatibilidad sobre `build_query_partner_completo`: todos
    los procesos consultan los mismos campos del partner, por lo que
    reutilizan la misma query maestra para evitar duplicación.

    Args:
        ruts: Colección de RUTs normalizados (formato "XXXXXXXX-X").

    Returns:
        Objeto `TextClause` de SQLAlchemy listo para ejecutar.
    """
    return build_query_partner_completo(ruts)


def build_query_ocasion_consumo_giro(ruts: Sequence[str]) -> TextClause:
    """Construye la consulta de auditoría de Ocasión de Consumo y Giro en Odoo.

    Alias de compatibilidad sobre `build_query_partner_completo`.

    Args:
        ruts: Colección de RUTs normalizados (formato "XXXXXXXX-X").

    Returns:
        Objeto `TextClause` de SQLAlchemy listo para ejecutar.
    """
    return build_query_partner_completo(ruts)


def build_query_cartera_ejecutivos(ruts: Sequence[str]) -> TextClause:
    """Construye la consulta de auditoría de Cartera de Ejecutivos en Odoo.

    Alias de compatibilidad sobre `build_query_partner_completo` (incluye
    `x_ejecutivo_comercial`).

    Args:
        ruts: Colección de RUTs normalizados (formato "XXXXXXXX-X").

    Returns:
        Objeto `TextClause` de SQLAlchemy listo para ejecutar.
    """
    return build_query_partner_completo(ruts)


def build_query_creccu(ruts: Sequence[str]) -> TextClause:
    """Construye la consulta de auditoría de Asignación CRECCU en Odoo.

    Alias de compatibilidad sobre `build_query_partner_completo`. Los
    campos relevantes para este proceso son:
        - `x_tipo_cobranza`     ← partner_collection_type (Cobranza)
        - `x_grupo_cobranza`    ← partner_collection_group (Grupo)
        - `x_analista_cobranza` ← partner_collection_user (Analista)

    Args:
        ruts: Colección de RUTs normalizados (formato "XXXXXXXX-X").

    Returns:
        Objeto `TextClause` de SQLAlchemy listo para ejecutar.
    """
    return build_query_partner_completo(ruts)


def build_query_estado_comercial(ruts: Sequence[str]) -> TextClause:
    """Construye la consulta de auditoría de Estado Comercial para los 3 niveles.

    A diferencia de `build_query_partner_completo` (que parte desde la RS
    con parent_id IS NULL), esta query recorre la jerarquía completa
    RS → Facturación → Despacho usando CTEs encadenadas, retornando una
    fila por cada registro de cada nivel (excluyendo contactos-personas).

    Estructura de la jerarquía según DRF sección 4.2:
        - RS  (Razón Social)  : parent_id IS NULL  AND type = 'contact'
        - F   (Facturación)   : parent_id → RS     AND type = 'invoice'
        - D   (Despacho)      : parent_id → F      AND type = 'delivery'

    Args:
        ruts: Colección de RUTs normalizados (formato "XXXXXXXX-X")
            correspondientes a Razones Sociales.

    Returns:
        Objeto `TextClause` de SQLAlchemy con UNION ALL de los 3 niveles.
        Columnas: external_id, id_registro, vat, vat_rs, tipo_registro,
        nombre, estado_comercial_actual.
    """
    ruts_formateados = ", ".join(f"'{rut}'" for rut in ruts)

    query = f"""
    -- Alias fijos: rs = razón social, facturacion = nivel 2, despacho = nivel 3.
    -- No modificar el encadenamiento parent_id sin validar la jerarquía
    -- en DRF sección 4.2.

    WITH rs AS (
        SELECT
            imd.module || '.' || imd.name  AS external_id,
            rp.id                          AS id_registro,
            rp.vat                         AS vat,
            rp.vat                         AS vat_rs,
            'rs'                           AS tipo_registro,
            rp.name                        AS nombre,
            rpcs.name                      AS estado_comercial_actual
        FROM res_partner rp
        INNER JOIN ir_model_data imd
            ON (rp.id = imd.res_id AND imd.model = 'res.partner')
        LEFT JOIN res_partner_commercial_state rpcs
            ON rpcs.id = rp.commercial_state
        WHERE
            rp.parent_id IS NULL
            AND rp.type = 'contact'
            AND (imd.module || '.' || imd.name LIKE '__import__.%'
                 OR imd.module || '.' || imd.name LIKE '__export__.res_partner%%')
            AND imd.name NOT LIKE '%fij'
            AND imd.name NOT LIKE '%var'
            AND rp.vat IN ({ruts_formateados})
    ),

    facturacion AS (
        SELECT
            imd.module || '.' || imd.name  AS external_id,
            rp.id                          AS id_registro,
            rp.vat                         AS vat,
            rs.vat_rs                      AS vat_rs,
            'f'                            AS tipo_registro,
            rp.name                        AS nombre,
            rpcs.name                      AS estado_comercial_actual
        FROM res_partner rp
        INNER JOIN rs ON rs.id_registro = rp.parent_id
        INNER JOIN ir_model_data imd
            ON (rp.id = imd.res_id AND imd.model = 'res.partner')
        LEFT JOIN res_partner_commercial_state rpcs
            ON rpcs.id = rp.commercial_state
        WHERE rp.type = 'invoice'
            AND (imd.module || '.' || imd.name LIKE '__import__.%'
                 OR imd.module || '.' || imd.name LIKE '__export__.res_partner%%')
            AND imd.name NOT LIKE '%fij'
            AND imd.name NOT LIKE '%var'
    ),

    despacho AS (
        SELECT
            imd.module || '.' || imd.name  AS external_id,
            rp.id                          AS id_registro,
            rp.vat                         AS vat,
            facturacion.vat_rs             AS vat_rs,
            'd'                            AS tipo_registro,
            rp.name                        AS nombre,
            rpcs.name                      AS estado_comercial_actual
        FROM res_partner rp
        INNER JOIN facturacion ON facturacion.id_registro = rp.parent_id
        INNER JOIN ir_model_data imd
            ON (rp.id = imd.res_id AND imd.model = 'res.partner')
        LEFT JOIN res_partner_commercial_state rpcs
            ON rpcs.id = rp.commercial_state
        WHERE rp.type = 'delivery'
            AND (imd.module || '.' || imd.name LIKE '__import__.%'
                 OR imd.module || '.' || imd.name LIKE '__export__.res_partner%%')
            AND imd.name NOT LIKE '%fij'
            AND imd.name NOT LIKE '%var'
    )

    SELECT * FROM rs
    UNION ALL
    SELECT * FROM facturacion
    UNION ALL
    SELECT * FROM despacho
    ORDER BY vat_rs, tipo_registro DESC;
    """

    return text(query)


def build_query_tickets_diarios() -> TextClause:
    """Construye la consulta para extraer los tickets diarios del equipo Base de Datos.
    
    Returns:
        Objeto TextClause listo para ejecutar con SQLAlchemy.
    """
    query = """
    SELECT
        REPLACE(TO_CHAR(ht.id, '999,999'), ',', '.') AS "N° Ticket",
        htm.name AS "Motivo Ticket",
        ht.name AS "Asunto",
        TO_CHAR(ht.create_date, 'DD-MM-YYYY') AS "Fecha Creación",
        TO_CHAR(ht.write_date, 'DD-MM-YYYY') AS "Fecha Modificación",
        TO_CHAR(ht.create_date, 'HH24:MI:SS') AS "Detalle Hora"
    FROM helpdesk_ticket ht
    INNER JOIN helpdesk_stage hs ON ht.stage_id = hs.id
    INNER JOIN helpdesk_team hte ON ht.team_id = hte.id
    INNER JOIN helpdesk_ticket_motive htm ON ht.motive_id = htm.id
    WHERE hte.name = 'Base de Datos'
      AND hs.name = 'Nuevo BD'
      AND ht.active = TRUE
    ORDER BY ht.create_date DESC;
    """
    return text(query)


    from sqlalchemy import text

def get_clientes_informe_consumo_by_ruts(ruts: list[str]):
    """
    Obtiene los registros de facturación (type='invoice') asociados a los RUTs dados,
    incluyendo su external_id y los campos de informe de consumo.
    """
    # Formatear lista de RUTs para la cláusula IN
    ruts_formateados = ", ".join([f"'{rut}'" for rut in ruts])
    
    query_str = f"""
        SELECT 
            rp.id AS partner_id,
            COALESCE(imd.module ||'.'|| imd.name, '') AS external_id,
            COALESCE(rp.vat, rp_parent.vat) AS rut,
            COALESCE(rp.requires_report_ok, FALSE) AS requires_report_ok_odoo,
            COALESCE(rp.requires_report_mail, '') AS requires_report_mail_odoo
        FROM res_partner rp
        LEFT JOIN res_partner rp_parent ON rp.parent_id = rp_parent.id
        LEFT JOIN ir_model_data imd ON (
            imd.model = 'res.partner' 
            AND imd.res_id = rp.id
        )
        WHERE rp.type = 'invoice'
          AND COALESCE(rp.vat, rp_parent.vat) IN ({ruts_formateados})
          AND rp.active = TRUE;
    """
    return text(query_str)
