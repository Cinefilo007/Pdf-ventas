"""Conversión del documento a PDF usando LibreOffice.

Es la vía local: no requiere cuenta de Google y conserva los enlaces internos
del índice. Si el cliente prefiere hacerlo él mismo, en Google Docs es
*Archivo › Descargar › Documento PDF*.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import tempfile
from pathlib import Path

log = logging.getLogger(__name__)

_EJECUTABLES = ("soffice", "libreoffice")


def _buscar_libreoffice() -> str:
    for nombre in _EJECUTABLES:
        ruta = shutil.which(nombre)
        if ruta:
            return ruta
    raise RuntimeError(
        "LibreOffice no está instalado. Instálelo (en Ubuntu: "
        "«sudo apt install libreoffice-writer») o exporte el PDF desde "
        "Google Docs con Archivo › Descargar › Documento PDF."
    )


def convertir_a_pdf(ruta_docx: str | Path, destino: Path | None = None,
                    tiempo_limite: int = 600) -> Path:
    """Convierte el .docx a PDF y devuelve la ruta del resultado."""
    ruta_docx = Path(ruta_docx).resolve()
    if not ruta_docx.exists():
        raise FileNotFoundError(ruta_docx)

    programa = _buscar_libreoffice()
    destino = Path(destino) if destino else ruta_docx.with_suffix(".pdf")
    destino.parent.mkdir(parents=True, exist_ok=True)

    log.info("Convirtiendo a PDF con LibreOffice...")

    # Un perfil desechable evita chocar con una instancia ya abierta del
    # usuario, que haría fallar la conversión sin explicación.
    with tempfile.TemporaryDirectory() as perfil:
        proceso = subprocess.run(
            [
                programa,
                f"-env:UserInstallation=file://{perfil}",
                "--headless", "--norestore",
                "--convert-to", "pdf",
                "--outdir", str(destino.parent),
                str(ruta_docx),
            ],
            capture_output=True, text=True, timeout=tiempo_limite,
        )

    generado = destino.parent / f"{ruta_docx.stem}.pdf"
    if not generado.exists():
        raise RuntimeError(
            f"LibreOffice no produjo el PDF. Salida: {proceso.stdout} {proceso.stderr}"
        )

    if generado != destino:
        generado.replace(destino)
    return destino
