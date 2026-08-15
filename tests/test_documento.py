"""Pruebas del .docx generado, sobre todo del índice clickeable."""

from __future__ import annotations

import re
import zipfile
from pathlib import Path

import pytest

from catalogo.docx_builder import ConstructorCatalogo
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
        Categoria("DOVE", {"DIMASSI"},
                  [_producto("3", "DOVE JABON ORIGINAL 90GR", "DOVE")]),
    ]


@pytest.fixture
def xml(categorias, tmp_path):
    ruta = ConstructorCatalogo(categorias, empresa="Prueba").construir(
        tmp_path / "cat.docx"
    )
    with zipfile.ZipFile(ruta) as paquete:
        return paquete.read("word/document.xml").decode("utf-8")


class TestIndice:
    def test_cada_categoria_tiene_su_marcador(self, xml):
        marcadores = set(re.findall(r'w:bookmarkStart[^>]*w:name="([^"]+)"', xml))
        assert {"cat_heinz", "cat_dove", "indice_categorias"} <= marcadores

    def test_todo_enlace_apunta_a_un_marcador_existente(self, xml):
        marcadores = set(re.findall(r'w:bookmarkStart[^>]*w:name="([^"]+)"', xml))
        enlaces = set(re.findall(r'w:hyperlink w:anchor="([^"]+)"', xml))
        assert enlaces, "el documento debería tener enlaces internos"
        assert enlaces <= marcadores

    def test_cada_categoria_enlaza_de_vuelta_al_indice(self, xml):
        vueltas = re.findall(r'w:hyperlink w:anchor="indice_categorias"', xml)
        assert len(vueltas) == 2  # una por categoría


class TestEstructuraOoxml:
    """Word y LibreOffice rechazan el archivo entero si el orden es incorrecto."""

    def test_las_propiedades_van_delante_en_cada_parrafo(self, xml):
        for parrafo in re.findall(r"<w:p[ >].*?</w:p>", xml, re.DOTALL):
            if "<w:pPr>" not in parrafo:
                continue
            hijos = re.findall(r"<(w:[a-zA-Z]+)[ />]", parrafo)
            assert hijos[1] == "w:pPr", parrafo[:160]

    def test_el_sombreado_precede_a_la_alineacion_vertical(self, xml):
        for propiedades in re.findall(r"<w:tcPr>.*?</w:tcPr>", xml, re.DOTALL):
            if "<w:shd" in propiedades and "<w:vAlign" in propiedades:
                assert propiedades.index("<w:shd") < propiedades.index("<w:vAlign")

    def test_el_documento_se_puede_reabrir(self, categorias, tmp_path):
        from docx import Document

        ruta = ConstructorCatalogo(categorias).construir(tmp_path / "c.docx")
        documento = Document(ruta)
        # Portada (banda + cifras), índice y una tabla por categoría.
        assert len(documento.tables) == 5
        assert len(documento.paragraphs) > 10


class TestColumnas:
    def test_por_defecto_muestra_lo_pedido_y_nada_mas(self, categorias):
        constructor = ConstructorCatalogo(categorias)
        etiquetas = [c.etiqueta for c in constructor.columnas]
        assert etiquetas == ["Foto", "Código", "Modelo", "Cant. bulto", "Descripción"]

    def test_los_precios_son_opcionales(self, categorias):
        constructor = ConstructorCatalogo(categorias, mostrar_precios=True)
        etiquetas = [c.etiqueta for c in constructor.columnas]
        assert "Precio unit. US$" in etiquetas

    def test_las_columnas_llenan_el_ancho_de_la_pagina(self, categorias):
        for opciones in ({}, {"mostrar_precios": True}, {"mostrar_stock": True}):
            constructor = ConstructorCatalogo(categorias, **opciones)
            total = sum(c.ancho.cm for c in constructor.columnas)
            assert total == pytest.approx(ConstructorCatalogo.ANCHO_UTIL_CM, abs=0.01)

    def test_no_se_reservan_columnas_de_precio_mayor_sin_datos(self, categorias):
        # El Excel trae esas columnas vacías; no deben ocupar espacio.
        constructor = ConstructorCatalogo(categorias, mostrar_precios=True)
        assert not any("mayor" in c.etiqueta for c in constructor.columnas)


class TestImagenes:
    def test_una_foto_vertical_no_estira_la_fila(self, categorias, tmp_path):
        from PIL import Image

        foto = tmp_path / "alta.jpg"
        Image.new("RGB", (200, 800), "white").save(foto)
        categorias[0].productos[0].imagen = str(foto)

        constructor = ConstructorCatalogo(categorias, ancho_imagen_cm=2.4)
        ancho, alto = constructor._encajar(str(foto))
        assert alto.cm <= 2.4 + 1e-6
        assert ancho.cm == pytest.approx(0.6, abs=0.01)

    def test_una_imagen_ilegible_no_aborta_el_catalogo(self, categorias, tmp_path):
        rota = tmp_path / "rota.jpg"
        rota.write_bytes(b"esto no es una imagen")
        categorias[0].productos[0].imagen = str(rota)

        ruta = ConstructorCatalogo(categorias).construir(tmp_path / "c.docx")
        assert Path(ruta).exists()
