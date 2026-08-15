"""Construcción del catálogo en formato .docx.

El documento está pensado para vivir en Google Docs: el cliente lo abre, cambia
las fotos que no le gusten, ajusta textos y exporta a PDF. Por eso se evitan
recursos de Word que Google Docs no conserva (cuadros de texto, marcos
flotantes, campos calculados) y el índice se arma con marcadores e
hipervínculos internos, que sí sobreviven a la conversión.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Callable, Optional, Sequence

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL
from docx.enum.text import (WD_ALIGN_PARAGRAPH, WD_BREAK, WD_TAB_ALIGNMENT,
                            WD_TAB_LEADER)
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from PIL import Image

from . import iconos
from .modelos import Categoria, Producto

log = logging.getLogger(__name__)

# Misma paleta que la versión web: tinta de sello de despacho sobre papel
# cálido, con el oro reservado para las cantidades y el azul para los códigos.
SELLO = RGBColor(0xA8, 0x3A, 0x16)
SELLO_HEX = "A83A16"
SELLO_TENUE_HEX = "F6E9E2"
TINTA = RGBColor(0x17, 0x13, 0x10)
TINTA_HEX = "171310"
GRIS_HEX = "FAF7F3"
GRIS_TEXTO = RGBColor(0x7C, 0x73, 0x6B)
ORO = RGBColor(0x8A, 0x5F, 0x16)
BOLIGRAFO = RGBColor(0x24, 0x47, 0x6E)
BLANCO = RGBColor(0xFF, 0xFF, 0xFF)

ANCLA_INDICE = "indice_categorias"


def _entero(valor) -> str:
    return f"{valor:,}".replace(",", ".") if valor is not None else "—"


def _moneda(valor) -> str:
    if valor is None:
        return "—"
    return f"{valor:,.2f}".replace(",", "@").replace(".", ",").replace("@", ".")


@dataclass
class Columna:
    """Una columna de la tabla de productos.

    Declararlas en una lista evita el cálculo manual de índices cada vez que se
    activa o desactiva una columna opcional.
    """

    etiqueta: str
    ancho: Optional[Cm]
    #: "foto", "descripcion", "texto" o "numero"
    clase: str
    valor: Callable[[Producto], str] = lambda p: ""
    negrita: bool = False
    destacado: bool = False
    tamano: float = 9
    #: ancho mínimo en cm por debajo del cual la columna deja de ser legible
    minimo: float = 1.4


# --------------------------------------------------------------------------
# Utilidades de XML que python-docx no expone
# --------------------------------------------------------------------------

def _insertar_ordenado(padre, elemento, posteriores: Sequence[str]) -> None:
    """Inserta ``elemento`` respetando el orden que exige el esquema OOXML.

    Word y LibreOffice rechazan el documento entero si los hijos de ``w:rPr``,
    ``w:tcPr`` o ``w:p`` aparecen desordenados, así que el elemento se coloca
    delante del primero de sus sucesores que ya esté presente.
    """
    for etiqueta in posteriores:
        existente = padre.find(qn(etiqueta))
        if existente is not None:
            existente.addprevious(elemento)
            return
    padre.append(elemento)


def _marcador(parrafo, nombre: str, identificador: int) -> None:
    """Inserta un marcador de Word alrededor del párrafo.

    Es el destino al que apuntan los enlaces del índice. Google Docs lo importa
    como marcador nativo, así que los enlaces siguen funcionando tras convertir.
    """
    inicio = OxmlElement("w:bookmarkStart")
    inicio.set(qn("w:id"), str(identificador))
    inicio.set(qn("w:name"), nombre)
    fin = OxmlElement("w:bookmarkEnd")
    fin.set(qn("w:id"), str(identificador))

    # w:pPr tiene que seguir siendo el primer hijo de w:p.
    propiedades = parrafo._p.find(qn("w:pPr"))
    if propiedades is not None:
        propiedades.addnext(inicio)
    else:
        parrafo._p.insert(0, inicio)
    parrafo._p.append(fin)


def _enlace_interno(parrafo, texto: str, ancla: str, negrita: bool = False,
                    tamano: int = 11) -> None:
    """Añade al párrafo un hipervínculo que salta a un marcador del documento."""
    enlace = OxmlElement("w:hyperlink")
    enlace.set(qn("w:anchor"), ancla)

    corrida = OxmlElement("w:r")
    propiedades = OxmlElement("w:rPr")

    # El esquema fija este orden dentro de w:rPr: rStyle, b, color, sz, u.
    estilo = OxmlElement("w:rStyle")
    estilo.set(qn("w:val"), "Hyperlink")
    propiedades.append(estilo)

    if negrita:
        propiedades.append(OxmlElement("w:b"))

    color = OxmlElement("w:color")
    color.set(qn("w:val"), SELLO_HEX)
    propiedades.append(color)

    medida = OxmlElement("w:sz")
    medida.set(qn("w:val"), str(tamano * 2))
    propiedades.append(medida)

    subrayado = OxmlElement("w:u")
    subrayado.set(qn("w:val"), "single")
    propiedades.append(subrayado)

    corrida.append(propiedades)
    nodo_texto = OxmlElement("w:t")
    nodo_texto.text = texto
    nodo_texto.set(qn("xml:space"), "preserve")
    corrida.append(nodo_texto)
    enlace.append(corrida)
    parrafo._p.append(enlace)


def _sombrear(celda, color_hex: str) -> None:
    propiedades = celda._tc.get_or_add_tcPr()
    anterior = propiedades.find(qn("w:shd"))
    if anterior is not None:
        propiedades.remove(anterior)
    sombra = OxmlElement("w:shd")
    sombra.set(qn("w:val"), "clear")
    sombra.set(qn("w:color"), "auto")
    sombra.set(qn("w:fill"), color_hex)
    _insertar_ordenado(propiedades, sombra, (
        "w:noWrap", "w:tcMar", "w:textDirection", "w:tcFitText",
        "w:vAlign", "w:hideMark",
    ))


def _repetir_encabezado(fila) -> None:
    """Marca la fila como encabezado que se repite en cada página."""
    propiedades = fila._tr.get_or_add_trPr()
    encabezado = OxmlElement("w:tblHeader")
    encabezado.set(qn("w:val"), "true")
    _insertar_ordenado(propiedades, encabezado, ("w:tblCellSpacing", "w:jc", "w:ins", "w:del"))


def _no_partir(fila) -> None:
    """Impide que la fila se corte entre dos páginas."""
    propiedades = fila._tr.get_or_add_trPr()
    entera = OxmlElement("w:cantSplit")
    entera.set(qn("w:val"), "true")
    _insertar_ordenado(propiedades, entera, (
        "w:trHeight", "w:tblHeader", "w:tblCellSpacing", "w:jc", "w:ins", "w:del",
    ))


def _altura_minima(fila, altura: Cm) -> None:
    """Da a la fila un alto mínimo, sin impedir que crezca si hace falta.

    Uniforma la tabla: sin esto las filas sin foto quedan mucho más bajas que
    las que sí la tienen.
    """
    propiedades = fila._tr.get_or_add_trPr()
    alto = OxmlElement("w:trHeight")
    alto.set(qn("w:val"), str(int(altura.twips)))
    alto.set(qn("w:hRule"), "atLeast")
    _insertar_ordenado(propiedades, alto, (
        "w:tblHeader", "w:tblCellSpacing", "w:jc", "w:ins", "w:del",
    ))


def _fijar_anchos(tabla, anchos: Sequence[Cm]) -> None:
    """Aplica los anchos de columna de forma que Word los respete.

    No basta con ``cell.width``: hay que escribir también el ``w:tblGrid`` y
    declarar el diseño como fijo, o el procesador de texto reparte el ancho a su
    criterio y las columnas de texto quedan estranguladas.
    """
    tabla.autofit = False
    propiedades = tabla._tbl.tblPr
    anterior = propiedades.find(qn("w:tblLayout"))
    if anterior is not None:
        propiedades.remove(anterior)
    diseno = OxmlElement("w:tblLayout")
    diseno.set(qn("w:type"), "fixed")
    propiedades.append(diseno)

    for columna, ancho in zip(tabla.columns, anchos):
        columna.width = ancho
    for fila in tabla.rows:
        for celda, ancho in zip(fila.cells, anchos):
            celda.width = ancho


def _campo(parrafo, instruccion: str, provisional: str = "1"):
    """Inserta un campo de Word (PAGE, PAGEREF…) y devuelve su corrida.

    El valor ``provisional`` es lo que se ve hasta que el procesador de texto
    recalcula el campo; se deja un número para que la maquetación no salte.
    """
    corrida = parrafo.add_run()
    inicio = OxmlElement("w:fldChar")
    inicio.set(qn("w:fldCharType"), "begin")
    texto_instruccion = OxmlElement("w:instrText")
    texto_instruccion.set(qn("xml:space"), "preserve")
    texto_instruccion.text = instruccion
    separador = OxmlElement("w:fldChar")
    separador.set(qn("w:fldCharType"), "separate")
    valor = OxmlElement("w:t")
    valor.text = provisional
    fin = OxmlElement("w:fldChar")
    fin.set(qn("w:fldCharType"), "end")
    for nodo in (inicio, texto_instruccion, separador, valor, fin):
        corrida._r.append(nodo)
    return corrida


def _sin_bordes(tabla) -> None:
    """Quita las líneas de una tabla usada sólo para maquetar."""
    propiedades = tabla._tbl.tblPr
    bordes = OxmlElement("w:tblBorders")
    for lado in ("top", "left", "bottom", "right", "insideH", "insideV"):
        nodo = OxmlElement(f"w:{lado}")
        nodo.set(qn("w:val"), "none")
        nodo.set(qn("w:sz"), "0")
        bordes.append(nodo)
    propiedades.append(bordes)


def _margenes_celda(celda, arriba=60, abajo=60, izq=100, der=100) -> None:
    """Márgenes internos de una celda, en vigésimas de punto."""
    propiedades = celda._tc.get_or_add_tcPr()
    margenes = OxmlElement("w:tcMar")
    for lado, valor in (("top", arriba), ("start", izq), ("bottom", abajo), ("end", der)):
        nodo = OxmlElement(f"w:{lado}")
        nodo.set(qn("w:w"), str(valor))
        nodo.set(qn("w:type"), "dxa")
        margenes.append(nodo)
    _insertar_ordenado(propiedades, margenes, (
        "w:textDirection", "w:tcFitText", "w:vAlign", "w:hideMark",
    ))


def _borde_inferior(parrafo, color_hex: str, grosor: int = 12) -> None:
    """Regla horizontal bajo un párrafo, para separar secciones."""
    propiedades = parrafo._p.get_or_add_pPr()
    bordes = OxmlElement("w:pBdr")
    linea = OxmlElement("w:bottom")
    linea.set(qn("w:val"), "single")
    linea.set(qn("w:sz"), str(grosor))
    linea.set(qn("w:space"), "4")
    linea.set(qn("w:color"), color_hex)
    bordes.append(linea)
    propiedades.append(bordes)


# --------------------------------------------------------------------------
# Construcción del documento
# --------------------------------------------------------------------------

class ConstructorCatalogo:
    """Arma el .docx a partir de las categorías ya agrupadas."""

    def __init__(self, categorias: Sequence[Categoria], *,
                 titulo: str = "Catálogo de Productos",
                 empresa: str = "",
                 subtitulo: str = "",
                 fecha: Optional[date] = None,
                 mostrar_stock: bool = False,
                 mostrar_precios: bool = False,
                 ancho_imagen_cm: float = 2.4,
                 carpeta_iconos: Optional[Path] = None) -> None:
        self.categorias = list(categorias)
        self.titulo = titulo
        self.empresa = empresa
        self.subtitulo = subtitulo
        self.fecha = fecha or date.today()
        self.mostrar_stock = mostrar_stock
        self.mostrar_precios = mostrar_precios
        self.ancho_imagen_cm = ancho_imagen_cm
        self.carpeta_iconos = Path(carpeta_iconos or "datos/iconos")
        self.documento = Document()
        self._id_marcador = 1
        self._iconos: dict[str, iconos.Icono] = {}

        productos = [p for c in self.categorias for p in c.productos]
        self.total_productos = len(productos)
        # Sólo se reservan columnas de precio al mayor si el Excel las trae.
        self.hay_precio_mayor = (
            mostrar_precios and any(p.precio_unit_mayor is not None for p in productos)
        )
        # Sin ninguna foto no tiene sentido reservar el alto de fila para ellas:
        # duplicaría las páginas del documento con espacio en blanco.
        self.hay_imagenes = any(p.imagen for p in productos)
        self.columnas = self._definir_columnas()

        for categoria in self.categorias:
            self._iconos[categoria.nombre] = iconos.clasificar(
                categoria.nombre, [p.descripcion for p in categoria.productos]
            )

    def _icono_png(self, categoria: Categoria, color: str) -> Optional[Path]:
        """Rasteriza el icono de la categoría, o None si no se puede."""
        icono = self._iconos.get(categoria.nombre)
        if icono is None:
            return None
        nombre = f"{icono.clave}_{color.lstrip('#')}.png"
        try:
            return iconos.png(icono, self.carpeta_iconos / nombre, lado=64, color=color)
        except OSError as error:
            log.warning("No se pudo generar el icono %s: %s", nombre, error)
            return None

    def _definir_columnas(self) -> list["Columna"]:
        """Columnas de la tabla, en el orden en que se muestran."""
        columnas = [
            Columna("Foto", Cm(self.ancho_imagen_cm + 0.5), "foto"),
            Columna("Código", Cm(1.7), "texto",
                    lambda p: p.codigo or "—", negrita=True, minimo=1.3),
            Columna("Modelo", Cm(3.0), "texto",
                    lambda p: p.modelo or "—", tamano=8, minimo=1.9),
            Columna("Cant. bulto", Cm(1.7), "numero",
                    lambda p: _entero(p.cantidad_bulto), minimo=1.4),
            Columna("Descripción", None, "descripcion", minimo=4.0),
        ]
        if self.mostrar_stock:
            columnas.append(Columna("Stock", Cm(1.5), "numero",
                                    lambda p: _entero(p.stock)))
        if self.mostrar_precios:
            columnas += [
                Columna("Precio unit. US$", Cm(2.2), "moneda",
                        lambda p: _moneda(p.precio_unit_detal), destacado=True),
                Columna("Precio bulto US$", Cm(2.4), "moneda",
                        lambda p: _moneda(p.precio_bulto_detal)),
            ]
        if self.hay_precio_mayor:
            columnas += [
                Columna("Unit. mayor US$", Cm(2.2), "moneda",
                        lambda p: _moneda(p.precio_unit_mayor)),
                Columna("Bulto mayor US$", Cm(2.4), "moneda",
                        lambda p: _moneda(p.precio_bulto_mayor)),
            ]

        # La columna de ancho libre (la descripción) absorbe lo que sobra.
        fijo = sum(c.ancho.cm for c in columnas if c.ancho is not None)
        for columna in columnas:
            if columna.ancho is None:
                columna.ancho = Cm(max(columna.minimo, self.ANCHO_UTIL_CM - fijo))

        self._ajustar_al_ancho(columnas)
        return columnas

    def _ajustar_al_ancho(self, columnas: list["Columna"]) -> None:
        """Comprime las columnas si la suma se sale de la página.

        Activar las columnas opcionales puede desbordar el ancho útil. En ese
        caso se recorta el exceso de las que tienen holgura sobre su mínimo,
        repartido en proporción a esa holgura.
        """
        exceso = sum(c.ancho.cm for c in columnas) - self.ANCHO_UTIL_CM
        if exceso <= 0.01:
            return

        holguras = {id(c): max(0.0, c.ancho.cm - c.minimo) for c in columnas}
        total = sum(holguras.values())
        if total <= 0:
            log.warning("Las columnas no caben en la página ni en su ancho mínimo.")
            return

        for columna in columnas:
            recorte = exceso * holguras[id(columna)] / total
            columna.ancho = Cm(columna.ancho.cm - recorte)

    # -- configuración general ------------------------------------------------

    def _configurar_pagina(self) -> None:
        for seccion in self.documento.sections:
            seccion.top_margin = Cm(1.8)
            seccion.bottom_margin = Cm(1.8)
            seccion.left_margin = Cm(2.0)
            seccion.right_margin = Cm(2.0)

        normal = self.documento.styles["Normal"]
        normal.font.name = "Calibri"
        normal.font.size = Pt(10)

        for nombre, tamano in (("Heading 1", 21), ("Heading 2", 13)):
            estilo = self.documento.styles[nombre]
            estilo.font.name = "Georgia"
            estilo.font.size = Pt(tamano)
            estilo.font.bold = False
            estilo.font.color.rgb = TINTA

    def _pie_de_pagina(self) -> None:
        pie = self.documento.sections[0].footer
        parrafo = pie.paragraphs[0]
        parrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER
        etiqueta = parrafo.add_run(f"{self.empresa or self.titulo}   ·   ")
        _campo(parrafo, "PAGE")
        for corrida in parrafo.runs:
            corrida.font.size = Pt(8)
            corrida.font.color.rgb = GRIS_TEXTO

    # -- secciones ------------------------------------------------------------

    def _banda(self, color_hex: str, alto_cm: float) -> None:
        """Bloque de color a todo el ancho: da peso visual sin usar imágenes."""
        tabla = self.documento.add_table(rows=1, cols=1)
        _sin_bordes(tabla)
        celda = tabla.rows[0].cells[0]
        _sombrear(celda, color_hex)
        celda.width = Cm(self.ANCHO_UTIL_CM)
        _altura_minima(tabla.rows[0], Cm(alto_cm))
        celda.paragraphs[0].paragraph_format.space_after = Pt(0)

    def _portada(self) -> None:
        doc = self.documento

        self._banda(SELLO_HEX, 0.5)

        espacio = doc.add_paragraph()
        espacio.paragraph_format.space_before = Pt(120)

        if self.empresa:
            parrafo = doc.add_paragraph()
            parrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER
            corrida = parrafo.add_run("   ".join(self.empresa.upper()))
            corrida.font.size = Pt(9.5)
            corrida.font.bold = True
            corrida.font.color.rgb = SELLO

        parrafo = doc.add_paragraph()
        parrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER
        parrafo.paragraph_format.space_before = Pt(10)
        parrafo.paragraph_format.space_after = Pt(4)
        corrida = parrafo.add_run(self.titulo)
        corrida.font.name = "Georgia"
        corrida.font.size = Pt(40)
        corrida.font.color.rgb = TINTA

        if self.subtitulo:
            parrafo = doc.add_paragraph()
            parrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER
            corrida = parrafo.add_run(self.subtitulo)
            corrida.font.size = Pt(12.5)
            corrida.font.color.rgb = GRIS_TEXTO

        # Cifras destacadas, como en la cinta de la versión web.
        espacio = doc.add_paragraph()
        espacio.paragraph_format.space_before = Pt(30)

        cifras = (
            (str(self.total_productos), "PRODUCTOS"),
            (str(len(self.categorias)), "CATEGORÍAS"),
            (self.fecha.strftime("%d/%m/%Y"), "ACTUALIZADO"),
        )
        tabla = doc.add_table(rows=2, cols=len(cifras))
        _sin_bordes(tabla)
        for indice, (valor, etiqueta) in enumerate(cifras):
            celda = tabla.cell(0, indice)
            parrafo = celda.paragraphs[0]
            parrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER
            corrida = parrafo.add_run(valor)
            corrida.font.size = Pt(22)
            corrida.font.bold = True
            corrida.font.color.rgb = SELLO

            celda = tabla.cell(1, indice)
            parrafo = celda.paragraphs[0]
            parrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER
            corrida = parrafo.add_run(etiqueta)
            corrida.font.size = Pt(7.5)
            corrida.font.bold = True
            corrida.font.color.rgb = GRIS_TEXTO
        _fijar_anchos(tabla, [Cm(self.ANCHO_UTIL_CM / len(cifras))] * len(cifras))

        nota = doc.add_paragraph()
        nota.alignment = WD_ALIGN_PARAGRAPH.CENTER
        nota.paragraph_format.space_before = Pt(70)
        corrida = nota.add_run(
            "Documento editable. Puede cambiar cualquier foto haciendo clic derecho "
            "sobre ella y eligiendo «Reemplazar imagen».\n"
            "Para obtener el PDF: Archivo › Descargar › Documento PDF (.pdf)."
        )
        corrida.font.size = Pt(8.5)
        corrida.font.italic = True
        corrida.font.color.rgb = GRIS_TEXTO

        doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    def _indice(self) -> None:
        doc = self.documento

        titulo = doc.add_heading("Índice de categorías", level=1)
        titulo.paragraph_format.space_after = Pt(2)
        _marcador(titulo, ANCLA_INDICE, self._siguiente_id())

        ayuda = doc.add_paragraph()
        ayuda.paragraph_format.space_after = Pt(12)
        corrida = ayuda.add_run(
            "Toque una categoría para saltar a sus productos. "
            "El número de la derecha es su página."
        )
        corrida.font.size = Pt(9)
        corrida.font.color.rgb = GRIS_TEXTO

        # Dos columnas de fichas: cada ficha lleva icono, nombre, cantidad de
        # productos y el número de página, que se calcula solo al paginar.
        columnas = 2
        filas = -(-len(self.categorias) // columnas)
        tabla = doc.add_table(rows=filas, cols=columnas)
        _sin_bordes(tabla)

        for posicion, categoria in enumerate(self.categorias):
            celda = tabla.cell(posicion % filas, posicion // filas)
            _margenes_celda(celda, arriba=40, abajo=40, izq=0, der=120)
            self._ficha_indice(celda, categoria)

        _fijar_anchos(tabla, [Cm(self.ANCHO_UTIL_CM / columnas)] * columnas)
        doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    def _ficha_indice(self, celda, categoria: Categoria) -> None:
        parrafo = celda.paragraphs[0]
        parrafo.paragraph_format.space_after = Pt(3)
        _borde_inferior(parrafo, "E6E0D6", grosor=6)

        icono = self._icono_png(categoria, "#" + SELLO_HEX)
        if icono is not None:
            try:
                parrafo.add_run().add_picture(str(icono), width=Cm(0.42))
                parrafo.add_run("  ")
            except Exception as error:  # un icono no debe romper el catálogo
                log.debug("Icono no insertado: %s", error)

        _enlace_interno(parrafo, categoria.nombre, categoria.ancla,
                        negrita=True, tamano=10.5)

        detalle = parrafo.add_run(f"   {len(categoria.productos)}")
        detalle.font.size = Pt(8)
        detalle.font.color.rgb = GRIS_TEXTO

        # Tabulador a la derecha para alinear los números de página.
        parrafo.paragraph_format.tab_stops.add_tab_stop(
            Cm(self.ANCHO_UTIL_CM / 2 - 0.9), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS
        )
        parrafo.add_run("\t").font.size = Pt(9)
        corrida = _campo(parrafo, f' PAGEREF {categoria.ancla} \\h ', "—")
        corrida.font.size = Pt(9)
        corrida.font.bold = True
        corrida.font.color.rgb = SELLO

    def _encabezado_tabla(self, tabla) -> None:
        fila = tabla.rows[0]
        for celda, columna in zip(fila.cells, self.columnas):
            celda.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            _sombrear(celda, SELLO_HEX)
            _margenes_celda(celda, arriba=90, abajo=90, izq=110, der=110)
            parrafo = celda.paragraphs[0]
            parrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER
            corrida = parrafo.add_run(columna.etiqueta)
            corrida.font.bold = True
            corrida.font.size = Pt(8)
            corrida.font.color.rgb = BLANCO
        _repetir_encabezado(fila)

    #: ancho útil de una página carta con los márgenes de este documento
    ANCHO_UTIL_CM = 17.2

    def _fila_producto(self, tabla, producto: Producto) -> None:
        fila = tabla.add_row()
        for celda, columna in zip(fila.cells, self.columnas):
            celda.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            _margenes_celda(celda, arriba=80, abajo=80, izq=110, der=110)
            parrafo = celda.paragraphs[0]

            if columna.clase == "foto":
                self._pintar_foto(parrafo, producto)
                continue

            if columna.clase == "descripcion":
                corrida = parrafo.add_run(producto.titulo)
                corrida.font.bold = True
                corrida.font.size = Pt(9.5)
                continue

            texto = columna.valor(producto)
            if columna.clase == "numero":
                parrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER
            elif columna.clase == "moneda":
                parrafo.alignment = (WD_ALIGN_PARAGRAPH.CENTER if texto == "—"
                                     else WD_ALIGN_PARAGRAPH.RIGHT)
            corrida = parrafo.add_run(texto)
            corrida.font.size = Pt(columna.tamano)
            corrida.font.bold = columna.negrita
            if columna.destacado:
                corrida.font.color.rgb = ORO
            elif texto == "—":
                corrida.font.color.rgb = GRIS_TEXTO

    def _pintar_foto(self, parrafo, producto: Producto) -> None:
        parrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if producto.imagen and Path(producto.imagen).exists():
            try:
                ancho, alto = self._encajar(producto.imagen)
                parrafo.add_run().add_picture(producto.imagen, width=ancho, height=alto)
                return
            except Exception as error:  # imagen corrupta: no debe abortar el catálogo
                log.warning("No se pudo insertar %s: %s", producto.imagen, error)
        self._marca_sin_foto(parrafo)

    def _encajar(self, ruta: str) -> tuple[Cm, Cm]:
        """Escala la imagen para que quepa en la caja sin deformarla.

        Sin acotar también el alto, una foto vertical estira la fila hasta el
        doble y descuadra la página.
        """
        with Image.open(ruta) as imagen:
            ancho_px, alto_px = imagen.size

        caja = self.ancho_imagen_cm
        escala = min(caja / ancho_px, caja / alto_px)
        return Cm(ancho_px * escala), Cm(alto_px * escala)

    @staticmethod
    def _marca_sin_foto(parrafo) -> None:
        corrida = parrafo.add_run("[ foto ]")
        corrida.font.size = Pt(7)
        corrida.font.color.rgb = RGBColor(0xC9, 0xC1, 0xB6)

    def _categoria(self, categoria: Categoria) -> None:
        doc = self.documento

        titulo = doc.add_heading("", level=1)
        titulo.paragraph_format.space_after = Pt(3)
        _marcador(titulo, categoria.ancla, self._siguiente_id())

        icono = self._icono_png(categoria, "#" + SELLO_HEX)
        if icono is not None:
            try:
                titulo.add_run().add_picture(str(icono), width=Cm(0.72))
                titulo.add_run("  ")
            except Exception as error:
                log.debug("Icono no insertado: %s", error)

        corrida = titulo.add_run(categoria.nombre)
        corrida.font.name = "Georgia"
        corrida.font.size = Pt(21)
        corrida.font.color.rgb = TINTA

        familia = self._iconos.get(categoria.nombre)
        linea = doc.add_paragraph()
        linea.paragraph_format.space_after = Pt(9)
        _borde_inferior(linea, SELLO_HEX, grosor=16)
        partes = [f"{len(categoria.productos)} productos"]
        if familia is not None:
            partes.append(familia.etiqueta)
        if categoria.proveedor_principal and categoria.proveedor_principal != categoria.nombre:
            partes.append(categoria.proveedor_principal)
        corrida = linea.add_run("   ·   ".join(partes))
        corrida.font.size = Pt(8.5)
        corrida.font.color.rgb = GRIS_TEXTO

        tabla = doc.add_table(rows=1, cols=len(self.columnas))
        tabla.style = "Table Grid"
        self._encabezado_tabla(tabla)

        for numero, producto in enumerate(categoria.productos):
            self._fila_producto(tabla, producto)
            _no_partir(tabla.rows[-1])
            _altura_minima(tabla.rows[-1],
                           Cm(self.ancho_imagen_cm + 0.3) if self.hay_imagenes else Cm(0.95))
            if numero % 2 == 1:
                for celda in tabla.rows[-1].cells:
                    _sombrear(celda, GRIS_HEX)

        _fijar_anchos(tabla, [c.ancho for c in self.columnas])

        volver = doc.add_paragraph()
        volver.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        volver.paragraph_format.space_before = Pt(6)
        _enlace_interno(volver, "↑ Volver al índice", ANCLA_INDICE, tamano=9)

        doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    def _siguiente_id(self) -> int:
        self._id_marcador += 1
        return self._id_marcador

    # -- API ------------------------------------------------------------------

    def construir(self, destino: str | Path) -> Path:
        self._configurar_pagina()
        self._pie_de_pagina()
        self._portada()
        self._indice()

        for numero, categoria in enumerate(self.categorias, start=1):
            log.info("Escribiendo categoría %d/%d: %s (%d productos)",
                     numero, len(self.categorias), categoria.nombre,
                     len(categoria.productos))
            self._categoria(categoria)

        destino = Path(destino)
        destino.parent.mkdir(parents=True, exist_ok=True)
        self.documento.save(destino)
        return destino
