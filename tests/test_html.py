"""Pruebas de la aplicación web del catálogo.

La página ya no lleva los productos escritos en el marcado: los recibe como
JSON y los dibuja con JavaScript. Por eso lo que se comprueba aquí son los
datos incrustados y el andamiaje, y la conducta (paginar, buscar, editar,
exportar) se prueba en un navegador de verdad en ``test_navegador.py``.
"""

from __future__ import annotations

import json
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
    return construir_html(categorias, tmp_path / "c.html", titulo="Catálogo",
                          empresa="Distribuidora").read_text(encoding="utf-8")


def _datos(pagina: str) -> dict:
    crudo = re.search(r"const DATOS = (\{.*?\});</script>", pagina, re.DOTALL).group(1)
    return json.loads(crudo.replace(r"<\/", "</"))


class TestDatosIncrustados:
    def test_lleva_todas_las_categorias_y_productos(self, pagina):
        datos = _datos(pagina)
        assert [c["nombre"] for c in datos["categorias"]] == ["HEINZ", "ST MORITZ"]
        assert sum(len(c["productos"]) for c in datos["categorias"]) == 3

    def test_cada_producto_trae_los_campos_de_la_tabla(self, pagina):
        producto = _datos(pagina)["categorias"][0]["productos"][0]
        assert set(producto) == {"codigo", "modelo", "descripcion",
                                 "cantidad_bulto", "imagen"}
        assert producto["descripcion"] == "KETCHUP 397 G"
        assert producto["cantidad_bulto"] == 24

    def test_cada_categoria_recibe_un_icono_disponible(self, pagina):
        datos = _datos(pagina)
        for categoria in datos["categorias"]:
            assert categoria["icono"] in datos["iconos"]
            assert datos["iconos"][categoria["icono"]].startswith("<svg")
            assert categoria["familia"]

    def test_la_portada_del_pdf_tiene_lo_que_necesita(self, pagina):
        datos = _datos(pagina)
        assert datos["titulo"] == "Catálogo"
        assert datos["empresa"] == "Distribuidora"
        assert re.fullmatch(r"\d{2}/\d{2}/\d{4}", datos["fecha"])


class TestAndamiaje:
    def test_estan_los_controles_que_usa_la_aplicacion(self, pagina):
        for identificador in ("buscar", "contenido", "migas", "aviso", "impresion",
                              "alternar-edicion", "exportar", "exportar-pdf",
                              "cifra-productos"):
            assert f'id="{identificador}"' in pagina, identificador

    def test_incluye_el_guion_y_el_generador_de_excel(self, pagina):
        assert "function construirLibro" in pagina
        assert "function dibujarParaImprimir" in pagina

    def test_avisa_si_no_hay_javascript(self, pagina):
        assert "<noscript>" in pagina


class TestAutonomia:
    """El archivo tiene que funcionar solo, sin red ni carpetas al lado."""

    def test_no_pide_ningun_recurso_externo(self, pagina):
        assert not re.findall(r'(?:src|href)="https?://', pagina)

    def test_las_fotos_van_incrustadas_en_el_archivo(self, categorias, tmp_path):
        from PIL import Image

        foto = tmp_path / "f.jpg"
        Image.new("RGB", (60, 60), "white").save(foto)
        categorias[0].productos[0].imagen = str(foto)

        datos = _datos(construir_html(categorias, tmp_path / "c.html")
                       .read_text(encoding="utf-8"))
        assert datos["categorias"][0]["productos"][0]["imagen"].startswith(
            "data:image/jpeg;base64,")

    def test_sin_foto_el_producto_queda_en_nulo(self, pagina):
        assert _datos(pagina)["categorias"][0]["productos"][0]["imagen"] is None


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

    def test_el_tema_oscuro_no_inventa_tokens(self, pagina):
        def tokens(bloque):
            return set(re.findall(r"(--[a-z0-9-]+):", bloque))

        claro = tokens(re.search(r"^:root \{(.*?)\n\}", pagina,
                                 re.DOTALL | re.MULTILINE).group(1))
        oscuro = tokens(re.search(r':root\[data-theme="dark"\] \{(.*?)\n\}',
                                  pagina, re.DOTALL).group(1))
        assert oscuro <= claro
        assert {"--papel", "--tinta", "--sello", "--borde"} <= oscuro


class TestEscapado:
    def test_el_texto_del_producto_viaja_seguro(self, categorias, tmp_path):
        # Va dentro de un <script>: lo peligroso no es «<b>» sino «</script>».
        categorias[0].productos[0].descripcion = 'SALSA </script><b>"picante"</b>'
        pagina = construir_html(categorias, tmp_path / "c.html").read_text(encoding="utf-8")

        datos = _datos(pagina)
        assert datos["categorias"][0]["productos"][0]["descripcion"] == \
            'SALSA </script><b>"picante"</b>'


class TestFragmento:
    def test_omite_el_esqueleto_pero_conserva_el_titulo(self, categorias, tmp_path):
        pagina = construir_html(categorias, tmp_path / "c.html", titulo="Catálogo",
                                fragmento=True).read_text(encoding="utf-8")
        assert pagina.startswith("<title>Catálogo</title>")
        for etiqueta in ("<!doctype", "<html ", "<head>", "<body>"):
            assert etiqueta not in pagina.lower()

    def test_el_archivo_completo_si_lleva_esqueleto(self, pagina):
        assert pagina.startswith("<!doctype html>")
        assert pagina.rstrip().endswith("</html>")
