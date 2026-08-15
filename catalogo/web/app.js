/* Catálogo interactivo.

   Los productos llegan en DATOS (incrustado por el generador) y la vista se
   dibuja desde ahí. Trabajar con datos en memoria en vez de con HTML fijo es
   lo que permite paginar, filtrar y editar sin recargar la página.

   Las ediciones se guardan en el navegador (localStorage) y nunca sobre el
   original: al exportar a Excel se combinan los datos de partida con los
   cambios guardados. */

const POR_PAGINA = 24;
const almacen = crearAlmacen(DATOS.id || 'principal');

const estado = {
  vista: 'categorias',   // 'categorias' | 'productos'
  categoria: null,
  pagina: 1,
  consulta: '',
  editando: false,
  cambios: {},
  eliminados: [],
  nuevos: [],
  //: catálogo cargado desde un Excel, que sustituye al que trae el archivo
  importado: null,
  //: fotos por id de producto; se guardan aparte porque son lo único pesado
  fotos: new Map(),
  ajustes: {},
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

/** Categorías vigentes: las importadas si las hay, si no las del archivo. */
const categorias = () => estado.importado || DATOS.categorias;

let PRODUCTOS = [];

/** Rehace el índice plano de productos a partir de las categorías vigentes. */
function indexar() {
  PRODUCTOS = [];
  categorias().forEach((categoria, ic) => {
    categoria.productos.forEach((producto, ip) => {
      PRODUCTOS.push({
        ...producto,
        _cat: ic,
        _id: producto.codigo ? `c${producto.codigo}` : `p${ic}-${ip}`,
      });
    });
  });

  for (const nuevo of estado.nuevos) {
    const indice = categorias().findIndex((c) => c.nombre === nuevo._categoria);
    if (indice >= 0) PRODUCTOS.push({ ...nuevo, _cat: indice });
  }

  if (estado.eliminados.length) {
    const fuera = new Set(estado.eliminados);
    PRODUCTOS = PRODUCTOS.filter((producto) => !fuera.has(producto._id));
  }
}

async function cargarCambios() {
  const guardado = await almacen.leerEstado();
  if (guardado) {
    estado.cambios = guardado.cambios || {};
    estado.eliminados = guardado.eliminados || [];
    estado.nuevos = guardado.nuevos || [];
    estado.importado = guardado.importado || null;

    // Las versiones anteriores guardaban la foto dentro del propio cambio.
    for (const [id, cambio] of Object.entries(estado.cambios)) {
      if (cambio && cambio.imagen) {
        await almacen.guardarFoto(id, cambio.imagen);
        delete cambio.imagen;
        if (!Object.keys(cambio).length) delete estado.cambios[id];
      }
    }
  }
  estado.fotos = await almacen.leerFotos();
  estado.ajustes = await almacen.leerAjustes();
}

let guardadoPendiente = null;

/** Guarda el registro de cambios. Se agrupan las escrituras seguidas para no
    castigar el disco mientras se escribe en un campo. */
function guardarCambios() {
  clearTimeout(guardadoPendiente);
  guardadoPendiente = setTimeout(() => {
    almacen.guardarEstado({
      cambios: estado.cambios,
      eliminados: estado.eliminados,
      nuevos: estado.nuevos,
      importado: estado.importado,
    }).then((bien) => {
      if (!bien) avisar('No se pudieron guardar los cambios en este dispositivo.');
    });
  }, 250);
  return true;
}

async function guardarFoto(id, datos) {
  estado.fotos.set(id, datos);
  const bien = await almacen.guardarFoto(id, datos);
  if (!bien) {
    estado.fotos.delete(id);
    avisar('No hay espacio para más fotos en este dispositivo.');
  }
  return bien;
}

/** Producto con sus ediciones y su foto aplicadas encima. */
function vigente(producto) {
  const cambio = estado.cambios[producto._id];
  const base = cambio ? { ...producto, ...cambio } : producto;
  const foto = estado.fotos.get(producto._id);
  return foto ? { ...base, imagen: foto } : base;
}

const fueEditado = (producto) =>
  Boolean(estado.cambios[producto._id]) || estado.fotos.has(producto._id);
const esNuevo = (producto) => Boolean(producto._nuevo);

function editar(id, campo, valor) {
  const original = PRODUCTOS.find((p) => p._id === id);
  if (!original) return;

  // Un producto añadido a mano no tiene original contra el que comparar: se
  // modifica en su sitio para que no arrastre un cambio permanente.
  if (original._nuevo) {
    const nuevo = estado.nuevos.find((p) => p._id === id);
    if (nuevo) {
      nuevo[campo] = valor;
      Object.assign(original, { [campo]: valor });
      guardarCambios();
    }
    return;
  }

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

/* --- Alta y baja de productos ------------------------------------------- */

function anadirProducto(indiceCategoria) {
  const categoria = categorias()[indiceCategoria];
  if (!categoria) return;

  const producto = {
    _id: `n${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    _categoria: categoria.nombre,
    _nuevo: true,
    codigo: '',
    modelo: '',
    descripcion: 'PRODUCTO NUEVO',
    cantidad_bulto: null,
    imagen: null,
  };

  estado.nuevos.push(producto);
  guardarCambios();
  indexar();

  // Se abre la edición en la página donde ha quedado, para poder escribirlo ya.
  estado.editando = true;
  sincronizarBotonEdicion();
  estado.pagina = totalPaginas(visibles().length);
  dibujar();
  actualizarCifras();

  const campo = nodos.contenido.querySelector(`[data-id="${producto._id}"][data-campo="descripcion"]`);
  if (campo) { campo.focus(); campo.select(); }
  avisar('Producto añadido: escriba sus datos');
}

let ultimoBorrado = null;

function eliminarProducto(id) {
  const producto = PRODUCTOS.find((p) => p._id === id);
  if (!producto) return;

  ultimoBorrado = {
    id,
    nuevo: producto._nuevo ? { ...estado.nuevos.find((p) => p._id === id) } : null,
    cambio: estado.cambios[id] ? { ...estado.cambios[id] } : null,
    foto: estado.fotos.get(id) || null,
    descripcion: vigente(producto).descripcion,
  };

  if (producto._nuevo) {
    estado.nuevos = estado.nuevos.filter((p) => p._id !== id);
  } else {
    estado.eliminados.push(id);
  }
  delete estado.cambios[id];
  if (estado.fotos.has(id)) { estado.fotos.delete(id); almacen.borrarFoto(id); }

  guardarCambios();
  indexar();
  dibujar();
  actualizarCifras();
  avisar(`Eliminado «${ultimoBorrado.descripcion}»`, {
    etiqueta: 'Deshacer', accion: deshacerBorrado,
  });
}

function deshacerBorrado() {
  if (!ultimoBorrado) return;
  const { id, nuevo, cambio, foto } = ultimoBorrado;

  if (nuevo) estado.nuevos.push(nuevo);
  else estado.eliminados = estado.eliminados.filter((x) => x !== id);
  if (cambio) estado.cambios[id] = cambio;
  if (foto) guardarFoto(id, foto);

  ultimoBorrado = null;
  guardarCambios();
  indexar();
  dibujar();
  actualizarCifras();
}

/* --- Filtrado y paginación --------------------------------------------- */

function visibles() {
  let lista = PRODUCTOS;

  if (estado.consulta) {
    const terminos = normalizar(estado.consulta).split(/\s+/).filter(Boolean);
    lista = lista.filter((producto) => {
      const p = vigente(producto);
      const texto = normalizar(`${p.descripcion} ${p.codigo} ${p.modelo} ${categorias()[p._cat].nombre}`);
      return terminos.every((t) => texto.includes(t));
    });
  } else if (estado.categoria !== null) {
    lista = lista.filter((producto) => producto._cat === estado.categoria);
  }

  return lista;
}

const totalPaginas = (n) => Math.max(1, Math.ceil(n / POR_PAGINA));

/** Productos que tiene ahora una categoría, contando altas y bajas. */
const cuantos = (indice) => PRODUCTOS.filter((p) => p._cat === indice).length;

/* --- Dibujo ------------------------------------------------------------ */

function icono(clave) {
  return DATOS.iconos[clave] || DATOS.iconos.caja || '';
}

function dibujarCategorias() {
  const tarjetas = categorias().map((categoria, i) => `
    <button class="categoria" data-categoria="${i}">
      <span class="emblema">${icono(categoria.icono)}</span>
      <span class="texto">
        <span class="nombre">${escapar(categoria.nombre)}</span>
        <span class="familia">${escapar(categoria.familia)}</span>
      </span>
      <span class="cuenta">${cuantos(i)}</span>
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
    const categoria = categorias()[estado.categoria];
    cabecera = `
      <div class="titulo-seccion">
        <span class="emblema">${icono(categoria.icono)}</span>
        <div>
          <h2>${escapar(categoria.nombre)}</h2>
          <span class="meta">${cuantos(estado.categoria)} productos${
            categoria.proveedor && categoria.proveedor !== categoria.nombre
              ? '  ·  ' + escapar(categoria.proveedor) : ''}</span>
        </div>
      </div>`;
  }

  if (lista.length === 0) {
    nodos.contenido.innerHTML = cabecera
      + (estado.consulta
        ? `<p class="vacio">No hay productos que coincidan con «${escapar(estado.consulta)}».</p>`
        : '<p class="vacio">Esta categoría se ha quedado sin productos.</p>')
      + dibujarAnadir();
    return;
  }

  nodos.contenido.innerHTML = cabecera
    + `<div class="lista">${pagina.map(dibujarArticulo).join('')}</div>`
    + dibujarPaginacion(paginas)
    + `<p class="resumen-pagina">Mostrando ${desde + 1}–${desde + pagina.length} de ${lista.length} productos</p>`
    + dibujarAnadir();
}

function dibujarArticulo(producto) {
  const p = vigente(producto);
  const cat = categorias()[producto._cat];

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

  const lateral = estado.editando
    ? `<button class="borrar" data-borrar="${escapar(producto._id)}"
               title="Eliminar producto" aria-label="Eliminar producto">${ICONO_PAPELERA}</button>`
    : `<div class="bulto"><strong>${p.cantidad_bulto ?? '—'}</strong><span>por bulto</span></div>`;

  return `<article class="articulo${esNuevo(producto) ? ' es-nuevo' : ''}">
    <div class="foto">${foto}${boton}</div>
    <div>${cuerpo}</div>
    ${lateral}
  </article>`;
}

/** Alta de producto: sólo dentro de una categoría, que es donde va a caer. */
function dibujarAnadir() {
  if (estado.categoria === null || estado.consulta) return '';
  return `<div class="zona-anadir">
    <button class="boton" data-anadir="${estado.categoria}">${ICONO_MAS}<span>Añadir producto</span></button>
  </div>`;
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
      <span>${escapar(categorias()[estado.categoria].nombre)}</span>`;
  } else {
    nodos.migas.innerHTML = `<span>${categorias().length} categorías · toque una para ver sus productos</span>`;
  }
}

function dibujar() {
  document.body.classList.toggle('editando', estado.editando);
  dibujarMigas();
  if (estado.vista === 'categorias' && !estado.consulta) dibujarCategorias();
  else dibujarProductos();
}

function actualizarCifras() {
  // Un producto al que sólo se le cambió la foto también cuenta como tocado.
  const conCambio = new Set([...Object.keys(estado.cambios), ...estado.fotos.keys()]);
  const tocados = conCambio.size + estado.nuevos.length + estado.eliminados.length;
  nodos.cifraProductos.textContent = tocados
    ? `${PRODUCTOS.length} · ${tocados} con cambios`
    : PRODUCTOS.length;
}

/* --- Interacción -------------------------------------------------------- */

let temporizadorAviso;
function avisar(mensaje, accion) {
  nodos.aviso.textContent = mensaje;
  nodos.aviso.classList.toggle('con-accion', Boolean(accion));

  if (accion) {
    const boton = document.createElement('button');
    boton.textContent = accion.etiqueta;
    boton.addEventListener('click', () => {
      nodos.aviso.classList.remove('visible');
      accion.accion();
    });
    nodos.aviso.appendChild(boton);
  }

  nodos.aviso.classList.add('visible');
  clearTimeout(temporizadorAviso);
  temporizadorAviso = setTimeout(
    () => nodos.aviso.classList.remove('visible'), accion ? 7000 : 3600
  );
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
  if (foto) { elegirFoto(foto.dataset.foto); return; }

  const anadir = evento.target.closest('[data-anadir]');
  if (anadir) { anadirProducto(Number(anadir.dataset.anadir)); return; }

  const borrar = evento.target.closest('[data-borrar]');
  if (borrar) eliminarProducto(borrar.dataset.borrar);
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

function sincronizarBotonEdicion() {
  nodos.editar.classList.toggle('activo', estado.editando);
  nodos.editar.querySelector('span').textContent =
    estado.editando ? 'Terminar edición' : 'Editar';
}

nodos.editar.addEventListener('click', () => {
  estado.editando = !estado.editando;
  sincronizarBotonEdicion();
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
    if (archivo) reducirImagen(archivo, 620).then(async (datos) => {
      await guardarFoto(id, datos);
      dibujar();
      actualizarCifras();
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

/* --- Importar un Excel nuevo --------------------------------------------

   Cuando el distribuidor manda una lista actualizada, se lee aquí mismo con el
   mismo criterio que usa el generador. Las correcciones que ya se hubieran
   hecho se conservan por código de producto: lo que cambia es el catálogo, no
   el trabajo hecho encima de él. */

function clasificarCategoria(nombre, descripciones) {
  const tabla = DATOS.clasificador;
  if (!tabla) return { clave: 'caja', etiqueta: 'Varios' };

  const limpio = (texto) => ` ${String(texto ?? '').toLowerCase().replace(/\s+/g, ' ')} `;
  const puntos = {};
  const sumar = (clave, cuanto) => { puntos[clave] = (puntos[clave] || 0) + cuanto; };

  const encabezado = limpio(nombre);
  for (const [clave, palabras] of tabla.pistas) {
    if (palabras.some((p) => encabezado.includes(p))) sumar(clave, tabla.peso_nombre);
  }
  for (const descripcion of descripciones) {
    const texto = limpio(descripcion);
    for (const [clave, palabras] of tabla.pistas) {
      if (palabras.some((p) => texto.includes(p))) sumar(clave, 1);
    }
  }

  const orden = tabla.pistas.map(([clave]) => clave);
  const claves = Object.keys(puntos);
  const clave = claves.length
    ? claves.reduce((a, b) => {
      if (puntos[b] !== puntos[a]) return puntos[b] > puntos[a] ? b : a;
      return orden.indexOf(b) < orden.indexOf(a) ? b : a;
    })
    : tabla.reserva;

  return { clave, etiqueta: tabla.etiquetas[clave] || 'Varios' };
}

async function importarExcel(archivo) {
  avisar(`Leyendo ${archivo.name}…`);

  const libro = await leerLibro(await archivo.arrayBuffer());
  const { categorias: nuevas, total, formato } = interpretarLibro(libro, DATOS.alias || {});
  if (!total) throw new Error('No se reconoció ningún producto en ese archivo.');

  for (const categoria of nuevas) {
    const familia = clasificarCategoria(
      categoria.nombre, categoria.productos.map((p) => p.descripcion)
    );
    categoria.icono = familia.clave;
    categoria.familia = familia.etiqueta;
  }

  // Las fotos guardadas se conservan solas: su clave se deriva del código, que
  // es lo único estable entre una lista y la siguiente.

  const antes = PRODUCTOS.length;
  const codigosAntes = new Set(PRODUCTOS.map((p) => p.codigo).filter(Boolean));
  const codigosDespues = new Set(
    nuevas.flatMap((c) => c.productos.map((p) => p.codigo)).filter(Boolean)
  );
  const altas = [...codigosDespues].filter((c) => !codigosAntes.has(c)).length;
  const bajas = [...codigosAntes].filter((c) => !codigosDespues.has(c)).length;

  estado.importado = nuevas;
  estado.eliminados = [];
  estado.nuevos = [];
  estado.categoria = null;
  estado.vista = 'categorias';
  estado.consulta = '';
  estado.pagina = 1;
  nodos.buscar.value = '';

  guardarCambios();
  indexar();
  dibujar();
  actualizarCifras();

  return { antes, total, altas, bajas, formato, categorias: nuevas.length };
}

const selectorExcel = document.createElement('input');
selectorExcel.type = 'file';
selectorExcel.accept = '.xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';

$('#importar').addEventListener('click', () => {
  selectorExcel.value = '';
  selectorExcel.onchange = async () => {
    const archivo = selectorExcel.files && selectorExcel.files[0];
    if (!archivo) return;
    try {
      const r = await importarExcel(archivo);
      avisar(`${r.total} productos en ${r.categorias} categorías · ${r.altas} nuevos, ${r.bajas} ya no están`);
    } catch (error) {
      console.error(error);
      avisar(error.message || 'No se pudo leer ese archivo');
    }
  };
  selectorExcel.click();
});

/* --- Exportación a PDF --------------------------------------------------

   Se arma una vista con el catálogo completo (no sólo la página que se está
   viendo) y se manda a imprimir: el propio navegador ofrece «Guardar como
   PDF», que en tablet y escritorio es la vía que no necesita instalar nada. */

function dibujarParaImprimir() {
  const bloques = categorias().map((categoria, ic) => {
    const filas = PRODUCTOS
      .filter((producto) => producto._cat === ic)
      .map((producto) => {
        const p = vigente(producto);
        // decoding="sync": el diálogo puede abrirse antes de que el navegador
        // termine de decodificar, y entonces la foto saldría en blanco.
        const foto = p.imagen
          ? `<img src="${p.imagen}" alt="" decoding="sync" loading="eager">`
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
        <span class="meta">${cuantos(ic)} productos${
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

  const indice = categorias().map((categoria, ic) =>
    `<li><span class="emblema">${icono(categoria.icono)}</span>
     <span class="nombre">${escapar(categoria.nombre)}</span>
     <span class="cuenta">${cuantos(ic)}</span></li>`).join('');

  return `
    <div class="portada-impresion">
      ${DATOS.empresa ? `<p class="empresa">${escapar(DATOS.empresa)}</p>` : ''}
      <h1>${escapar(DATOS.titulo)}</h1>
      ${DATOS.subtitulo ? `<p class="lema">${escapar(DATOS.subtitulo)}</p>` : ''}
      <p class="cifras-impresion">${PRODUCTOS.length} productos · ${categorias().length} categorías · ${DATOS.fecha}</p>
    </div>
    <section class="bloque-impresion indice-impresion">
      <h2>Índice de categorías</h2>
      <ul>${indice}</ul>
    </section>
    ${bloques}`;
}

const contenedorImpresion = $('#impresion');

function prepararImpresion() {
  contenedorImpresion.innerHTML = dibujarParaImprimir();
  document.body.classList.add('imprimiendo');
}

function terminarImpresion() {
  document.body.classList.remove('imprimiendo');
  contenedorImpresion.innerHTML = '';
}

/* En el escritorio `window.print()` se queda esperando a que se cierre el
   diálogo, pero en el teléfono devuelve el control enseguida. Limpiar justo
   después dejaba la página vacía antes de que el sistema la capturara, y el PDF
   salía en blanco. Por eso la limpieza va colgada de que la impresión termine
   de verdad, no de que la llamada regrese. */
window.addEventListener('afterprint', terminarImpresion);

// Safari en iOS no siempre dispara afterprint; sí avisa por el media query.
if (window.matchMedia) {
  const consulta = window.matchMedia('print');
  const alCambiar = (evento) => { if (!evento.matches) terminarImpresion(); };
  if (consulta.addEventListener) consulta.addEventListener('change', alCambiar);
  else if (consulta.addListener) consulta.addListener(alCambiar);
}

// Imprimir con el menú del navegador (Ctrl+P) también tiene que salir bien.
window.addEventListener('beforeprint', () => {
  if (!contenedorImpresion.innerHTML) prepararImpresion();
});

$('#exportar-pdf').addEventListener('click', () => {
  prepararImpresion();
  avisar('En el diálogo, elija «Guardar como PDF»');
  // Sin retardo: iOS sólo abre el diálogo si la llamada sale del propio toque.
  window.print();
});

/* --- Exportación a hoja de cálculo -------------------------------------- */

const ENCABEZADOS = ['Categoría', 'Proveedor', 'Código', 'Modelo',
                     'Cant. bulto', 'Descripción', 'Editado', 'Tiene foto'];

function filasParaExportar() {
  return PRODUCTOS.map((producto) => {
    const p = vigente(producto);
    const categoria = categorias()[producto._cat];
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

const ICONO_PAPELERA = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6M10 11v6M14 11v6"/></svg>';
const ICONO_MAS = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>';

async function arrancar() {
  await cargarCambios();
  indexar();
  actualizarCifras();
  dibujar();
  sincronizarAjustes();
  // Sin esto el navegador puede tirar las fotos al necesitar espacio.
  if (estado.fotos.size) almacen.pedirPermanencia();
}

arrancar();

/* --- Credenciales y búsqueda automática de fotos -------------------------

   Las claves se guardan sólo en este dispositivo y nunca viajan dentro del
   catálogo exportado: quien reciba el PDF o el Excel no las recibe. */

const dialogo = $('#ajustes');
const campos = {
  gemini: $('#clave-gemini'),
  busquedaClave: $('#clave-busqueda'),
  busquedaCx: $('#motor-busqueda'),
};

function sincronizarAjustes() {
  for (const [nombre, campo] of Object.entries(campos)) {
    if (campo) campo.value = estado.ajustes[nombre] || '';
  }
  const listo = Boolean(estado.ajustes.busquedaClave && estado.ajustes.busquedaCx);
  $('#buscar-fotos').disabled = !listo;
  $('#estado-claves').textContent = listo
    ? 'Listo para buscar fotos automáticamente.'
    : 'Faltan las claves de búsqueda: sin ellas sólo se pueden poner fotos a mano.';
  $('#estado-claves').classList.toggle('bien', listo);
}

$('#abrir-ajustes').addEventListener('click', async () => {
  await mostrarEspacio();
  sincronizarAjustes();
  dialogo.showModal();
});

$('#cerrar-ajustes').addEventListener('click', () => dialogo.close());

$('#guardar-ajustes').addEventListener('click', async () => {
  for (const [nombre, campo] of Object.entries(campos)) {
    if (campo) estado.ajustes[nombre] = campo.value.trim();
  }
  await almacen.guardarAjustes(estado.ajustes);
  sincronizarAjustes();
  avisar('Credenciales guardadas en este dispositivo');
});

$('#borrar-claves').addEventListener('click', async () => {
  estado.ajustes = {};
  await almacen.guardarAjustes({});
  sincronizarAjustes();
  avisar('Credenciales borradas de este dispositivo');
});

async function mostrarEspacio() {
  const nodo = $('#espacio');
  const datos = await almacen.espacio();
  const conFoto = estado.fotos.size;

  if (!datos || !datos.cuota) {
    nodo.textContent = `${conFoto} fotos guardadas en este dispositivo.`;
    return;
  }
  const mb = (n) => (n / 1048576).toFixed(1);
  nodo.textContent = `${conFoto} fotos guardadas · ${mb(datos.usado)} MB usados de `
    + `${mb(datos.cuota)} MB disponibles${almacen.usaIndexedDb ? '' : ' (almacenamiento reducido)'}`;
}

/* --- Ejecutar la búsqueda ------------------------------------------------ */

let cancelarBusqueda = false;

$('#buscar-fotos').addEventListener('click', async () => {
  const soloFaltantes = $('#solo-faltantes').checked;
  const pendientes = PRODUCTOS
    .filter((producto) => !(soloFaltantes && estado.fotos.has(producto._id)))
    .map((producto) => ({ producto, categoria: categorias()[producto._cat] }));

  if (!pendientes.length) {
    avisar('Todos los productos ya tienen foto');
    return;
  }

  const panel = $('#progreso');
  const barra = $('#barra-progreso');
  const detalle = $('#detalle-progreso');
  panel.hidden = false;
  cancelarBusqueda = false;
  $('#buscar-fotos').disabled = true;
  $('#cancelar-busqueda').hidden = false;

  const resumen = await buscarFotos(pendientes, estado.ajustes, {
    seCancelo: () => cancelarBusqueda,
    alEncontrar: async (id, datos) => { await guardarFoto(id, datos); },
    alProgresar: (paso) => {
      const porcentaje = paso.total ? Math.round((paso.hechos / paso.total) * 100) : 0;
      barra.style.width = `${porcentaje}%`;
      barra.parentElement.setAttribute('aria-valuenow', String(porcentaje));

      if (paso.fase === 'terminos') {
        detalle.textContent = `Preparando términos de búsqueda… ${paso.hechos}/${paso.total}`;
      } else if (paso.fase === 'buscando') {
        detalle.textContent = `${paso.hechos}/${paso.total} · ${paso.encontradas} encontradas`
          + (paso.termino ? ` · buscando «${paso.termino}»` : '');
      } else {
        detalle.textContent = paso.aviso || 'Terminado';
      }
    },
  });

  $('#buscar-fotos').disabled = false;
  $('#cancelar-busqueda').hidden = true;
  await mostrarEspacio();
  indexar();
  dibujar();
  actualizarCifras();

  const partes = [`${resumen.encontradas} fotos añadidas`];
  if (resumen.sinResultado) partes.push(`${resumen.sinResultado} sin resultados`);
  if (resumen.bloqueadas) partes.push(`${resumen.bloqueadas} no se dejaron descargar`);
  if (resumen.errores) partes.push(`${resumen.errores} con error`);
  detalle.textContent = partes.join(' · ');
  avisar(partes.join(' · '));
});

$('#cancelar-busqueda').addEventListener('click', () => {
  cancelarBusqueda = true;
  $('#detalle-progreso').textContent = 'Cancelando…';
});
