"""Construcción del catálogo como página web autocontenida.

Pensada para consultarlo en tablet o teléfono: un solo archivo .html que se
abre con doble clic o desde un enlace, sin necesidad de Word ni de Google Docs.
Incluye buscador en vivo, porque con 658 productos el índice por sí solo no
basta para encontrar uno concreto.

Las imágenes se incrustan en base64 para que el archivo siga funcionando al
enviarlo por correo o WhatsApp, sin carpeta de fotos al lado.
"""

from __future__ import annotations

import base64
import html
import logging
import mimetypes
from datetime import date
from pathlib import Path
from typing import Optional, Sequence

from .modelos import Categoria

log = logging.getLogger(__name__)

_HOJA_DE_ESTILO = """
:root {
  color-scheme: light dark;

  --papel: #FBFAF7;
  --tarjeta: #FFFFFF;
  --tinta: #1A1714;
  --tinta-suave: #57514B;
  --tenue: #8A827A;
  --borde: #E5E0D8;
  --borde-fuerte: #D3CCC0;
  --sello: #B4471F;
  --sello-fondo: #F7EAE4;
  --boligrafo: #2C4A6E;
  --sombra: 0 1px 2px rgba(26, 23, 20, .05), 0 8px 24px -12px rgba(26, 23, 20, .12);

  --display: Georgia, 'Iowan Old Style', 'Times New Roman', serif;
  --texto: system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif;
  --dato: ui-monospace, 'SF Mono', SFMono-Regular, Menlo, Consolas, monospace;
}

@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --papel: #151310;
    --tarjeta: #1F1C18;
    --tinta: #EDE8E0;
    --tinta-suave: #BAB2A8;
    --tenue: #8C837A;
    --borde: #2E2A25;
    --borde-fuerte: #413B34;
    --sello: #E07346;
    --sello-fondo: #332017;
    --boligrafo: #7FA6D0;
    --sombra: 0 1px 2px rgba(0, 0, 0, .4), 0 8px 24px -12px rgba(0, 0, 0, .6);
  }
}

:root[data-theme="dark"] {
  --papel: #151310;
  --tarjeta: #1F1C18;
  --tinta: #EDE8E0;
  --tinta-suave: #BAB2A8;
  --tenue: #8C837A;
  --borde: #2E2A25;
  --borde-fuerte: #413B34;
  --sello: #E07346;
  --sello-fondo: #332017;
  --boligrafo: #7FA6D0;
  --sombra: 0 1px 2px rgba(0, 0, 0, .4), 0 8px 24px -12px rgba(0, 0, 0, .6);
}

* { box-sizing: border-box; }

body {
  margin: 0;
  background: var(--papel);
  color: var(--tinta);
  font-family: var(--texto);
  font-size: 16px;
  line-height: 1.5;
  -webkit-text-size-adjust: 100%;
}

.envoltura { max-width: 1060px; margin: 0 auto; padding: 0 20px 96px; }

/* --- Portada ---------------------------------------------------------- */

.portada {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 56px 0 32px;
  border-bottom: 2px solid var(--tinta);
}

.empresa {
  font-family: var(--texto);
  font-size: .74rem;
  font-weight: 650;
  letter-spacing: .16em;
  text-transform: uppercase;
  color: var(--sello);
}

.portada h1 {
  font-family: var(--display);
  font-size: clamp(2.4rem, 7vw, 4rem);
  font-weight: 400;
  line-height: 1.02;
  letter-spacing: -.022em;
  margin: 0;
  text-wrap: balance;
}

.portada .lema { color: var(--tinta-suave); margin: 0; max-width: 54ch; }

.cifras {
  display: flex;
  flex-wrap: wrap;
  gap: 10px 28px;
  margin-top: 14px;
  font-family: var(--dato);
  font-size: .82rem;
  color: var(--tinta-suave);
  font-variant-numeric: tabular-nums;
}

.cifras b { color: var(--tinta); font-weight: 650; }

/* --- Buscador --------------------------------------------------------- */

.barra {
  position: sticky;
  top: 0;
  z-index: 20;
  background: var(--papel);
  padding: 14px 0 12px;
  border-bottom: 1px solid var(--borde);
  margin-bottom: 28px;
}

.campo { position: relative; display: flex; align-items: center; }

.campo svg {
  position: absolute;
  left: 14px;
  width: 17px;
  height: 17px;
  stroke: var(--tenue);
  fill: none;
  stroke-width: 2;
  pointer-events: none;
}

#buscar {
  width: 100%;
  padding: 13px 14px 13px 42px;
  font: inherit;
  font-size: 1rem;
  color: var(--tinta);
  background: var(--tarjeta);
  border: 1.5px solid var(--borde-fuerte);
  border-radius: 3px;
  appearance: none;
}

#buscar::placeholder { color: var(--tenue); }
#buscar:focus { outline: 2.5px solid var(--sello); outline-offset: 1px; border-color: transparent; }

.resultado {
  margin-top: 9px;
  font-family: var(--dato);
  font-size: .78rem;
  color: var(--tinta-suave);
  font-variant-numeric: tabular-nums;
  min-height: 1.2em;
}

/* --- Índice ----------------------------------------------------------- */

.indice h2, .grupo h2 { font-family: var(--display); font-weight: 400; }

.indice h2 {
  font-size: 1.05rem;
  letter-spacing: .01em;
  margin: 0 0 4px;
}

.indice .pista { margin: 0 0 16px; font-size: .85rem; color: var(--tenue); }

.rejilla {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(178px, 1fr));
  gap: 8px;
  margin-bottom: 44px;
}

.ficha {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 10px;
  padding: 11px 13px;
  background: var(--tarjeta);
  border: 1px solid var(--borde);
  border-left: 3px solid var(--sello);
  border-radius: 2px;
  color: var(--tinta);
  text-decoration: none;
  transition: border-color .12s, transform .12s;
}

.ficha:hover, .ficha:focus-visible {
  border-color: var(--borde-fuerte);
  border-left-color: var(--sello);
  transform: translateX(2px);
  outline: none;
}

.ficha:focus-visible { outline: 2.5px solid var(--sello); outline-offset: 2px; }
.ficha span { font-weight: 620; font-size: .93rem; }
.ficha em {
  font-family: var(--dato);
  font-style: normal;
  font-size: .76rem;
  color: var(--tenue);
  font-variant-numeric: tabular-nums;
}

/* --- Categorías ------------------------------------------------------- */

/* El alto de la barra de búsqueda lo mide el guion al cargar: fijarlo a ojo
   deja el encabezado de categoría solapado con el buscador. */
.grupo { margin-bottom: 40px; scroll-margin-top: calc(var(--alto-barra, 90px) + 8px); }

.titulo-grupo {
  position: sticky;
  top: var(--alto-barra, 90px);
  z-index: 10;
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 8px 14px;
  padding: 11px 0 9px;
  background: var(--papel);
  border-bottom: 2px solid var(--tinta);
  margin-bottom: 2px;
}

.titulo-grupo h2 { font-size: 1.55rem; margin: 0; letter-spacing: -.01em; }
.titulo-grupo .meta {
  font-family: var(--dato);
  font-size: .74rem;
  color: var(--tenue);
  font-variant-numeric: tabular-nums;
}
.titulo-grupo .arriba {
  margin-left: auto;
  font-size: .76rem;
  color: var(--sello);
  text-decoration: none;
  white-space: nowrap;
}
.titulo-grupo .arriba:hover { text-decoration: underline; }

/* --- Productos -------------------------------------------------------- */

.articulo {
  display: grid;
  grid-template-columns: 62px 1fr auto;
  align-items: center;
  gap: 16px;
  padding: 12px 4px;
  border-bottom: 1px solid var(--borde);
}

.foto {
  width: 62px;
  height: 62px;
  display: grid;
  place-items: center;
  background: var(--tarjeta);
  border: 1px solid var(--borde);
  border-radius: 2px;
  overflow: hidden;
}

.foto img { max-width: 100%; max-height: 100%; display: block; }
.foto.vacia::after {
  content: "sin foto";
  font-family: var(--dato);
  font-size: .58rem;
  color: var(--tenue);
}

/* Sin ninguna foto en el catálogo, la columna sólo aportaría cajas vacías. */
.sin-fotos .articulo { grid-template-columns: 1fr auto; }

.nombre {
  font-weight: 620;
  font-size: .97rem;
  line-height: 1.32;
  margin: 0 0 3px;
}

.identidad {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 14px;
  font-family: var(--dato);
  font-size: .73rem;
  color: var(--tenue);
  font-variant-numeric: tabular-nums;
}

.identidad b { font-weight: 600; color: var(--boligrafo); }

.bulto {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 1px;
  padding: 6px 11px;
  background: var(--sello-fondo);
  border-radius: 2px;
  min-width: 62px;
}

.bulto strong {
  font-family: var(--dato);
  font-size: 1.02rem;
  font-weight: 650;
  color: var(--sello);
  font-variant-numeric: tabular-nums;
  line-height: 1.1;
}

.bulto span {
  font-size: .56rem;
  letter-spacing: .09em;
  text-transform: uppercase;
  color: var(--sello);
  opacity: .78;
}

.vacio {
  padding: 44px 0;
  text-align: center;
  color: var(--tenue);
  font-size: .93rem;
}

.pie {
  margin-top: 56px;
  padding-top: 18px;
  border-top: 1px solid var(--borde);
  font-size: .78rem;
  color: var(--tenue);
}

[hidden] { display: none !important; }

@media (max-width: 620px) {
  .envoltura { padding: 0 15px 72px; }
  .articulo { grid-template-columns: 48px 1fr auto; gap: 12px; }
  .foto { width: 48px; height: 48px; }
  .titulo-grupo { top: 68px; }
  .grupo { scroll-margin-top: 78px; }
}

@media (prefers-reduced-motion: reduce) {
  * { transition: none !important; }
  html { scroll-behavior: auto; }
}

html { scroll-behavior: smooth; }

@media print {
  .barra, .titulo-grupo .arriba { display: none; }
  .titulo-grupo { position: static; }
  .articulo { break-inside: avoid; }
}
"""

_GUION = """
const buscador = document.getElementById('buscar');
const aviso = document.getElementById('resultado');
const articulos = Array.from(document.querySelectorAll('.articulo'));
const grupos = Array.from(document.querySelectorAll('.grupo'));
const indice = document.getElementById('indice');
const sinResultados = document.getElementById('sin-resultados');
const TOTAL = articulos.length;

const normalizar = (texto) => texto
  .toLowerCase()
  .normalize('NFD')
  .replace(/[\\u0300-\\u036f]/g, '');

articulos.forEach((articulo) => {
  articulo.dataset.busqueda = normalizar(articulo.textContent);
});

function filtrar() {
  const consulta = normalizar(buscador.value.trim());

  if (!consulta) {
    articulos.forEach((a) => { a.hidden = false; });
    grupos.forEach((g) => { g.hidden = false; });
    indice.hidden = false;
    sinResultados.hidden = true;
    aviso.textContent = '';
    return;
  }

  const terminos = consulta.split(/\\s+/);
  let encontrados = 0;

  articulos.forEach((articulo) => {
    const coincide = terminos.every((t) => articulo.dataset.busqueda.includes(t));
    articulo.hidden = !coincide;
    if (coincide) encontrados += 1;
  });

  grupos.forEach((grupo) => {
    grupo.hidden = !grupo.querySelector('.articulo:not([hidden])');
  });

  indice.hidden = true;
  sinResultados.hidden = encontrados > 0;
  aviso.textContent = encontrados === 0
    ? 'Ningún producto coincide con «' + buscador.value.trim() + '»'
    : encontrados + (encontrados === 1 ? ' producto' : ' productos') + ' de ' + TOTAL;
}

buscador.addEventListener('input', filtrar);
buscador.addEventListener('search', filtrar);

// Los encabezados de categoría se pegan justo debajo del buscador. Su alto
// depende del ancho de la pantalla, así que se mide en vez de suponerlo.
const barra = document.querySelector('.barra');

function medirBarra() {
  const alto = Math.round(barra.getBoundingClientRect().height);
  document.documentElement.style.setProperty('--alto-barra', alto + 'px');
}

medirBarra();
if (window.ResizeObserver) new ResizeObserver(medirBarra).observe(barra);
window.addEventListener('orientationchange', () => setTimeout(medirBarra, 120));

// Escapar limpia la búsqueda sin tener que borrar a mano en la tablet.
buscador.addEventListener('keydown', (evento) => {
  if (evento.key === 'Escape') { buscador.value = ''; filtrar(); }
});
"""


def _escapar(texto: Optional[str]) -> str:
    return html.escape(texto or "", quote=True)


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


def construir_html(categorias: Sequence[Categoria], destino: str | Path, *,
                   titulo: str = "Catálogo de Productos",
                   empresa: str = "",
                   subtitulo: str = "",
                   fecha: Optional[date] = None,
                   incrustar_imagenes: bool = True,
                   fragmento: bool = False) -> Path:
    """Genera la página del catálogo en un único archivo .html.

    Con ``fragmento`` se omiten las etiquetas ``html``, ``head`` y ``body``,
    para publicarlo en un anfitrión que aporta su propio esqueleto.
    """
    fecha = fecha or date.today()
    total = sum(len(c.productos) for c in categorias)
    hay_fotos = incrustar_imagenes and any(
        p.imagen for c in categorias for p in c.productos
    )

    piezas: list[str] = []
    if fragmento:
        piezas.append(f"""<title>{_escapar(titulo)}</title>
<style>{_HOJA_DE_ESTILO}</style>
<div class="envoltura">""")
    else:
        piezas.append(f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_escapar(titulo)}</title>
<style>{_HOJA_DE_ESTILO}</style>
</head>
<body>
<div class="envoltura">""")

    piezas.append(f"""

<header class="portada" id="arriba">
  {f'<p class="empresa">{_escapar(empresa)}</p>' if empresa else ''}
  <h1>{_escapar(titulo)}</h1>
  {f'<p class="lema">{_escapar(subtitulo)}</p>' if subtitulo else ''}
  <div class="cifras">
    <span><b>{total}</b> productos</span>
    <span><b>{len(categorias)}</b> categorías</span>
    <span>Actualizado al {fecha.strftime('%d/%m/%Y')}</span>
  </div>
</header>

<div class="barra">
  <label class="campo">
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <circle cx="11" cy="11" r="7"/><path d="M20 20l-4.3-4.3"/>
    </svg>
    <input id="buscar" type="search" autocomplete="off" spellcheck="false"
           placeholder="Buscar por nombre, código o modelo…"
           aria-label="Buscar productos">
  </label>
  <p class="resultado" id="resultado" role="status" aria-live="polite"></p>
</div>

<nav class="indice" id="indice" aria-label="Categorías">
  <h2>Categorías</h2>
  <p class="pista">Toque una categoría para ir a sus productos.</p>
  <div class="rejilla">""")

    for categoria in categorias:
        piezas.append(
            f'    <a class="ficha" href="#{categoria.ancla}">'
            f'<span>{_escapar(categoria.nombre)}</span>'
            f'<em>{len(categoria.productos)}</em></a>'
        )

    piezas.append(f"""  </div>
</nav>

<p class="vacio" id="sin-resultados" hidden>No hay productos que coincidan con la búsqueda.</p>

<main{'' if hay_fotos else ' class="sin-fotos"'}>""")

    for categoria in categorias:
        meta = [f"{len(categoria.productos)} productos"]
        if (categoria.proveedor_principal
                and categoria.proveedor_principal != categoria.nombre):
            meta.append(_escapar(categoria.proveedor_principal))

        piezas.append(f"""<section class="grupo" id="{categoria.ancla}">
  <div class="titulo-grupo">
    <h2>{_escapar(categoria.nombre)}</h2>
    <span class="meta">{'  ·  '.join(meta)}</span>
    <a class="arriba" href="#arriba">↑ Índice</a>
  </div>""")

        for producto in categoria.productos:
            foto = ""
            if hay_fotos:
                fuente = _incrustar(producto.imagen) if producto.imagen else None
                foto = (f'<div class="foto"><img src="{fuente}" alt="" loading="lazy"></div>'
                        if fuente else '<div class="foto vacia"></div>')

            identidad = []
            if producto.codigo:
                identidad.append(f"Código <b>{_escapar(producto.codigo)}</b>")
            if producto.modelo:
                identidad.append(f"Modelo <b>{_escapar(producto.modelo)}</b>")

            if producto.cantidad_bulto is not None:
                bulto = (f'<div class="bulto"><strong>{producto.cantidad_bulto}</strong>'
                         f'<span>por bulto</span></div>')
            else:
                bulto = '<div class="bulto"><strong>—</strong><span>por bulto</span></div>'

            piezas.append(f"""  <article class="articulo">
    {foto}
    <div>
      <p class="nombre">{_escapar(producto.titulo)}</p>
      <div class="identidad">{''.join(f'<span>{d}</span>' for d in identidad)}</div>
    </div>
    {bulto}
  </article>""")

        piezas.append("</section>")

    piezas.append(f"""</main>

<footer class="pie">
  {_escapar(empresa or titulo)} · {total} productos en {len(categorias)} categorías ·
  Generado el {fecha.strftime('%d/%m/%Y')}
</footer>

</div>
<script>{_GUION}</script>""")

    if not fragmento:
        piezas.append("</body>\n</html>")

    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text("\n".join(piezas), encoding="utf-8")
    return destino
