"""Búsqueda y descarga automática de imágenes de producto.

El proceso tiene tres pasos y todos ellos guardan resultado en disco, de modo
que una segunda ejecución sólo trabaja sobre lo que falta:

1. **Gemini** convierte la descripción abreviada del Excel en un término de
   búsqueda legible. ``"COL. POUCH MANZANA POLLY 100G"`` de la marca HEINZ pasa
   a ``"Heinz Polly compota pouch manzana 100g"``, que es lo que realmente
   encuentra fotos del producto.
2. **Google Programmable Search** busca ese término en el índice de imágenes y
   devuelve candidatas.
3. La imagen se descarga, se recorta a un tamaño razonable y se guarda en la
   carpeta de caché.

Si no hay credenciales configuradas el módulo no falla: devuelve productos sin
imagen y el documento se genera igual, dejando el hueco para que el cliente
pegue la suya.
"""

from __future__ import annotations

import base64
import io
import json
import logging
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

import requests
from PIL import Image

from .modelos import Producto

log = logging.getLogger(__name__)

_API_GEMINI = "https://generativelanguage.googleapis.com/v1beta/models"
_API_BUSQUEDA = "https://www.googleapis.com/customsearch/v1"

_INSTRUCCION = """Eres un asistente de catálogo de productos de consumo masivo en Venezuela.
Recibes descripciones abreviadas de un sistema de inventario y devuelves, para cada una,
el término de búsqueda que mejor encuentra una FOTO REAL del empaque de ese producto.

Reglas:
- Escribe la marca completa primero.
- Expande las abreviaturas (COL. = compota, SPP = salsa para pasta, DEO AER = desodorante
  en aerosol, ACOND = acondicionador, JAB = jabón, TOALL HUM = toallas húmedas, UF = ultrafina).
- Conserva el tamaño o presentación (100g, 500ml, 1X48UND).
- Elimina cantidades por bulto entre paréntesis, códigos y siglas internas.
- No inventes productos que no estén en la descripción.
- Responde SOLO un array JSON de objetos {"id": <id recibido>, "termino": "<texto>"}."""

_PROMPT_IMAGEN = (
    "Fotografía de producto de catálogo comercial: {termino}. "
    "Empaque completo y centrado sobre fondo blanco liso, iluminación de estudio "
    "suave, sin texto añadido, sin marcas de agua, sin personas."
)


@dataclass
class ConfiguracionImagenes:
    """Credenciales y parámetros del proceso de imágenes."""

    api_key_gemini: Optional[str] = None
    api_key_busqueda: Optional[str] = None
    motor_busqueda: Optional[str] = None  # cx del Programmable Search Engine
    modelo_texto: str = "gemini-2.5-flash"
    modelo_imagen: str = "gemini-2.5-flash-image"
    carpeta: Path = Path("datos/imagenes")
    ancho_max: int = 600
    generar_faltantes: bool = False
    pausa: float = 0.3  # segundos entre llamadas, para no agotar la cuota

    @classmethod
    def desde_entorno(cls, **extra) -> "ConfiguracionImagenes":
        return cls(
            api_key_gemini=os.environ.get("GEMINI_API_KEY"),
            api_key_busqueda=os.environ.get("GOOGLE_SEARCH_API_KEY"),
            motor_busqueda=os.environ.get("GOOGLE_SEARCH_CX"),
            **extra,
        )

    @property
    def puede_buscar(self) -> bool:
        return bool(self.api_key_busqueda and self.motor_busqueda)

    @property
    def puede_usar_gemini(self) -> bool:
        return bool(self.api_key_gemini)


class _Indice:
    """Registro en disco de qué se buscó y con qué resultado."""

    def __init__(self, ruta: Path) -> None:
        self.ruta = ruta
        self.datos: dict[str, dict] = {}
        if ruta.exists():
            try:
                self.datos = json.loads(ruta.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                log.warning("Índice de imágenes corrupto, se regenera: %s", ruta)

    def get(self, clave: str) -> dict:
        return self.datos.get(clave, {})

    def set(self, clave: str, **campos) -> None:
        self.datos.setdefault(clave, {}).update(campos)

    def guardar(self) -> None:
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self.ruta.write_text(
            json.dumps(self.datos, ensure_ascii=False, indent=2), encoding="utf-8"
        )


def _termino_basico(producto: Producto) -> str:
    """Término de reserva cuando Gemini no está disponible."""
    texto = re.sub(r"\(.*?\)", " ", producto.descripcion)
    texto = re.sub(r"\b\d+X\d+\s*UN[ID]*\b", " ", texto, flags=re.IGNORECASE)
    texto = re.sub(r"\s+", " ", texto).strip()
    marca = producto.marca.title()
    if marca.lower() not in texto.lower():
        texto = f"{marca} {texto}"
    return texto.title()


def _llamar_gemini(cfg: ConfiguracionImagenes, modelo: str, cuerpo: dict) -> dict:
    url = f"{_API_GEMINI}/{modelo}:generateContent"
    for intento in range(4):
        try:
            respuesta = requests.post(
                url,
                params={"key": cfg.api_key_gemini},
                json=cuerpo,
                timeout=120,
            )
            if respuesta.status_code == 429 or respuesta.status_code >= 500:
                espera = 2 ** intento
                log.warning("Gemini respondió %s; reintento en %ss",
                            respuesta.status_code, espera)
                time.sleep(espera)
                continue
            respuesta.raise_for_status()
            return respuesta.json()
        except requests.RequestException as error:
            if intento == 3:
                raise
            log.warning("Fallo de red con Gemini (%s); reintento", error)
            time.sleep(2 ** intento)
    return {}


def _texto_de_respuesta(respuesta: dict) -> str:
    partes = (
        respuesta.get("candidates", [{}])[0]
        .get("content", {})
        .get("parts", [])
    )
    return "".join(p.get("text", "") for p in partes)


def generar_terminos(productos: list[Producto], cfg: ConfiguracionImagenes,
                     indice: _Indice, tamano_lote: int = 40) -> dict[str, str]:
    """Devuelve, por clave de producto, el término con el que buscar su imagen."""
    terminos: dict[str, str] = {}
    pendientes: list[Producto] = []

    for producto in productos:
        guardado = indice.get(producto.clave_imagen).get("termino")
        if guardado:
            terminos[producto.clave_imagen] = guardado
        else:
            pendientes.append(producto)

    if not pendientes:
        return terminos

    if not cfg.puede_usar_gemini:
        log.info("Sin GEMINI_API_KEY: se usan términos derivados de la descripción.")
        for producto in pendientes:
            termino = _termino_basico(producto)
            terminos[producto.clave_imagen] = termino
            indice.set(producto.clave_imagen, termino=termino, origen_termino="local")
        return terminos

    log.info("Normalizando %d descripciones con %s", len(pendientes), cfg.modelo_texto)
    for inicio in range(0, len(pendientes), tamano_lote):
        lote = pendientes[inicio:inicio + tamano_lote]
        entrada = [
            {"id": p.clave_imagen, "marca": p.marca, "descripcion": p.descripcion}
            for p in lote
        ]
        cuerpo = {
            "systemInstruction": {"parts": [{"text": _INSTRUCCION}]},
            "contents": [{"parts": [{"text": json.dumps(entrada, ensure_ascii=False)}]}],
            "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
        }
        try:
            crudo = _texto_de_respuesta(_llamar_gemini(cfg, cfg.modelo_texto, cuerpo))
            respuestas = json.loads(crudo)
            mapa = {r["id"]: r["termino"] for r in respuestas if r.get("termino")}
        except (requests.RequestException, json.JSONDecodeError, KeyError, IndexError) as error:
            log.warning("Lote %d sin respuesta útil de Gemini (%s); se usa el término local",
                        inicio // tamano_lote + 1, error)
            mapa = {}

        for producto in lote:
            termino = mapa.get(producto.clave_imagen) or _termino_basico(producto)
            origen = "gemini" if producto.clave_imagen in mapa else "local"
            terminos[producto.clave_imagen] = termino
            indice.set(producto.clave_imagen, termino=termino, origen_termino=origen)

        indice.guardar()
        time.sleep(cfg.pausa)

    return terminos


def _buscar_urls(cfg: ConfiguracionImagenes, termino: str) -> list[str]:
    for intento in range(3):
        try:
            respuesta = requests.get(
                _API_BUSQUEDA,
                params={
                    "key": cfg.api_key_busqueda,
                    "cx": cfg.motor_busqueda,
                    "q": termino,
                    "searchType": "image",
                    "num": 5,
                    "safe": "active",
                    "imgSize": "medium",
                },
                timeout=30,
            )
            if respuesta.status_code == 429:
                log.warning("Cuota de Custom Search agotada o excedida por minuto.")
                time.sleep(2 ** intento * 5)
                continue
            respuesta.raise_for_status()
            return [item["link"] for item in respuesta.json().get("items", [])]
        except requests.RequestException as error:
            if intento == 2:
                log.warning("Búsqueda fallida para %r: %s", termino, error)
                return []
            time.sleep(2 ** intento)
    return []


def _descargar_y_normalizar(url: str, destino: Path, ancho_max: int) -> bool:
    """Descarga la imagen y la guarda como JPEG con ancho acotado."""
    try:
        respuesta = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
        respuesta.raise_for_status()
        imagen = Image.open(io.BytesIO(respuesta.content))
        imagen.load()
    except (requests.RequestException, OSError, Image.DecompressionBombError) as error:
        log.debug("No se pudo usar %s: %s", url, error)
        return False

    if imagen.width < 80 or imagen.height < 80:
        return False

    if imagen.mode in ("RGBA", "LA", "P"):
        fondo = Image.new("RGB", imagen.size, "white")
        imagen = imagen.convert("RGBA")
        fondo.paste(imagen, mask=imagen.split()[-1])
        imagen = fondo
    else:
        imagen = imagen.convert("RGB")

    if imagen.width > ancho_max:
        alto = round(imagen.height * ancho_max / imagen.width)
        imagen = imagen.resize((ancho_max, alto), Image.LANCZOS)

    destino.parent.mkdir(parents=True, exist_ok=True)
    imagen.save(destino, "JPEG", quality=85, optimize=True)
    return True


def _generar_con_gemini(cfg: ConfiguracionImagenes, termino: str, destino: Path) -> bool:
    """Último recurso: una imagen ilustrativa generada, no una foto real."""
    cuerpo = {
        "contents": [{"parts": [{"text": _PROMPT_IMAGEN.format(termino=termino)}]}],
    }
    try:
        respuesta = _llamar_gemini(cfg, cfg.modelo_imagen, cuerpo)
        for parte in respuesta["candidates"][0]["content"]["parts"]:
            datos = parte.get("inlineData", {}).get("data")
            if not datos:
                continue
            imagen = Image.open(io.BytesIO(base64.b64decode(datos))).convert("RGB")
            if imagen.width > cfg.ancho_max:
                alto = round(imagen.height * cfg.ancho_max / imagen.width)
                imagen = imagen.resize((cfg.ancho_max, alto), Image.LANCZOS)
            destino.parent.mkdir(parents=True, exist_ok=True)
            imagen.save(destino, "JPEG", quality=85, optimize=True)
            return True
    except (requests.RequestException, KeyError, IndexError, OSError, ValueError) as error:
        log.debug("Generación fallida para %r: %s", termino, error)
    return False


def resolver_imagenes(productos: Iterable[Producto],
                      cfg: ConfiguracionImagenes) -> dict[str, int]:
    """Asigna a cada producto la ruta de su imagen. Devuelve un resumen."""
    productos = list(productos)
    cfg.carpeta.mkdir(parents=True, exist_ok=True)
    indice = _Indice(cfg.carpeta / "_indice.json")
    resumen = {"en_cache": 0, "descargadas": 0, "generadas": 0, "sin_imagen": 0}

    terminos = generar_terminos(productos, cfg, indice)

    for numero, producto in enumerate(productos, start=1):
        destino = cfg.carpeta / f"{producto.clave_imagen}.jpg"

        if destino.exists():
            producto.imagen = str(destino)
            resumen["en_cache"] += 1
            continue

        termino = terminos.get(producto.clave_imagen) or _termino_basico(producto)
        registro = indice.get(producto.clave_imagen)

        # No reintentar en cada ejecución los términos que ya se agotaron.
        if registro.get("estado") == "sin_resultados" and not cfg.generar_faltantes:
            resumen["sin_imagen"] += 1
            continue

        conseguida = False
        if cfg.puede_buscar:
            log.info("[%d/%d] Buscando: %s", numero, len(productos), termino)
            for url in _buscar_urls(cfg, termino):
                if _descargar_y_normalizar(url, destino, cfg.ancho_max):
                    indice.set(producto.clave_imagen, estado="descargada", url=url)
                    resumen["descargadas"] += 1
                    conseguida = True
                    break
            time.sleep(cfg.pausa)

        if not conseguida and cfg.generar_faltantes and cfg.puede_usar_gemini:
            log.info("[%d/%d] Generando imagen ilustrativa: %s",
                     numero, len(productos), termino)
            if _generar_con_gemini(cfg, termino, destino):
                indice.set(producto.clave_imagen, estado="generada")
                resumen["generadas"] += 1
                conseguida = True

        if conseguida:
            producto.imagen = str(destino)
        else:
            indice.set(producto.clave_imagen, estado="sin_resultados")
            resumen["sin_imagen"] += 1

        if numero % 25 == 0:
            indice.guardar()

    indice.guardar()
    return resumen
