"""Análisis completo de un video, sin ventanas ni video de salida.

Lo usan la versión de escritorio (`analizar.py`) y el servidor web:

    from voley.pipeline import analizar_video
    resultado = analizar_video("IMG2.mov", red, {"femenino": False, "modo": "preciso"})

`resultado` es el dict del "Resultado" del contrato de PLAN.md.
"""
import math
import os
from dataclasses import dataclass
from typing import Callable, Optional

import numpy as np

from .analisis import Red, Vuelo, analizar
from .config import Config
from .deteccion import (DetectorRecorte, detectar_movimiento, detectar_video,
                        info_video, radio_tipico)
from .seguimiento import seguir_pelota

ETAPAS = ("deteccion", "movimiento", "seguimiento", "analisis")


@dataclass
class Analisis:
    """Todo lo que sale del análisis (lo que necesita el escritorio para dibujar)."""
    ruta: str
    info: dict              # {"n", "fps", "w", "h"} según el encabezado del video
    red: Red
    cfg: Config
    pos: np.ndarray         # (n, 3) x, y, radio por cuadro (nan = no se sabe)
    fuente: np.ndarray      # (n,) SIN_DATO / DETECTADA / REFINADA / INTERPOLADA
    vuelos: list            # list[Vuelo]
    armados: list           # índices de vuelos

    @property
    def fps(self):
        return self.info["fps"]


def _nada(*_args, **_kw):
    pass


def como_red(red) -> Red:
    """Acepta un Red, un dict {"x1","y1","x2","y2","y_piso"} o un texto "x1,y1,x2,y2[,y_piso]"."""
    if isinstance(red, Red):
        return red
    if isinstance(red, str):
        from .calibracion import desde_texto
        return desde_texto(red)
    y_piso = red.get("y_piso")
    return Red(float(red["x1"]), float(red["y1"]), float(red["x2"]), float(red["y2"]),
               None if y_piso is None else float(y_piso))


def config_desde_opciones(opciones: Optional[dict], cfg: Optional[Config] = None) -> Config:
    cfg = cfg or Config()
    if (opciones or {}).get("femenino"):
        cfg.altura_red_m = 2.24
    return cfg


def procesar(ruta: str, red: Red, cfg: Config, *, refinar=True, movimiento=True,
             cache=False, progreso: Optional[Callable[[str, float], None]] = None,
             barra=None, log=_nada) -> Analisis:
    """Detección → movimiento → seguimiento → análisis.

    - refinar: buscar la pelota en recortes con el modelo grande (modo "preciso").
    - movimiento: sumar candidatos por diferencia de cuadros.
    - cache: True = cachés *.det.json / *.mov.json junto al video; False = no se leen ni
      escriben; "carpeta" = en esa carpeta.
    - progreso(etapa, fraccion): etapa en ETAPAS, fracción 0–1 de esa etapa.
    - barra(hechos, total, seg=None): barra de texto del escritorio.
    - log(texto): mensajes de avance (print en el escritorio).
    """
    progreso = progreso or _nada

    def avance(etapa):
        def cb(hechos, total, seg=None):
            if barra:
                barra(hechos, total, seg)
            progreso(etapa, min(1.0, hechos / max(total, 1)))
        return cb

    info = info_video(ruta)
    fps = info["fps"]

    # 1) Detección
    log(f"Detectando pelota con {cfg.modelo} @ {cfg.imgsz}px"
        f"{' (se guarda en caché)' if cache else ''}...")
    progreso("deteccion", 0.0)
    cuadros = detectar_video(ruta, cfg, progreso=avance("deteccion"), cache=cache)
    progreso("deteccion", 1.0)

    # 2) Movimiento
    mov = None
    if cfg.usar_movimiento and movimiento:
        radio = radio_tipico(cuadros, info["w"])
        log(f"Buscando candidatos por movimiento (radio pelota ~{radio:.0f}px)...")
        progreso("movimiento", 0.0)
        mov = detectar_movimiento(ruta, radio, cfg, progreso=avance("movimiento"), cache=cache)
    progreso("movimiento", 1.0)

    # 3) Seguimiento
    log("Siguiendo la pelota...")
    progreso("seguimiento", 0.0)
    detector = DetectorRecorte(ruta, cfg) if refinar else None
    try:
        pos, fuente = seguir_pelota(cuadros, cfg, fps, detector, mov, log=log)
    finally:
        if detector:
            detector.cerrar()
    progreso("seguimiento", 1.0)

    # 4) Análisis
    progreso("analisis", 0.0)
    vuelos, armados = analizar(pos, fuente, red, fps, cfg)
    progreso("analisis", 1.0)
    return Analisis(ruta, info, red, cfg, pos, fuente, vuelos, armados)


def _limpio(x):
    """Pasa a tipos de JSON: tuplas → listas, numpy → Python, nan/inf → None."""
    if isinstance(x, dict):
        return {k: _limpio(v) for k, v in x.items()}
    if isinstance(x, (list, tuple, np.ndarray)):
        return [_limpio(v) for v in x]
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (float, np.floating)):
        x = float(x)
        return None if math.isnan(x) or math.isinf(x) else x
    return x


def altura_inicio(v: Vuelo, a: Analisis):
    """Posición de la pelota en el cuadro `ini` y su altura sobre la red (m, o None)."""
    x, y = a.pos[v.ini, :2]
    if np.isnan(x) or np.isnan(y):
        x, y = v.xy(v.ini, a.fps)
    escala = v.metricas.get("px_por_m")
    h = (a.red.y_en(x) - y) / escala if escala else None
    return [float(x), float(y)], h


def resultado(a: Analisis, armados=None) -> dict:
    """El dict del "Resultado" del contrato (PLAN.md). `armados` reemplaza a los automáticos."""
    ks = sorted(a.armados if armados is None else armados)
    fps = a.fps
    vuelos = []
    for k, v in enumerate(a.vuelos):
        inicio_xy, inicio_h = altura_inicio(v, a)
        vuelos.append({
            "ini": v.ini, "fin": v.fin, "t_ini": v.ini / fps, "t_fin": v.fin / fps,
            "toque": v.toque, "es_armado": k in ks,
            **v.metricas,
            "inicio_xy": inicio_xy, "inicio_sobre_red_m": inicio_h,
        })
    datos = {
        "video": os.path.basename(a.ruta),
        "ancho": a.info["w"], "alto": a.info["h"], "n_cuadros": len(a.pos), "fps": fps,
        "red": dict(a.red.__dict__), "armados": ks,
        "vuelos": vuelos,
        "trayectoria": [[None if np.isnan(p[0]) else round(float(p[0]), 1),
                         None if np.isnan(p[1]) else round(float(p[1]), 1), int(s)]
                        for p, s in zip(a.pos, a.fuente)],
    }
    return _limpio(datos)


def analizar_video(ruta: str, red, opciones: Optional[dict] = None,
                   progreso: Optional[Callable[[str, float], None]] = None,
                   *, cache=False, cfg: Optional[Config] = None, log=_nada) -> dict:
    """Analiza el video y devuelve el dict del "Resultado" (contrato de PLAN.md).

    - red: Red, dict {"x1","y1","x2","y2","y_piso"} o texto "x1,y1,x2,y2[,y_piso]".
    - opciones: {"femenino": bool, "modo": "rapido" | "preciso"} (def: masculino, preciso).
      "rapido" no busca la pelota en recortes. Otras claves se ignoran.
    - progreso(etapa, fraccion): etapa en deteccion | movimiento | seguimiento | analisis.
    - cache: por defecto NO se escriben *.det.json / *.mov.json (ver `procesar`).
    No abre ventanas ni exporta video.
    """
    opciones = opciones or {}
    modo = opciones.get("modo", "preciso")
    if modo not in ("rapido", "preciso"):
        raise ValueError(f"modo desconocido: {modo!r} (tiene que ser 'rapido' o 'preciso')")
    cfg = config_desde_opciones(opciones, cfg)
    a = procesar(ruta, como_red(red), cfg, refinar=(modo == "preciso"),
                 cache=cache, progreso=progreso, log=log)
    return resultado(a)
