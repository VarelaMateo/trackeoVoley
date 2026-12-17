"""Stub de `voley.pipeline.analizar_video` mientras el Paso 1 no esté listo.

Tiene la misma firma que la de PLAN.md: tarda unos segundos, avisa el progreso de
cada etapa y devuelve `ejemplos/IMG2.resultado.json` (con la red que mandó el usuario
y el tamaño del video). Cuando exista `voley/pipeline.py`, `app.py` usa ese y este
archivo se puede borrar.
"""
import json
import time
from pathlib import Path
from typing import Callable, Optional

import cv2

EJEMPLO = Path(__file__).resolve().parent.parent / "ejemplos" / "IMG2.resultado.json"
ETAPAS = ("deteccion", "movimiento", "seguimiento", "analisis")
SEGUNDOS_POR_ETAPA = 1.0


def analizar_video(ruta: str, red, opciones: dict,
                   progreso: Optional[Callable[[str, float], None]] = None) -> dict:
    for etapa in ETAPAS:
        for i in range(5):
            if progreso:
                progreso(etapa, i / 5)
            time.sleep(SEGUNDOS_POR_ETAPA / 5)
        if progreso:
            progreso(etapa, 1.0)

    with open(EJEMPLO, encoding="utf-8") as f:
        resultado = json.load(f)

    cap = cv2.VideoCapture(str(ruta))
    resultado["ancho"] = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    resultado["alto"] = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    resultado["n_cuadros"] = len(resultado.get("trayectoria", []))
    cap.release()

    resultado["video"] = Path(ruta).name
    resultado["red"] = {k: getattr(red, k) for k in ("x1", "y1", "x2", "y2", "y_piso")}
    for v in resultado.get("vuelos", []):
        v.setdefault("inicio_xy", None)
        v.setdefault("inicio_sobre_red_m", None)
    return resultado
