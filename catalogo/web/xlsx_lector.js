/* Lectura de archivos .xlsx dentro del navegador, sin dependencias.

   Un .xlsx es un ZIP con documentos XML. Descomprimirlo a mano sería inviable,
   pero los navegadores traen DecompressionStream, que hace el inflado nativo:
   basta con recorrer el directorio central del ZIP y pasarle cada entrada.

   Se devuelve una matriz de celdas por hoja; interpretar qué significa cada
   columna es trabajo de parser.js, porque depende de cómo venga el archivo. */

const ZIP_FIRMA_CENTRAL = 0x02014b50;
const ZIP_FIRMA_FINAL = 0x06054b50;

function localizarFinal(vista) {
  // El registro final va al final del archivo, pero puede llevar un comentario
  // detrás, así que se busca hacia atrás dentro de los últimos 64 KB.
  const minimo = Math.max(0, vista.byteLength - 65558);
  for (let i = vista.byteLength - 22; i >= minimo; i--) {
    if (vista.getUint32(i, true) === ZIP_FIRMA_FINAL) return i;
  }
  throw new Error('El archivo no parece un .xlsx válido (falta el índice del ZIP).');
}

async function inflar(bytes, metodo) {
  if (metodo === 0) return bytes;              // almacenado sin comprimir
  if (metodo !== 8) throw new Error(`Compresión no soportada (método ${metodo}).`);
  if (typeof DecompressionStream === 'undefined') {
    throw new Error('Este navegador no puede descomprimir el archivo. Pruebe con Chrome, Safari o Firefox actualizados.');
  }
  const flujo = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('deflate-raw'));
  return new Uint8Array(await new Response(flujo).arrayBuffer());
}

/** Devuelve {ruta: texto} con el contenido de cada entrada del ZIP. */
async function abrirZip(bufer) {
  const bytes = new Uint8Array(bufer);
  const vista = new DataView(bufer);
  const final = localizarFinal(vista);
  const cantidad = vista.getUint16(final + 10, true);
  let cursor = vista.getUint32(final + 16, true);

  const decodificador = new TextDecoder('utf-8');
  const entradas = {};

  for (let i = 0; i < cantidad; i++) {
    if (vista.getUint32(cursor, true) !== ZIP_FIRMA_CENTRAL) break;

    const metodo = vista.getUint16(cursor + 10, true);
    const comprimido = vista.getUint32(cursor + 20, true);
    const largoNombre = vista.getUint16(cursor + 28, true);
    const largoExtra = vista.getUint16(cursor + 30, true);
    const largoComentario = vista.getUint16(cursor + 32, true);
    const desplazamiento = vista.getUint32(cursor + 42, true);
    const nombre = decodificador.decode(bytes.subarray(cursor + 46, cursor + 46 + largoNombre));

    // La cabecera local repite los tamaños de nombre y extra, y pueden no
    // coincidir con los del directorio: hay que leerlos de ahí.
    const nombreLocal = vista.getUint16(desplazamiento + 26, true);
    const extraLocal = vista.getUint16(desplazamiento + 28, true);
    const inicio = desplazamiento + 30 + nombreLocal + extraLocal;

    if (/\.(xml|rels)$/i.test(nombre)) {
      const crudo = bytes.subarray(inicio, inicio + comprimido);
      entradas[nombre] = decodificador.decode(await inflar(crudo, metodo));
    }

    cursor += 46 + largoNombre + largoExtra + largoComentario;
  }

  return entradas;
}

const desescapar = (texto) => texto
  .replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"')
  .replace(/&apos;/g, "'")
  .replace(/&#x([0-9A-Fa-f]+);/g, (_, h) => String.fromCodePoint(parseInt(h, 16)))
  .replace(/&#(\d+);/g, (_, d) => String.fromCodePoint(Number(d)))
  .replace(/&amp;/g, '&');   // el ampersand va al final, o desharía los demás

/** Textos de xl/sharedStrings.xml, donde Excel guarda las cadenas repetidas. */
function leerCadenas(xml) {
  if (!xml) return [];
  return [...xml.matchAll(/<si>([\s\S]*?)<\/si>/g)].map((entrada) => {
    // Una celda con formato mixto parte su texto en varios <t>.
    const trozos = [...entrada[1].matchAll(/<t[^>]*>([\s\S]*?)<\/t>/g)];
    return desescapar(trozos.map((t) => t[1]).join(''));
  });
}

const columnaANumero = (referencia) => {
  const letras = referencia.match(/^[A-Z]+/)[0];
  let n = 0;
  for (const letra of letras) n = n * 26 + (letra.charCodeAt(0) - 64);
  return n - 1;
};

function leerHoja(xml, cadenas) {
  const filas = [];

  for (const fila of xml.matchAll(/<row[^>]*>([\s\S]*?)<\/row>/g)) {
    const celdas = [];
    // La celda vacía va autocerrada (`<c r="A1" s="1"/>`). Esa alternativa tiene
    // que probarse primero: si no, `<c ...>` la acepta y el motor sigue buscando
    // el `</c>` de la celda siguiente, tragándose su contenido.
    for (const celda of fila[1].matchAll(/<c\s([^>]*?)\/>|<c\s([^>]*?)>([\s\S]*?)<\/c>/g)) {
      const atributos = celda[1] || celda[2] || '';
      const cuerpo = celda[3] || '';
      const referencia = (atributos.match(/r="([A-Z]+\d+)"/) || [])[1];
      const tipo = (atributos.match(/t="([^"]+)"/) || [])[1];

      let valor = null;
      if (tipo === 's') {
        const indice = (cuerpo.match(/<v>(\d+)<\/v>/) || [])[1];
        valor = indice !== undefined ? cadenas[Number(indice)] : null;
      } else if (tipo === 'inlineStr') {
        const trozos = [...cuerpo.matchAll(/<t[^>]*>([\s\S]*?)<\/t>/g)];
        valor = trozos.length ? desescapar(trozos.map((t) => t[1]).join('')) : null;
      } else {
        const bruto = (cuerpo.match(/<v>([\s\S]*?)<\/v>/) || [])[1];
        if (bruto !== undefined) {
          if (tipo === 'str') {
            valor = desescapar(bruto);
          } else {
            // Una celda numérica guarda el número, no su apariencia: el código
            // «0100» está almacenado con ceros delante pero vale 100, y así hay
            // que leerlo para que coincida con el catálogo generado.
            const numero = Number(bruto);
            valor = (Number.isFinite(numero) && Math.abs(numero) < 1e15)
              ? String(numero) : bruto;
          }
        }
      }

      const posicion = referencia ? columnaANumero(referencia) : celdas.length;
      while (celdas.length < posicion) celdas.push(null);
      celdas[posicion] = valor;
    }
    filas.push(celdas);
  }

  return filas;
}

/**
 * Lee el libro completo.
 * @returns {Promise<Array<{nombre: string, filas: Array<Array<string|null>>}>>}
 */
async function leerLibro(bufer) {
  const entradas = await abrirZip(bufer);
  const cadenas = leerCadenas(entradas['xl/sharedStrings.xml']);

  // Los nombres visibles de las hojas están en workbook.xml, en el mismo orden
  // que los archivos sheetN.xml.
  const nombres = [...(entradas['xl/workbook.xml'] || '')
    .matchAll(/<sheet[^>]*name="([^"]*)"/g)].map((m) => desescapar(m[1]));

  const rutas = Object.keys(entradas)
    .filter((ruta) => /^xl\/worksheets\/sheet\d+\.xml$/.test(ruta))
    .sort((a, b) => Number(a.match(/\d+/)[0]) - Number(b.match(/\d+/)[0]));

  if (!rutas.length) throw new Error('El archivo no contiene ninguna hoja de cálculo.');

  return rutas.map((ruta, indice) => ({
    nombre: nombres[indice] || `Hoja ${indice + 1}`,
    filas: leerHoja(entradas[ruta], cadenas),
  }));
}
