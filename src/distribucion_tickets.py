import logging
import pandas as pd
from typing import Tuple

logger = logging.getLogger(__name__)

def distribuir_tickets_equitativamente(df_tickets: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Divide un DataFrame de tickets equitativamente entre dos personas (Claudia y Samuel)."""
    if df_tickets.empty:
        logger.warning("No hay tickets para distribuir.")
        return pd.DataFrame(), pd.DataFrame()
    
    total_tickets = len(df_tickets)
    mitad = total_tickets // 2
    
    # Asignamos la primera mitad (y el ticket sobrante si es impar) a Claudia
    df_claudia = df_tickets.iloc[:mitad + (total_tickets % 2)].copy()
    df_samuel = df_tickets.iloc[mitad + (total_tickets % 2):].copy()
    
    logger.info("Distribución completada: %d tickets para Claudia, %d para Samuel.", len(df_claudia), len(df_samuel))
    return df_claudia, df_samuel

def generar_html_correo(df_claudia: pd.DataFrame, df_samuel: pd.DataFrame, fecha_str: str) -> str:
    """Genera el código HTML para el cuerpo del correo con diseño y firma institucional sin texto de confidencialidad."""
    
    estilo_tabla = "border-collapse: collapse; width: 620px; font-family: Calibri, sans-serif; font-size: 14px;"
    estilo_th = "border: 1px solid black; background-color: #C6E0B4; font-weight: bold; text-align: center; padding: 6px;"
    estilo_td_num = "border: 1px solid black; padding: 5px; text-align: left; width: 25%;"
    estilo_td_motivo = "border: 1px solid black; padding: 5px; text-align: left; width: 75%;"
    
    html = f"""
    <html>
    <body style="font-family: Arial, sans-serif; font-size: 14px; color: #222;">
        <p>Estimados,</p>
        <p>Adjunto la distribución de tickets para hoy ({fecha_str}):</p>
        
        <table style="{estilo_tabla}">
            <tr>
                <th colspan="2" style="{estilo_th}">CLAUDIA</th>
            </tr>
    """
    
    # Filas de Claudia
    for _, row in df_claudia.iterrows():
        html += f"""
            <tr>
                <td style="{estilo_td_num}">{row['N° Ticket']}</td>
                <td style="{estilo_td_motivo}">{row['Motivo Ticket']}</td>
            </tr>
        """
        
    html += f"""
            <tr>
                <td colspan="2" style="border: none; padding: 12px;"></td>
            </tr>
            <tr>
                <th colspan="2" style="{estilo_th}">SAMUEL</th>
            </tr>
    """
    
    # Filas de Samuel
    for _, row in df_samuel.iterrows():
        html += f"""
            <tr>
                <td style="{estilo_td_num}">{row['N° Ticket']}</td>
                <td style="{estilo_td_motivo}">{row['Motivo Ticket']}</td>
            </tr>
        """
        
    # Pie de firma corporativo
    html += """
        </table>
        
        <br>
        <div style="font-family: Arial, sans-serif; font-size: 13px; color: #333; line-height: 1.4;">
            <p style="margin: 0;">Atte,</p>
            <p style="margin: 2px 0; font-weight: bold; color: #111;">Samuel Solís C.</p>
            <p style="margin: 2px 0; color: #444;">Adm. Inteligencia de Negocios y Datos</p>
            <p style="margin: 2px 0; color: #444;">Casa Matriz</p>
            <p style="margin: 6px 0;"><a href="https://www.manantial.com" target="_blank" style="color: #0066cc; text-decoration: none;">www.manantial.com</a></p>
        </div>
    </body>
    </html>
    """
    return html