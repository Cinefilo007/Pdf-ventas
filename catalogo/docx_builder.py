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
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from PIL import Image

from .modelos import Categoria, Producto

log = logging.getLogger(__name__)

AZUL = RGBColor(0x1B, 0x3A, 0x5C)
AZUL_HEX = "1B3A5C"
GRIS_HEX = "F2F4F7"
GRIS_TEXTO = RGBColor(0x6B, 0x72, 0x80)
VERDE = RGBColor(0x0F, 0x7B, 0x3E)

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
    color.set(qn("w:val"), AZUL_HEX)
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


def _numero_de_pagina(parrafo) -> None:
    """Campo PAGE de Word para el pie de página."""
    corrida = parrafo.add_run()
    inicio = OxmlElement("w:fldChar")
    inicio.set(qn("w:fldCharType"), "begin")
    instruccion = OxmlElement("w:instrText")
    instruccion.set(qn("xml:space"), "preserve")
    instruccion.text = "PAGE"
    fin = OxmlElement("w:fldChar")
    fin.set(qn("w:fldCharType"), "end")
    corrida._r.append(inicio)
    corrida._r.append(instruccion)
    corrida._r.append(fin)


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
                 ancho_imagen_cm: float = 2.4) -> None:
        self.categorias = list(categorias)
        self.titulo = titulo
        self.empresa = empresa
        self.subtitulo = subtitulo
        self.fecha = fecha or date.today()
        self.mostrar_stock = mostrar_stock
        self.mostrar_precios = mostrar_precios
        self.ancho_imagen_cm = ancho_imagen_cm
        self.documento = Document()
        self._id_marcador = 1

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

        for nombre, tamano, color in (("Heading 1", 20, AZUL), ("Heading 2", 13, AZUL)):
            estilo = self.documento.styles[nombre]
            estilo.font.name = "Calibri"
            estilo.font.size = Pt(tamano)
            estilo.font.bold = True
            estilo.font.color.rgb = color

    def _pie_de_pagina(self) -> None:
        pie = self.documento.sections[0].footer
        parrafo = pie.paragraphs[0]
        parrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER
        etiqueta = parrafo.add_run(f"{self.empresa or self.titulo}  ·  página ")
        etiqueta.font.size = Pt(8)
        etiqueta.font.color.rgb = GRIS_TEXTO
        _numero_de_pagina(parrafo)
        for corrida in parrafo.runs:
            corrida.font.size = Pt(8)
            corrida.font.color.rgb = GRIS_TEXTO

    # -- secciones ------------------------------------------------------------

    def _portada(self) -> None:
        doc = self.documento

        espacio = doc.add_paragraph()
        espacio.paragraph_format.space_before = Pt(90)

        if self.empresa:
            parrafo = doc.add_paragraph()
            parrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER
            corrida = parrafo.add_run(self.empresa.upper())
            corrida.font.size = Pt(13)
            corrida.font.bold = True
            corrida.font.color.rgb = GRIS_TEXTO

        parrafo = doc.add_paragraph()
        parrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER
        corrida = parrafo.add_run(self.titulo)
        corrida.font.size = Pt(36)
        corrida.font.bold = True
        corrida.font.color.rgb = AZUL

        if self.subtitulo:
            parrafo = doc.add_paragraph()
            parrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER
            corrida = parrafo.add_run(self.subtitulo)
            corrida.font.size = Pt(14)
            corrida.font.color.rgb = GRIS_TEXTO

        parrafo = doc.add_paragraph()
        parrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER
        parrafo.paragraph_format.space_before = Pt(24)
        corrida = parrafo.add_run(
            f"{self.total_productos} productos  ·  {len(self.categorias)} categorías"
        )
        corrida.font.size = Pt(12)
        corrida.font.bold = True

        parrafo = doc.add_paragraph()
        parrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER
        corrida = parrafo.add_run(f"Actualizado al {self.fecha.strftime('%d/%m/%Y')}")
        corrida.font.size = Pt(11)
        corrida.font.color.rgb = GRIS_TEXTO

        nota = doc.add_paragraph()
        nota.alignment = WD_ALIGN_PARAGRAPH.CENTER
        nota.paragraph_format.space_before = Pt(60)
        corrida = nota.add_run(
            "Documento editable. Puede cambiar cualquier foto haciendo clic derecho "
            "sobre ella y eligiendo «Reemplazar imagen».\n"
            "Para obtener el PDF: Archivo › Descargar › Documento PDF (.pdf)."
        )
        corrida.font.size = Pt(9)
        corrida.font.italic = True
        corrida.font.color.rgb = GRIS_TEXTO

        doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    def _indice(self) -> None:
        doc = self.documento

        titulo = doc.add_heading("Índice de categorías", level=1)
        _marcador(titulo, ANCLA_INDICE, self._siguiente_id())

        ayuda = doc.add_paragraph()
        corrida = ayuda.add_run(
            "Haga clic en una categoría para ir directamente a sus productos."
        )
        corrida.font.size = Pt(9.5)
        corrida.font.italic = True
        corrida.font.color.rgb = GRIS_TEXTO

        columnas = 3
        filas = -(-len(self.categorias) // columnas)  # división hacia arriba
        tabla = doc.add_table(rows=filas, cols=columnas)
        tabla.autofit = True

        for posicion, categoria in enumerate(self.categorias):
            celda = tabla.cell(posicion % filas, posicion // filas)
            parrafo = celda.paragraphs[0]
            parrafo.paragraph_format.space_after = Pt(4)
            _enlace_interno(parrafo, categoria.nombre, categoria.ancla,
                            negrita=True, tamano=11)
            detalle = parrafo.add_run(f"  ({len(categoria.productos)})")
            detalle.font.size = Pt(9)
            detalle.font.color.rgb = GRIS_TEXTO

        doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    def _encabezado_tabla(self, tabla) -> None:
        fila = tabla.rows[0]
        for celda, columna in zip(fila.cells, self.columnas):
            celda.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            _sombrear(celda, AZUL_HEX)
            parrafo = celda.paragraphs[0]
            parrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER
            corrida = parrafo.add_run(columna.etiqueta)
            corrida.font.bold = True
            corrida.font.size = Pt(8)
            corrida.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        _repetir_encabezado(fila)

    #: ancho útil de una página carta con los márgenes de este documento
    ANCHO_UTIL_CM = 17.2

    def _fila_producto(self, tabla, producto: Producto) -> None:
        fila = tabla.add_row()
        for celda, columna in zip(fila.cells, self.columnas):
            celda.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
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
                corrida.font.color.rgb = VERDE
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
        corrida.font.size = Pt(7.5)
        corrida.font.color.rgb = RGBColor(0xC0, 0xC4, 0xCC)

    def _categoria(self, categoria: Categoria) -> None:
        doc = self.documento

        titulo = doc.add_heading(categoria.nombre, level=1)
        _marcador(titulo, categoria.ancla, self._siguiente_id())

        linea = doc.add_paragraph()
        linea.paragraph_format.space_after = Pt(8)
        partes = [f"{len(categoria.productos)} productos"]
        if categoria.proveedor_principal and categoria.proveedor_principal != categoria.nombre:
            partes.append(categoria.proveedor_principal)
        corrida = linea.add_run("  ·  ".join(partes))
        corrida.font.size = Pt(9)
        corrida.font.color.rgb = GRIS_TEXTO

        tabla = doc.add_table(rows=1, cols=len(self.columnas))
        tabla.style = "Table Grid"
        self._encabezado_tabla(tabla)

        for numero, producto in enumerate(categoria.productos):
            self._fila_producto(tabla, producto)
            _no_partir(tabla.rows[-1])
            if self.hay_imagenes:
                _altura_minima(tabla.rows[-1], Cm(self.ancho_imagen_cm + 0.3))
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
