"""Pruebas de la aplicación web ejecutándose en un navegador real.

Comprueban lo que no se puede ver leyendo el HTML: que la paginación avance,
que el buscador filtre, que las ediciones sobrevivan a recargar la página y
que el .xlsx exportado lo pueda abrir Excel.

Necesitan Playwright con Chromium; si no está, se saltan.

    pip install playwright && playwright install chromium
"""

from __future__ import annotations

import os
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
    contexto = navegador.new_context(viewport={"width": 1000, "height": 900},
                                     accept_downloads=True)
    hoja = contexto.new_page()
    fallos: list[str] = []
    hoja.on("pageerror", lambda e: fallos.append(str(e)))
    hoja.on("console", lambda m: fallos.append(m.text) if m.type == "error" else None)
    hoja.goto(pagina_url)
    hoja.wait_for_selector(".categoria")
    yield hoja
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

    def test_la_vista_de_impresion_trae_el_catalogo_entero(self, pagina):
        # El PDF no debe salir recortado a la página que se esté viendo.
        pagina.evaluate(
            "document.getElementById('impresion').innerHTML = dibujarParaImprimir()"
        )
        filas = pagina.eval_on_selector_all("#impresion tbody tr", "e => e.length")
        assert filas == 65
        assert pagina.eval_on_selector_all("#impresion .bloque-impresion",
                                           "e => e.length") == 3  # índice + 2
