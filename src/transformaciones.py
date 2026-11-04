"""
Módulo de transformaciones y limpieza de datos.

Contiene funciones puras (sin efectos secundarios) utilizadas para
normalizar identificadores (RUT) y valores de relevancia provenientes
tanto del archivo Excel de origen como de la base de datos Odoo.
"""

import re
from typing import Union

import pandas as pd


def sanitizar_rut(rut_sucio: Union[str, int]) -> str:
    """Limpia y normaliza un RUT chileno.

    Reglas aplicadas:
        - Elimina espacios al inicio/fin.
        - Elimina puntos de separación de miles.
        - Convierte la letra K a mayúscula.
        - Asegura el guión separador del dígito verificador.

    Args:
        rut_sucio: RUT en formato original (string o número).

    Returns:
        RUT normalizado en formato "XXXXXXXX-X". Retorna cadena vacía
        si el valor de entrada es nulo (NaN).
    """
    if pd.isna(rut_sucio):
        return ""

    rut_str = str(rut_sucio).strip().replace(".", "").upper()

    if "-" not in rut_str and len(rut_str) > 1:
        rut_str = f"{rut_str[:-1]}-{rut_str[-1]}"

    return rut_str


def extraer_numero_relevancia(relevancia_raw: Union[str, int]) -> int:
    """Extrae el componente numérico de un valor de relevancia.

    Soporta formatos mixtos como "R3", "Relevancia 3" o "3", devolviendo
    siempre el primer número encontrado en la cadena.

    Args:
        relevancia_raw: Valor de relevancia en formato original.

    Returns:
        Número de relevancia como entero. Retorna 0 si el valor es nulo
        o si no se encuentra ningún número en la cadena.
    """
    if pd.isna(relevancia_raw):
        return 0

    relevancia_str = str(relevancia_raw).strip()
    match = re.search(r"\d+", relevancia_str)

    return int(match.group()) if match else 0
