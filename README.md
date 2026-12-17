# Analizador de armados de vóley

Subís un video, el programa sigue la pelota, detecta los toques y mide el **armado**
(2do toque del equipo): cuánto sube la pelota **sobre la red** y cuánto **tiempo** tarda.

- 🔴 **RAPIDO**: menos de 0.8 m sobre la red o menos de 0.6 s
- 🟡 **MEDIO**
- 🟢 **ALTO**: más de 2.0 m sobre la red o más de 1.2 s

(los umbrales se cambian en `voley/config.py`).

## Versión web

```powershell
.venv-1\Scripts\python.exe -m pip install -r requirements.txt
.venv-1\Scripts\python.exe -m uvicorn servidor.app:app --port 8000
```

Abrí `http://localhost:8000`: elegís el video, marcás la red sobre un cuadro, elegís las
opciones y esperás el análisis. El video se reproduce desde tu compu; el servidor lo borra
apenas termina de analizarlo (y borra cualquier cosa que tenga más de 30 min). Los votos
quedan en `servidor/datos/votos.jsonl`. Para probar la página sin servidor:
`http://localhost:8000/?demo` (usa `ejemplos/IMG2.resultado.json` con `IMG2.mov`).

El plan y el contrato de la API están en `PLAN.md`.

## Uso en la compu (escritorio)

```powershell
.venv-1\Scripts\python.exe analizar.py IMG2.mov --femenino
```

1. La primera vez se abre una ventana para **marcar la red**: click en el extremo izquierdo
   y derecho de la faja superior y (opcional, recomendado) un click en el piso justo debajo
   del primer punto. Se guarda en `VIDEO.red.json`.
2. Detecta la pelota en todos los cuadros (se guarda en `VIDEO.det.json`; la 2da vez es instantáneo).
3. Arma la trayectoria, detecta toques y armados, exporta `VIDEO_analizado.mp4`
   y `VIDEO.resultado.json`.
4. Abre el reproductor:

| Tecla | Acción |
|---|---|
| ESPACIO | pausa |
| A / D | cuadro anterior / siguiente |
| W / S | vuelo anterior / siguiente |
| M | marcar / desmarcar el vuelo actual como armado |
| + / - | velocidad |
| Q | salir (si cambiaste armados, re-exporta el video) |

Opciones útiles: `--red x1,y1,x2,y2[,y_piso]` (sin ventana), `--recalibrar`,
`--sin-ventana`, `--sin-refino` (más rápido), `--modelo yolov8m.pt`, `--imgsz 960`.

## Cómo funciona

```
video ─► YOLO (sports ball) en cada cuadro ─► tracklets ─► mejor cadena (prog. dinámica)
      ─► huecos: candidatos por movimiento cerca de la predicción
                 + búsqueda en recortes con yolov8m + interpolación parabólica
      ─► vuelos = tramos parabólicos ─► toques = saltos de velocidad
      ─► conteo de toques por posesión (1 recepción, 2 ARMADO, 3 ataque)
      ─► altura sobre la red + tiempo ─► color
```

- `voley/deteccion.py` – YOLO + caché, detector en recortes
- `voley/seguimiento.py` – tracklets, descarte de pelotas quietas, cadena óptima, relleno de huecos
- `voley/analisis.py` – segmentación en vuelos, toques, armado, medidas
- `voley/visualizacion.py` – dibujo, exportación y reproductor
- `voley/calibracion.py` – marcar la red

**Altura en metros**: si marcaste el piso, la escala sale de la altura de la red
(2.43 m / 2.24 m con `--femenino`). Si no, se estima con la gravedad del propio vuelo
(la curvatura de la parábola en píxeles equivale a 9.81 m/s²).

**Tiempo**: de toque del armador a toque del atacante. Si el ataque no se ve,
usa la duración visible del vuelo.

## Limitaciones conocidas

- **Mejor cámara**: detrás de una línea de fondo, a altura de persona, con la red completa
  a la vista (como `IMG2.mov`). Con cámaras de TV muy altas, "altura sobre la red" en
  la imagen no corresponde a la altura real.
- Si YOLO ve la pelota en menos del 35% del video (pelota muy chica/lejana, como en
  `IMG_5976.MOV`), se usan candidatos por **movimiento**; eso sigue bien los arcos
  limpios pero puede confundirse con jugadores. Lo que más mejoraría todo: entrenar un
  YOLO con imágenes de pelotas de vóley propias.
- CPU: ~0.4 s por cuadro (un video de 10 s ≈ 2 min la primera vez).
- La pelota delante de fondos complejos (murales, tribunas) a veces se pierde; se rellena
  por interpolación, pero si el hueco es muy largo el vuelo queda partido.
- El conteo de toques no sabe de qué lado de la red está la pelota: si se equivoca,
  marcá el armado a mano con **M**.
