"""
Módulo de detección flexible de columnas en archivos Excel.

A diferencia del proceso de Relevancias (donde las columnas se detectan
por longitud promedio de caracteres), el archivo de Ocasiones de Consumo
trae nombres de columna explícitos, pero estos pueden variar levemente
entre envíos mensuales (mayúsculas/minúsculas, tildes, espacios extra,
abreviaciones, etc.).

Este módulo provee una función que busca, dentro de una lista de nombres
candidatos (alias), la columna real del DataFrame que mejor coincide,
normalizando texto para evitar errores típicos de formato.
"""

import logging
import unicodedata
from typing import List

import pandas as pd

logger = logging.getLogger(__name__)


def _normalizar_texto(texto: str) -> str:
    """Normaliza un texto para comparación robusta de nombres de columna.

    Aplica las siguientes transformaciones:
        - Convierte a minúsculas.
        - Elimina tildes y diacríticos (á -> a, ñ -> n, etc.).
        - Elimina espacios al inicio/fin y colapsa espacios internos.
        - Elimina caracteres no alfanuméricos (puntos, guiones, etc.).

    Args:
        texto: Texto a normalizar (por ejemplo, el nombre de una columna).

    Returns:
        Texto normalizado, útil para comparaciones case/acento-insensibles.
    """
    texto = str(texto).strip().lower()
    # Elimina tildes y diacríticos
    texto = "".join(
        c for c in unicodedata.normalize("NFD", texto)
        if unicodedata.category(c) != "Mn"
    )
    # Colapsa espacios y elimina caracteres no alfanuméricos
    texto = "".join(c for c in texto if c.isalnum() or c.isspace())
    texto = " ".join(texto.split())
    return texto


def detectar_columna(
    df: pd.DataFrame, alias_candidatos: List[str], descripcion: str
) -> str:
    """Detecta la columna de un DataFrame que coincide con un conjunto de alias.

    La búsqueda se realiza en dos fases:
        1. Coincidencia exacta (normalizada) entre el nombre de la columna
           y alguno de los alias.
        2. Si no hay coincidencia exacta, coincidencia parcial: la columna
           contiene alguno de los alias como subcadena (o viceversa).

    Args:
        df: DataFrame en el que se buscará la columna.
        alias_candidatos: Lista de nombres posibles para la columna
            (ej: ["rut", "r.u.t", "rut cliente"]).
        descripcion: Nombre descriptivo de la columna buscada, usado
            únicamente para mensajes de log/error (ej: "RUT").

    Returns:
        Nombre real de la columna encontrada en `df.columns`.

    Raises:
        ValueError: Si no se encuentra ninguna columna que coincida con
            los alias proporcionados.
    """
    columnas_normalizadas = {col: _normalizar_texto(col) for col in df.columns}
    alias_normalizados = [_normalizar_texto(a) for a in alias_candidatos]

    # Fase 1: coincidencia exacta
    for col, col_norm in columnas_normalizadas.items():
        if col_norm in alias_normalizados:
            logger.info("Columna '%s' detectada para '%s' (coincidencia exacta).", col, descripcion)
            return col

    # Fase 2: coincidencia parcial (subcadena en cualquier dirección)
    for col, col_norm in columnas_normalizadas.items():
        for alias_norm in alias_normalizados:
            if alias_norm in col_norm or col_norm in alias_norm:
                logger.info("Columna '%s' detectada para '%s' (coincidencia parcial con '%s').", col, descripcion, alias_norm)
                return col

    raise ValueError(
        f"No se pudo identificar la columna correspondiente a '{descripcion}'. "
        f"Columnas disponibles en el archivo: {list(df.columns)}. "
        f"Alias esperados: {alias_candidatos}."
    )


def limpiar_nombre_ejecutivo(nombre_raw: str) -> str:
    """Limpia y valida el nombre de un ejecutivo comercial.

    Aplica las siguientes transformaciones:
        - Elimina saltos de línea, tabulaciones y espacios redundantes.
        - Capitaliza cada palabra (Title Case), ej: "javiera leyton" ->
          "Javiera Leyton".

    Args:
        nombre_raw: Nombre del ejecutivo en formato original, puede
            contener saltos de línea o variaciones de mayúsculas/minúsculas.

    Returns:
        Nombre limpio y normalizado en Title Case. Retorna cadena vacía
        si el valor de entrada es nulo (NaN).
    """
    if pd.isna(nombre_raw):
        return ""

    # Reemplaza saltos de línea/tabulaciones por espacio y colapsa espacios
    nombre_limpio = " ".join(str(nombre_raw).split())
    return nombre_limpio.title()


def es_nombre_completo_valido(nombre_raw: str) -> bool:
    """Valida que un texto contenga al menos nombre y apellido (2+ palabras).

    Se utiliza para detectar registros de la columna "Ejecutivos" que no
    corresponden a un nombre de persona válido (celdas vacías, valores
    de una sola palabra, códigos, etc.), ya que se espera que cada
    ejecutivo tenga al menos un nombre y un apellido.

    Args:
        nombre_raw: Texto a validar (nombre del ejecutivo en formato
            original, antes o después de limpieza).

    Returns:
        True si el texto, una vez limpiado de espacios/saltos de línea,
        contiene 2 o más palabras (tokens separados por espacio).
        False en caso contrario (incluye valores nulos o vacíos).
    """
    if pd.isna(nombre_raw):
        return False

    tokens = str(nombre_raw).split()
    return len(tokens) >= 2
