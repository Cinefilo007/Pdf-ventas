"""Pruebas de la página web del catálogo."""

from __future__ import annotations

import re

import pytest

from catalogo.html_builder import construir_html
from catalogo.modelos import Categoria, Producto


def _producto(codigo: str, descripcion: str, marca: str = "HEINZ") -> Producto:
    return Producto(
        proveedor="ALIMENTOS HEINZ C.A.", marca=marca, codigo=codigo,
        modelo=f"MOD_{codigo}", cantidad_bulto=24, descripcion=descripcion,
        stock=10, precio_unit_detal=1.5, precio_bulto_detal=36.0,
        precio_unit_mayor=None, precio_bulto_mayor=None, hoja="Table 1", fila=1,
    )


@pytest.fixture
def categorias():
    return [
        Categoria("HEINZ", {"ALIMENTOS HEINZ C.A."},
                  [_producto("1", "KETCHUP 397 G"), _producto("2", "MOSTAZA 195 G")]),
        Categoria("ST MORITZ", {"CHOCOLATES ST MORITZ, C.A."},
                  [_producto("3", "CHOCOLATE BLANCO 32g", "ST MORITZ")]),
    ]


@pytest.fixture
def pagina(categorias, tmp_path):
    ruta = construir_html(categorias, tmp_path / "c.html", titulo="Catálogo",
                          empresa="Distribuidora")
    return ruta.read_text(encoding="utf-8")


class TestNavegacion:
    def test_el_indice_lleva_a_cada_categoria(self, pagina):
        secciones = set(re.findall(r'<section class="grupo" id="([^"]+)"', pagina))
        enlaces = set(re.findall(r'href="#([^"]+)"', pagina))
        assert secciones == {"cat_heinz", "cat_st_moritz"}
        assert secciones <= enlaces

    def test_ningun_enlace_queda_sin_destino(self, pagina):
        destinos = set(re.findall(r'id="([^"]+)"', pagina))
        enlaces = set(re.findall(r'href="#([^"]+)"', pagina))
        assert enlaces <= destinos

    def test_aparecen_todos_los_productos(self, pagina):
        assert pagina.count('class="articulo"') == 3


class TestAutonomia:
    """El archivo tiene que funcionar solo, sin red ni carpetas al lado."""

    def test_no_pide_ningun_recurso_externo(self, pagina):
        assert not re.findall(r'(?:src|href)="https?://', pagina)

    def test_las_fotos_van_incrustadas_en_el_archivo(self, categorias, tmp_path):
        from PIL import Image

        foto = tmp_path / "f.jpg"
        Image.new("RGB", (60, 60), "white").save(foto)
        categorias[0].productos[0].imagen = str(foto)

        pagina = construir_html(categorias, tmp_path / "c.html").read_text(encoding="utf-8")
        assert 'src="data:image/jpeg;base64,' in pagina

    def test_sin_fotos_no_se_dibuja_la_columna(self, pagina):
        assert 'class="sin-fotos"' in pagina
        assert 'class="foto' not in pagina


class TestTemas:
    def test_el_fondo_de_la_pagina_es_explicito(self, pagina):
        # Un body transparente adopta el fondo del anfitrión y deja texto
        # de un tema sobre el fondo del otro.
        cuerpo = re.search(r"\nbody \{(.*?)\}", pagina, re.DOTALL).group(1)
        assert "background: var(--papel)" in cuerpo

    def test_los_tres_estados_de_tema_estan_definidos(self, pagina):
        assert re.search(r"^:root \{", pagina, re.MULTILINE)
        assert ':root:not([data-theme="light"])' in pagina
        assert ':root[data-theme="dark"]' in pagina

    def test_cada_tema_define_la_paleta_completa(self, pagina):
        def tokens(bloque):
            return set(re.findall(r"(--[a-z-]+):", bloque))

        claro = tokens(re.search(r"^:root \{(.*?)\n\}", pagina, re.DOTALL | re.MULTILINE).group(1))
        oscuro = tokens(re.search(r':root\[data-theme="dark"\] \{(.*?)\n\}',
                                  pagina, re.DOTALL).group(1))
        assert oscuro <= claro, "el tema oscuro define tokens que el claro no tiene"
        # Los colores se redefinen; las tipografías se heredan del tema claro.
        assert {"--papel", "--tinta", "--sello", "--borde"} <= oscuro


class TestEscapado:
    def test_el_texto_del_producto_se_escapa(self, categorias, tmp_path):
        categorias[0].productos[0].descripcion = 'SALSA <b>"picante"</b> & Cía.'
        pagina = construir_html(categorias, tmp_path / "c.html").read_text(encoding="utf-8")
        assert "SALSA &lt;b&gt;" in pagina
        assert "<b>picante" not in pagina


class TestFragmento:
    def test_omite_el_esqueleto_pero_conserva_el_titulo(self, categorias, tmp_path):
        pagina = construir_html(categorias, tmp_path / "c.html", titulo="Catálogo",
                                fragmento=True).read_text(encoding="utf-8")
        assert pagina.startswith("<title>Catálogo</title>")
        for etiqueta in ("<!doctype", "<html", "<head>", "<body>"):
            assert etiqueta not in pagina.lower()

    def test_el_archivo_completo_si_lleva_esqueleto(self, pagina):
        assert pagina.startswith("<!doctype html>")
        assert pagina.rstrip().endswith("</html>")
