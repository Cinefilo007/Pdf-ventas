/* Búsqueda automática de fotos desde la propia página.

   Hace lo mismo que catalogo/imagenes.py, pero con las claves que el encargado
   guarda en su dispositivo: Gemini convierte la descripción abreviada en un
   término de búsqueda legible y Google Programmable Search encuentra la foto.

   La diferencia está en el último paso. Un script de servidor descarga la
   imagen y ya está; el navegador no puede: la foto vive en el sitio de un
   tercero que casi nunca autoriza la lectura desde otro origen (CORS), y sin
   esa autorización no se pueden obtener sus bytes para guardarla dentro del
   catálogo. Por eso se intenta en este orden:

     1. la imagen original, por si su servidor sí lo permite;
     2. la miniatura que sirve el propio Google, que sí autoriza la lectura y
        basta de sobra para el tamaño al que se imprime (unos 2,4 cm);
     3. si ninguna se deja leer, el producto se queda sin foto y se cuenta
        aparte, para poder revisarlo a mano.

   El script de Python no tiene esa limitación, así que para la primera carga
   masiva sigue siendo la vía de mejor calidad. */

const API_GEMINI = 'https://generativelanguage.googleapis.com/v1beta/models';
const API_BUSQUEDA = 'https://www.googleapis.com/customsearch/v1';

const INSTRUCCION_TERMINOS = `Eres un asistente de catálogo de productos de consumo masivo en Venezuela.
Recibes descripciones abreviadas de un sistema de inventario y devuelves, para cada una,
el término de búsqueda que mejor encuentra una FOTO REAL del empaque de ese producto.

Reglas:
- Escribe la marca completa primero.
- Expande las abreviaturas (COL. = compota, SPP = salsa para pasta, DEO AER = desodorante
  en aerosol, ACOND = acondicionador, JAB = jabón, TOALL HUM = toallas húmedas, UF = ultrafina).
- Conserva el tamaño o presentación (100g, 500ml, 1X48UND).
- Elimina cantidades por bulto entre paréntesis, códigos y siglas internas.
- No inventes productos que no estén en la descripción.
- Responde SOLO un array JSON de objetos {"id": <id recibido>, "termino": "<texto>"}.`;

const esperar = (ms) => new Promise((r) => setTimeout(r, ms));

/** Término de reserva cuando no hay clave de Gemini o falla la llamada. */
function terminoBasico(producto, categoria) {
  let texto = producto.descripcion
    .replace(/\(.*?\)/g, ' ')
    .replace(/\b\d+X\d+\s*UN[ID]*\b/gi, ' ')
    .replace(/\s+/g, ' ')
    .trim();
  const marca = categoria.nombre;
  if (!texto.toUpperCase().includes(marca.toUpperCase())) texto = `${marca} ${texto}`;
  return texto;
}

async function pedirTerminos(productos, ajustes, alAvanzar) {
  const terminos = new Map();
  if (!ajustes.gemini) {
    for (const { producto, categoria } of productos) {
      terminos.set(producto._id, terminoBasico(producto, categoria));
    }
    return terminos;
  }

  const TAMANO = 40;
  for (let inicio = 0; inicio < productos.length; inicio += TAMANO) {
    const lote = productos.slice(inicio, inicio + TAMANO);
    const entrada = lote.map(({ producto, categoria }) => ({
      id: producto._id, marca: categoria.nombre, descripcion: producto.descripcion,
    }));

    let mapa = {};
    try {
      const respuesta = await fetch(
        `${API_GEMINI}/${ajustes.modelo || 'gemini-2.5-flash'}:generateContent?key=${encodeURIComponent(ajustes.gemini)}`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            systemInstruction: { parts: [{ text: INSTRUCCION_TERMINOS }] },
            contents: [{ parts: [{ text: JSON.stringify(entrada) }] }],
            generationConfig: { temperature: 0.1, responseMimeType: 'application/json' },
          }),
        }
      );
      if (!respuesta.ok) throw new Error(`Gemini respondió ${respuesta.status}`);
      const datos = await respuesta.json();
      const texto = (datos.candidates?.[0]?.content?.parts || [])
        .map((p) => p.text || '').join('');
      for (const fila of JSON.parse(texto)) {
        if (fila && fila.id && fila.termino) mapa[fila.id] = fila.termino;
      }
    } catch (error) {
      console.warn('Lote sin respuesta útil de Gemini:', error);
      mapa = {};
    }

    for (const { producto, categoria } of lote) {
      terminos.set(producto._id, mapa[producto._id] || terminoBasico(producto, categoria));
    }
    if (alAvanzar) alAvanzar(Math.min(inicio + TAMANO, productos.length), productos.length);
  }

  return terminos;
}

async function buscarCandidatas(termino, ajustes) {
  const url = new URL(API_BUSQUEDA);
  url.searchParams.set('key', ajustes.busquedaClave);
  url.searchParams.set('cx', ajustes.busquedaCx);
  url.searchParams.set('q', termino);
  url.searchParams.set('searchType', 'image');
  url.searchParams.set('num', '5');
  url.searchParams.set('safe', 'active');
  url.searchParams.set('imgSize', 'medium');

  const respuesta = await fetch(url);
  if (respuesta.status === 429) {
    const error = new Error('Se agotó la cuota de búsquedas por hoy.');
    error.cuota = true;
    throw error;
  }
  if (!respuesta.ok) throw new Error(`La búsqueda respondió ${respuesta.status}`);

  const datos = await respuesta.json();
  const candidatas = [];
  for (const elemento of datos.items || []) {
    if (elemento.link) candidatas.push(elemento.link);
    // La miniatura la sirve el propio Google y sí autoriza su lectura.
    if (elemento.image?.thumbnailLink) candidatas.push(elemento.image.thumbnailLink);
  }
  return candidatas;
}

/** Descarga y reescala. Devuelve null si el servidor no autoriza la lectura. */
function traerImagen(url, anchoMaximo = 620) {
  return new Promise((resolver) => {
    const imagen = new Image();
    imagen.crossOrigin = 'anonymous';
    const rendirse = () => resolver(null);
    imagen.onerror = rendirse;
    imagen.onload = () => {
      if (imagen.width < 80 || imagen.height < 80) return rendirse();
      try {
        const escala = Math.min(1, anchoMaximo / imagen.width, anchoMaximo / imagen.height);
        const lienzo = document.createElement('canvas');
        lienzo.width = Math.round(imagen.width * escala);
        lienzo.height = Math.round(imagen.height * escala);
        const ctx = lienzo.getContext('2d');
        ctx.fillStyle = '#fff';
        ctx.fillRect(0, 0, lienzo.width, lienzo.height);
        ctx.drawImage(imagen, 0, 0, lienzo.width, lienzo.height);
        resolver(lienzo.toDataURL('image/jpeg', 0.82));
      } catch (error) {
        // Sin permiso de lectura el lienzo queda "contaminado" y toDataURL falla.
        rendirse();
      }
    };
    imagen.src = url;
  });
}

/**
 * Busca fotos para los productos indicados.
 *
 * @param {Array<{producto: object, categoria: object}>} pendientes
 * @param {object} ajustes  claves de las APIs
 * @param {object} manejadores  {alProgresar, alEncontrar, seCancelo}
 */
async function buscarFotos(pendientes, ajustes, manejadores = {}) {
  const { alProgresar = () => {}, alEncontrar = () => {}, seCancelo = () => false } = manejadores;
  const resumen = { revisados: 0, encontradas: 0, sinResultado: 0, bloqueadas: 0, errores: 0 };

  alProgresar({ fase: 'terminos', hechos: 0, total: pendientes.length, ...resumen });
  const terminos = await pedirTerminos(pendientes, ajustes,
    (hechos, total) => alProgresar({ fase: 'terminos', hechos, total, ...resumen }));

  for (const { producto } of pendientes) {
    if (seCancelo()) break;

    const termino = terminos.get(producto._id);
    resumen.revisados += 1;

    try {
      const candidatas = await buscarCandidatas(termino, ajustes);
      if (!candidatas.length) {
        resumen.sinResultado += 1;
      } else {
        let conseguida = null;
        for (const url of candidatas) {
          conseguida = await traerImagen(url);
          if (conseguida) break;
        }
        if (conseguida) {
          resumen.encontradas += 1;
          await alEncontrar(producto._id, conseguida);
        } else {
          // Hubo resultados, pero ninguno se dejó leer desde el navegador.
          resumen.bloqueadas += 1;
        }
      }
    } catch (error) {
      resumen.errores += 1;
      if (error.cuota) {
        alProgresar({ fase: 'fin', hechos: resumen.revisados, total: pendientes.length,
                      ...resumen, aviso: error.message });
        return resumen;
      }
      console.warn(`Fallo buscando «${termino}»:`, error);
    }

    alProgresar({ fase: 'buscando', hechos: resumen.revisados,
                  total: pendientes.length, termino, ...resumen });
    await esperar(320);   // no agotar la cuota por minuto
  }

  alProgresar({ fase: 'fin', hechos: resumen.revisados, total: pendientes.length, ...resumen });
  return resumen;
}
