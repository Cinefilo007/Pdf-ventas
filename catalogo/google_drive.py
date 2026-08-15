"""Publicación del catálogo en Google Drive como documento editable.

Se sube el .docx pidiendo a Drive que lo convierta a Google Docs nativo. Esa
ruta conserva las imágenes incrustadas y los marcadores del índice, cosa que no
ocurre si se construye el documento con la API de Google Docs e imágenes
enlazadas por URL.

Autenticación: cuenta de servicio (recomendada para automatizar) o el flujo de
usuario con ``credentials.json``, que abre el navegador la primera vez.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Optional

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google.oauth2.service_account import Credentials as CredencialesServicio
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

log = logging.getLogger(__name__)

PERMISOS = ["https://www.googleapis.com/auth/drive"]
MIME_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MIME_GDOC = "application/vnd.google-apps.document"


def obtener_credenciales(cuenta_servicio: Optional[str] = None,
                         credenciales_oauth: str = "credentials.json",
                         token: str = "token.json"):
    """Resuelve credenciales de Drive, por cuenta de servicio o por OAuth."""
    cuenta_servicio = cuenta_servicio or os.environ.get("GOOGLE_SERVICE_ACCOUNT")

    if cuenta_servicio and Path(cuenta_servicio).exists():
        log.info("Autenticando con la cuenta de servicio %s", cuenta_servicio)
        return CredencialesServicio.from_service_account_file(
            cuenta_servicio, scopes=PERMISOS
        )

    credenciales = None
    if Path(token).exists():
        credenciales = Credentials.from_authorized_user_file(token, PERMISOS)

    if credenciales and credenciales.expired and credenciales.refresh_token:
        credenciales.refresh(Request())
    elif not credenciales or not credenciales.valid:
        if not Path(credenciales_oauth).exists():
            raise FileNotFoundError(
                f"No se encontró «{credenciales_oauth}» ni una cuenta de servicio. "
                "Consulte docs/GUIA_CONFIGURACION.md para crear las credenciales."
            )
        flujo = InstalledAppFlow.from_client_secrets_file(credenciales_oauth, PERMISOS)
        credenciales = flujo.run_local_server(port=0)
        Path(token).write_text(credenciales.to_json(), encoding="utf-8")

    return credenciales


def subir_como_google_doc(ruta_docx: str | Path, *, nombre: Optional[str] = None,
                          carpeta: Optional[str] = None,
                          compartir_con: Optional[list[str]] = None,
                          enlace_publico: bool = False,
                          credenciales=None) -> dict:
    """Sube el .docx y lo convierte a Google Docs. Devuelve id y enlaces."""
    ruta_docx = Path(ruta_docx)
    if not ruta_docx.exists():
        raise FileNotFoundError(ruta_docx)

    servicio = build("drive", "v3", credentials=credenciales or obtener_credenciales())

    metadatos = {"name": nombre or ruta_docx.stem, "mimeType": MIME_GDOC}
    if carpeta:
        metadatos["parents"] = [carpeta]

    medio = MediaFileUpload(str(ruta_docx), mimetype=MIME_DOCX, resumable=True)
    log.info("Subiendo %s a Google Drive (%.1f MB)...",
             ruta_docx.name, ruta_docx.stat().st_size / 1e6)

    peticion = servicio.files().create(
        body=metadatos, media_body=medio,
        fields="id, name, webViewLink", supportsAllDrives=True,
    )
    respuesta = None
    while respuesta is None:
        estado, respuesta = peticion.next_chunk()
        if estado:
            log.info("  %d%%", int(estado.progress() * 100))

    archivo_id = respuesta["id"]

    for correo in compartir_con or []:
        servicio.permissions().create(
            fileId=archivo_id,
            body={"type": "user", "role": "writer", "emailAddress": correo},
            sendNotificationEmail=True,
            supportsAllDrives=True,
        ).execute()
        log.info("Compartido con %s (permiso de edición)", correo)

    if enlace_publico:
        servicio.permissions().create(
            fileId=archivo_id,
            body={"type": "anyone", "role": "writer"},
            supportsAllDrives=True,
        ).execute()
        log.info("Documento accesible por enlace, con permiso de edición")

    return {
        "id": archivo_id,
        "nombre": respuesta["name"],
        "enlace": respuesta.get("webViewLink", f"https://docs.google.com/document/d/{archivo_id}/edit"),
        "enlace_pdf": f"https://docs.google.com/document/d/{archivo_id}/export?format=pdf",
    }
