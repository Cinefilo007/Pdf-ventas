"""Pruebas del parser sobre los casos raros del volcado de PDF a Excel."""

from __future__ import annotations

from pathlib import Path

import pytest

from catalogo.parser_excel import (
    _clasificar_fila,
    _nombres_de_seccion,
    _parsear_producto,
    _tokenizar,
    agrupar_por_categoria,
    leer_productos,
)

EXCEL = Path(__file__).resolve().parents[1] / "datos/entrada/Precios_Tinito_Maturin.xlsx"


def _producto(fila, marca="MARCA"):
    return _parsear_producto(_tokenizar(fila), "PROV", marca, "Hoja", 1)


class TestTokenizado:
    def test_separa_campos_fusionados_por_espacios(self):
        # El volcado pega modelo y cantidad por bulto en una sola celda.
        assert _tokenizar(["HEINZ_15228            24"]) == ["HEINZ_15228", "24"]

    def test_conserva_los_espacios_internos_de_la_descripcion(self):
        # Dos espacios son parte del texto; sólo tres o más separan campos.
        assert _tokenizar(["GEL. LIMON 132  g."]) == ["GEL. LIMON 132  g."]

    def test_separa_las_lineas_de_una_celda(self):
        assert _tokenizar(["DIMASSI\nALEA"]) == ["DIMASSI", "ALEA"]


class TestClasificacion:
    def test_reconoce_una_fila_de_encabezado(self):
        fila = ["Cambio", "Codigo", "Modelo", "Descripción", "Stock",
                "Precio Unit\nDetal US $"]
        assert _clasificar_fila(_tokenizar(fila)) == "encabezado"

    def test_reconoce_una_fila_de_categoria(self):
        assert _clasificar_fila(_tokenizar(["ALIMENTOS HEINZ C.A."])) == "seccion"

    def test_reconoce_una_fila_de_producto(self):
        fila = ["", "2799", "HEINZ_15764", "", "24", "COL. BANANA 186G",
                "8", "0.9", "21.6"]
        assert _clasificar_fila(_tokenizar(fila)) == "producto"


class TestProducto:
    def test_columnas_en_su_posicion_habitual(self):
        producto = _producto(["", "2799", "HEINZ_15764", "", "24",
                              "COL. BANANA 186G", "8", "0.9", "21.6"])
        assert producto.codigo == "2799"
        assert producto.modelo == "HEINZ_15764"
        assert producto.cantidad_bulto == 24
        assert producto.descripcion == "COL. BANANA 186G"
        assert producto.stock == 8
        assert producto.precio_unit_detal == 0.9
        assert producto.precio_bulto_detal == 21.6

    def test_descripcion_con_tantas_letras_como_el_modelo(self):
        # "FLAN 46  g." y "HEINZ_15353" tienen cinco letras cada uno: sin
        # ponderar los espacios, el parser tomaría el modelo por descripción.
        producto = _producto(["", "2847", "HEINZ_15353", "", "48",
                              "FLAN 46  g.", "103", "1.33", "63.84"])
        assert producto.descripcion == "FLAN 46 g."
        assert producto.modelo == "HEINZ_15353"

    def test_codigo_y_modelo_fusionados_en_una_celda(self):
        producto = _producto(["2628          0601030010546", "", "", "12", "",
                              "DOVE ACONDICIONADOR OLEO NUTRICION 370ML(12)",
                              "", "6", "9.53", "114.36"])
        assert producto.codigo == "2628"
        assert producto.modelo == "0601030010546"
        assert producto.cantidad_bulto == 12

    def test_fila_sin_modelo(self):
        producto = _producto(["3154                                     24", "",
                              "ACONDICIONADOR APPLE  375ML (24)", "115",
                              "3.45", "82.8"])
        assert producto.codigo == "3154"
        assert producto.modelo == ""
        assert producto.cantidad_bulto == 24

    def test_cantidad_de_bulto_pegada_a_la_descripcion(self):
        producto = _producto(["3050", "3801010170779", "", "",
                              "24      ALEA  TOALLAS HUMEDAS AVENA 1X72UND (24)",
                              "", "", "1", "1.56", "37.44"])
        assert producto.cantidad_bulto == 24
        assert producto.descripcion.startswith("ALEA TOALLAS HUMEDAS")

    def test_producto_sin_precio(self):
        # La oferta del día viene sin precio en el archivo original.
        producto = _producto(["3267", "", "24", "",
                              "PROMO TOALLAS HUGGIES LIMPIEZA EFECTIVA 1X48UN", "218"])
        assert producto.precio_unit_detal is None
        assert producto.stock == 218

    def test_descarta_la_marca_arrastrada_hasta_el_modelo(self):
        producto = _producto(["2593", "339394", "MILKA", "12",
                              "MINI OREO GO PACKS 12/3.50Z 99g (12)",
                              "350", "2,58", "30,96"], marca="MILKA")
        assert "MILKA" not in producto.modelo
        assert producto.precio_unit_detal == 2.58


class TestSecciones:
    def test_proveedor_y_marca_en_la_misma_celda(self):
        assert _nombres_de_seccion(["C.A. SUCESORA DE JOSE PUIG & CIA.\nPUIG"]) == [
            "C.A. SUCESORA DE JOSE PUIG & CIA.", "PUIG"
        ]

    def test_marca_escondida_en_un_encabezado(self):
        assert _nombres_de_seccion(["Cambio     Codigo\nSEDAL", "Modelo"]) == ["SEDAL"]

    def test_ignora_los_rotulos_de_columna(self):
        assert _nombres_de_seccion(["Descripción", "Stock", "Precio Unit"]) == []


@pytest.mark.skipif(not EXCEL.exists(), reason="falta la lista de precios")
class TestArchivoCompleto:
    @pytest.fixture(scope="class")
    def productos(self):
        return leer_productos(str(EXCEL))

    def test_extrae_todos_los_productos(self, productos):
        assert len(productos) == 658

    def test_los_codigos_no_se_repiten(self, productos):
        codigos = [p.codigo for p in productos]
        assert len(set(codigos)) == len(codigos)

    def test_toda_descripcion_es_texto_real(self, productos):
        # Un modelo colado como descripción no tendría espacios.
        assert all(" " in p.descripcion for p in productos)

    def test_los_precios_son_coherentes(self, productos):
        """El precio por bulto tiene que ser el unitario por la cantidad.

        Es la comprobación que demuestra que las columnas se asignaron bien:
        si el parser confundiera el stock con un precio, esto fallaría.
        """
        for producto in productos:
            if not (producto.precio_unit_detal and producto.precio_bulto_detal
                    and producto.cantidad_bulto):
                continue
            esperado = producto.precio_unit_detal * producto.cantidad_bulto
            assert abs(esperado - producto.precio_bulto_detal) <= max(0.05, esperado * 0.02), (
                f"{producto.codigo} {producto.descripcion}"
            )

    def test_toda_categoria_tiene_nombre(self, productos):
        categorias = agrupar_por_categoria(productos)
        assert len(categorias) == 36
        assert all(c.nombre.strip() for c in categorias)

    def test_los_alias_renombran_la_categoria(self, productos):
        categorias = agrupar_por_categoria(productos, {"GALLETA": "MILKA"})
        nombres = {c.nombre for c in categorias}
        assert "MILKA" in nombres
        assert "GALLETA" not in nombres

    def test_la_clave_de_imagen_no_depende_del_alias(self, productos):
        antes = {p.codigo: p.clave_imagen for p in productos}
        agrupar_por_categoria(productos, {"GALLETA": "MILKA"})
        assert {p.codigo: p.clave_imagen for p in productos} == antes
