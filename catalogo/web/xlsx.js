/* Generador de archivos .xlsx sin dependencias externas.

   Un .xlsx es un ZIP con varios XML dentro. Como la página no puede cargar
   librerías de terceros, aquí se arma el ZIP a mano usando el método "stored"
   (sin compresión), que sólo necesita calcular el CRC32 de cada entrada.
   Excel, LibreOffice y Google Sheets abren el resultado sin problema. */

const CRC_TABLA = (() => {
  const tabla = new Uint32Array(256);
  for (let i = 0; i < 256; i++) {
    let c = i;
    for (let j = 0; j < 8; j++) c = (c & 1) ? (0xEDB88320 ^ (c >>> 1)) : (c >>> 1);
    tabla[i] = c >>> 0;
  }
  return tabla;
})();

function crc32(bytes) {
  let c = 0xFFFFFFFF;
  for (let i = 0; i < bytes.length; i++) c = CRC_TABLA[(c ^ bytes[i]) & 0xFF] ^ (c >>> 8);
  return (c ^ 0xFFFFFFFF) >>> 0;
}

function crearZip(archivos) {
  const codificador = new TextEncoder();
  const entradas = archivos.map((a) => ({
    nombre: codificador.encode(a.nombre),
    datos: codificador.encode(a.contenido),
  }));

  const locales = [];
  const centrales = [];
  let desplazamiento = 0;

  for (const entrada of entradas) {
    const suma = crc32(entrada.datos);
    const tamano = entrada.datos.length;

    const cabecera = new DataView(new ArrayBuffer(30));
    cabecera.setUint32(0, 0x04034b50, true);   // firma
    cabecera.setUint16(4, 20, true);           // versión necesaria
    cabecera.setUint16(8, 0, true);            // método: almacenado
    cabecera.setUint32(14, suma, true);
    cabecera.setUint32(18, tamano, true);      // comprimido
    cabecera.setUint32(22, tamano, true);      // sin comprimir
    cabecera.setUint16(26, entrada.nombre.length, true);
    locales.push(new Uint8Array(cabecera.buffer), entrada.nombre, entrada.datos);

    const central = new DataView(new ArrayBuffer(46));
    central.setUint32(0, 0x02014b50, true);
    central.setUint16(4, 20, true);
    central.setUint16(6, 20, true);
    central.setUint16(10, 0, true);
    central.setUint32(16, suma, true);
    central.setUint32(20, tamano, true);
    central.setUint32(24, tamano, true);
    central.setUint16(28, entrada.nombre.length, true);
    central.setUint32(42, desplazamiento, true);
    centrales.push(new Uint8Array(central.buffer), entrada.nombre);

    desplazamiento += 30 + entrada.nombre.length + tamano;
  }

  const tamanoCentral = centrales.reduce((n, p) => n + p.length, 0);
  const fin = new DataView(new ArrayBuffer(22));
  fin.setUint32(0, 0x06054b50, true);
  fin.setUint16(8, entradas.length, true);
  fin.setUint16(10, entradas.length, true);
  fin.setUint32(12, tamanoCentral, true);
  fin.setUint32(16, desplazamiento, true);

  const partes = [...locales, ...centrales, new Uint8Array(fin.buffer)];
  const total = partes.reduce((n, p) => n + p.length, 0);
  const salida = new Uint8Array(total);
  let cursor = 0;
  for (const parte of partes) { salida.set(parte, cursor); cursor += parte.length; }
  return salida;
}

const escaparXml = (texto) => String(texto ?? '')
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  .replace(/"/g, '&quot;')
  // Excel rechaza el archivo entero si aparece un carácter de control.
  .replace(/[\x00-\x08\x0B\x0C\x0E-\x1F]/g, '');

const columna = (n) => {
  let nombre = '';
  while (n > 0) { const r = (n - 1) % 26; nombre = String.fromCharCode(65 + r) + nombre; n = (n - r - 1) / 26; }
  return nombre;
};

/* Construye la hoja. Los números van como tipo numérico y el texto en línea,
   que evita tener que mantener la tabla de cadenas compartidas. */
function hoja(encabezados, filas) {
  const lineas = [];

  lineas.push('<row r="1">' + encabezados.map((titulo, i) =>
    `<c r="${columna(i + 1)}1" t="inlineStr" s="1"><is><t>${escaparXml(titulo)}</t></is></c>`
  ).join('') + '</row>');

  filas.forEach((fila, f) => {
    const celdas = fila.map((valor, i) => {
      const ref = `${columna(i + 1)}${f + 2}`;
      if (valor === null || valor === undefined || valor === '') return '';
      if (typeof valor === 'number' && Number.isFinite(valor)) {
        return `<c r="${ref}"><v>${valor}</v></c>`;
      }
      return `<c r="${ref}" t="inlineStr"><is><t xml:space="preserve">${escaparXml(valor)}</t></is></c>`;
    }).join('');
    lineas.push(`<row r="${f + 2}">${celdas}</row>`);
  });

  const anchos = encabezados.map((titulo, i) => {
    const largo = Math.max(String(titulo).length,
      ...filas.slice(0, 400).map((f) => String(f[i] ?? '').length));
    return `<col min="${i + 1}" max="${i + 1}" width="${Math.min(58, Math.max(9, largo + 3))}" customWidth="1"/>`;
  }).join('');

  return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<cols>${anchos}</cols>
<sheetData>${lineas.join('')}</sheetData>
</worksheet>`;
}

function construirLibro(nombreHoja, encabezados, filas) {
  return crearZip([
    {
      nombre: '[Content_Types].xml',
      contenido: `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>
</Types>`,
    },
    {
      nombre: '_rels/.rels',
      contenido: `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>`,
    },
    {
      nombre: 'xl/workbook.xml',
      contenido: `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
<sheets><sheet name="${escaparXml(nombreHoja).slice(0, 31)}" sheetId="1" r:id="rId1"/></sheets>
</workbook>`,
    },
    {
      nombre: 'xl/_rels/workbook.xml.rels',
      contenido: `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>`,
    },
    {
      nombre: 'xl/styles.xml',
      contenido: `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts>
<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FFA83A16"/><bgColor indexed="64"/></patternFill></fill></fills>
<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/></cellXfs>
</styleSheet>`,
    },
    { nombre: 'xl/worksheets/sheet1.xml', contenido: hoja(encabezados, filas) },
  ]);
}
