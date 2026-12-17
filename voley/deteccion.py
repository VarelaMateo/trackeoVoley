"""Detección de candidatos a pelota con YOLO, con caché en disco."""
import json
import os
import time

import cv2
import numpy as np

from .config import Config


def ruta_cache(ruta, extension, cache=True):
    """Dónde va la caché de un video, o None si no hay que usarla.

    cache=True: junto al video; cache=False/None: ni se lee ni se escribe;
    cache="carpeta": en esa carpeta, con el nombre del video.
    """
    if not cache:
        return None
    base = os.path.splitext(os.path.basename(ruta))[0]
    carpeta = os.path.dirname(ruta) if cache is True else cache
    return os.path.join(carpeta, base + extension)


def info_video(ruta):
    cap = cv2.VideoCapture(ruta)
    if not cap.isOpened():
        raise FileNotFoundError(f"No se pudo abrir el video: {ruta}")
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    ok, cuadro = cap.read()
    cap.release()
    h, w = cuadro.shape[:2]
    return {"n": n, "fps": fps, "w": w, "h": h}


def _cajas_a_candidatos(res, dx=0.0, dy=0.0, escala=1.0):
    cands = []
    for b in res.boxes:
        x1, y1, x2, y2 = (b.xyxy[0].cpu().numpy() * escala)
        cands.append([
            float((x1 + x2) / 2 + dx), float((y1 + y2) / 2 + dy),
            float(max(x2 - x1, y2 - y1) / 2), float(b.conf[0]),
        ])
    return cands


def detectar_video(ruta, cfg: Config, progreso=None, cache=True):
    """Devuelve lista (por cuadro) de candidatos [x, y, radio, conf].

    Se guarda en <video>.det.json para no recalcular (ver `ruta_cache`).
    """
    cache = ruta_cache(ruta, ".det.json", cache)
    clave = f"{cfg.modelo}|{cfg.imgsz}|{cfg.conf_min}"
    if cache and os.path.exists(cache):
        with open(cache) as f:
            datos = json.load(f)
        if datos.get("clave") == clave:
            return datos["cuadros"]

    from ultralytics import YOLO
    modelo = YOLO(cfg.modelo)
    cap = cv2.VideoCapture(ruta)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    cuadros, lote = [], []
    t0 = time.time()

    def procesar(lote):
        res = modelo(lote, imgsz=cfg.imgsz, conf=cfg.conf_min,
                     classes=[cfg.clase_pelota], verbose=False)
        for r in res:
            cuadros.append(_cajas_a_candidatos(r))

    while True:
        ok, cuadro = cap.read()
        if not ok:
            break
        lote.append(cuadro)
        if len(lote) == cfg.lote:
            procesar(lote)
            lote = []
            if progreso:
                progreso(len(cuadros), total, time.time() - t0)
    if lote:
        procesar(lote)
    cap.release()

    if cache:
        with open(cache, "w") as f:
            json.dump({"clave": clave, "cuadros": cuadros}, f)
    return cuadros


def radio_tipico(cuadros, ancho):
    """Radio de pelota típico según YOLO (o una estimación por el ancho del video)."""
    rs = [c[2] for cs in cuadros for c in cs if c[3] > 0.3]
    return float(np.median(rs)) if len(rs) >= 5 else ancho / 160


def detectar_movimiento(ruta, radio, cfg: Config, progreso=None, cache=True):
    """Candidatos por movimiento: diferencia de 3 cuadros + manchas redondas.

    Encuentra la pelota cuando YOLO no la ve (lejos, borrosa, sobre fondos raros).
    Devuelve lista por cuadro de [x, y, r, conf_baja]. Se cachea en <video>.mov.json.
    """
    cache = ruta_cache(ruta, ".mov.json", cache)
    clave = f"v3|{radio:.1f}|{cfg.mov_umbral}"
    if cache and os.path.exists(cache):
        with open(cache) as f:
            datos = json.load(f)
        if datos.get("clave") == clave:
            return datos["cuadros"]

    cap = cv2.VideoCapture(ruta)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    grises, salida = [], []
    esc = None
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))

    def procesar(a, b, c):
        d1 = cv2.absdiff(b, a)
        d2 = cv2.absdiff(c, b)
        mov = cv2.min(d1, d2)  # solo lo que se movió en ambos pasos => está en b
        _, m = cv2.threshold(mov, cfg.mov_umbral, 255, cv2.THRESH_BINARY)
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, kernel)
        n, _, stats, cents = cv2.connectedComponentsWithStats(m)
        r = radio * esc
        a_min, a_max = 0.25 * np.pi * r * r, 3.0 * np.pi * r * r
        cands = []
        for i in range(1, n):
            x, y, w, h, area = stats[i]
            if not (a_min <= area <= a_max):
                continue
            if max(w, h) > 3.5 * r or max(w, h) / max(1, min(w, h)) > 2.5:
                continue
            if area / (w * h) < 0.35:
                continue
            cx, cy = cents[i]
            cands.append([float(cx / esc), float(cy / esc), float(max(w, h) / 2 / esc),
                          cfg.mov_conf, float(area)])
        cands.sort(key=lambda c: -c[4])
        # 5to elemento = 1 marca "viene de movimiento"
        return [c[:4] + [1] for c in cands[:cfg.mov_max_por_cuadro]]

    idx = 0
    while True:
        ok, cuadro = cap.read()
        if not ok:
            break
        if esc is None:
            esc = min(1.0, 960 / cuadro.shape[1])
        g = cv2.cvtColor(cv2.resize(cuadro, None, fx=esc, fy=esc), cv2.COLOR_BGR2GRAY)
        grises.append(cv2.GaussianBlur(g, (3, 3), 0))
        if len(grises) == 3:
            salida.append(procesar(*grises))
            grises.pop(0)
        elif len(grises) == 2 and idx == 1:
            salida.append([])  # el primer cuadro no tiene anterior
        idx += 1
        if progreso and idx % 30 == 0:
            progreso(idx, total)
    cap.release()
    salida.append([])  # el último no tiene siguiente
    salida = salida[:idx]
    if cache:
        with open(cache, "w") as f:
            json.dump({"clave": clave, "cuadros": salida}, f)
    return salida


def combinar(yolo, mov, radio):
    """Une candidatos; si uno de movimiento coincide con uno de YOLO, gana YOLO."""
    out = []
    for cy, cm in zip(yolo, mov):
        cs = list(cy)
        for c in cm:
            if all(np.hypot(c[0] - y[0], c[1] - y[1]) > 2 * radio for y in cy):
                cs.append(c)
        out.append(cs)
    return out


class DetectorRecorte:
    """Busca la pelota en un recorte alrededor de una posición esperada.

    Al recortar, la pelota ocupa más píxeles para la red => detecta mucho mejor.
    """

    def __init__(self, ruta, cfg: Config):
        from ultralytics import YOLO
        self.modelo = YOLO(cfg.modelo_refino)
        self.cfg = cfg
        self.cap = cv2.VideoCapture(ruta)

    def leer(self, idx):
        self.cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, cuadro = self.cap.read()
        return cuadro if ok else None

    def buscar(self, idx, x, y, lado):
        cuadro = self.leer(idx)
        if cuadro is None:
            return []
        h, w = cuadro.shape[:2]
        lado = int(min(max(lado, 160), min(h, w)))
        x1 = int(np.clip(x - lado / 2, 0, w - lado))
        y1 = int(np.clip(y - lado / 2, 0, h - lado))
        recorte = cuadro[y1:y1 + lado, x1:x1 + lado]
        r = self.modelo(recorte, imgsz=640, conf=self.cfg.conf_min,
                        classes=[self.cfg.clase_pelota], verbose=False)[0]
        return _cajas_a_candidatos(r, dx=x1, dy=y1)

    def cerrar(self):
        self.cap.release()
