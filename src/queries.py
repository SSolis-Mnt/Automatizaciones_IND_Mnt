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


def build_query_reajuste_facturacion(ruts: Sequence[str]) -> TextClause:
    """Construye la consulta de auditoría para Próximo Reajuste y Frecuencia.
    Apunta específicamente a los contactos de nivel Facturación (type = 'invoice').
    
    Args:
        ruts: Colección de RUTs normalizados (formato "XXXXXXXX-X").
              Se busca tanto en el VAT de la facturación como en el de su Razón Social padre.
    
    Returns:
        Objeto `TextClause` de SQLAlchemy listo para ejecutar.
    """
    ruts_formateados = ", ".join(f"'{rut}'" for rut in ruts)
    
    query = f"""
    SELECT
        imd.module || '.' || imd.name AS external_id,
        rp.id AS id_registro,
        COALESCE(rp.vat, rs.vat) AS vat,
        rp.name AS nombre,
        rp.date_start AS fecha_reajuste_actual,
        rp.readjustment_frequency AS frecuencia_reajuste_actual
    FROM res_partner rp
    LEFT JOIN res_partner rs ON rs.id = rp.parent_id
    INNER JOIN ir_model_data imd
        ON (rp.id = imd.res_id AND imd.model = 'res.partner')
    WHERE 
        rp.type = 'invoice'
        AND rp.active IS TRUE
        AND (imd.module || '.' || imd.name LIKE '__import__.%'
             OR imd.module || '.' || imd.name LIKE '__export__.res_partner%%')
        AND imd.name NOT LIKE '%fij'
        AND imd.name NOT LIKE '%var'
        AND (rp.vat IN ({ruts_formateados}) OR rs.vat IN ({ruts_formateados}));
    """
    return text(query)


def build_query_plazo_pago_facturacion(ruts: Sequence[str]) -> TextClause:
    """Construye la consulta de auditoría para Plazos de Pago.
    Apunta a los registros de Facturación (type = 'invoice').
    En Odoo, property_payment_term_id se almacena en ir_property.
    
    Args:
        ruts: Colección de RUTs normalizados (formato "XXXXXXXX-X").
              Busca tanto en el RUT de facturación como en el de la Razón Social padre.
    
    Returns:
        Objeto TextClause listo para ejecutar con SQLAlchemy.
    """
    ruts_formateados = ", ".join(f"'{rut}'" for rut in ruts)
    
    query = f"""
    SELECT DISTINCT
        imd.module || '.' || imd.name AS external_id,
        rp.id AS id_registro,
        COALESCE(rp.vat, rs.vat) AS vat,
        rp.name AS nombre,
        apt.name AS plazo_pago_actual
    FROM res_partner rp
    LEFT JOIN res_partner rs ON rs.id = rp.parent_id
    INNER JOIN ir_model_data imd
        ON (rp.id = imd.res_id AND imd.model = 'res.partner')
    LEFT JOIN ir_property ip
        ON (ip.name = 'property_payment_term_id' 
            AND ip.res_id = 'res.partner,' || rp.id)
    LEFT JOIN account_payment_term apt
        ON (ip.value_reference = 'account.payment.term,' || apt.id)
    WHERE 
        rp.type = 'invoice'
        AND rp.active IS TRUE
        AND (imd.module || '.' || imd.name LIKE '__import__.%'
             OR imd.module || '.' || imd.name LIKE '__export__.res_partner%%')
        AND imd.name NOT LIKE '%fij'
        AND imd.name NOT LIKE '%var'
        AND (rp.vat IN ({ruts_formateados}) OR rs.vat IN ({ruts_formateados}));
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


def build_query_nps_general(fecha_inicio: str, fecha_fin: str, sstt_ids: Sequence[str] = None) -> TextClause:
    """Consulta de candidatos NPS para Canales Distribución, Ecommerce y SSTT."""
    if sstt_ids and len(sstt_ids) > 0:
        ids_formateados = ", ".join(f"'{str(i).strip()}'" for i in sstt_ids if str(i).strip())
        cte_sstt = f"""
        sstt_ids(id) AS (
            SELECT UNNEST(ARRAY[{ids_formateados}]::text[]) AS id
        ),
        """
        join_sstt = "JOIN sstt_ids ON ht.id::text = sstt_ids.id"
    else:
        cte_sstt = "sstt_ids(id) AS (SELECT ''::text WHERE FALSE),"
        join_sstt = "JOIN sstt_ids ON FALSE"

    query = f"""
    WITH parametros AS (
        SELECT 
            DATE '{fecha_inicio}' AS fecha_inicio,
            DATE '{fecha_fin}' AS fecha_fin
    ),
    {cte_sstt}
    base_distrib AS (
        SELECT 
            so.id,
            so.name AS pedido,
            so.create_date,
            LOWER(rp.email) AS email,
            rp.phone,
            rp.city,
            rp3.name AS name,
            rp.name AS razon_social,
            fb.name AS sucursal,
            CASE 
                WHEN rp.client_type = 'DISTRIB' THEN 'MULTICANAL'
                WHEN rp.client_type IN ('EVENTO', 'OTRO', 'RELACIONADA', 'SINTIPO', 'FILIAL', '') THEN 'EMPRESA'
                WHEN rp.client_type = 'INTERNO' THEN 'HOGAR'
                ELSE rp.client_type
            END AS tipo_clien,
            1 AS "DISTRIBUCIÓN",
            0 AS "ECOMMERCE",
            0 AS "SSTT",
            ROW_NUMBER() OVER (PARTITION BY LOWER(rp.email) ORDER BY so.create_date DESC) AS rn
        FROM sale_order so 
        LEFT JOIN res_partner rp ON rp.id = so.partner_shipping_id 
        LEFT JOIN res_partner rp2 ON rp2.id = rp.parent_id 
        LEFT JOIN res_partner rp3 ON rp3.id = rp2.parent_id 
        LEFT JOIN fsm_branch fb ON fb.id = rp.branch_id 
        WHERE so.state = 'sale'
            AND so.create_date BETWEEN (SELECT fecha_inicio FROM parametros) 
                                     AND (SELECT fecha_fin FROM parametros)
            AND rp.email IS NOT NULL
            AND rp.email ~ '^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{{2,}}$'
            AND LOWER(rp.email) NOT LIKE '%notiene%'
            AND LOWER(rp.email) NOT LIKE '%sincorreo%'
    ),
    base_ecommerce AS (
        SELECT 
            so.id,
            so.name AS pedido,
            so.create_date,
            LOWER(rp.email) AS email,
            rp.phone,
            rp.city,
            rp3.name AS name,
            rp.name AS razon_social,
            fb.name AS sucursal,
            CASE 
                WHEN rp.client_type = 'DISTRIB' THEN 'MULTICANAL'
                WHEN rp.client_type IN ('EVENTO', 'OTRO', 'RELACIONADA', 'SINTIPO', 'FILIAL', '') THEN 'EMPRESA'
                WHEN rp.client_type = 'INTERNO' THEN 'HOGAR'
                ELSE rp.client_type
            END AS tipo_clien,
            0 AS "DISTRIBUCIÓN",
            1 AS "ECOMMERCE",
            0 AS "SSTT",
            ROW_NUMBER() OVER (PARTITION BY LOWER(rp.email) ORDER BY so.create_date DESC) AS rn
        FROM sale_order so
        LEFT JOIN res_partner rp ON rp.id = so.partner_shipping_id
        LEFT JOIN res_partner rp2 ON rp2.id = rp.parent_id
        LEFT JOIN res_partner rp3 ON rp3.id = rp2.parent_id
        LEFT JOIN sale_order_type sot ON sot.id = so.type_id
        LEFT JOIN fsm_branch fb ON fb.id = rp.branch_id
        LEFT JOIN fsm_order fo ON fo.sale_id = so.id
        LEFT JOIN fsm_stage fs2 ON fs2.id = fo.stage_id
        WHERE 
            so.state = 'sale'
            AND fs2.name = 'Efectuado'
            AND sot.id IN ('1','24','28')
            AND so.origin = 'E-COMMERCE 2.0'
            AND so.create_date BETWEEN (SELECT fecha_inicio FROM parametros) 
                                     AND (SELECT fecha_fin FROM parametros)
            AND rp.email IS NOT NULL
            AND rp.email ~ '^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{{2,}}$'
            AND LOWER(rp.email) NOT LIKE '%notiene%'
            AND LOWER(rp.email) NOT LIKE '%sincorreo%'
    ),
    base_sstt AS (
        SELECT 
            ht.id,
            ht.name AS pedido,
            ht.create_date,
            LOWER(rp.email) AS email,
            rp.phone,
            rp.city,
            htt.name AS name,
            rp.name AS razon_social,
            ht2.name AS sucursal,
            CASE 
                WHEN rp.client_type = 'DISTRIB' THEN 'MULTICANAL'
                WHEN rp.client_type IN ('EVENTO', 'OTRO', 'RELACIONADA', 'SINTIPO', 'FILIAL', '') THEN 'EMPRESA'
                WHEN rp.client_type = 'INTERNO' THEN 'HOGAR'
                ELSE rp.client_type
            END AS tipo_clien,
            0 AS "DISTRIBUCIÓN",
            0 AS "ECOMMERCE",
            1 AS "SSTT",
            ROW_NUMBER() OVER (PARTITION BY LOWER(rp.email) ORDER BY ht.create_date DESC) AS rn
        FROM helpdesk_ticket ht 
        {join_sstt}
        LEFT JOIN helpdesk_team ht2 ON ht2.id = ht.team_id 
        LEFT JOIN helpdesk_ticket_type htt ON htt.id = ht.ticket_type_id 
        LEFT JOIN res_partner rp ON rp.id = ht.partner_id 
        LEFT JOIN fsm_branch fb ON fb.id = rp.branch_id 
        WHERE 
            rp.email IS NOT NULL
            AND rp.email ~ '^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{{2,}}$'
            AND LOWER(rp.email) NOT LIKE '%notiene%'
            AND LOWER(rp.email) NOT LIKE '%sincorreo%'
    ),
    consolidado_union AS (
        SELECT * FROM base_distrib WHERE rn = 1
        UNION ALL
        SELECT * FROM base_ecommerce WHERE rn = 1
        UNION ALL
        SELECT * FROM base_sstt WHERE rn = 1
    ),
    final AS (
        SELECT 
            FIRST_VALUE(id) OVER w AS id,
            FIRST_VALUE(pedido) OVER w AS pedido,
            FIRST_VALUE(create_date) OVER w AS create_date,
            email,
            FIRST_VALUE(phone) OVER w AS phone,
            FIRST_VALUE(city) OVER w AS city,
            FIRST_VALUE(name) OVER w AS name,
            FIRST_VALUE(razon_social) OVER w AS razon_social,
            FIRST_VALUE(sucursal) OVER w AS sucursal,
            FIRST_VALUE(tipo_clien) OVER w AS tipo_cliente_normalizado,
            MAX("DISTRIBUCIÓN") OVER w AS "DISTRIBUCIÓN",
            MAX("ECOMMERCE") OVER w AS "ECOMMERCE",
            MAX("SSTT") OVER w AS "SSTT",
            ROW_NUMBER() OVER w AS rn_global
        FROM consolidado_union
        WINDOW w AS (PARTITION BY email ORDER BY create_date DESC)
    )
    SELECT 
        id,
        pedido,
        TO_CHAR(create_date, 'YYYY-MM-DD') AS create_date,
        email,
        phone,
        city,
        name,
        razon_social,
        sucursal,
        tipo_cliente_normalizado AS tipo_cliente,
        "DISTRIBUCIÓN",
        "ECOMMERCE",
        "SSTT",
        0 AS "FACTURACIÓN"
    FROM final
    WHERE rn_global = 1
    ORDER BY create_date DESC;
    """
    return text(query)


def build_query_nps_facturacion(fecha_extraccion: str, partner_ids: Sequence[str]) -> TextClause:
    """Consulta de candidatos NPS para Facturación Mensual (Semana 2) optimizada."""
    ids_array = ", ".join(f"{int(i)}" for i in partner_ids if str(i).strip())
    query = f"""
    SELECT DISTINCT 
        rp2.id AS id,
        '0' AS pedido,
        '{fecha_extraccion}' AS create_date,
        LOWER(rp2.email) AS email,
        rp2.phone,
        rp2.city,
        rp2.name AS name,
        rp3.name AS razon_social,
        fb.name AS sucursal,
        CASE 
            WHEN rp3.client_type = 'DISTRIB' THEN 'MULTICANAL'
            WHEN rp3.client_type IN ('EVENTO', 'OTRO', 'RELACIONADA', 'SINTIPO', 'FILIAL', '') THEN 'EMPRESA'
            WHEN rp3.client_type IN ('INTERNO', 'HOGAR') THEN 'HOGAR'
            ELSE rp3.client_type
        END AS tipo_cliente,
        0 AS "DISTRIBUCIÓN",
        0 AS "ECOMMERCE",
        0 AS "SSTT",
        1 AS "FACTURACIÓN"
    FROM sale_order so
    LEFT JOIN res_partner rp  ON rp.id  = so.partner_shipping_id 
    LEFT JOIN res_partner rp2 ON rp2.id = rp.parent_id 
    LEFT JOIN res_partner rp3 ON rp3.id = rp2.parent_id 
    LEFT JOIN fsm_branch fb   ON fb.id  = rp2.branch_id 
    LEFT JOIN res_partner_relevance rpr ON rpr.id = rp3.relevance
    WHERE 
        rp2.email IS NOT NULL
        AND LOWER(rp2.email) NOT LIKE '%notiene%'
        AND LOWER(rp2.email) NOT LIKE '%sincorreo%'
        AND rp2.email ~ '^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{{2,}}$'
        AND rp2.id = ANY(ARRAY[{ids_array}]::int[])
        AND (
            (rp3.client_type IN ('INTERNO','HOGAR') AND rpr.name IS NULL)
            OR
            (rp3.client_type NOT IN ('INTERNO','HOGAR','DISTRIB') AND rpr.name = '3')
        )
    ORDER BY create_date DESC;
    """
    return text(query)