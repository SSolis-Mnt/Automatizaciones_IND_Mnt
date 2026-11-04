"""
Módulo de infraestructura de conexiones a bases de datos.

Centraliza la creación de motores SQLAlchemy hacia las dos fuentes de
datos del pipeline:
    - Odoo (PostgreSQL): base de datos transaccional de origen (solo lectura).
    - Data Warehouse (SQL Server): base de datos analítica de destino.
"""

import logging
from typing import Any, Dict, Optional

import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


class ManantialPipelineEngine:
    """Gestiona la infraestructura de conexiones y extracción del pipeline.

    Conecta Odoo (origen) con SQL Server (destino) y expone un método
    genérico de extracción de datos vía pandas + SQLAlchemy.

    Attributes:
        odoo_engine: Motor SQLAlchemy hacia Odoo (PostgreSQL).
        dw_engine: Motor SQLAlchemy hacia el Data Warehouse (SQL Server).
    """

    def __init__(self, config_odoo: Dict[str, Any], config_dw: Dict[str, Any]):
        """Inicializa el motor del pipeline.

        Args:
            config_odoo: Diccionario con las credenciales de conexión a
                Odoo. Debe contener las claves: user, pass, host, port, db.
            config_dw: Diccionario con las credenciales de conexión al
                Data Warehouse. Debe contener las claves: user, pass,
                host, db, driver.
        """
        self._config_odoo = config_odoo
        self._config_dw = config_dw
        self.odoo_engine: Optional[Engine] = None
        self.dw_engine: Optional[Engine] = None

    def connect_odoo(self) -> Engine:
        """Establece la conexión con la base de datos PostgreSQL de Odoo.

        Returns:
            Instancia de Engine de SQLAlchemy conectada a Odoo.

        Raises:
            SQLAlchemyError: Si la creación del motor de conexión falla.
        """
        try:
            conn_str = (
                f"postgresql+psycopg2://{self._config_odoo['user']}:"
                f"{self._config_odoo['pass']}@{self._config_odoo['host']}:"
                f"{self._config_odoo['port']}/{self._config_odoo['db']}"
            )
            self.odoo_engine = create_engine(conn_str, pool_size=5, max_overflow=10)
            logger.info("Conexión establecida con Odoo (PostgreSQL).")
            return self.odoo_engine
        except SQLAlchemyError:
            logger.exception("No se pudo conectar a Odoo.")
            raise

    def connect_dw(self) -> Engine:
        """Establece la conexión con el Data Warehouse SQL Server.

        Activa la opción `fast_executemany` para optimizar inserciones
        masivas vía pyodbc.

        Returns:
            Instancia de Engine de SQLAlchemy conectada al Data Warehouse.

        Raises:
            SQLAlchemyError: Si la creación del motor de conexión falla.
        """
        try:
            conn_str = (
                f"mssql+pyodbc://{self._config_dw['user']}:{self._config_dw['pass']}"
                f"@{self._config_dw['host']}/{self._config_dw['db']}"
                f"?driver={self._config_dw['driver']}"
            )
            self.dw_engine = create_engine(
                conn_str, pool_size=5, max_overflow=10
            ).execution_options(fast_executemany=True)
            logger.info(
                "Conexión establecida con el Data Warehouse "
                "(optimización de inserción masiva activa)."
            )
            return self.dw_engine
        except SQLAlchemyError:
            logger.exception("No se pudo conectar al Data Warehouse (SQL Server).")
            raise

    def extract_data(self, query) -> pd.DataFrame:
        """Ejecuta una consulta SQL contra Odoo y retorna un DataFrame.

        Args:
            query: Consulta SQL a ejecutar. Se recomienda envolverla con
                `sqlalchemy.text()` para evitar conflictos de parámetros
                con el carácter '%'.

        Returns:
            DataFrame con el resultado de la consulta.

        Raises:
            ValueError: Si el motor de Odoo no ha sido inicializado.
            Exception: Si ocurre un error durante la ejecución de la query.
        """
        if not self.odoo_engine:
            raise ValueError(
                "El motor de Odoo no está inicializado. "
                "Llama a connect_odoo() primero."
            )

        try:
            logger.info("Descargando datos desde Odoo...")
            # Se extrae el texto SQL puro del TextClause de SQLAlchemy para
            # evitar que el motor interprete los RUTs con guión (ej. '79837120-7')
            # como bind parameters con formato %(nombre)s, lo que provoca el error
            # "A value is required for bind parameter '79837120'".
            # Se usa raw_connection() para obtener la conexión psycopg2 subyacente
            # directamente, evitando la capa SQLAlchemy que genera conflictos de
            # tipo immutabledict al pasar strings puros a pandas.read_sql.
            sql_str = query.text if hasattr(query, "text") else str(query)
            raw_conn = self.odoo_engine.raw_connection()
            try:
                df = pd.read_sql(sql_str, con=raw_conn)
            finally:
                raw_conn.close()
            logger.info("Extracción exitosa. Registros recuperados: %d", len(df))
            return df
        except Exception:
            logger.exception("Error durante la extracción de datos.")
            raise
