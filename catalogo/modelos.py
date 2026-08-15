"""Estructuras de datos del catálogo."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from typing import Optional


def _slug(texto: str) -> str:
    """Convierte un nombre de categoría en un identificador apto para marcador."""
    base = texto.lower()
    for origen, destino in (("á", "a"), ("é", "e"), ("í", "i"), ("ó", "o"),
                            ("ú", "u"), ("ü", "u"), ("ñ", "n")):
        base = base.replace(origen, destino)
    base = re.sub(r"[^a-z0-9]+", "_", base).strip("_")
    return base or "categoria"


@dataclass
class Producto:
    """Una línea de la lista de precios ya normalizada."""

    proveedor: str
    marca: str
    codigo: str
    modelo: str
    cantidad_bulto: Optional[int]
    descripcion: str
    stock: Optional[int]
    precio_unit_detal: Optional[float]
    precio_bulto_detal: Optional[float]
    precio_unit_mayor: Optional[float]
    precio_bulto_mayor: Optional[float]
    hoja: str
    fila: int
    imagen: Optional[str] = None

    @property
    def clave_imagen(self) -> str:
        """Nombre de archivo de la imagen de este producto.

        Se construye con el código, que es único en la lista y no cambia al
        renombrar categorías. Usar la marca haría que cualquier alias nuevo
        invalidara las imágenes ya descargadas.
        """
        if self.codigo:
            return "p" + _slug(self.codigo)[:60]
        return _slug(f"{self.hoja}_{self.fila}_{self.descripcion}")[:80]

    @property
    def titulo(self) -> str:
        return self.descripcion.strip()

    def dict(self) -> dict:
        return asdict(self)


@dataclass
class Categoria:
    """Agrupación de productos que se muestra como sección del catálogo."""

    nombre: str
    proveedores: set[str] = field(default_factory=set)
    productos: list[Producto] = field(default_factory=list)

    @property
    def ancla(self) -> str:
        return "cat_" + _slug(self.nombre)

    @property
    def proveedor_principal(self) -> str:
        if not self.proveedores:
            return ""
        return sorted(self.proveedores)[0]
