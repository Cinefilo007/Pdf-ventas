# Guía de configuración

Todo lo que hay que preparar una sola vez para que el catálogo se genere con
fotos y se publique en Google Drive.

---

## 1. Buscar las fotos de los productos

Se usan dos servicios de Google que trabajan juntos:

| Servicio | Para qué | Coste |
|---|---|---|
| **Gemini API** | traduce `"COL. POUCH MANZANA POLLY 100G"` a `"Heinz Polly compota pouch manzana 100g"` | gratis en el nivel básico |
| **Programmable Search Engine** | busca esa frase entre las imágenes de Google | 100 búsquedas/día gratis; después 5 US$ por cada 1.000 |

Para los ~658 productos de la lista, la primera pasada cuesta unos **3 US$**.
Las siguientes ejecuciones son gratis: las imágenes quedan guardadas en
`datos/imagenes/` y no se vuelven a buscar.

### 1.1 Clave de Gemini

1. Entre en <https://aistudio.google.com/apikey>.
2. **Create API key** y copie la clave.

### 1.2 Motor de búsqueda de imágenes

1. Entre en <https://programmablesearchengine.google.com/controlpanel/create>.
2. Nombre: `Catálogo de productos`.
3. Marque **Buscar en toda la web**.
4. Cree el motor y copie el **ID del motor de búsqueda** (el `cx`).
5. Dentro del motor, active **Búsqueda de imágenes**.
6. Ahora la clave de API: entre en
   <https://console.cloud.google.com/apis/library/customsearch.googleapis.com>,
   active la **Custom Search API** y cree una clave en
   *Credenciales › Crear credenciales › Clave de API*.

### 1.3 Guardarlas

Copie `.env.example` a `.env` y rellene:

```bash
GEMINI_API_KEY=AIza...
GOOGLE_SEARCH_API_KEY=AIza...
GOOGLE_SEARCH_CX=a1b2c3d4e5f6g7h8i
```

Antes de ejecutar:

```bash
set -a && source .env && set +a
```

### 1.4 Probar antes de gastar la cuota

```bash
python -m catalogo --imagenes --limite 20
```

Revise las fotos que quedaron en `datos/imagenes/`. Si no le convencen,
ajuste y borre esa carpeta para repetir. Cuando esté conforme:

```bash
python -m catalogo --imagenes
```

> **Aviso sobre `--generar-faltantes`**
> Con esa opción, los productos sin foto reciben una imagen *generada* por
> Gemini. Es una ilustración parecida al producto, **no una foto real de ese
> empaque**. Sirve para que el catálogo no tenga huecos, pero no debe usarse
> como referencia visual exacta de lo que el cliente va a recibir. Quedan
> registradas como `"estado": "generada"` en `datos/imagenes/_indice.json`.

---

## 1.5 Dar las claves a la persona encargada

Si quiere que otra persona complete las fotos sin tocar el código, no hace falta
que instale nada: **el propio catálogo en .html trae la búsqueda incorporada**.

1. Envíele el archivo `Catalogo.html`.
2. Dígale que abra **«Fotos y claves»** en la parte de arriba.
3. Que pegue ahí la clave de búsqueda, el ID del motor y, si la tiene, la de
   Gemini, y pulse **Guardar**.
4. **Empezar búsqueda** recorre los productos sin foto y las va poniendo. Se
   puede cancelar en cualquier momento y retomar después.
5. Las que no queden bien se cambian a mano con **Editar › Cambiar**.

Las claves se guardan **sólo en el dispositivo de esa persona**. No viajan
dentro del PDF ni del Excel que exporte, ni quedan grabadas en el archivo
`.html` que usted le mandó.

### Antes de entregar una clave

Restrinja la clave en Google Cloud para que no pueda usarse en otro sitio:

- *Credenciales › su clave › Restricciones de API*: permita **solo** «Custom
  Search API» (y «Generative Language API» si entrega también la de Gemini).
- En *Cuotas*, ponga un tope diario de consultas. Así un error o un mal uso no
  se lleva por delante su facturación.
- Si la persona deja el puesto, borre esa clave y cree otra: el catálogo seguirá
  funcionando, sólo dejará de buscar fotos nuevas.

### Una limitación de buscar desde el navegador

El script de Python descarga cualquier foto que encuentre. El navegador no
siempre puede: muchos sitios no autorizan que una página ajena lea sus
imágenes. En esos casos el catálogo prueba con la miniatura que sirve el propio
Google, que sí lo permite y basta para el tamaño al que se imprime; si tampoco
se puede, el producto se cuenta aparte («no se dejaron descargar») y queda para
ponerle la foto a mano.

Por eso, **para la primera carga masiva de las 658 fotos conviene usar el script
de Python** (`python -m catalogo --imagenes`), que no tiene esa restricción, y
dejar la búsqueda desde la página para ir completando los que falten.

---

## 2. Publicar en Google Drive

### Opción A — cuenta personal (la más sencilla)

1. Entre en <https://console.cloud.google.com/apis/library/drive.googleapis.com>
   y active la **Google Drive API**.
2. Vaya a *Credenciales › Crear credenciales › ID de cliente de OAuth*.
3. Tipo de aplicación: **Aplicación de escritorio**.
4. Descargue el JSON y guárdelo como `credentials.json` en la raíz del proyecto.
5. La primera vez que ejecute `--subir` se abrirá el navegador para que
   autorice. Queda guardado en `token.json` y no se repite.

### Opción B — cuenta de servicio (para automatizar)

1. *Credenciales › Crear credenciales › Cuenta de servicio*.
2. Cree una clave JSON y guárdela, por ejemplo, como `cuenta-servicio.json`.
3. Añada a `.env`:
   ```bash
   GOOGLE_SERVICE_ACCOUNT=cuenta-servicio.json
   ```
4. **Importante**: una cuenta de servicio tiene su propio Drive, no el suyo.
   Cree una carpeta en su Drive, compártala como editor con el correo de la
   cuenta de servicio (`...@....iam.gserviceaccount.com`) y pase su ID:
   ```bash
   python -m catalogo --subir --carpeta-drive 1AbC...
   ```

### Compartir con el cliente

```bash
# Como editor, con notificación por correo
python -m catalogo --imagenes --subir --compartir cliente@ejemplo.com

# O que cualquiera con el enlace pueda editar
python -m catalogo --imagenes --subir --enlace-publico
```

---

## 3. Comprobaciones al recibir el documento

Al abrir el Google Doc, verifique:

- [ ] El índice de la segunda página lleva a cada categoría al hacer clic.
- [ ] El enlace «↑ Volver al índice» del final de cada categoría funciona.
- [ ] Las fotos se ven dentro de sus celdas.
- [ ] *Archivo › Descargar › Documento PDF* conserva los enlaces del índice.

---

## Problemas frecuentes

**«Faltan GOOGLE_SEARCH_API_KEY y GOOGLE_SEARCH_CX»**
No cargó el `.env`. Ejecute `set -a && source .env && set +a`.

**Se agotó la cuota diaria de búsqueda**
El nivel gratuito son 100 búsquedas al día. Espere al día siguiente y vuelva a
ejecutar el mismo comando: continúa donde quedó, sin repetir lo ya descargado.
Para hacerlo de una vez, active la facturación en Google Cloud.

**Una foto no corresponde al producto**
Bórrela de `datos/imagenes/`, corrija su término en `_indice.json` y vuelva a
ejecutar; sólo se buscará esa. También puede reemplazarla directamente en el
Google Doc, que suele ser más rápido para casos sueltos.

**El índice no salta en el PDF**
Exporte desde Google Docs (*Archivo › Descargar › PDF*), no imprimiendo a PDF
desde el navegador: esa vía descarta los enlaces internos.
