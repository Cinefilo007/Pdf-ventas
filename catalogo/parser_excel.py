"""Lectura y normalización de la lista de precios en Excel.

El archivo de origen es un volcado de PDF a Excel: cada hoja tiene un número de
columnas distinto, los encabezados se repiten en mitad de la tabla y varios
campos llegan fusionados dentro de una misma celda (por ejemplo
``"HEINZ_15228            24"`` o ``"2628          0601030010546"``).

En vez de confiar en la posición de las columnas, el parser aplana cada fila a
una lista de tokens y los clasifica por su forma: la descripción es el token con
más letras, a su derecha quedan stock y precios, y a su izquierda código, modelo
y cantidad por bulto.
"""

from __future__ import annotations

import re
from typing import Iterable, Optional

import openpyxl

from .modelos import Categoria, Producto

# Separador de campos fusionados: tres o más espacios. Se elige ese umbral
# porque las descripciones reales contienen a lo sumo dos espacios seguidos
# (p. ej. "GEL. LIMON 132  g.").
_SEPARADOR = re.compile(r"\s{3,}")

# Palabras que sólo aparecen en filas de encabezado.
_ETIQUETAS = {
    "cambio", "codigo", "código", "modelo", "descripcion", "descripción",
    "stock", "cantidad", "bulto", "precio", "precio unit", "precio bulto",
    "detal", "mayor", "unit", "us $", "detal us $", "mayor us $",
    "precio unit detal us $", "precio bulto detal us $",
    "precio unit mayor us $", "precio bulto mayor us $",
    "cambio codigo", "cantidad bulto", "cambio     codigo",
}

# Indicios de que una línea nombra a la empresa proveedora y no a la marca.
_PATRON_PROVEEDOR = re.compile(
    r"(\bC\.?A\b|\bS\.?A\b|\bS\.?C\.?A\b|\bCIA\b|\bC\.A\.|"
    r"INDUSTRIA|DISTRIBUIDORA|INVERSIONES|ALIMENTOS|CHOCOLATES|PAPELES|"
    r"GALLETERA|GRANOS|SUCESORA|VENEZOLANA|PEPSICO|OFERTAS)",
    re.IGNORECASE,
)

_NUM_ENTERO = re.compile(r"^\d{1,7}$")
_NUM_DECIMAL = re.compile(r"^\d{1,7}[.,]\d{1,3}$")


def _es_etiqueta(token: str) -> bool:
    limpio = re.sub(r"\s+", " ", token).strip().lower()
    if limpio in _ETIQUETAS:
        return True
    # Encabezados de varias columnas pegados en una sola celda.
    palabras = set(re.split(r"[\s/]+", limpio))
    return len(palabras) >= 2 and palabras <= {
        "cambio", "codigo", "código", "modelo", "descripción", "descripcion",
        "stock", "cantidad", "bulto", "precio", "unit", "detal", "mayor",
        "us", "$",
    }


def _letras(token: str) -> int:
    return sum(1 for c in token if c.isalpha())


def _puntuacion_descripcion(token: str) -> int:
    """Cuánto se parece un token a la descripción de un producto.

    Contar sólo letras no basta: ``"HEINZ_15353"`` y ``"FLAN 46  g."`` tienen
    las mismas cinco letras. Lo que separa a una descripción de un código de
    modelo es que la descripción son varias palabras, así que cada espacio pesa.
    """
    return _letras(token) + 5 * token.count(" ")


def _a_decimal(token: str) -> Optional[float]:
    if _NUM_DECIMAL.match(token) or _NUM_ENTERO.match(token):
        try:
            return float(token.replace(",", "."))
        except ValueError:
            return None
    return None


def _tokenizar(fila: Iterable) -> list[str]:
    """Aplana una fila a tokens, partiendo celdas con campos fusionados."""
    tokens: list[str] = []
    for celda in fila:
        if celda is None:
            continue
        texto = str(celda).strip()
        if not texto:
            continue
        for linea in texto.split("\n"):
            for parte in _SEPARADOR.split(linea):
                parte = parte.strip()
                if parte:
                    tokens.append(parte)
    return tokens


def _nombres_de_seccion(fila: Iterable) -> list[str]:
    """Nombres de proveedor/marca presentes en una fila, en orden de lectura.

    El volcado deja estos nombres tanto en filas propias (``"DEL MONTE"``) como
    pegados a un encabezado (``"Cambio     Codigo\\nSEDAL"``) o apilados en una
    misma celda (``"DIMASSI\\nALEA"``).
    """
    nombres: list[str] = []
    for celda in fila:
        if celda is None:
            continue
        for linea in str(celda).split("\n"):
            linea = re.sub(r"\s{2,}", " ", linea).strip()
            if (linea and not _es_etiqueta(linea) and _letras(linea) >= 3
                    and not any(c.isdigit() for c in linea)):
                nombres.append(linea)
    return nombres


def _clasificar_fila(tokens: list[str]) -> str:
    """Devuelve 'encabezado', 'seccion', 'producto' o 'ignorar'."""
    if not tokens:
        return "ignorar"

    etiquetas = sum(1 for t in tokens if _es_etiqueta(t))
    utiles = [t for t in tokens if not _es_etiqueta(t)]

    # Fila de encabezado: mayoría de tokens son rótulos de columna y no hay
    # ninguna descripción de producto acompañándolos.
    if etiquetas >= 1 and not any(_letras(t) >= 6 and any(c.isdigit() for c in t) or _letras(t) >= 10 for t in utiles):
        return "encabezado"

    if not utiles:
        return "ignorar"

    hay_numeros = any(_a_decimal(t) is not None for t in utiles)
    descripcion = max(utiles, key=_puntuacion_descripcion)

    if _letras(descripcion) >= 5 and hay_numeros:
        return "producto"
    if _letras(descripcion) >= 2 and not hay_numeros:
        return "seccion"
    return "ignorar"


def _parsear_producto(tokens: list[str], proveedor: str, marca: str,
                      hoja: str, fila: int) -> Optional[Producto]:
    utiles = [t for t in tokens if not _es_etiqueta(t)]
    if not utiles:
        return None

    idx = max(range(len(utiles)), key=lambda i: _puntuacion_descripcion(utiles[i]))
    descripcion = re.sub(r"\s+", " ", utiles[idx]).strip()
    izquierda = utiles[:idx]
    derecha = [t for t in utiles[idx + 1:] if _a_decimal(t) is not None]

    # A la derecha de la descripción: stock, precio unitario y precio por bulto
    # al detal, y opcionalmente los dos precios al mayor.
    stock = int(float(derecha[0].replace(",", "."))) if derecha else None
    numeros = [_a_decimal(t) for t in derecha[1:]]
    numeros += [None] * (4 - len(numeros))
    p_unit_detal, p_bulto_detal, p_unit_mayor, p_bulto_mayor = numeros[:4]

    # A la izquierda: código, modelo y cantidad por bulto. La cantidad por bulto
    # es el último token cuando es un entero pequeño y hay al menos dos tokens.
    codigo, modelo, cantidad_bulto = "", "", None
    if izquierda:
        resto = list(izquierda)
        if len(resto) >= 2 and _NUM_ENTERO.match(resto[-1]) and int(resto[-1]) <= 999:
            cantidad_bulto = int(resto.pop())
        if resto:
            codigo = resto.pop(0)
        # Lo que quede es el modelo; se descarta la marca si el volcado la
        # arrastró hasta aquí.
        resto = [t for t in resto if t.upper() != marca.upper()]
        modelo = " ".join(resto)

    if not descripcion or _letras(descripcion) < 5:
        return None

    return Producto(
        proveedor=proveedor,
        marca=marca,
        codigo=codigo,
        modelo=modelo,
        cantidad_bulto=cantidad_bulto,
        descripcion=descripcion,
        stock=stock,
        precio_unit_detal=p_unit_detal,
        precio_bulto_detal=p_bulto_detal,
        precio_unit_mayor=p_unit_mayor,
        precio_bulto_mayor=p_bulto_mayor,
        hoja=hoja,
        fila=fila,
    )


class _Contexto:
    """Proveedor y marca vigentes mientras se recorren las filas."""

    def __init__(self) -> None:
        self.proveedor = ""
        self.marca = ""
        # Último nombre visto si desde entonces no ha aparecido ningún producto.
        # Sirve para resolver el par proveedor/marca cuando el volcado los pone
        # en dos filas seguidas ("Kellogg´s" y luego "KELLOGGS").
        self.pendiente: Optional[str] = None

    def registrar(self, nombres: list[str]) -> None:
        if not nombres:
            return

        if len(nombres) >= 2:
            self.proveedor, self.marca = nombres[0], nombres[-1]
            self.pendiente = nombres[-1]
            return

        nombre = nombres[0]
        if self.pendiente is not None and self.pendiente != nombre:
            self.proveedor = self.pendiente
        elif _PATRON_PROVEEDOR.search(nombre) or not self.proveedor:
            self.proveedor = nombre
        self.marca = nombre
        self.pendiente = nombre

    def confirmar_producto(self) -> None:
        self.pendiente = None


def leer_productos(ruta_excel: str) -> list[Producto]:
    """Extrae todos los productos del libro de Excel."""
    libro = openpyxl.load_workbook(ruta_excel, data_only=True, read_only=True)
    productos: list[Producto] = []
    contexto = _Contexto()

    for hoja in libro.worksheets:
        for numero, fila in enumerate(hoja.iter_rows(values_only=True), start=1):
            tokens = _tokenizar(fila)
            tipo = _clasificar_fila(tokens)

            if tipo == "ignorar":
                continue

            if tipo in ("encabezado", "seccion"):
                contexto.registrar(_nombres_de_seccion(fila))
                continue

            producto = _parsear_producto(
                tokens, contexto.proveedor, contexto.marca, hoja.title, numero
            )
            if producto is not None:
                productos.append(producto)
                contexto.confirmar_producto()

    libro.close()
    return productos


def agrupar_por_categoria(productos: Iterable[Producto],
                          alias: Optional[dict[str, str]] = None) -> list[Categoria]:
    """Agrupa por marca, que es la categoría que ve el cliente.

    ``alias`` permite renombrar o fusionar categorías sin tocar el Excel; se
    carga desde ``configuracion/categorias.json``.
    """
    alias = {k.upper(): v for k, v in (alias or {}).items()}
    categorias: dict[str, Categoria] = {}
    for producto in productos:
        nombre = producto.marca or producto.proveedor or "SIN CATEGORÍA"
        nombre = alias.get(nombre.upper(), nombre)
        producto.marca = nombre
        categoria = categorias.setdefault(nombre, Categoria(nombre=nombre))
        if producto.proveedor:
            categoria.proveedores.add(producto.proveedor)
        categoria.productos.append(producto)

    for categoria in categorias.values():
        categoria.productos.sort(key=lambda p: p.descripcion)

    return sorted(categorias.values(), key=lambda c: c.nombre)
