/* Catálogo interactivo.

   Los productos llegan en DATOS (incrustado por el generador) y la vista se
   dibuja desde ahí. Trabajar con datos en memoria en vez de con HTML fijo es
   lo que permite paginar, filtrar y editar sin recargar la página.

   Las ediciones se guardan en el navegador (localStorage) y nunca sobre el
   original: al exportar a Excel se combinan los datos de partida con los
   cambios guardados. */

const POR_PAGINA = 24;
const CLAVE_GUARDADO = 'catalogo:' + (DATOS.id || 'principal');

const estado = {
  vista: 'categorias',   // 'categorias' | 'productos'
  categoria: null,
  pagina: 1,
  consulta: '',
  editando: false,
  cambios: {},
};

const $ = (selector) => document.querySelector(selector);
const nodos = {
  migas: $('#migas'),
  contenido: $('#contenido'),
  buscar: $('#buscar'),
  editar: $('#alternar-edicion'),
  exportar: $('#exportar'),
  aviso: $('#aviso'),
  cifraProductos: $('#cifra-productos'),
};

const normalizar = (t) => String(t ?? '').toLowerCase()
  .normalize('NFD').replace(/[\u0300-\u036f]/g, '');

const escapar = (t) => String(t ?? '')
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  .replace(/"/g, '&quot;');

/* --- Datos ------------------------------------------------------------- */

const PRODUCTOS = [];
DATOS.categorias.forEach((categoria, ic) => {
  categoria.productos.forEach((producto, ip) => {
    PRODUCTOS.push({ ...producto, _cat: ic, _id: producto.codigo || `${ic}-${ip}` });
  });
});

function cargarCambios() {
  try {
    estado.cambios = JSON.parse(localStorage.getItem(CLAVE_GUARDADO) || '{}');
  } catch (error) {
    console.warn('No se pudieron leer los cambios guardados:', error);
    estado.cambios = {};
  }
}

function guardarCambios() {
  try {
    localStorage.setItem(CLAVE_GUARDADO, JSON.stringify(estado.cambios));
    return true;
  } catch (error) {
    // Las fotos en base64 llenan la cuota del navegador antes que el texto.
    avisar('No hay espacio para guardar más fotos. Exporte a Excel para no perder los cambios.');
    return false;
  }
}

/** Producto con sus ediciones aplicadas encima. */
function vigente(producto) {
  const cambio = estado.cambios[producto._id];
  return cambio ? { ...producto, ...cambio } : producto;
}

const fueEditado = (producto) => Boolean(estado.cambios[producto._id]);

function editar(id, campo, valor) {
  const original = PRODUCTOS.find((p) => p._id === id);
  if (!original) return;

  const cambio = { ...(estado.cambios[id] || {}) };
  if (String(original[campo] ?? '') === String(valor ?? '')) {
    delete cambio[campo];
  } else {
    cambio[campo] = valor;
  }

  if (Object.keys(cambio).length === 0) delete estado.cambios[id];
  else estado.cambios[id] = cambio;

  guardarCambios();
  actualizarCifras();
}

/* --- Filtrado y paginación --------------------------------------------- */

function visibles() {
  let lista = PRODUCTOS;

  if (estado.consulta) {
    const terminos = normalizar(estado.consulta).split(/\s+/).filter(Boolean);
    lista = lista.filter((producto) => {
      const p = vigente(producto);
      const texto = normalizar(`${p.descripcion} ${p.codigo} ${p.modelo} ${DATOS.categorias[p._cat].nombre}`);
      return terminos.every((t) => texto.includes(t));
    });
  } else if (estado.categoria !== null) {
    lista = lista.filter((producto) => producto._cat === estado.categoria);
  }

  return lista;
}

const totalPaginas = (n) => Math.max(1, Math.ceil(n / POR_PAGINA));

/* --- Dibujo ------------------------------------------------------------ */

function icono(clave) {
  return DATOS.iconos[clave] || DATOS.iconos.caja || '';
}

function dibujarCategorias() {
  const tarjetas = DATOS.categorias.map((categoria, i) => `
    <button class="categoria" data-categoria="${i}">
      <span class="emblema">${icono(categoria.icono)}</span>
      <span class="texto">
        <span class="nombre">${escapar(categoria.nombre)}</span>
        <span class="familia">${escapar(categoria.familia)}</span>
      </span>
      <span class="cuenta">${categoria.productos.length}</span>
    </button>`).join('');

  nodos.contenido.innerHTML = `<div class="rejilla">${tarjetas}</div>`;
}

function dibujarProductos() {
  const lista = visibles();
  const paginas = totalPaginas(lista.length);
  estado.pagina = Math.min(estado.pagina, paginas);

  const desde = (estado.pagina - 1) * POR_PAGINA;
  const pagina = lista.slice(desde, desde + POR_PAGINA);

  let cabecera = '';
  if (estado.categoria !== null && !estado.consulta) {
    const categoria = DATOS.categorias[estado.categoria];
    cabecera = `
      <div class="titulo-seccion">
        <span class="emblema">${icono(categoria.icono)}</span>
        <div>
          <h2>${escapar(categoria.nombre)}</h2>
          <span class="meta">${categoria.productos.length} productos${
            categoria.proveedor && categoria.proveedor !== categoria.nombre
              ? '  ·  ' + escapar(categoria.proveedor) : ''}</span>
        </div>
      </div>`;
  }

  if (lista.length === 0) {
    nodos.contenido.innerHTML = cabecera +
      `<p class="vacio">No hay productos que coincidan con «${escapar(estado.consulta)}».</p>`;
    return;
  }

  nodos.contenido.innerHTML = cabecera
    + `<div class="lista">${pagina.map(dibujarArticulo).join('')}</div>`
    + dibujarPaginacion(paginas)
    + `<p class="resumen-pagina">Mostrando ${desde + 1}–${desde + pagina.length} de ${lista.length} productos</p>`;
}

function dibujarArticulo(producto) {
  const p = vigente(producto);
  const cat = DATOS.categorias[producto._cat];

  const foto = p.imagen
    ? `<img src="${p.imagen}" alt="">`
    : `<span class="marcador">${icono(cat.icono)}</span>`;

  const identidad = [
    p.codigo ? `<span>Código <b>${escapar(p.codigo)}</b></span>` : '',
    p.modelo ? `<span>Modelo <b>${escapar(p.modelo)}</b></span>` : '',
    estado.consulta ? `<span>${escapar(cat.nombre)}</span>` : '',
    fueEditado(producto) ? '<span class="editado">editado</span>' : '',
  ].join('');

  const cuerpo = estado.editando ? `
      <input class="campo-edit" type="text" value="${escapar(p.descripcion)}"
             data-id="${escapar(producto._id)}" data-campo="descripcion"
             aria-label="Descripción del producto">
      <div class="fila-edit">
        <label><span>Código</span>
          <input class="campo-edit" type="text" value="${escapar(p.codigo)}"
                 data-id="${escapar(producto._id)}" data-campo="codigo"></label>
        <label><span>Modelo</span>
          <input class="campo-edit" type="text" value="${escapar(p.modelo)}"
                 data-id="${escapar(producto._id)}" data-campo="modelo"></label>
        <label><span>Cant. bulto</span>
          <input class="campo-edit" type="number" min="0" value="${p.cantidad_bulto ?? ''}"
                 data-id="${escapar(producto._id)}" data-campo="cantidad_bulto"></label>
      </div>`
    : `<p class="nombre-producto">${escapar(p.descripcion)}</p>
       <div class="identidad">${identidad}</div>`;

  const boton = estado.editando
    ? `<button class="cambiar" data-foto="${escapar(producto._id)}">Cambiar</button>`
    : '';

  return `<article class="articulo">
    <div class="foto">${foto}${boton}</div>
    <div>${cuerpo}</div>
    <div class="bulto"><strong>${p.cantidad_bulto ?? '—'}</strong><span>por bulto</span></div>
  </article>`;
}

function dibujarPaginacion(paginas) {
  if (paginas <= 1) return '';

  const actual = estado.pagina;
  const numeros = [];
  // Hasta siete páginas caben todas; a partir de ahí se muestran la primera,
  // la última, la actual y sus vecinas, y el resto se resume con puntos.
  for (let n = 1; n <= paginas; n++) {
    if (paginas <= 7 || n === 1 || n === paginas || Math.abs(n - actual) <= 1) numeros.push(n);
    else if (numeros[numeros.length - 1] !== '…') numeros.push('…');
  }

  const botones = numeros.map((n) => n === '…'
    ? '<span class="puntos">…</span>'
    : `<button data-pagina="${n}"${n === actual ? ' aria-current="page"' : ''}>${n}</button>`
  ).join('');

  return `<nav class="paginacion" aria-label="Paginación">
    <button data-pagina="${actual - 1}"${actual === 1 ? ' disabled' : ''} aria-label="Página anterior">‹</button>
    ${botones}
    <button data-pagina="${actual + 1}"${actual === paginas ? ' disabled' : ''} aria-label="Página siguiente">›</button>
  </nav>`;
}

function dibujarMigas() {
  if (estado.consulta) {
    const n = visibles().length;
    nodos.migas.innerHTML = `<button data-ir="inicio">Categorías</button><span>›</span>
      <span>${n} ${n === 1 ? 'resultado' : 'resultados'} para «${escapar(estado.consulta)}»</span>`;
  } else if (estado.categoria !== null) {
    nodos.migas.innerHTML = `<button data-ir="inicio">Categorías</button><span>›</span>
      <span>${escapar(DATOS.categorias[estado.categoria].nombre)}</span>`;
  } else {
    nodos.migas.innerHTML = `<span>${DATOS.categorias.length} categorías · toque una para ver sus productos</span>`;
  }
}

function dibujar() {
  document.body.classList.toggle('editando', estado.editando);
  dibujarMigas();
  if (estado.vista === 'categorias' && !estado.consulta) dibujarCategorias();
  else dibujarProductos();
}

function actualizarCifras() {
  const n = Object.keys(estado.cambios).length;
  nodos.cifraProductos.textContent = n ? `${PRODUCTOS.length} · ${n} editados` : PRODUCTOS.length;
}

/* --- Interacción -------------------------------------------------------- */

let temporizadorAviso;
function avisar(mensaje) {
  nodos.aviso.textContent = mensaje;
  nodos.aviso.classList.add('visible');
  clearTimeout(temporizadorAviso);
  temporizadorAviso = setTimeout(() => nodos.aviso.classList.remove('visible'), 3600);
}

function irArriba() {
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

nodos.contenido.addEventListener('click', (evento) => {
  const categoria = evento.target.closest('[data-categoria]');
  if (categoria) {
    estado.categoria = Number(categoria.dataset.categoria);
    estado.vista = 'productos';
    estado.pagina = 1;
    dibujar();
    irArriba();
    return;
  }

  const pagina = evento.target.closest('[data-pagina]');
  if (pagina && !pagina.disabled) {
    estado.pagina = Number(pagina.dataset.pagina);
    dibujar();
    irArriba();
    return;
  }

  const foto = evento.target.closest('[data-foto]');
  if (foto) elegirFoto(foto.dataset.foto);
});

nodos.contenido.addEventListener('input', (evento) => {
  const campo = evento.target.closest('.campo-edit');
  if (!campo) return;
  const valor = campo.dataset.campo === 'cantidad_bulto'
    ? (campo.value === '' ? null : Number(campo.value))
    : campo.value;
  editar(campo.dataset.id, campo.dataset.campo, valor);
});

nodos.migas.addEventListener('click', (evento) => {
  if (!evento.target.closest('[data-ir="inicio"]')) return;
  estado.vista = 'categorias';
  estado.categoria = null;
  estado.consulta = '';
  estado.pagina = 1;
  nodos.buscar.value = '';
  dibujar();
  irArriba();
});

let temporizadorBusqueda;
nodos.buscar.addEventListener('input', () => {
  clearTimeout(temporizadorBusqueda);
  temporizadorBusqueda = setTimeout(() => {
    estado.consulta = nodos.buscar.value.trim();
    estado.pagina = 1;
    estado.vista = estado.consulta ? 'productos' : (estado.categoria !== null ? 'productos' : 'categorias');
    dibujar();
  }, 160);
});

nodos.buscar.addEventListener('keydown', (evento) => {
  if (evento.key === 'Escape') {
    nodos.buscar.value = '';
    nodos.buscar.dispatchEvent(new Event('input'));
  }
});

nodos.editar.addEventListener('click', () => {
  estado.editando = !estado.editando;
  nodos.editar.classList.toggle('activo', estado.editando);
  nodos.editar.querySelector('span').textContent = estado.editando ? 'Terminar edición' : 'Editar';
  if (estado.editando && estado.vista === 'categorias' && !estado.consulta) {
    avisar('Abra una categoría para editar sus productos.');
  }
  dibujar();
});

/* --- Fotos -------------------------------------------------------------- */

const selector = document.createElement('input');
selector.type = 'file';
selector.accept = 'image/*';

function elegirFoto(id) {
  selector.value = '';
  selector.onchange = () => {
    const archivo = selector.files && selector.files[0];
    if (archivo) reducirImagen(archivo, 620).then((datos) => {
      editar(id, 'imagen', datos);
      dibujar();
      avisar('Foto actualizada');
    }).catch(() => avisar('No se pudo leer esa imagen'));
  };
  selector.click();
}

/** Reescala la foto antes de guardarla: una imagen de cámara son varios MB y
    localStorage no llega a 10. */
function reducirImagen(archivo, anchoMaximo) {
  return new Promise((resolver, rechazar) => {
    const lector = new FileReader();
    lector.onerror = rechazar;
    lector.onload = () => {
      const imagen = new Image();
      imagen.onerror = rechazar;
      imagen.onload = () => {
        const escala = Math.min(1, anchoMaximo / imagen.width, anchoMaximo / imagen.height);
        const lienzo = document.createElement('canvas');
        lienzo.width = Math.round(imagen.width * escala);
        lienzo.height = Math.round(imagen.height * escala);
        const ctx = lienzo.getContext('2d');
        ctx.fillStyle = '#fff';
        ctx.fillRect(0, 0, lienzo.width, lienzo.height);
        ctx.drawImage(imagen, 0, 0, lienzo.width, lienzo.height);
        resolver(lienzo.toDataURL('image/jpeg', 0.82));
      };
      imagen.src = lector.result;
    };
    lector.readAsDataURL(archivo);
  });
}

/* --- Exportación a PDF --------------------------------------------------

   Se arma una vista con el catálogo completo (no sólo la página que se está
   viendo) y se manda a imprimir: el propio navegador ofrece «Guardar como
   PDF», que en tablet y escritorio es la vía que no necesita instalar nada. */

function dibujarParaImprimir() {
  const bloques = DATOS.categorias.map((categoria, ic) => {
    const filas = PRODUCTOS
      .filter((producto) => producto._cat === ic)
      .map((producto) => {
        const p = vigente(producto);
        const foto = p.imagen
          ? `<img src="${p.imagen}" alt="">`
          : `<span class="marcador">${icono(categoria.icono)}</span>`;
        return `<tr>
          <td class="celda-foto"><div class="foto">${foto}</div></td>
          <td class="celda-codigo">${escapar(p.codigo)}</td>
          <td class="celda-modelo">${escapar(p.modelo)}</td>
          <td class="celda-bulto">${p.cantidad_bulto ?? '—'}</td>
          <td>${escapar(p.descripcion)}</td>
        </tr>`;
      }).join('');

    return `<section class="bloque-impresion">
      <div class="titulo-impresion">
        <span class="emblema">${icono(categoria.icono)}</span>
        <h2>${escapar(categoria.nombre)}</h2>
        <span class="meta">${categoria.productos.length} productos${
          categoria.proveedor && categoria.proveedor !== categoria.nombre
            ? '  ·  ' + escapar(categoria.proveedor) : ''}</span>
      </div>
      <table>
        <thead><tr>
          <th>Foto</th><th>Código</th><th>Modelo</th><th>Cant. bulto</th><th>Descripción</th>
        </tr></thead>
        <tbody>${filas}</tbody>
      </table>
    </section>`;
  }).join('');

  const indice = DATOS.categorias.map((categoria) =>
    `<li><span class="emblema">${icono(categoria.icono)}</span>
     <span class="nombre">${escapar(categoria.nombre)}</span>
     <span class="cuenta">${categoria.productos.length}</span></li>`).join('');

  return `
    <div class="portada-impresion">
      ${DATOS.empresa ? `<p class="empresa">${escapar(DATOS.empresa)}</p>` : ''}
      <h1>${escapar(DATOS.titulo)}</h1>
      ${DATOS.subtitulo ? `<p class="lema">${escapar(DATOS.subtitulo)}</p>` : ''}
      <p class="cifras-impresion">${PRODUCTOS.length} productos · ${DATOS.categorias.length} categorías · ${DATOS.fecha}</p>
    </div>
    <section class="bloque-impresion indice-impresion">
      <h2>Índice de categorías</h2>
      <ul>${indice}</ul>
    </section>
    ${bloques}`;
}

$('#exportar-pdf').addEventListener('click', () => {
  const contenedor = $('#impresion');
  contenedor.innerHTML = dibujarParaImprimir();
  document.body.classList.add('imprimiendo');
  avisar('En el diálogo de impresión, elija «Guardar como PDF»');

  // Dar tiempo al navegador a maquetar las imágenes antes de abrir el diálogo.
  setTimeout(() => {
    window.print();
    document.body.classList.remove('imprimiendo');
    contenedor.innerHTML = '';
  }, 350);
});

/* --- Exportación a hoja de cálculo -------------------------------------- */

const ENCABEZADOS = ['Categoría', 'Proveedor', 'Código', 'Modelo',
                     'Cant. bulto', 'Descripción', 'Editado', 'Tiene foto'];

function filasParaExportar() {
  return PRODUCTOS.map((producto) => {
    const p = vigente(producto);
    const categoria = DATOS.categorias[producto._cat];
    return [
      categoria.nombre,
      categoria.proveedor || '',
      p.codigo || '',
      p.modelo || '',
      p.cantidad_bulto ?? '',
      p.descripcion || '',
      fueEditado(producto) ? 'Sí' : '',
      p.imagen ? 'Sí' : '',
    ];
  });
}

function comoCsv(filas) {
  const celda = (v) => {
    const texto = String(v ?? '');
    return /[";\n]/.test(texto) ? `"${texto.replace(/"/g, '""')}"` : texto;
  };
  // Punto y coma y BOM: es lo que hace que Excel en español abra el archivo
  // en columnas y con los acentos correctos, sin pasar por el asistente.
  return '﻿' + [ENCABEZADOS, ...filas].map((f) => f.map(celda).join(';')).join('\r\n');
}

function descargaLocal(nombre, blob) {
  const url = URL.createObjectURL(blob);
  const enlace = document.createElement('a');
  enlace.href = url;
  enlace.download = nombre;
  document.body.appendChild(enlace);
  enlace.click();
  enlace.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}

nodos.exportar.addEventListener('click', async () => {
  const filas = filasParaExportar();
  const fecha = new Date().toISOString().slice(0, 10);

  // Cuando la página corre dentro del visor de claude.ai, los enlaces de
  // descarga están bloqueados y hay que pasar por la capacidad del anfitrión,
  // que además sólo admite ciertos formatos: ahí se entrega CSV.
  const anfitrion = (typeof claude !== 'undefined' && claude.use)
    ? await claude.use('downloads').catch(() => null)
    : null;

  if (anfitrion) {
    try {
      await anfitrion.save({ filename: `Catalogo_${fecha}.csv`, data: comoCsv(filas) });
      avisar('Exportado en CSV, que Excel abre directamente');
    } catch (error) {
      if (error && error.code !== 'declined') {
        avisar('No se pudo guardar el archivo aquí. Descargue el catálogo y ábralo en su dispositivo.');
      }
    }
    return;
  }

  const libro = construirLibro('Catálogo', ENCABEZADOS, filas);
  const nombre = `Catalogo_${fecha}.xlsx`;
  descargaLocal(nombre, new Blob([libro], {
    type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
  }));
  avisar(`Exportado: ${nombre}`);
});

/* --- Arranque ----------------------------------------------------------- */

cargarCambios();
actualizarCifras();
dibujar();
