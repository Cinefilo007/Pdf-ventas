"""Pruebas de la aplicación web ejecutándose en un navegador real.

Comprueban lo que no se puede ver leyendo el HTML: que la paginación avance,
que el buscador filtre, que las ediciones sobrevivan a recargar la página y
que el .xlsx exportado lo pueda abrir Excel.

Necesitan Playwright con Chromium; si no está, se saltan.

    pip install playwright && playwright install chromium
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

playwright = pytest.importorskip("playwright.sync_api",
                                 reason="Playwright no está instalado")

from catalogo.html_builder import construir_html  # noqa: E402
from catalogo.modelos import Categoria, Producto  # noqa: E402

#: Chromium preinstalado en algunos entornos; si no, Playwright usa el suyo.
_CHROMIUM = os.environ.get("CHROMIUM_PATH", "/opt/pw-browsers/chromium")


def _producto(numero: int, marca: str = "HEINZ") -> Producto:
    return Producto(
        proveedor="ALIMENTOS HEINZ C.A.", marca=marca, codigo=str(1000 + numero),
        modelo=f"MOD{numero:03d}", cantidad_bulto=24,
        descripcion=f"PRODUCTO DE PRUEBA {numero:03d}", stock=10,
        precio_unit_detal=1.5, precio_bulto_detal=36.0, precio_unit_mayor=None,
        precio_bulto_mayor=None, hoja="Table 1", fila=numero,
    )


@pytest.fixture(scope="module")
def pagina_url(tmp_path_factory):
    """Un catálogo con productos de sobra para que haya varias páginas."""
    categorias = [
        Categoria("HEINZ", {"ALIMENTOS HEINZ C.A."},
                  [_producto(n) for n in range(1, 61)]),
        Categoria("DOVE", {"DIMASSI"},
                  [_producto(n, "DOVE") for n in range(200, 205)]),
    ]
    destino = tmp_path_factory.mktemp("web") / "catalogo.html"
    construir_html(categorias, destino, titulo="Catálogo", empresa="Prueba")
    return destino.as_uri()


@pytest.fixture
def navegador():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        opciones = {}
        if Path(_CHROMIUM).exists():
            opciones["executable_path"] = _CHROMIUM
        try:
            explorador = pw.chromium.launch(**opciones)
        except Exception as error:  # navegador no descargado
            pytest.skip(f"Chromium no disponible: {error}")
        yield explorador
        explorador.close()


@pytest.fixture
def pagina(navegador, pagina_url):
    """Abre el catálogo y, al terminar, exige que no haya fallado nada en JS.

    Un test que provoque un error a propósito lo declara con
    ``pagina.tolerar_errores = True``.
    """
    contexto = navegador.new_context(viewport={"width": 1000, "height": 900},
                                     accept_downloads=True)
    hoja = contexto.new_page()
    fallos: list[str] = []
    hoja.on("pageerror", lambda e: fallos.append(str(e)))
    hoja.on("console", lambda m: fallos.append(m.text) if m.type == "error" else None)
    hoja.tolerar_errores = False
    hoja.goto(pagina_url)
    hoja.wait_for_selector(".categoria")
    yield hoja
    if not hoja.tolerar_errores:
        assert not fallos, f"errores de JavaScript: {fallos}"
    contexto.close()


class TestNavegacion:
    def test_arranca_mostrando_las_categorias(self, pagina):
        assert pagina.eval_on_selector_all(".categoria", "e => e.length") == 2

    def test_abrir_una_categoria_muestra_sus_productos(self, pagina):
        pagina.click("text=DOVE")
        pagina.wait_for_selector(".articulo")
        assert pagina.eval_on_selector_all(".articulo", "e => e.length") == 5

    def test_se_puede_volver_al_indice(self, pagina):
        pagina.click("text=DOVE")
        pagina.wait_for_selector(".articulo")
        pagina.click('[data-ir="inicio"]')
        pagina.wait_for_selector(".categoria")
        assert pagina.eval_on_selector_all(".categoria", "e => e.length") == 2


class TestPaginacion:
    def test_parte_la_categoria_larga_en_paginas(self, pagina):
        pagina.click("text=HEINZ")
        pagina.wait_for_selector(".paginacion")
        assert pagina.eval_on_selector_all(".articulo", "e => e.length") == 24
        assert "1–24 de 60" in pagina.inner_text(".resumen-pagina")

    def test_la_ultima_pagina_muestra_el_resto(self, pagina):
        pagina.click("text=HEINZ")
        pagina.wait_for_selector(".paginacion")
        pagina.click('[data-pagina="3"]')
        pagina.wait_for_timeout(200)
        assert "49–60 de 60" in pagina.inner_text(".resumen-pagina")
        assert pagina.eval_on_selector_all(".articulo", "e => e.length") == 12

    def test_las_flechas_se_desactivan_en_los_extremos(self, pagina):
        pagina.click("text=HEINZ")
        pagina.wait_for_selector(".paginacion")
        primera = pagina.query_selector(".paginacion button")
        assert primera.is_disabled()


class TestBuscador:
    def test_filtra_por_texto(self, pagina):
        pagina.fill("#buscar", "PRODUCTO DE PRUEBA 007")
        pagina.wait_for_timeout(350)
        assert pagina.eval_on_selector_all(".articulo", "e => e.length") == 1

    def test_busca_por_codigo(self, pagina):
        pagina.fill("#buscar", "1002")
        pagina.wait_for_timeout(350)
        assert "1 resultado" in pagina.inner_text("#migas")

    def test_avisa_cuando_no_hay_coincidencias(self, pagina):
        pagina.fill("#buscar", "zzzz")
        pagina.wait_for_timeout(350)
        assert "No hay productos" in pagina.inner_text(".vacio")


class TestEdicion:
    def test_los_cambios_sobreviven_a_recargar(self, pagina, pagina_url):
        pagina.click("text=DOVE")
        pagina.wait_for_selector(".articulo")
        pagina.click("#alternar-edicion")
        pagina.wait_for_selector("input[data-campo='descripcion']")
        pagina.fill("input[data-campo='descripcion']", "DESCRIPCIÓN CORREGIDA")
        pagina.wait_for_timeout(300)

        pagina.reload()
        pagina.wait_for_selector(".categoria")
        pagina.click("text=DOVE")
        pagina.wait_for_selector(".articulo")
        assert "DESCRIPCIÓN CORREGIDA" in pagina.inner_text(".lista")

    def test_marca_los_productos_editados(self, pagina):
        pagina.click("text=DOVE")
        pagina.wait_for_selector(".articulo")
        assert "editado" not in pagina.inner_text(".lista").lower()

        pagina.click("#alternar-edicion")
        pagina.wait_for_selector("input[data-campo='descripcion']")
        pagina.fill("input[data-campo='descripcion']", "OTRA DESCRIPCIÓN")
        pagina.wait_for_timeout(300)
        pagina.click("#alternar-edicion")
        pagina.wait_for_selector(".nombre-producto")

        assert "editado" in pagina.inner_text(".lista").lower()


class TestExportacion:
    def test_el_excel_lo_puede_abrir_una_hoja_de_calculo(self, pagina, tmp_path):
        openpyxl = pytest.importorskip("openpyxl")

        with pagina.expect_download() as descarga:
            pagina.click("#exportar")
        archivo = tmp_path / descarga.value.suggested_filename
        descarga.value.save_as(str(archivo))

        libro = openpyxl.load_workbook(archivo)
        hoja = libro.active
        assert hoja.max_row == 66  # 65 productos + encabezado
        assert [c.value for c in hoja[1]][:6] == [
            "Categoría", "Proveedor", "Código", "Modelo", "Cant. bulto", "Descripción"
        ]
        # La cantidad por bulto tiene que llegar como número, no como texto.
        assert isinstance(hoja.cell(row=2, column=5).value, int)

    def test_el_contenido_sigue_puesto_cuando_print_no_bloquea(self, pagina):
        """En el teléfono `window.print()` devuelve el control enseguida.

        Limpiar justo después vaciaba la página antes de que el sistema la
        capturara y el PDF salía en blanco.
        """
        pagina.evaluate("window.__llamado = false; window.print = () => { window.__llamado = true; };")
        pagina.click("#exportar-pdf")
        pagina.wait_for_timeout(300)

        assert pagina.evaluate("window.__llamado") is True
        assert pagina.eval_on_selector_all("#impresion tbody tr", "e => e.length") == 65
        assert pagina.evaluate("document.body.classList.contains('imprimiendo')") is True

    def test_al_terminar_la_impresion_se_limpia(self, pagina):
        pagina.evaluate("window.print = () => {};")
        pagina.click("#exportar-pdf")
        pagina.wait_for_timeout(200)

        pagina.evaluate("window.dispatchEvent(new Event('afterprint'))")
        pagina.wait_for_timeout(200)
        assert pagina.eval_on_selector_all("#impresion tbody tr", "e => e.length") == 0
        assert pagina.evaluate("document.body.classList.contains('imprimiendo')") is False

    def test_imprimir_desde_el_menu_del_navegador_prepara_el_contenido(self, pagina):
        # Ctrl+P no pasa por el botón, pero tampoco debe salir en blanco.
        pagina.evaluate("window.dispatchEvent(new Event('beforeprint'))")
        pagina.wait_for_timeout(300)
        assert pagina.eval_on_selector_all("#impresion tbody tr", "e => e.length") == 65

    def test_la_vista_de_impresion_trae_el_catalogo_entero(self, pagina):
        # El PDF no debe salir recortado a la página que se esté viendo.
        pagina.evaluate(
            "document.getElementById('impresion').innerHTML = dibujarParaImprimir()"
        )
        filas = pagina.eval_on_selector_all("#impresion tbody tr", "e => e.length")
        assert filas == 65
        assert pagina.eval_on_selector_all("#impresion .bloque-impresion",
                                           "e => e.length") == 3  # índice + 2


@pytest.fixture
def excel_distribuidor(tmp_path):
    """Un Excel con la forma caótica del volcado del distribuidor."""
    openpyxl = pytest.importorskip("openpyxl")

    libro = openpyxl.Workbook()
    hoja = libro.active
    hoja.append(["Cambio     Codigo", "Modelo", "Cantidad Bulto", "Descripción",
                 "Stock", "Precio Unit\nDetal US $"])
    hoja.append(["ALIMENTOS ACME C.A.\nACME", None, None, None, None, None])
    hoja.append(["Cambio", "Codigo", "Modelo", "Descripción", "Stock", "Precio"])
    # Código con ceros delante, guardado como número: tiene que leerse como 55.
    hoja.append([55, "ACME_001", 12, "SALSA DE TOMATE 400G", 30, 1.5])
    hoja.append([56, "ACME_002            24", "GALLETA MARIA 200G", 12, 0.9, None])
    hoja.append(["OTRA MARCA", None, None, None, None, None])
    hoja.append([57, "OM_1", 6, "JABON AZUL 250G", 8, 2.25])

    destino = tmp_path / "distribuidor.xlsx"
    libro.save(destino)
    return str(destino)


class TestImportacion:
    def test_lee_un_excel_del_distribuidor(self, pagina, excel_distribuidor):
        with pagina.expect_file_chooser() as selector:
            pagina.click("#importar")
        selector.value.set_files(excel_distribuidor)
        pagina.wait_for_timeout(1200)

        assert pagina.evaluate("PRODUCTOS.length") == 3
        assert pagina.evaluate("categorias().length") == 2

    def test_los_codigos_pierden_los_ceros_de_relleno(self, pagina, excel_distribuidor):
        # Excel guarda «0055» como el número 55; leerlo como texto daría un
        # código distinto al del catálogo y rompería el emparejamiento.
        with pagina.expect_file_chooser() as selector:
            pagina.click("#importar")
        selector.value.set_files(excel_distribuidor)
        pagina.wait_for_timeout(1200)

        codigos = pagina.evaluate("PRODUCTOS.map(p => p.codigo)")
        assert "55" in codigos

    def test_la_categoria_importada_recibe_icono(self, pagina, excel_distribuidor):
        with pagina.expect_file_chooser() as selector:
            pagina.click("#importar")
        selector.value.set_files(excel_distribuidor)
        pagina.wait_for_timeout(1200)

        for categoria in pagina.evaluate("categorias()"):
            assert categoria["icono"]
            assert categoria["familia"]

    def test_la_importacion_sobrevive_a_recargar(self, pagina, excel_distribuidor):
        with pagina.expect_file_chooser() as selector:
            pagina.click("#importar")
        selector.value.set_files(excel_distribuidor)
        pagina.wait_for_timeout(1200)

        pagina.reload()
        pagina.wait_for_selector(".categoria")
        assert pagina.evaluate("PRODUCTOS.length") == 3

    def test_un_archivo_que_no_es_excel_avisa_sin_romper(self, pagina, tmp_path):
        pagina.tolerar_errores = True   # el fallo se registra en consola aposta
        basura = tmp_path / "cualquier.xlsx"
        basura.write_bytes(b"esto no es un libro de Excel")

        with pagina.expect_file_chooser() as selector:
            pagina.click("#importar")
        selector.value.set_files(str(basura))
        pagina.wait_for_timeout(900)

        assert pagina.inner_text("#aviso")
        assert pagina.evaluate("PRODUCTOS.length") == 65   # el catálogo sigue


class TestAltaYBaja:
    def _abrir_dove(self, pagina):
        pagina.click("text=DOVE")
        pagina.wait_for_selector(".articulo")

    def test_anadir_crea_el_producto_en_su_categoria(self, pagina):
        self._abrir_dove(pagina)
        assert pagina.evaluate("PRODUCTOS.filter(p => p._cat === 1).length") == 5

        pagina.click("[data-anadir]")
        pagina.wait_for_timeout(400)
        assert pagina.evaluate("PRODUCTOS.filter(p => p._cat === 1).length") == 6

    def test_el_producto_nuevo_se_puede_escribir_y_persiste(self, pagina):
        self._abrir_dove(pagina)
        pagina.click("[data-anadir]")
        pagina.wait_for_selector("input[data-campo='descripcion'][data-id^='n']")
        pagina.fill("input[data-campo='descripcion'][data-id^='n']", "JABON RECIEN LLEGADO")
        pagina.wait_for_timeout(300)

        pagina.reload()
        pagina.wait_for_selector(".categoria")
        pagina.fill("#buscar", "RECIEN LLEGADO")
        pagina.wait_for_timeout(400)
        assert "JABON RECIEN LLEGADO" in pagina.inner_text("#contenido")

    def test_eliminar_quita_el_producto(self, pagina):
        self._abrir_dove(pagina)
        pagina.click("#alternar-edicion")
        pagina.wait_for_selector("[data-borrar]")
        pagina.query_selector_all("[data-borrar]")[0].click()
        pagina.wait_for_timeout(400)
        assert pagina.evaluate("PRODUCTOS.filter(p => p._cat === 1).length") == 4

    def test_se_puede_deshacer_un_borrado(self, pagina):
        self._abrir_dove(pagina)
        pagina.click("#alternar-edicion")
        pagina.wait_for_selector("[data-borrar]")
        pagina.query_selector_all("[data-borrar]")[0].click()
        pagina.wait_for_selector("#aviso button")
        pagina.click("#aviso button")
        pagina.wait_for_timeout(400)
        assert pagina.evaluate("PRODUCTOS.filter(p => p._cat === 1).length") == 5

    def test_lo_eliminado_no_vuelve_al_exportar(self, pagina):
        self._abrir_dove(pagina)
        pagina.click("#alternar-edicion")
        pagina.wait_for_selector("[data-borrar]")
        pagina.query_selector_all("[data-borrar]")[0].click()
        pagina.wait_for_timeout(400)
        pagina.click("#alternar-edicion")

        filas = pagina.evaluate(
            "document.getElementById('impresion').innerHTML = dibujarParaImprimir();"
            "document.querySelectorAll('#impresion tbody tr').length"
        )
        assert filas == 64


class TestAlmacenamiento:
    def test_usa_indexeddb_cuando_esta_disponible(self, pagina):
        # localStorage son ~5 MB: no caben cientos de fotos de producto.
        assert pagina.evaluate("almacen.usaIndexedDb") is True

    def test_la_foto_sobrevive_a_recargar(self, pagina):
        pagina.click("text=DOVE")
        pagina.wait_for_selector(".articulo")
        identificador = pagina.evaluate("PRODUCTOS.find(p => p._cat === 1)._id")

        pagina.evaluate("""async (id) => {
            const lienzo = document.createElement('canvas');
            lienzo.width = 80; lienzo.height = 80;
            lienzo.getContext('2d').fillRect(0, 0, 80, 80);
            await guardarFoto(id, lienzo.toDataURL('image/jpeg', 0.7));
        }""", identificador)
        pagina.wait_for_timeout(400)

        pagina.reload()
        pagina.wait_for_selector(".categoria")
        pagina.wait_for_timeout(500)
        assert pagina.evaluate("estado.fotos.size") == 1

        pagina.click("text=DOVE")
        pagina.wait_for_selector(".articulo")
        assert pagina.eval_on_selector_all(".foto img", "e => e.length") == 1

    def test_la_foto_se_va_con_el_producto_y_vuelve_al_deshacer(self, pagina):
        pagina.click("text=DOVE")
        pagina.wait_for_selector(".articulo")
        identificador = pagina.evaluate("PRODUCTOS.find(p => p._cat === 1)._id")
        pagina.evaluate("""async (id) => {
            const lienzo = document.createElement('canvas');
            lienzo.width = 80; lienzo.height = 80;
            lienzo.getContext('2d').fillRect(0, 0, 80, 80);
            await guardarFoto(id, lienzo.toDataURL('image/jpeg', 0.7));
        }""", identificador)
        pagina.wait_for_timeout(300)

        pagina.evaluate("(id) => eliminarProducto(id)", identificador)
        pagina.wait_for_timeout(300)
        assert pagina.evaluate("estado.fotos.size") == 0

        pagina.click("#aviso button")
        pagina.wait_for_timeout(400)
        assert pagina.evaluate("estado.fotos.size") == 1


class TestCredenciales:
    def test_sin_claves_no_se_puede_lanzar_la_busqueda(self, pagina):
        pagina.click("#abrir-ajustes")
        pagina.wait_for_timeout(300)
        assert pagina.evaluate("document.getElementById('buscar-fotos').disabled") is True
        assert "Faltan las claves" in pagina.inner_text("#estado-claves")

    def test_guardar_las_claves_habilita_la_busqueda(self, pagina):
        pagina.click("#abrir-ajustes")
        pagina.wait_for_timeout(300)
        pagina.fill("#clave-busqueda", "clave-de-prueba")
        pagina.fill("#motor-busqueda", "cx-de-prueba")
        pagina.click("#guardar-ajustes")
        pagina.wait_for_timeout(400)

        assert pagina.evaluate("document.getElementById('buscar-fotos').disabled") is False
        assert "Listo para buscar" in pagina.inner_text("#estado-claves")

    def test_las_claves_sobreviven_a_recargar_y_se_pueden_borrar(self, pagina):
        pagina.click("#abrir-ajustes")
        pagina.wait_for_timeout(300)
        pagina.fill("#clave-busqueda", "clave-de-prueba")
        pagina.fill("#motor-busqueda", "cx-de-prueba")
        pagina.click("#guardar-ajustes")
        pagina.wait_for_timeout(400)

        pagina.reload()
        pagina.wait_for_selector(".categoria")
        pagina.wait_for_timeout(400)
        assert pagina.evaluate("estado.ajustes.busquedaClave") == "clave-de-prueba"

        pagina.click("#abrir-ajustes")
        pagina.wait_for_timeout(300)
        pagina.click("#borrar-claves")
        pagina.wait_for_timeout(400)
        assert not pagina.evaluate("estado.ajustes.busquedaClave")

    def test_las_claves_no_viajan_en_el_catalogo(self, pagina, pagina_url):
        # Quien reciba el archivo no debe heredar las credenciales de nadie: las
        # claves viven en el navegador, nunca dentro del documento.
        pagina.click("#abrir-ajustes")
        pagina.wait_for_timeout(300)
        pagina.fill("#clave-busqueda", "SECRETO-QUE-NO-DEBE-SALIR")
        pagina.click("#guardar-ajustes")
        pagina.wait_for_timeout(400)

        contenido = Path(pagina_url.replace("file://", "")).read_text(encoding="utf-8")
        assert "SECRETO-QUE-NO-DEBE-SALIR" not in contenido
        # Y los campos del formulario salen siempre vacíos.
        for campo in ("clave-busqueda", "motor-busqueda", "clave-gemini"):
            marcado = re.search(rf'id="{campo}"[^>]*>', contenido).group(0)
            assert "value=" not in marcado, marcado


class TestBusquedaDeFotos:
    """Se simulan las respuestas de Google: probar con claves reales gastaría
    cuota y ataría el resultado a lo que devuelva el buscador ese día."""

    @staticmethod
    def _simular(pagina, *, imagen_accesible=True, resultados=True):
        import base64 as b64
        # PNG rojo de 100×100, suficiente para pasar el mínimo de tamaño.
        png = b64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAGQAAABkCAIAAAD/gAIDAAAAWklEQVR4nO3BAQ0AAADCoPdP"
            "bQ8HFAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
            "AAAAAAAAAAAAAAAAAAAAvBtPoAABJ2Y0dwAAAABJRU5ErkJggg=="
        )
        pagina.route("**/generativelanguage.googleapis.com/**", lambda ruta: ruta.fulfill(
            status=200, content_type="application/json",
            body='{"candidates":[{"content":{"parts":[{"text":"[]"}]}}]}'))

        cuerpo = ('{"items":[{"link":"https://foto.example/f.png",'
                  '"image":{"thumbnailLink":"https://foto.example/m.png"}}]}') if resultados else '{}'
        pagina.route("**/www.googleapis.com/customsearch/**", lambda ruta: ruta.fulfill(
            status=200, content_type="application/json", body=cuerpo))

        if imagen_accesible:
            pagina.route("**/foto.example/**", lambda ruta: ruta.fulfill(
                status=200, content_type="image/png", body=png,
                headers={"Access-Control-Allow-Origin": "*"}))
        else:
            pagina.route("**/foto.example/**", lambda ruta: ruta.abort())

    @staticmethod
    def _lanzar(pagina, cuantos=2):
        pagina.click("#abrir-ajustes")
        pagina.wait_for_timeout(300)
        pagina.fill("#clave-busqueda", "k")
        pagina.fill("#motor-busqueda", "cx")
        pagina.click("#guardar-ajustes")
        pagina.wait_for_timeout(300)
        pagina.evaluate(f"PRODUCTOS = PRODUCTOS.slice(0, {cuantos})")
        pagina.click("#buscar-fotos")
        pagina.wait_for_function(
            "document.getElementById('detalle-progreso').textContent.includes('añadidas')",
            timeout=45000,
        )
        return pagina.inner_text("#detalle-progreso")

    def test_descarga_y_guarda_las_fotos_encontradas(self, pagina):
        self._simular(pagina)
        assert "2 fotos añadidas" in self._lanzar(pagina)
        assert pagina.evaluate("estado.fotos.size") == 2

    def test_cuenta_aparte_las_que_no_se_dejan_descargar(self, pagina):
        # Es el caso corriente: el sitio de origen no autoriza la lectura.
        pagina.tolerar_errores = True   # el navegador registra el fallo de red
        self._simular(pagina, imagen_accesible=False)
        detalle = self._lanzar(pagina)
        assert "0 fotos añadidas" in detalle
        assert "no se dejaron descargar" in detalle
        assert pagina.evaluate("estado.fotos.size") == 0

    def test_informa_cuando_la_busqueda_no_encuentra_nada(self, pagina):
        self._simular(pagina, resultados=False)
        assert "sin resultados" in self._lanzar(pagina)

    def test_la_busqueda_se_puede_cancelar(self, pagina):
        self._simular(pagina)
        pagina.click("#abrir-ajustes")
        pagina.wait_for_timeout(300)
        pagina.fill("#clave-busqueda", "k")
        pagina.fill("#motor-busqueda", "cx")
        pagina.click("#guardar-ajustes")
        pagina.wait_for_timeout(300)
        pagina.evaluate("PRODUCTOS = PRODUCTOS.slice(0, 25)")
        pagina.click("#buscar-fotos")
        pagina.wait_for_timeout(1200)
        pagina.click("#cancelar-busqueda")
        pagina.wait_for_function(
            "document.getElementById('detalle-progreso').textContent.includes('añadidas')",
            timeout=45000,
        )
        # Si de verdad se cortó, no llegó a las 25.
        assert pagina.evaluate("estado.fotos.size") < 25
