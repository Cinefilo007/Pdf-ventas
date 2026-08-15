/* Reconocimiento de la lista de precios dentro del navegador.

   Es el mismo criterio que aplica catalogo/parser_excel.py, portado aquí para
   que el cliente pueda cargar un Excel nuevo del distribuidor sin volver a
   ejecutar nada. Si los dos se tocan, hay que tocarlos a la vez.

   Se aceptan dos formas de archivo:

   - El volcado del distribuidor, con columnas distintas en cada hoja y campos
     fusionados dentro de una celda. Ahí no sirve fijarse en la posición: cada
     fila se aplana a una lista de piezas y se clasifican por su forma.
   - El Excel que exporta esta misma aplicación, con encabezados propios. Ese
     se lee por nombre de columna, que es más fiable cuando existe. */

const SEPARADOR = /\s{3,}/;

const ETIQUETAS = new Set([
  'cambio', 'codigo', 'código', 'modelo', 'descripcion', 'descripción',
  'stock', 'cantidad', 'bulto', 'precio', 'precio unit', 'precio bulto',
  'detal', 'mayor', 'unit', 'us $', 'detal us $', 'mayor us $',
  'precio unit detal us $', 'precio bulto detal us $',
  'precio unit mayor us $', 'precio bulto mayor us $',
  'cambio codigo', 'cantidad bulto',
]);

const PALABRAS_ETIQUETA = new Set([
  'cambio', 'codigo', 'código', 'modelo', 'descripción', 'descripcion',
  'stock', 'cantidad', 'bulto', 'precio', 'unit', 'detal', 'mayor', 'us', '$',
]);

const PATRON_PROVEEDOR = /(\bC\.?A\b|\bS\.?A\b|\bS\.?C\.?A\b|\bCIA\b|INDUSTRIA|DISTRIBUIDORA|INVERSIONES|ALIMENTOS|CHOCOLATES|PAPELES|GALLETERA|GRANOS|SUCESORA|VENEZOLANA|PEPSICO|OFERTAS)/i;

const ENTERO = /^\d{1,7}$/;
const DECIMAL = /^\d{1,7}[.,]\d{1,3}$/;

const esEtiqueta = (pieza) => {
  const limpio = pieza.replace(/\s+/g, ' ').trim().toLowerCase();
  if (ETIQUETAS.has(limpio)) return true;
  const palabras = limpio.split(/[\s/]+/).filter(Boolean);
  return palabras.length >= 2 && palabras.every((p) => PALABRAS_ETIQUETA.has(p));
};

const letras = (texto) => (texto.match(/[a-záéíóúüñA-ZÁÉÍÓÚÜÑ]/g) || []).length;

/* Contar sólo letras no basta: "HEINZ_15353" y "FLAN 46  g." tienen las mismas
   cinco. Lo que distingue a una descripción es que son varias palabras. */
const puntuacion = (texto) => letras(texto) + 5 * (texto.split(' ').length - 1);

const aNumero = (pieza) => {
  if (!ENTERO.test(pieza) && !DECIMAL.test(pieza)) return null;
  const valor = Number(pieza.replace(',', '.'));
  return Number.isFinite(valor) ? valor : null;
};

function despiezar(fila) {
  const piezas = [];
  for (const celda of fila) {
    if (celda === null || celda === undefined) continue;
    const texto = String(celda).trim();
    if (!texto) continue;
    for (const linea of texto.split('\n')) {
      for (const parte of linea.split(SEPARADOR)) {
        const limpio = parte.trim();
        if (limpio) piezas.push(limpio);
      }
    }
  }
  return piezas;
}

function nombresDeSeccion(fila) {
  const nombres = [];
  for (const celda of fila) {
    if (celda === null || celda === undefined) continue;
    for (const bruto of String(celda).split('\n')) {
      const linea = bruto.replace(/\s{2,}/g, ' ').trim();
      if (linea && !esEtiqueta(linea) && letras(linea) >= 3 && !/\d/.test(linea)) {
        nombres.push(linea);
      }
    }
  }
  return nombres;
}

function clasificar(piezas) {
  if (!piezas.length) return 'ignorar';

  const etiquetas = piezas.filter(esEtiqueta).length;
  const utiles = piezas.filter((p) => !esEtiqueta(p));

  if (etiquetas >= 1 && !utiles.some((p) => (letras(p) >= 6 && /\d/.test(p)) || letras(p) >= 10)) {
    return 'encabezado';
  }
  if (!utiles.length) return 'ignorar';

  const hayNumeros = utiles.some((p) => aNumero(p) !== null);
  const candidata = utiles.reduce((a, b) => (puntuacion(b) > puntuacion(a) ? b : a));

  if (letras(candidata) >= 5 && hayNumeros) return 'producto';
  if (letras(candidata) >= 2 && !hayNumeros) return 'seccion';
  return 'ignorar';
}

function leerProducto(piezas, marca) {
  const utiles = piezas.filter((p) => !esEtiqueta(p));
  if (!utiles.length) return null;

  let indice = 0;
  utiles.forEach((pieza, i) => {
    if (puntuacion(pieza) > puntuacion(utiles[indice])) indice = i;
  });

  const descripcion = utiles[indice].replace(/\s+/g, ' ').trim();
  if (!descripcion || letras(descripcion) < 5) return null;

  const izquierda = utiles.slice(0, indice);
  const derecha = utiles.slice(indice + 1).filter((p) => aNumero(p) !== null);

  let codigo = '';
  let modelo = '';
  let cantidadBulto = null;

  if (izquierda.length) {
    const resto = [...izquierda];
    const ultimo = resto[resto.length - 1];
    if (resto.length >= 2 && ENTERO.test(ultimo) && Number(ultimo) <= 999) {
      cantidadBulto = Number(resto.pop());
    }
    if (resto.length) codigo = resto.shift();
    modelo = resto.filter((p) => p.toUpperCase() !== marca.toUpperCase()).join(' ');
  }

  return {
    codigo,
    modelo,
    descripcion,
    cantidad_bulto: cantidadBulto,
    stock: derecha.length ? Math.trunc(aNumero(derecha[0])) : null,
    imagen: null,
  };
}

/* --- Excel exportado por esta misma aplicación --------------------------- */

const SIN_ACENTOS = (t) => String(t ?? '').toLowerCase()
  .normalize('NFD').replace(/[\u0300-\u036f]/g, '').trim();

function comoExportacionPropia(hojas) {
  const filas = hojas[0].filas;
  if (!filas.length) return null;

  const encabezado = filas[0].map(SIN_ACENTOS);
  const columna = (...nombres) => encabezado.findIndex((c) => nombres.includes(c));

  const iDescripcion = columna('descripcion');
  const iCategoria = columna('categoria');
  if (iDescripcion < 0 || iCategoria < 0) return null;

  const iCodigo = columna('codigo');
  const iModelo = columna('modelo');
  const iBulto = columna('cant. bulto', 'cant bulto', 'cantidad bulto');
  const iProveedor = columna('proveedor');

  const porCategoria = new Map();
  for (const fila of filas.slice(1)) {
    const descripcion = String(fila[iDescripcion] ?? '').trim();
    if (!descripcion) continue;

    const nombre = String(fila[iCategoria] ?? 'SIN CATEGORÍA').trim() || 'SIN CATEGORÍA';
    if (!porCategoria.has(nombre)) {
      porCategoria.set(nombre, {
        nombre,
        proveedor: iProveedor >= 0 ? String(fila[iProveedor] ?? '').trim() : '',
        productos: [],
      });
    }
    const bulto = iBulto >= 0 ? Number(fila[iBulto]) : NaN;
    porCategoria.get(nombre).productos.push({
      codigo: iCodigo >= 0 ? String(fila[iCodigo] ?? '').trim() : '',
      modelo: iModelo >= 0 ? String(fila[iModelo] ?? '').trim() : '',
      descripcion,
      cantidad_bulto: Number.isFinite(bulto) ? bulto : null,
      imagen: null,
    });
  }

  return porCategoria.size ? [...porCategoria.values()] : null;
}

/* --- Volcado del distribuidor -------------------------------------------- */

function comoVolcadoDeDistribuidor(hojas) {
  const contexto = { proveedor: '', marca: '', pendiente: null };
  const porMarca = new Map();

  const registrar = (nombres) => {
    if (!nombres.length) return;
    if (nombres.length >= 2) {
      contexto.proveedor = nombres[0];
      contexto.marca = nombres[nombres.length - 1];
      contexto.pendiente = contexto.marca;
      return;
    }
    const nombre = nombres[0];
    if (contexto.pendiente !== null && contexto.pendiente !== nombre) {
      contexto.proveedor = contexto.pendiente;
    } else if (PATRON_PROVEEDOR.test(nombre) || !contexto.proveedor) {
      contexto.proveedor = nombre;
    }
    contexto.marca = nombre;
    contexto.pendiente = nombre;
  };

  for (const hoja of hojas) {
    for (const fila of hoja.filas) {
      const piezas = despiezar(fila);
      const tipo = clasificar(piezas);
      if (tipo === 'ignorar') continue;

      if (tipo === 'encabezado' || tipo === 'seccion') {
        registrar(nombresDeSeccion(fila));
        continue;
      }

      const producto = leerProducto(piezas, contexto.marca);
      if (!producto) continue;

      const nombre = contexto.marca || contexto.proveedor || 'SIN CATEGORÍA';
      if (!porMarca.has(nombre)) {
        porMarca.set(nombre, { nombre, proveedor: contexto.proveedor, productos: [] });
      }
      porMarca.get(nombre).productos.push(producto);
      contexto.pendiente = null;
    }
  }

  return [...porMarca.values()];
}

/**
 * Convierte un libro leído en categorías con productos.
 * @returns {{categorias: Array, total: number, formato: string}}
 */
function interpretarLibro(hojas, alias = {}) {
  let categorias = comoExportacionPropia(hojas);
  let formato = 'exportación del catálogo';

  if (!categorias) {
    categorias = comoVolcadoDeDistribuidor(hojas);
    formato = 'lista del distribuidor';
  }

  // Renombres del catálogo (por ejemplo GALLETA → MILKA). Dos categorías que
  // se renombren igual se funden en una sola.
  if (Object.keys(alias).length) {
    const fundidas = new Map();
    for (const categoria of categorias) {
      const nombre = alias[categoria.nombre.toUpperCase()] || categoria.nombre;
      if (fundidas.has(nombre)) {
        fundidas.get(nombre).productos.push(...categoria.productos);
      } else {
        fundidas.set(nombre, { ...categoria, nombre });
      }
    }
    categorias = [...fundidas.values()];
  }

  categorias = categorias
    .filter((c) => c.productos.length)
    .sort((a, b) => a.nombre.localeCompare(b.nombre, 'es'));

  for (const categoria of categorias) {
    categoria.productos.sort((a, b) => a.descripcion.localeCompare(b.descripcion, 'es'));
  }

  return {
    categorias,
    total: categorias.reduce((n, c) => n + c.productos.length, 0),
    formato,
  };
}
