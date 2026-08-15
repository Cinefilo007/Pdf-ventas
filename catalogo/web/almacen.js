/* Persistencia de los cambios en el dispositivo.

   localStorage se queda corto en cuanto entran fotos: son unos 5 MB en total y
   una sola foto de catálogo ronda los 60 KB, así que a las ochenta imágenes ya
   se llena. IndexedDB no tiene ese techo (cientos de MB según el navegador) y
   además guarda cada foto por separado, de modo que escribir una no obliga a
   reescribir todas las demás.

   Las fotos viven en su propio almacén, separadas del resto de ediciones, para
   que el registro de cambios siga siendo pequeño y rápido de leer.

   Si IndexedDB no está disponible (navegador antiguo, o el archivo abierto en
   modo privado en algunos navegadores) se cae a localStorage sin avisar: se
   pierde capacidad, no funcionalidad. */

const ALMACEN_VERSION = 1;
const ALMACEN_ESTADO = 'estado';
const ALMACEN_FOTOS = 'fotos';
const ALMACEN_AJUSTES = 'ajustes';

function crearAlmacen(nombreBase) {
  let base = null;
  let usaIndexedDb = typeof indexedDB !== 'undefined';

  const clavePlana = (sufijo) => `catalogo:${nombreBase}:${sufijo}`;

  function abrir() {
    if (!usaIndexedDb) return Promise.resolve(null);
    if (base) return Promise.resolve(base);

    return new Promise((resolver) => {
      let peticion;
      try {
        peticion = indexedDB.open(`catalogo:${nombreBase}`, ALMACEN_VERSION);
      } catch (error) {
        usaIndexedDb = false;
        return resolver(null);
      }

      peticion.onupgradeneeded = () => {
        const db = peticion.result;
        for (const nombre of [ALMACEN_ESTADO, ALMACEN_FOTOS, ALMACEN_AJUSTES]) {
          if (!db.objectStoreNames.contains(nombre)) db.createObjectStore(nombre);
        }
      };
      peticion.onsuccess = () => { base = peticion.result; resolver(base); };
      peticion.onerror = () => { usaIndexedDb = false; resolver(null); };
      peticion.onblocked = () => { usaIndexedDb = false; resolver(null); };
    });
  }

  function transaccion(almacen, modo, trabajo) {
    return abrir().then((db) => {
      if (!db) return null;
      return new Promise((resolver, rechazar) => {
        const tx = db.transaction(almacen, modo);
        const peticion = trabajo(tx.objectStore(almacen));
        tx.oncomplete = () => resolver(peticion ? peticion.result : undefined);
        tx.onerror = () => rechazar(tx.error);
        tx.onabort = () => rechazar(tx.error || new Error('Transacción cancelada'));
      });
    });
  }

  const leerPlano = (sufijo, reserva) => {
    try {
      const crudo = localStorage.getItem(clavePlana(sufijo));
      return crudo ? JSON.parse(crudo) : reserva;
    } catch (error) {
      return reserva;
    }
  };

  const escribirPlano = (sufijo, valor) => {
    try {
      localStorage.setItem(clavePlana(sufijo), JSON.stringify(valor));
      return true;
    } catch (error) {
      return false;
    }
  };

  return {
    get usaIndexedDb() { return usaIndexedDb; },

    async leerEstado() {
      const guardado = await transaccion(ALMACEN_ESTADO, 'readonly',
        (almacen) => almacen.get('principal')).catch(() => null);
      if (guardado) return guardado;

      // Primera apertura tras la versión que sólo usaba localStorage.
      return leerPlano('estado', null) || leerPlano('', null);
    },

    async guardarEstado(estado) {
      const copia = JSON.parse(JSON.stringify(estado));
      try {
        const hecho = await transaccion(ALMACEN_ESTADO, 'readwrite',
          (almacen) => almacen.put(copia, 'principal'));
        if (hecho !== null) return true;
      } catch (error) {
        console.warn('IndexedDB rechazó el estado, se usa localStorage:', error);
      }
      return escribirPlano('estado', copia);
    },

    async leerFotos() {
      const fotos = new Map();
      const db = await abrir();

      if (db) {
        await new Promise((resolver) => {
          const tx = db.transaction(ALMACEN_FOTOS, 'readonly');
          const cursor = tx.objectStore(ALMACEN_FOTOS).openCursor();
          cursor.onsuccess = () => {
            const actual = cursor.result;
            if (!actual) return resolver();
            fotos.set(actual.key, actual.value);
            actual.continue();
          };
          cursor.onerror = () => resolver();
        });
        if (fotos.size) return fotos;
      }

      for (const [id, valor] of Object.entries(leerPlano('fotos', {}))) {
        fotos.set(id, valor);
      }
      return fotos;
    },

    async guardarFoto(id, datos) {
      try {
        const hecho = await transaccion(ALMACEN_FOTOS, 'readwrite',
          (almacen) => almacen.put(datos, id));
        if (hecho !== null) return true;
      } catch (error) {
        console.warn('No se pudo guardar la foto en IndexedDB:', error);
      }
      const todas = leerPlano('fotos', {});
      todas[id] = datos;
      return escribirPlano('fotos', todas);
    },

    async borrarFoto(id) {
      try {
        await transaccion(ALMACEN_FOTOS, 'readwrite', (almacen) => almacen.delete(id));
      } catch (error) { /* si no estaba, no hay nada que deshacer */ }
      const todas = leerPlano('fotos', {});
      if (id in todas) { delete todas[id]; escribirPlano('fotos', todas); }
      return true;
    },

    async vaciarFotos() {
      try {
        await transaccion(ALMACEN_FOTOS, 'readwrite', (almacen) => almacen.clear());
      } catch (error) { /* nada que vaciar */ }
      escribirPlano('fotos', {});
    },

    async leerAjustes() {
      const guardado = await transaccion(ALMACEN_AJUSTES, 'readonly',
        (almacen) => almacen.get('apis')).catch(() => null);
      return guardado || leerPlano('ajustes', {});
    },

    async guardarAjustes(ajustes) {
      try {
        const hecho = await transaccion(ALMACEN_AJUSTES, 'readwrite',
          (almacen) => almacen.put({ ...ajustes }, 'apis'));
        if (hecho !== null) return true;
      } catch (error) { /* se intenta abajo */ }
      return escribirPlano('ajustes', ajustes);
    },

    /** Espacio ocupado y disponible, cuando el navegador lo informa. */
    async espacio() {
      if (!navigator.storage || !navigator.storage.estimate) return null;
      try {
        const { usage, quota } = await navigator.storage.estimate();
        return { usado: usage || 0, cuota: quota || 0 };
      } catch (error) {
        return null;
      }
    },

    /** Pide que los datos no se borren al liberar espacio automáticamente. */
    async pedirPermanencia() {
      if (!navigator.storage || !navigator.storage.persist) return false;
      try {
        return await navigator.storage.persist();
      } catch (error) {
        return false;
      }
    },
  };
}
