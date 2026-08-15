# Catálogo interactivo de productos

Convierte la lista de precios en Excel en un catálogo con fotos, índice de
categorías clickeable y formato editable, listo para compartir con el cliente en
Google Docs y exportar a PDF.

```
                                        ┌→ .docx  →  Google Docs  →  PDF
Excel  →  parser  →  búsqueda de fotos ─┼→ .html  →  tablet o teléfono
                                        └→ .pdf
```

## Los tres formatos

| Formato | Cuándo usarlo |
|---|---|
| **.docx** | para que el cliente lo edite en Word o Google Docs, cambie fotos y exporte a PDF |
| **.html** | para consultarlo en tablet o teléfono: un solo archivo, con buscador, se abre en cualquier navegador |
| **.pdf** | para enviarlo o imprimirlo tal cual; conserva los enlaces del índice |

Un `.docx` es por dentro un archivo zip. Si su tablet lo muestra como zip en
vez de abrirlo, le falta una app que lo lea (Google Docs, Word o WPS Office);
para verlo sin instalar nada, use el `.html` o el `.pdf`.

## Qué genera

- **Portada** con el nombre de la empresa, el total de productos y la fecha.
- **Índice de categorías clickeable**: cada categoría es un enlace que salta a
  su sección, y cada sección tiene un «↑ Volver al índice». Los enlaces siguen
  funcionando después de convertir a Google Docs y después de exportar a PDF.
- **Una sección por categoría** con la tabla de productos: foto, código,
  modelo, cantidad por bulto y descripción.
- Todo es **editable**: el cliente puede cambiar cualquier foto con clic
  derecho › «Reemplazar imagen», reordenar filas o corregir textos.

## Instalación

```bash
pip install -r requirements.txt
```

## Uso

```bash
# 1. Sólo el documento, sin fotos. Rápido, para revisar el formato.
python -m catalogo

# 2. Los tres formatos a la vez
python -m catalogo --formato docx html pdf

# 3. Con búsqueda automática de fotos (requiere las claves de API, ver abajo)
python -m catalogo --imagenes --formato docx html

# 4. Todo y publicado en Drive, compartido con el cliente
python -m catalogo --imagenes --subir --compartir cliente@ejemplo.com
```

El resultado queda en `datos/salida/`, junto a un `Catalogo.json` con los datos
extraídos del Excel por si quiere revisarlos.

El PDF se genera con LibreOffice (`sudo apt install libreoffice-writer`). Si no
lo tiene instalado, puede obtener el mismo PDF desde Google Docs con
*Archivo › Descargar › Documento PDF*.

### Opciones útiles

| Opción | Para qué |
|---|---|
| `--formato docx html pdf` | qué formatos generar (por defecto sólo `docx`) |
| `--excel RUTA` | usar otra lista de precios |
| `--limite 20` | procesar sólo 20 productos, para probar sin gastar cuota |
| `--con-precios` | añadir las columnas de precio unitario y por bulto |
| `--con-stock` | añadir la columna de existencias |
| `--generar-faltantes` | cuando la búsqueda no encuentra foto, generar una ilustración con Gemini |
| `--enlace-publico` | que cualquiera con el enlace pueda editar |
| `--carpeta-drive ID` | dejar el documento en una carpeta concreta de Drive |

## Configuración de las APIs de Google

Las fotos y la publicación en Drive necesitan credenciales. Están explicadas
paso a paso en **[docs/GUIA_CONFIGURACION.md](docs/GUIA_CONFIGURACION.md)**.

```bash
cp .env.example .env      # y rellenar las claves
set -a && source .env && set +a
```

Sin credenciales el programa no falla: genera el documento con el hueco de la
foto vacío, listo para que el cliente pegue las suyas.

## Renombrar o fusionar categorías

Las categorías salen de la marca de cada producto. Para cambiar cómo se ven,
edite `configuracion/categorias.json` sin tocar el Excel:

```json
{
  "GALLETA": "MILKA",
  "ST MORIZT": "ST MORITZ"
}
```

## Cómo está organizado

| Archivo | Responsabilidad |
|---|---|
| `catalogo/parser_excel.py` | normaliza el Excel a una lista de productos |
| `catalogo/modelos.py` | estructuras `Producto` y `Categoria` |
| `catalogo/imagenes.py` | términos de búsqueda con Gemini, descarga y caché |
| `catalogo/docx_builder.py` | maquetación del .docx |
| `catalogo/html_builder.py` | página web autocontenida, con buscador |
| `catalogo/pdf.py` | conversión a PDF con LibreOffice |
| `catalogo/google_drive.py` | subida y conversión a Google Docs |
| `catalogo/cli.py` | línea de comandos |

### Sobre el parser

La lista de precios es un volcado de PDF a Excel: cada una de las 16 hojas
tiene un número distinto de columnas, los encabezados se repiten a mitad de
tabla y hay campos fusionados dentro de una misma celda
(`"HEINZ_15228            24"`). Por eso el parser no se apoya en la posición
de las columnas: aplana cada fila a una lista de tokens y los clasifica por su
forma. La descripción es el token con más letras y espacios, a su derecha
quedan el stock y los precios, y a su izquierda el código, el modelo y la
cantidad por bulto.

Como verificación, en las 658 filas reconocidas se cumple
`precio_bulto = precio_unitario × cantidad_bulto`, lo que confirma que las
columnas se asignaron correctamente en todas.

## Pruebas

```bash
python -m pytest tests/ -v
```
