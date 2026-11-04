import os
import smtplib
import logging
from email.header import Header
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders
from email.utils import formataddr
from typing import List

logger = logging.getLogger(__name__)

def enviar_reporte_nps_email(
    remitente_nombre: str,
    remitente_correo: str,
    password_app: str,
    destinatarios: List[str],
    asunto: str,
    cuerpo_texto: str,
    ruta_adjunto: str
) -> bool:
    """Envía el correo mediante SMTP con el Excel adjunto y tu firma formal."""
    msg = MIMEMultipart()
    msg['From'] = formataddr((remitente_nombre, remitente_correo))
    msg['To'] = ", ".join(destinatarios)
    msg['Subject'] = Header(asunto, 'utf-8')
    
    cuerpo_html = f"""
    <html>
    <body style="font-family: Arial, sans-serif; font-size: 14px; color: #333;">
        <p>Estimados,</p>
        <p>{cuerpo_texto}</p>
        <br>
        <div style="font-size: 13px; line-height: 1.4;">
            <p style="margin: 0;">Atte,</p>
            <p style="margin: 2px 0; font-weight: bold; color: #111;">{remitente_nombre}</p>
            <p style="margin: 2px 0; color: #444;">Adm. Inteligencia de Negocios y Datos</p>
            <p style="margin: 2px 0; color: #444;">Casa Matriz</p>
            <p style="margin: 6px 0;"><a href="https://www.manantial.com" target="_blank" style="color: #0066cc;">www.manantial.com</a></p>
        </div>
    </body>
    </html>
    """
    msg.attach(MIMEText(cuerpo_html, 'html', 'utf-8'))
    
    if os.path.exists(ruta_adjunto):
        nombre_archivo = os.path.basename(ruta_adjunto)
        with open(ruta_adjunto, "rb") as f:
            parte = MIMEBase("application", "octet-stream")
            parte.set_payload(f.read())
        encoders.encode_base64(parte)
        parte.add_header("Content-Disposition", f'attachment; filename="{nombre_archivo}"')
        msg.attach(parte)
    else:
        logger.error("No se encontró el archivo adjunto: %s", ruta_adjunto)
        return False
        
    try:
        server = smtplib.SMTP('smtp.gmail.com', 587)
        server.starttls()
        server.login(remitente_correo, password_app)
        server.sendmail(remitente_correo, destinatarios, msg.as_string())
        server.quit()
        logger.info("Correo enviado exitosamente.")
        return True
    except Exception as e:
        logger.error("Error al enviar correo: %s", e)
        return False