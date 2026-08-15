"""Iconos de categoría, dibujados como línea fina.

Cada icono existe en dos formas porque los dos medios del catálogo son
distintos: SVG para la página web, donde escala sin perder nitidez, y un
dibujo con Pillow para el documento de Word, que sólo admite mapas de bits.

La categoría se clasifica por palabras clave de su nombre y de las
descripciones de sus productos, así que una marca nueva recibe un icono
razonable sin tener que registrarla a mano.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Optional

from PIL import Image, ImageDraw

log = logging.getLogger(__name__)

#: Lienzo de referencia de los dibujos: todo se define sobre una caja de 24×24.
_LADO = 24


@dataclass(frozen=True)
class Icono:
    clave: str
    etiqueta: str
    #: Contenido interior de un <svg viewBox="0 0 24 24">
    svg: str
    #: Dibuja el icono sobre un lienzo cuadrado ya escalado
    trazar: Callable[[ImageDraw.ImageDraw, float, str, float], None]


def _e(dibujo, caja, color, grosor, x0, y0, x1, y1):
    """Elipse en coordenadas de 24×24."""
    k = caja / _LADO
    dibujo.ellipse([x0 * k, y0 * k, x1 * k, y1 * k], outline=color, width=int(grosor))


def _r(dibujo, caja, color, grosor, x0, y0, x1, y1, radio=0):
    k = caja / _LADO
    puntos = [x0 * k, y0 * k, x1 * k, y1 * k]
    if radio:
        dibujo.rounded_rectangle(puntos, radius=radio * k, outline=color, width=int(grosor))
    else:
        dibujo.rectangle(puntos, outline=color, width=int(grosor))


def _l(dibujo, caja, color, grosor, *puntos):
    k = caja / _LADO
    dibujo.line([p * k for p in puntos], fill=color, width=int(grosor), joint="curve")


# --------------------------------------------------------------------------
# Definición de cada icono
# --------------------------------------------------------------------------

def _lata(d, c, col, g):
    _e(d, c, col, g, 6, 2.5, 18, 6.5)
    _l(d, c, col, g, 6, 4.5, 6, 19.5)
    _l(d, c, col, g, 18, 4.5, 18, 19.5)
    _e(d, c, col, g, 6, 17.5, 18, 21.5)


def _botella(d, c, col, g):
    _l(d, c, col, g, 10, 2, 14, 2)
    _l(d, c, col, g, 10, 2, 10, 7)
    _l(d, c, col, g, 14, 2, 14, 7)
    _r(d, c, col, g, 7, 7, 17, 22, radio=3)


def _carton(d, c, col, g):
    _l(d, c, col, g, 6, 8, 12, 3, 18, 8, 18, 21, 6, 21, 6, 8)
    _l(d, c, col, g, 6, 8, 18, 8)


def _galleta(d, c, col, g):
    _e(d, c, col, g, 3, 3, 21, 21)
    for x, y in ((9, 9), (14, 8), (11, 14), (16, 15)):
        _e(d, c, col, max(1, g * 0.9), x - 1, y - 1, x + 1, y + 1)


def _tableta(d, c, col, g):
    _r(d, c, col, g, 4, 5, 20, 19, radio=2)
    _l(d, c, col, max(1, g * 0.7), 12, 5, 12, 19)
    _l(d, c, col, max(1, g * 0.7), 4, 12, 20, 12)


def _gota(d, c, col, g):
    # Sólo el contorno: dos lados rectos desde la punta y un arco que los cierra.
    k = c / _LADO
    _l(d, c, col, g, 12, 2.2, 4.6, 13.4)
    _l(d, c, col, g, 12, 2.2, 19.4, 13.4)
    d.arc([4.6 * k, 6.6 * k, 19.4 * k, 20.2 * k], 0, 180, fill=col, width=int(g))


def _frasco(d, c, col, g):
    _r(d, c, col, g, 9, 2, 15, 5, radio=1)
    _l(d, c, col, g, 11.5, 5, 11.5, 7)
    _r(d, c, col, g, 6, 7, 18, 22, radio=2.5)


def _spray(d, c, col, g):
    _l(d, c, col, g, 8, 2, 13, 2, 13, 5)
    _l(d, c, col, g, 15, 3, 18, 3)
    _l(d, c, col, g, 15, 5.5, 18, 5.5)
    _r(d, c, col, g, 7, 5, 15, 22, radio=2)


def _rollo(d, c, col, g):
    _e(d, c, col, g, 4, 3, 20, 8)
    _l(d, c, col, g, 4, 5.5, 4, 18.5)
    _l(d, c, col, g, 20, 5.5, 20, 18.5)
    _e(d, c, col, g, 4, 16, 20, 21)
    _e(d, c, col, max(1, g * 0.8), 10, 4.5, 14, 6.5)


def _bateria(d, c, col, g):
    _r(d, c, col, g, 2, 8, 19, 16, radio=1.5)
    _r(d, c, col, g, 19.5, 10.5, 22, 13.5, radio=0.8)
    _l(d, c, col, max(1, g * 0.8), 6, 10.5, 6, 13.5)
    _l(d, c, col, max(1, g * 0.8), 9.5, 10.5, 9.5, 13.5)


def _biberon(d, c, col, g):
    _l(d, c, col, g, 11, 1.5, 13, 1.5)
    _l(d, c, col, g, 10.5, 1.5, 10.5, 4)
    _l(d, c, col, g, 13.5, 1.5, 13.5, 4)
    _r(d, c, col, g, 8, 4, 16, 6.5, radio=0.8)
    _r(d, c, col, g, 7, 6.5, 17, 22, radio=2.5)
    _l(d, c, col, max(1, g * 0.7), 10, 11, 12, 11)
    _l(d, c, col, max(1, g * 0.7), 10, 15, 12, 15)


def _bol(d, c, col, g):
    k = c / _LADO
    d.arc([3 * k, 6 * k, 21 * k, 21 * k], 0, 180, fill=col, width=int(g))
    _l(d, c, col, g, 3, 13.5, 21, 13.5)
    _l(d, c, col, max(1, g * 0.8), 8, 9, 9.5, 6.5)
    _l(d, c, col, max(1, g * 0.8), 12, 8.5, 12, 5.5)


def _bolsa(d, c, col, g):
    _l(d, c, col, g, 5, 5, 7.5, 3, 10, 5, 12, 3, 14, 5, 16.5, 3, 19, 5)
    _l(d, c, col, g, 5, 5, 5, 21, 19, 21, 19, 5)
    _l(d, c, col, max(1, g * 0.7), 9, 11, 15, 11)
    _l(d, c, col, max(1, g * 0.7), 9, 15, 15, 15)


def _caja(d, c, col, g):
    _l(d, c, col, g, 3, 7, 12, 2.5, 21, 7, 21, 17, 12, 21.5, 3, 17, 3, 7)
    _l(d, c, col, g, 3, 7, 12, 11.5, 21, 7)
    _l(d, c, col, g, 12, 11.5, 12, 21.5)


ICONOS: tuple[Icono, ...] = (
    Icono("lata", "Conservas", '<ellipse cx="12" cy="4.5" rx="6" ry="2"/>'
          '<path d="M6 4.5v15M18 4.5v15"/><ellipse cx="12" cy="19.5" rx="6" ry="2"/>', _lata),
    Icono("botella", "Bebidas", '<path d="M10 2h4M10 2v5M14 2v5"/>'
          '<rect x="7" y="7" width="10" height="15" rx="3"/>', _botella),
    Icono("carton", "Lácteos", '<path d="M6 8l6-5 6 5v13H6V8zM6 8h12"/>', _carton),
    Icono("galleta", "Galletas", '<circle cx="12" cy="12" r="9"/>'
          '<circle cx="9" cy="9" r="1"/><circle cx="14" cy="8" r="1"/>'
          '<circle cx="11" cy="14" r="1"/><circle cx="16" cy="15" r="1"/>', _galleta),
    Icono("tableta", "Chocolates", '<rect x="4" y="5" width="16" height="14" rx="2"/>'
          '<path d="M12 5v14M4 12h16"/>', _tableta),
    Icono("gota", "Higiene",
          '<path d="M12 2.2 4.6 13.4a7.4 7.4 0 0 0 14.8 0z"/>', _gota),
    Icono("frasco", "Cuidado del cabello",
          '<rect x="9" y="2" width="6" height="3" rx="1"/><path d="M11.5 5v2"/>'
          '<rect x="6" y="7" width="12" height="15" rx="2.5"/>', _frasco),
    Icono("spray", "Limpieza", '<path d="M8 2h5v3M15 3h3M15 5.5h3"/>'
          '<rect x="7" y="5" width="8" height="17" rx="2"/>', _spray),
    Icono("rollo", "Papel", '<ellipse cx="12" cy="5.5" rx="8" ry="2.5"/>'
          '<path d="M4 5.5v13M20 5.5v13"/><ellipse cx="12" cy="18.5" rx="8" ry="2.5"/>'
          '<ellipse cx="12" cy="5.5" rx="2" ry="1"/>', _rollo),
    Icono("bateria", "Pilas", '<rect x="2" y="8" width="17" height="8" rx="1.5"/>'
          '<rect x="19.5" y="10.5" width="2.5" height="3" rx=".8"/>'
          '<path d="M6 10.5v3M9.5 10.5v3"/>', _bateria),
    Icono("biberon", "Bebé", '<path d="M11 1.5h2M10.5 1.5V4M13.5 1.5V4"/>'
          '<rect x="8" y="4" width="8" height="2.5" rx=".8"/>'
          '<rect x="7" y="6.5" width="10" height="15.5" rx="2.5"/>'
          '<path d="M10 11h2M10 15h2"/>', _biberon),
    Icono("bol", "Cereales", '<path d="M3 13.5a9 7 0 0 0 18 0"/><path d="M3 13.5h18"/>'
          '<path d="M8 9l1.5-2.5M12 8.5v-3"/>', _bol),
    Icono("bolsa", "Snacks y golosinas", '<path d="M5 5l2.5-2L10 5l2-2 2 2 2.5-2L19 5"/>'
          '<path d="M5 5v16h14V5"/><path d="M9 11h6M9 15h6"/>', _bolsa),
    Icono("caja", "Varios", '<path d="M3 7l9-4.5L21 7v10l-9 4.5L3 17V7z"/>'
          '<path d="M3 7l9 4.5L21 7M12 11.5v10"/>', _caja),
)

_POR_CLAVE = {icono.clave: icono for icono in ICONOS}

# Palabras que delatan a qué familia pertenece un producto. Se buscan como
# fragmento, así que conviene evitar las que viven dentro de otra palabra:
# "rollo" casaría con "DEO ROLLON", que no es papel higiénico.
_PISTAS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("bateria", ("pila", "bateria", "batería", "alcalina", "greencell",
                 "bat alk", "energizer")),
    ("biberon", ("pañal", "panal", "bebe ", "bebé", " bb ", "compota", "col. ",
                 "toallas humedas", "toall hum", "colonia de niñ", "crema protectora")),
    ("rollo", ("papel higienico", "papel higiénico", "servilleta", "papel toalla",
               "rollo de papel")),
    ("spray", ("detergente", "lavaplatos", "limpia vidrios", "suavizante",
               "desengrasante", "cloro", "removedor de oxido", "quitamancha")),
    ("frasco", ("shampoo", "champu", "acondicionador", "crema de peinar",
                "baño de crema", "keratina", "anticaspa", "ristras acondicionador")),
    ("gota", ("desodorante", "jabon", "jabón", "deo aer", "deo rollon", "deo stick",
              "talco", "toalla fem", "toallas ultrapro", "protector diario",
              "protector largo", "locion", "loción", "crema noche", "serum")),
    ("tableta", ("chocolate", "cacao", "bombon", "bombón", "grageado", "crismelo",
                 "chocolat", "flaquito", "choco latte")),
    ("galleta", ("galleta", "maria ", "soda ", "wafer", "oreo", "club social",
                 "belvita", "cracker", "marilu", "brownie", "mordisquito")),
    ("bolsa", ("cotufa", "snack", "doritos", "cheetos", "ruffles", "platanitos",
               "tostitos", "pepito", "chicharron", "papas fritas", "caramelo",
               "gomita", "chupeta", "menticas", "chicle", "buzzy", "arequipe",
               "confite", "mastica")),
    ("bol", ("cereal", "avena", "hojuela", "corn flakes", "zucaritas", "krispis",
             "corn pops", "harina", "caraota", "lenteja", "arroz", "pasta ",
             "fideo", "spaghetti", "semola", "sémola", "arveja", "frijol",
             "garbanzo", "linaza", "cebada")),
    ("carton", ("leche", "lacteo", "lácteo", "yogur", "queso", "mantequilla",
                "chicha", "merengada", "helado", "crema de leche", "uht")),
    ("botella", ("vinagre", "aceite", "refresco", "jugo", "gaseosa", "malta",
                 "agua mineral", "bebida")),
    ("lata", ("lata", "conserva", "guisante", "maiz", "maíz", "atun", "atún",
              "sardina", "tomate", "salsa", "ketchup", "mayonesa", "mostaza",
              "pure ", "puré", "mermelada", "melocoton", "gelatina", "gel.",
              "flan", "pudin")),
)

#: El nombre de la categoría vale más que cualquier producto suelto: una marca
#: reconocible identifica la familia mejor que una descripción aislada.
_PESO_NOMBRE = 40


def clasificar(nombre: str, descripciones: Iterable[str] = ()) -> Icono:
    """Elige el icono que mejor representa a una categoría.

    Se vota entre todos los productos en vez de quedarse con la primera pista:
    una sola mención de «avena» no debe convertir una marca de lácteos en
    cereales.
    """
    def limpio(texto: str) -> str:
        return re.sub(r"\s+", " ", f" {texto.lower()} ")

    puntos: dict[str, int] = {}
    encabezado = limpio(nombre)
    for clave, palabras in _PISTAS:
        if any(palabra in encabezado for palabra in palabras):
            puntos[clave] = puntos.get(clave, 0) + _PESO_NOMBRE

    for descripcion in descripciones:
        texto = limpio(descripcion)
        for clave, palabras in _PISTAS:
            if any(palabra in texto for palabra in palabras):
                puntos[clave] = puntos.get(clave, 0) + 1

    if not puntos:
        return _POR_CLAVE["caja"]

    orden = [clave for clave, _ in _PISTAS]
    mejor = max(puntos, key=lambda c: (puntos[c], -orden.index(c)))
    return _POR_CLAVE[mejor]


def tabla_para_web() -> dict:
    """Todo lo que la aplicación necesita para clasificar por su cuenta.

    Al importar un Excel nuevo pueden aparecer categorías que no existían, y el
    navegador tiene que poder asignarles icono sin volver a Python.
    """
    return {
        "svg": {icono.clave: svg(icono) for icono in ICONOS},
        "etiquetas": {icono.clave: icono.etiqueta for icono in ICONOS},
        "pistas": [[clave, list(palabras)] for clave, palabras in _PISTAS],
        "peso_nombre": _PESO_NOMBRE,
        "reserva": "caja",
    }


def svg(icono: Icono, tamano: int = 22, trazo: float = 1.6,
        clase: str = "icono") -> str:
    """Devuelve el icono como etiqueta ``<svg>`` lista para incrustar."""
    return (
        f'<svg class="{clase}" width="{tamano}" height="{tamano}" viewBox="0 0 24 24" '
        f'fill="none" stroke="currentColor" stroke-width="{trazo}" '
        f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        f'{icono.svg}</svg>'
    )


def png(icono: Icono, destino: Path, *, lado: int = 96, color: str = "#1B3A5C",
        grosor: Optional[float] = None) -> Path:
    """Rasteriza el icono a PNG con fondo transparente, para el .docx."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.exists():
        return destino

    # Se dibuja al cuádruple y se reduce: Pillow no suaviza los bordes al
    # trazar, y sin este paso las líneas salen dentadas.
    escala = 4
    lienzo = lado * escala
    margen = lienzo * 0.08
    imagen = Image.new("RGBA", (lienzo, lienzo), (0, 0, 0, 0))
    dibujo = ImageDraw.Draw(imagen)

    icono.trazar(dibujo, lienzo - 2 * margen, color,
                 grosor if grosor is not None else max(2.0, lienzo / 26))

    imagen = imagen.resize((lado, lado), Image.LANCZOS)
    imagen.save(destino, "PNG")
    return destino
