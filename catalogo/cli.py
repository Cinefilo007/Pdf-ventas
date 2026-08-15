"""Punto de entrada: del Excel al catálogo publicado.

    python -m catalogo --excel datos/entrada/lista.xlsx --imagenes --subir
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date
from pathlib import Path

from .docx_builder import ConstructorCatalogo
from .html_builder import construir_html
from .imagenes import ConfiguracionImagenes, resolver_imagenes
from .modelos import Producto
from .parser_excel import agrupar_por_categoria, leer_productos
from .pdf import convertir_a_pdf

log = logging.getLogger("catalogo")


def _cargar_alias(ruta: Path) -> dict[str, str]:
    if not ruta.exists():
        return {}
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    return {k: v for k, v in datos.items() if not k.startswith("_")}


def _exportar_datos(productos: list[Producto], destino: Path) -> None:
    """Vuelca lo extraído del Excel para poder revisarlo antes de maquetar."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(
        json.dumps([p.dict() for p in productos], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def construir_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="catalogo",
        description="Genera un catálogo de productos editable a partir de una lista de precios en Excel.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""ejemplos:
  # Sólo el documento, sin imágenes (rápido, para revisar el formato)
  python -m catalogo

  # Con búsqueda automática de imágenes
  python -m catalogo --imagenes

  # Todo el proceso y publicación en Drive compartida con el cliente
  python -m catalogo --imagenes --subir --compartir cliente@ejemplo.com
""",
    )
    parser.add_argument("--excel", default="datos/entrada/Precios_Tinito_Maturin.xlsx",
                        help="ruta del Excel de origen")
    parser.add_argument("--salida", default="datos/salida/Catalogo.docx",
                        help="ruta del archivo a generar (la extensión se ajusta "
                             "a cada formato pedido)")
    parser.add_argument("--formato", nargs="+", default=["docx"],
                        choices=["docx", "html", "pdf"],
                        help="formatos a generar: docx (editable en Word o Google "
                             "Docs), html (se abre en cualquier tablet o teléfono), "
                             "pdf (requiere LibreOffice instalado)")
    parser.add_argument("--titulo", default="Catálogo de Productos")
    parser.add_argument("--empresa", default="Distribuidora Tinito Maturín")
    parser.add_argument("--subtitulo", default="Listado general de productos")
    parser.add_argument("--alias", default="configuracion/categorias.json",
                        help="JSON con renombres de categorías")
    parser.add_argument("--con-stock", action="store_true",
                        help="añade la columna de existencias")
    parser.add_argument("--con-precios", action="store_true",
                        help="añade las columnas de precio unitario y por bulto")

    grupo = parser.add_argument_group("imágenes")
    grupo.add_argument("--imagenes", action="store_true",
                       help="busca y descarga las fotos de los productos")
    grupo.add_argument("--carpeta-imagenes", default="datos/imagenes")
    grupo.add_argument("--generar-faltantes", action="store_true",
                       help="cuando la búsqueda no encuentra nada, genera una imagen "
                            "ilustrativa con Gemini (no es una foto real del producto)")
    grupo.add_argument("--limite", type=int, default=None,
                       help="procesa sólo los primeros N productos (para pruebas)")

    grupo = parser.add_argument_group("publicación en Google Drive")
    grupo.add_argument("--subir", action="store_true",
                       help="sube el documento a Drive convertido a Google Docs")
    grupo.add_argument("--carpeta-drive", default=None,
                       help="id de la carpeta de Drive donde dejarlo")
    grupo.add_argument("--compartir", nargs="*", default=[], metavar="CORREO",
                       help="correos con los que compartir el documento como editores")
    grupo.add_argument("--enlace-publico", action="store_true",
                       help="permite editar a cualquiera que tenga el enlace")

    parser.add_argument("-v", "--verboso", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = construir_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verboso else logging.INFO,
        format="%(levelname)-7s %(message)s",
    )

    excel = Path(args.excel)
    if not excel.exists():
        log.error("No existe el archivo %s", excel)
        return 1

    log.info("Leyendo %s", excel)
    productos = leer_productos(str(excel))
    if not productos:
        log.error("No se reconoció ningún producto en el Excel.")
        return 1

    if args.limite:
        productos = productos[:args.limite]
        log.info("Limitado a %d productos", len(productos))

    categorias = agrupar_por_categoria(productos, _cargar_alias(Path(args.alias)))
    log.info("%d productos en %d categorías", len(productos), len(categorias))

    salida = Path(args.salida)
    _exportar_datos(productos, salida.with_suffix(".json"))
    log.info("Datos extraídos: %s", salida.with_suffix(".json"))

    if args.imagenes:
        cfg = ConfiguracionImagenes.desde_entorno(
            carpeta=Path(args.carpeta_imagenes),
            generar_faltantes=args.generar_faltantes,
        )
        if not cfg.puede_buscar and not cfg.generar_faltantes:
            log.warning(
                "Faltan GOOGLE_SEARCH_API_KEY y GOOGLE_SEARCH_CX: se generará el "
                "documento con los huecos de foto vacíos. Vea docs/GUIA_CONFIGURACION.md."
            )
        resumen = resolver_imagenes(productos, cfg)
        log.info("Imágenes — en caché: %(en_cache)d · descargadas: %(descargadas)d · "
                 "generadas: %(generadas)d · sin imagen: %(sin_imagen)d", resumen)

    generados: dict[str, Path] = {}

    if "docx" in args.formato or "pdf" in args.formato or args.subir:
        log.info("Construyendo el documento de Word...")
        constructor = ConstructorCatalogo(
            categorias,
            titulo=args.titulo,
            empresa=args.empresa,
            subtitulo=args.subtitulo,
            fecha=date.today(),
            mostrar_stock=args.con_stock,
            mostrar_precios=args.con_precios,
        )
        generados["docx"] = constructor.construir(salida.with_suffix(".docx"))

    if "html" in args.formato:
        log.info("Construyendo la página web...")
        generados["html"] = construir_html(
            categorias,
            salida.with_suffix(".html"),
            titulo=args.titulo,
            empresa=args.empresa,
            subtitulo=args.subtitulo,
            fecha=date.today(),
            alias=_cargar_alias(Path(args.alias)),
        )

    if "pdf" in args.formato:
        try:
            generados["pdf"] = convertir_a_pdf(generados["docx"])
        except RuntimeError as error:
            log.error("No se pudo generar el PDF: %s", error)

    for formato, ruta in generados.items():
        log.info("%-5s → %s (%.1f MB)", formato, ruta, ruta.stat().st_size / 1e6)

    if args.subir:
        from .google_drive import subir_como_google_doc

        resultado = subir_como_google_doc(
            generados["docx"],
            nombre=f"{args.titulo} — {date.today().strftime('%d-%m-%Y')}",
            carpeta=args.carpeta_drive,
            compartir_con=args.compartir,
            enlace_publico=args.enlace_publico,
        )
        log.info("Google Doc listo: %s", resultado["enlace"])
        log.info("Descarga directa en PDF: %s", resultado["enlace_pdf"])

    return 0


if __name__ == "__main__":
    sys.exit(main())
