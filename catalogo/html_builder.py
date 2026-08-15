"""Construcción del catálogo como aplicación web autocontenida.

Pensada para consultarlo en tablet o teléfono: un solo archivo .html que se
abre con doble clic o desde un enlace, sin Word ni Google Docs. Además de
mostrar el catálogo permite editar los productos, cambiarles la foto y
exportar todo a Excel.

Los productos viajan como JSON dentro del archivo y la vista se dibuja desde
ahí. Esa es la razón de que la página pueda paginar, filtrar y editar sin
recargar: si el HTML estuviera escrito fila por fila, cada cambio obligaría a
regenerar el documento completo.
"""

from __future__ import annotations

import base64
import html
import json
import logging
import mimetypes
from datetime import date
from pathlib import Path
from typing import Optional, Sequence

from . import iconos
from .modelos import Categoria

log = logging.getLogger(__name__)

_RECURSOS = Path(__file__).parent / "web"


def _escapar(texto: Optional[str]) -> str:
    return html.escape(texto or "", quote=True)


def _leer(nombre: str) -> str:
    return (_RECURSOS / nombre).read_text(encoding="utf-8")


def _json_para_script(datos: dict) -> str:
    """Serializa los datos para incrustarlos dentro de una etiqueta <script>.

    Un producto cuya descripción contuviera ``</script>`` cerraría la etiqueta
    antes de tiempo y dejaría la página rota, así que se neutraliza esa
    secuencia; ``<\\/`` sigue siendo válido dentro de una cadena JavaScript.
    """
    crudo = json.dumps(datos, ensure_ascii=False)
    return crudo.replace("</", r"<\/")


def _incrustar(ruta: str) -> Optional[str]:
    """Convierte la imagen en un data: URI para que el archivo sea autónomo."""
    camino = Path(ruta)
    if not camino.exists():
        return None
    tipo = mimetypes.guess_type(camino.name)[0] or "image/jpeg"
    try:
        datos = base64.b64encode(camino.read_bytes()).decode("ascii")
    except OSError as error:
        log.warning("No se pudo incrustar %s: %s", ruta, error)
        return None
    return f"data:{tipo};base64,{datos}"


def _datos(categorias: Sequence[Categoria], incrustar_imagenes: bool) -> dict:
    """Arma la estructura que consume la aplicación."""
    salida = []

    for categoria in categorias:
        icono = iconos.clasificar(
            categoria.nombre, [p.descripcion for p in categoria.productos]
        )

        salida.append({
            "nombre": categoria.nombre,
            "proveedor": categoria.proveedor_principal,
            "icono": icono.clave,
            "familia": icono.etiqueta,
            "productos": [
                {
                    "codigo": producto.codigo,
                    "modelo": producto.modelo,
                    "descripcion": producto.descripcion,
                    "cantidad_bulto": producto.cantidad_bulto,
                    "imagen": (_incrustar(producto.imagen)
                               if incrustar_imagenes and producto.imagen else None),
                }
                for producto in categoria.productos
            ],
        })

    tabla = iconos.tabla_para_web()
    return {"categorias": salida, "iconos": tabla["svg"], "clasificador": tabla}


def construir_html(categorias: Sequence[Categoria], destino: str | Path, *,
                   titulo: str = "Catálogo de Productos",
                   empresa: str = "",
                   subtitulo: str = "",
                   fecha: Optional[date] = None,
                   incrustar_imagenes: bool = True,
                   alias: Optional[dict[str, str]] = None,
                   fragmento: bool = False) -> Path:
    """Genera la aplicación del catálogo en un único archivo .html.

    Con ``fragmento`` se omiten las etiquetas ``html``, ``head`` y ``body``,
    para publicarlo en un anfitrión que aporta su propio esqueleto.
    """
    fecha = fecha or date.today()
    datos = _datos(categorias, incrustar_imagenes)
    total = sum(len(c["productos"]) for c in datos["categorias"])
    datos["id"] = _escapar(titulo)
    datos["titulo"] = titulo
    datos["empresa"] = empresa
    datos["subtitulo"] = subtitulo
    datos["fecha"] = fecha.strftime("%d/%m/%Y")
    # Los mismos renombres que aplica el generador, para que un Excel importado
    # desde la aplicación agrupe igual que el catálogo de partida.
    datos["alias"] = {k.upper(): v for k, v in (alias or {}).items()}

    cuerpo = f"""<div class="envoltura">

<header class="cabecera">
  <div class="marca">
    {f'<p class="empresa">{_escapar(empresa)}</p>' if empresa else ''}
    <h1>{_escapar(titulo)}</h1>
    {f'<p class="lema">{_escapar(subtitulo)}</p>' if subtitulo else ''}
  </div>
  <div class="acciones">
    <button class="boton" id="abrir-ajustes" type="button"
            title="Credenciales y búsqueda automática de fotos">
      {_ENGRANAJE}<span>Fotos y claves</span>
    </button>
    <button class="boton" id="importar" type="button"
            title="Cargar una lista de precios nueva del distribuidor">
      {_SUBIDA}<span>Importar Excel</span>
    </button>
    <button class="boton" id="alternar-edicion" type="button">
      {_LAPIZ}<span>Editar</span>
    </button>
    <button class="boton" id="exportar" type="button">
      {_HOJA}<span>Excel</span>
    </button>
    <button class="boton primario" id="exportar-pdf" type="button">
      {_DESCARGA}<span>Exportar a PDF</span>
    </button>
  </div>
</header>

<div class="cinta">
  <div class="dato"><b id="cifra-productos">{total}</b><span>Productos</span></div>
  <div class="dato"><b>{len(datos['categorias'])}</b><span>Categorías</span></div>
  <div class="dato"><b>{fecha.strftime('%d/%m/%Y')}</b><span>Actualizado</span></div>
</div>

<div class="barra">
  <label class="campo">
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <circle cx="11" cy="11" r="7"/><path d="M20 20l-4.3-4.3"/>
    </svg>
    <input id="buscar" type="search" autocomplete="off" spellcheck="false"
           placeholder="Buscar por nombre, código o modelo…"
           aria-label="Buscar productos">
  </label>
</div>

<nav class="migas" id="migas" aria-label="Ubicación"></nav>

<main id="contenido"></main>

<noscript>
  <p class="vacio">Este catálogo necesita JavaScript para funcionar.
  Ábralo en un navegador (Chrome, Safari, Firefox) o use la versión en PDF.</p>
</noscript>

<footer class="pie">
  {_escapar(empresa or titulo)} · {total} productos en {len(datos['categorias'])} categorías ·
  Generado el {fecha.strftime('%d/%m/%Y')}<br>
  Los cambios que haga se guardan en este dispositivo. Use «Exportar a PDF» o
  «Excel» para conservarlos fuera del navegador.
</footer>

</div>

<dialog class="modal" id="ajustes" aria-labelledby="titulo-ajustes">
  <form method="dialog" class="modal-caja">
    <header class="modal-cabecera">
      <h2 id="titulo-ajustes">Fotos automáticas</h2>
      <button class="cerrar" id="cerrar-ajustes" type="button" aria-label="Cerrar">×</button>
    </header>

    <div class="modal-cuerpo">
      <p class="explicacion">
        Con estas credenciales el catálogo busca solo las fotos de los productos.
        Se guardan <b>únicamente en este dispositivo</b>: no viajan dentro del PDF
        ni del Excel que exporte, ni se comparten con nadie más.
      </p>

      <label class="campo-ajuste">
        <span>Clave de Google Programmable Search</span>
        <input id="clave-busqueda" type="password" autocomplete="off" spellcheck="false"
               placeholder="AIza…">
        <small>Es la que encuentra las fotos. Obligatoria.</small>
      </label>

      <label class="campo-ajuste">
        <span>ID del motor de búsqueda (cx)</span>
        <input id="motor-busqueda" type="text" autocomplete="off" spellcheck="false"
               placeholder="a1b2c3d4e5f6g7h8i">
        <small>El buscador de imágenes que creó en Programmable Search. Obligatorio.</small>
      </label>

      <label class="campo-ajuste">
        <span>Clave de Gemini <em>(opcional)</em></span>
        <input id="clave-gemini" type="password" autocomplete="off" spellcheck="false"
               placeholder="AIza…">
        <small>Traduce «COL. POUCH MANZANA 100G» a un texto que encuentre la foto.
        Sin ella se busca con la descripción tal cual y se acierta menos.</small>
      </label>

      <p class="estado-claves" id="estado-claves"></p>

      <div class="modal-acciones">
        <button class="boton" id="borrar-claves" type="button">Borrar claves</button>
        <button class="boton primario" id="guardar-ajustes" type="button">Guardar</button>
      </div>

      <hr class="separador">

      <h3>Buscar fotos ahora</h3>
      <label class="casilla">
        <input id="solo-faltantes" type="checkbox" checked>
        <span>Sólo los productos que aún no tienen foto</span>
      </label>

      <div class="modal-acciones">
        <button class="boton primario" id="buscar-fotos" type="button" disabled>
          Empezar búsqueda
        </button>
        <button class="boton" id="cancelar-busqueda" type="button" hidden>Cancelar</button>
      </div>

      <div class="progreso" id="progreso" hidden>
        <div class="riel" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0">
          <div class="barra" id="barra-progreso"></div>
        </div>
        <p class="detalle" id="detalle-progreso"></p>
      </div>

      <p class="nota-limite">
        Las fotos se guardan en este dispositivo y pueden corregirse a mano
        después, con «Editar» › «Cambiar». Algunos sitios no permiten que un
        navegador descargue sus imágenes; esos productos se cuentan aparte y
        quedan para poner a mano.
      </p>

      <p class="espacio" id="espacio"></p>
    </div>
  </form>
</dialog>

<div class="aviso" id="aviso" role="status" aria-live="polite"></div>
<div id="impresion" aria-hidden="true"></div>

<script>const DATOS = {_json_para_script(datos)};</script>
<script>{_leer('almacen.js')}</script>
<script>{_leer('fotos.js')}</script>
<script>{_leer('xlsx.js')}</script>
<script>{_leer('xlsx_lector.js')}</script>
<script>{_leer('parser.js')}</script>
<script>{_leer('app.js')}</script>"""

    estilo = f"<style>{_leer('estilo.css')}</style>"

    if fragmento:
        pagina = f"<title>{_escapar(titulo)}</title>\n{estilo}\n{cuerpo}"
    else:
        pagina = f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_escapar(titulo)}</title>
{estilo}
</head>
<body>
{cuerpo}
</body>
</html>"""

    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(pagina, encoding="utf-8")
    return destino


_LAPIZ = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" '
          'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
          '<path d="M12 20h9"/>'
          '<path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/></svg>')

_ENGRANAJE = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" '
              'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
              '<circle cx="12" cy="12" r="3.2"/>'
              '<path d="M19.4 15a1.6 1.6 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.6 1.6 0 0 0-1.8-.3 '
              '1.6 1.6 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1A1.6 1.6 0 0 0 9 19.4a1.6 1.6 0 0 0-1.8.3l-.1.1a2 '
              '2 0 1 1-2.8-2.8l.1-.1a1.6 1.6 0 0 0 .3-1.8 1.6 1.6 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1A1.6 1.6 '
              '0 0 0 4.6 9a1.6 1.6 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.6 1.6 0 0 0 1.8.3H9a1.6 '
              '1.6 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.6 1.6 0 0 0 1 1.5 1.6 1.6 0 0 0 1.8-.3l.1-.1a2 2 0 1 '
              '1 2.8 2.8l-.1.1a1.6 1.6 0 0 0-.3 1.8V9a1.6 1.6 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.6 1.6 0 '
              '0 0-1.5 1z"/></svg>')

_SUBIDA = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" '
           'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
           '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
           '<path d="M7 8l5-5 5 5M12 3v12"/></svg>')

_HOJA = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" '
         'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
         '<rect x="3" y="3" width="18" height="18" rx="2"/>'
         '<path d="M3 9h18M9 3v18"/></svg>')

_DESCARGA = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" '
             'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
             '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
             '<path d="M7 10l5 5 5-5M12 15V3"/></svg>')
