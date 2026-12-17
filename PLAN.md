# Plan: versión web del analizador de armados

Objetivo: una página donde el usuario sube un video, marca la red, elige opciones,
espera el análisis y ve la pelota con los armados coloreados. El servidor **no guarda
videos**: los borra apenas termina (como máximo 30 min). Al final, el usuario vota si
el análisis quedó bien.

```
Navegador (web/)                          Servidor (servidor/ + voley/)
────────────────                          ─────────────────────────────
elige video (queda en su compu)
primer cuadro en <canvas> → marca la red
opciones de análisis
POST /api/analisis  ────────────────────► guarda video en tmp/, encola
GET  /api/analisis/{id} (cada 1 s) ◄────── progreso … resultado JSON
reproduce SU video + dibuja encima          borra el video al terminar
casillas de qué mostrar (en vivo)           limpieza: todo lo de más de 30 min
POST /api/analisis/{id}/voto ───────────► agrega a datos/votos.jsonl
```

## Pasos y quién los hace

| # | Paso | Depende de | Se puede hacer en paralelo con |
|---|------|-----------|-------------------------------|
| 1 | Núcleo Python: `voley/pipeline.py` + altura del 3er toque | — | 2, 3 |
| 2 | Servidor FastAPI: trabajos, borrado, votos | contrato de abajo (usa un stub de 1 hasta que exista) | 1, 3 |
| 3 | Página web: subir, marcar red, opciones, reproductor, filtros, voto | contrato de abajo (usa `ejemplos/IMG2.resultado.json`) | 1, 2 |
| 4 | Integración y prueba de punta a punta con IMG2.mov | 1, 2, 3 | — |
| 5 | Publicarla (Hugging Face Spaces con Docker, u Oracle Cloud Always Free) | 4 | — |
| 6 | Más adelante: entrenar un YOLO propio con los videos que los usuarios donen | 5 | — |

Los pasos 1, 2 y 3 tocan carpetas distintas (`voley/`, `servidor/`, `web/`) y solo
comparten el **contrato** de abajo: si hay que cambiarlo, se cambia primero acá.

Los videos de prueba no están en el repo (pesan mucho). Están en la carpeta original
del proyecto: `C:\Users\mateo\OneDrive\Escritorio\projects\trackeoVoley\` (por ejemplo,
`IMG2.mov`, red: `40,388,1030,380,605`).

---

### Paso 1: núcleo Python (`voley/`)

- Crear `voley/pipeline.py` con:
  ```python
  def analizar_video(ruta: str, red: Red, opciones: dict,
                     progreso: Callable[[str, float], None] | None = None) -> dict
  ```
  Hace lo mismo que hoy hace `analizar.py` (detección → movimiento → seguimiento →
  análisis) **sin abrir ninguna ventana** y sin exportar video. Devuelve el dict del
  *Resultado* (ver contrato). `progreso(etapa, fraccion)` con etapa en
  `deteccion | movimiento | seguimiento | analisis` y fracción 0–1 de esa etapa.
- `opciones`: `{"femenino": bool, "modo": "rapido" | "preciso"}`.
  `rapido` = sin refinamiento en recortes (`--sin-refino`); `preciso` = como hoy.
- Las cachés `*.det.json` / `*.mov.json`: en el servidor no se escriben (o se escriben
  en el mismo directorio temporal y se borran con el video). Agregar un parámetro para eso.
- **Altura del 3er toque**: a cada vuelo agregarle `inicio_xy` (posición de la pelota
  en el cuadro `ini`) e `inicio_sobre_red_m` (altura de ese punto sobre la red, en m;
  `null` si no hay escala). Para los vuelos con `toque == 3` es la altura del golpe del atacante.
- Que `analizar.py` (la versión de escritorio) use `pipeline.py`, para no duplicar código.
- Listo cuando: `python -c "from voley.pipeline import analizar_video; ..."` con IMG2.mov
  devuelve un dict que cumple el contrato, y `analizar.py IMG2.mov` sigue andando igual.

### Paso 2: servidor (`servidor/`)

- FastAPI + uvicorn (`servidor/app.py`). Agregar `fastapi`, `uvicorn[standard]` y
  `python-multipart` a `requirements.txt`.
- Sirve la carpeta `web/` como estáticos en `/` y la API en `/api`.
- **Un análisis a la vez** (cola en memoria + un hilo trabajador): YOLO usa toda la CPU.
- El video se guarda en `servidor/tmp/{id}/`, y **se borra apenas el análisis termina**
  (bien o con error). Un hilo de limpieza borra cada minuto todo lo que tenga más de
  30 min (videos olvidados y resultados en memoria).
- Límites: 200 MB por video, 3 minutos de duración; si se pasa, 413 / 422 con un mensaje claro.
- Si `guardar_video_para_mejorar` es true, el video se copia a `datos_mejora/{id}/`
  junto con la red y el resultado, en vez de borrarse.
- Votos: se agregan como una línea a `servidor/datos/votos.jsonl`:
  `{id, fecha, bien, comentario, opciones, resumen de vuelos/armados}` (sin el video).
- Mientras el paso 1 no esté, usar un stub que espere unos segundos y devuelva
  `ejemplos/IMG2.resultado.json`.
- Listo cuando: con `uvicorn servidor.app:app` se puede subir IMG2.mov por `curl`, ver el
  progreso, recibir el resultado, comprobar que `servidor/tmp/` quedó vacío y votar.

### Paso 3: página web (`web/`)

- HTML + CSS + JS sin framework ni build (`web/index.html`, `web/app.js`, `web/estilo.css`).
  Todo el texto en castellano rioplatense.
- **Pantalla 1: elegir el video.** `<input type=file>`; se crea un `URL.createObjectURL`
  y se reproduce **el archivo local** (no se vuelve a bajar del servidor).
- **Pantalla 2: marcar la red** sobre un cuadro del video (dibujado en `<canvas>`, con un
  deslizador para elegir el cuadro): click en el extremo izquierdo y derecho de la faja
  superior y, opcional, en el piso bajo el primer punto. Coordenadas **en píxeles del
  video original** (`videoWidth`/`videoHeight`), no de la pantalla.
- **Opciones de análisis** (antes de enviar): red masculina/femenina, modo rápido/preciso,
  casilla "permito guardar mi video para mejorar la app" (apagada por defecto).
- **Pantalla 3: progreso** (consulta `GET /api/analisis/{id}` cada 1 s; muestra etapa y barra).
- **Pantalla 4: resultado.** `<video>` con un `<canvas>` encima; cuadro actual =
  `Math.round(video.currentTime * fps)` (usar `requestVideoFrameCallback` si existe).
  Dibuja: la red, la pelota, la estela del vuelo actual y el armado coloreado
  (rojo `rapido`, amarillo `medio`, verde `alto`). Lista de vuelos al costado: click = saltar a
  ese vuelo; botón para marcar/desmarcar como armado (solo en el navegador).
- **Filtros de lo que se ve** (casillas, cambian al instante, se guardan en `localStorage`):
  - dejar en pantalla las líneas de **todos** los armados (no solo la del vuelo actual)
  - mostrar todos los vuelos / solo armados
  - altura sobre la red del armado
  - tiempo del armado
  - altura del 3er toque (golpe del atacante)
  - la línea de la red
- **Voto** al final: 👍 / 👎 + comentario opcional → `POST /api/analisis/{id}/voto`.
- Para desarrollar sin servidor: `?demo` en la URL carga `ejemplos/IMG2.resultado.json`
  y le pide al usuario que elija IMG2.mov.
- Listo cuando: con `?demo` + IMG2.mov se ve el armado (vuelo 4) en verde, sincronizado
  con el video, y todas las casillas funcionan.

### Paso 4: integración

Correr el servidor con el núcleo real, analizar IMG2.mov y video4.mp4 desde la página,
comparar contra `analizar.py`, revisar que no quede nada en `servidor/tmp/`, y escribir en
el README cómo levantarla (`.venv-1\Scripts\python.exe -m uvicorn servidor.app:app`).

### Paso 5: publicarla

Dockerfile con CPU-only torch y los pesos `yolov8n.pt`/`yolov8m.pt` descargados en el build.
Probar primero en Hugging Face Spaces (gratis, CPU, ~16 GB RAM). La capa gratis de AWS
(1 GB de RAM) se queda corta para torch + YOLO.

---

## Contrato

### `POST /api/analisis` (multipart/form-data)

| campo | tipo |
|---|---|
| `video` | archivo |
| `red` | JSON `{"x1","y1","x2","y2","y_piso"}` (px del video; `y_piso` puede ser `null`) |
| `opciones` | JSON `{"femenino": bool, "modo": "rapido"\|"preciso", "guardar_video_para_mejorar": bool}` |

Respuesta `202`: `{"id": "a1b2c3"}`

### `GET /api/analisis/{id}`

```json
{"estado": "en_cola" | "procesando" | "listo" | "error",
 "posicion_en_cola": 0,
 "etapa": "deteccion" | "movimiento" | "seguimiento" | "analisis" | null,
 "progreso": 0.42,
 "resultado": { ... } | null,
 "error": "mensaje para el usuario" | null}
```
`404` si no existe o ya pasaron 30 min.

### `POST /api/analisis/{id}/voto`

`{"bien": true, "comentario": "no era ese el armado"}` → `204`

### Resultado

El mismo formato que `ejemplos/IMG2.resultado.json` (lo que hoy escribe `analizar.py`), más:

```json
{
 "ancho": 1074, "alto": 720, "n_cuadros": 261, "fps": 30.0,
 "red": {"x1": 40, "y1": 388, "x2": 1030, "y2": 380, "y_piso": 605},
 "armados": [4],
 "vuelos": [{
   "ini": 0, "fin": 39, "t_ini": 0.0, "t_fin": 1.3,
   "toque": 1 | 2 | 3 | null, "es_armado": false,
   "tiempo_s": 1.3, "tiempo_fuente": "toque a toque",
   "apice_xy": [555.1, 21.0], "apice_frame": 13.1,
   "sobre_red_px": 362.8, "sobre_red_m": 3.75, "escala_fuente": "red",
   "clase": "rapido" | "medio" | "alto",
   "inicio_xy": [542.7, 381.0], "inicio_sobre_red_m": 0.03
 }],
 "trayectoria": [[x, y, fuente] , [null, null, 0], ...]
}
```
`trayectoria` tiene una entrada por cuadro (`null` = no se sabe dónde está la pelota).
Campos nuevos respecto del archivo de ejemplo: `ancho`, `alto`, `n_cuadros`,
`inicio_xy`, `inicio_sobre_red_m`.
