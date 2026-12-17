"""Divide la trayectoria en vuelos (entre toques), detecta el armado y lo mide."""
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from .config import Config
from .seguimiento import SIN_DATO


@dataclass
class Red:
    """Línea superior de la red en la imagen (+ opcional punto del piso bajo la red)."""
    x1: float
    y1: float
    x2: float
    y2: float
    y_piso: Optional[float] = None  # y del piso justo debajo de (x1, y1)

    def y_en(self, x):
        if self.x2 == self.x1:
            return (self.y1 + self.y2) / 2
        return self.y1 + (self.y2 - self.y1) * (x - self.x1) / (self.x2 - self.x1)

    def px_por_metro(self, cfg: Config):
        if self.y_piso is None:
            return None
        return (self.y_piso - self.y1) / cfg.altura_red_m


@dataclass
class Vuelo:
    ini: int
    fin: int
    cx: np.ndarray            # x(t) lineal  (t en segundos desde ini)
    cy: np.ndarray            # y(t) = a t^2 + b t + c
    radio: float
    error: float
    metricas: dict = field(default_factory=dict)
    toque: Optional[int] = None
    contacto_ini: bool = False   # empieza con un toque real (no es corte por hueco/perspectiva)

    def t(self, f, fps):
        return (f - self.ini) / fps

    def xy(self, f, fps):
        t = self.t(f, fps)
        return float(np.polyval(self.cx, t)), float(np.polyval(self.cy, t))

    @property
    def sube_al_inicio(self):
        return self.cy[1] < 0  # dy/dt en t=0 (y crece hacia abajo)

    def t_apice(self):
        a, b, _ = self.cy
        return -b / (2 * a) if a > 0 else None

    def vel(self, f, fps):
        t = self.t(f, fps)
        return np.array([np.polyval(np.polyder(self.cx), t), np.polyval(np.polyder(self.cy), t)])


def _ajustar(pos, i, j, fps):
    t = (np.arange(i, j + 1) - i) / fps
    x, y = pos[i:j + 1, 0], pos[i:j + 1, 1]
    # x cuadrático también: la perspectiva y el roce curvan un poco la horizontal
    cx = np.polyfit(t, x, 2 if len(t) >= 8 else 1)
    cy = np.polyfit(t, y, 2)
    err = np.max(np.hypot(np.polyval(cx, t) - x, np.polyval(cy, t) - y))
    return cx, cy, float(err)


def _aceleracion(pos):
    acc = np.full(len(pos), np.nan)
    acc[1:-1] = np.hypot(*(pos[2:, :2] - 2 * pos[1:-1, :2] + pos[:-2, :2]).T)
    return acc


def segmentar_vuelos(pos, fuente, fps, cfg: Config):
    """Corta la trayectoria donde deja de ser una parábola (= un toque)."""
    n = len(pos)
    valido = fuente != SIN_DATO
    acc = _aceleracion(pos)
    vuelos = []
    i = 0
    while i < n:
        if not valido[i]:
            i += 1
            continue
        j = i + cfg.min_cuadros_vuelo - 1
        if j >= n or not valido[i:j + 1].all():
            i += 1
            continue
        r = max(float(np.nanmedian(pos[i:j + 1, 2])), 3.0)
        tol = cfg.tol_parabola_radios * r
        cx, cy, err = _ajustar(pos, i, j, fps)
        if err > tol:
            i += 1
            continue
        while j + 1 < n and valido[j + 1]:
            cx2, cy2, err2 = _ajustar(pos, i, j + 1, fps)
            if err2 > tol:
                break
            j, cx, cy, err = j + 1, cx2, cy2, err2
        # el toque real suele estar 1-2 cuadros antes de que el ajuste falle:
        # lo ubicamos en el pico de aceleración cerca del final
        if j + 1 < n and valido[j + 1]:
            ventana = range(max(i + cfg.min_cuadros_vuelo - 1, j - 2), min(n - 1, j + 2))
            k = max(ventana, key=lambda q: -1 if np.isnan(acc[q]) else acc[q], default=j)
            if k < j:
                j = k
                cx, cy, err = _ajustar(pos, i, j, fps)
        recorrido = np.ptp(pos[i:j + 1, :2], axis=0).max()
        if recorrido < 3 * r:  # pelota quieta / en la mano: no es un vuelo
            i = j + 1
            continue
        vuelos.append(Vuelo(i, j, cx, cy, r, err))
        i = j  # el cuadro del toque es fin de uno e inicio del siguiente
        if i == vuelos[-1].ini:
            i += 1
    return _fusionar(vuelos, pos, acc, fps, cfg)


def _fusionar(vuelos, pos, acc, fps, cfg: Config):
    """Une vuelos contiguos si juntos siguen siendo una parábola y no hubo golpe."""
    cambio = True
    while cambio:
        cambio = False
        for k in range(len(vuelos) - 1):
            a, b = vuelos[k], vuelos[k + 1]
            if b.ini - a.fin > 1:
                continue
            cx, cy, err = _ajustar(pos, a.ini, b.fin, fps)
            r = max(a.radio, b.radio)
            golpe = np.nanmax(acc[max(a.fin - 1, 0):a.fin + 2]) if a.fin + 2 <= len(acc) else 0
            if err < cfg.tol_fusion_radios * r and not golpe > cfg.golpe_radios * r:
                vuelos[k:k + 2] = [Vuelo(a.ini, b.fin, cx, cy, r, err)]
                cambio = True
                break
    # ¿cada corte es un toque? => salto brusco de velocidad o de dirección
    for a, b in zip(vuelos[:-1], vuelos[1:]):
        if b.ini - a.fin > 1:
            continue
        va, vb = a.vel(a.fin, fps), b.vel(b.ini, fps)
        rel = np.linalg.norm(va - vb) / max(np.linalg.norm(va), 1.0)
        cos = np.dot(va, vb) / max(np.linalg.norm(va) * np.linalg.norm(vb), 1e-6)
        ang = np.degrees(np.arccos(np.clip(cos, -1, 1)))
        b.contacto_ini = rel > cfg.toque_salto_vel or ang > cfg.toque_angulo
    return vuelos


def ta_fit(v):
    t = v.t_apice()
    return -1 if t is None else t


def medir_vuelo(v: Vuelo, siguiente: Optional[Vuelo], red: Red, fps, cfg: Config):
    a, b, c = v.cy
    m = {}
    # --- tiempo del armado ---
    if siguiente is not None:
        m["tiempo_s"] = (siguiente.ini - v.ini) / fps
        m["tiempo_fuente"] = "toque a toque"
    else:
        m["tiempo_s"] = (v.fin - v.ini) / fps
        m["tiempo_fuente"] = "duración visible"

    # --- ápice ---
    ta = v.t_apice()
    if ta is not None and ta > 0:
        xa, ya = float(np.polyval(v.cx, ta)), float(np.polyval(v.cy, ta))
    else:  # no sube: el punto más alto es el inicio
        ta, (xa, ya) = 0.0, v.xy(v.ini, fps)
    m["apice_xy"] = (xa, ya)
    m["apice_frame"] = v.ini + ta * fps
    y_red = red.y_en(xa)
    m["sobre_red_px"] = y_red - ya

    # --- escala px/m: primero la red calibrada, si no, la gravedad del propio vuelo ---
    escala = red.px_por_metro(cfg)
    m["escala_fuente"] = "red"
    if escala is None:
        # solo si el vuelo muestra el ápice: si no, la curvatura es poco confiable
        if a > 0 and (v.fin - v.ini) / fps >= 0.3 and 0 < ta_fit(v) < (v.fin - v.ini) / fps:
            escala = 2 * a / cfg.g
            m["escala_fuente"] = "gravedad"
    m["px_por_m"] = escala
    m["sobre_red_m"] = m["sobre_red_px"] / escala if escala else None

    # --- altura por tiempo de caída (no depende de la perspectiva) ---
    # tiempo entre el ápice y que la pelota vuelve a la altura de la red
    if a > 0 and m["sobre_red_px"] > 0:
        t_caida = np.sqrt(m["sobre_red_px"] / a)  # y(ta+t) - ya = a t^2
        m["t_caida_s"] = float(t_caida)
        if m["sobre_red_m"] is None:
            m["sobre_red_m"] = 0.5 * cfg.g * t_caida ** 2
            m["escala_fuente"] = "tiempo de caída"
    m["clase"] = clasificar(m, cfg)
    return m


def clasificar(m, cfg: Config):
    h, t = m.get("sobre_red_m"), m.get("tiempo_s")
    if (h is not None and h < cfg.altura_rapida_m) or (t is not None and t < cfg.tiempo_rapido_s):
        return "rapido"
    if (h is not None and h > cfg.altura_alta_m) or (t is not None and t > cfg.tiempo_alto_s):
        return "alto"
    return "medio"


def numerar_toques(vuelos):
    """Asigna a cada vuelo el número de toque de la posesión (1, 2, 3) o None.

    - Un vuelo que empieza justo después de un hueco sin datos es continuación
      del anterior (no hubo toque visible).
    - Un vuelo que empieza BAJANDO es un ataque / bola que se va: el siguiente
      toque es el 1 de una nueva posesión.
    - Tras el toque 3, se reinicia.
    """
    toque_prev, sube_prev = None, False
    for k, v in enumerate(vuelos):
        if k == 0:
            v.toque = None
        elif not v.contacto_ini:  # continuación del mismo vuelo
            v.toque = vuelos[k - 1].toque
            continue
        elif toque_prev is None or not sube_prev or toque_prev >= 3:
            v.toque = 1
        else:
            v.toque = toque_prev + 1
        toque_prev, sube_prev = v.toque, v.sube_al_inicio
    return vuelos


def elegir_armados(vuelos, fps):
    """El armado es el 2do toque: un vuelo que sube, después de una recepción que subió."""
    numerar_toques(vuelos)
    armados = [k for k, v in enumerate(vuelos)
               if v.toque == 2 and v.contacto_ini and v.sube_al_inicio and v.cy[0] > 0
               and (v.fin - v.ini) / fps >= 0.2
               and v.metricas.get("sobre_red_px", 0) > 0]  # el armado pasa por encima de la red
    return armados


def proximo_toque(vuelos, k):
    """Siguiente vuelo que empieza con un toque real (saltando continuaciones)."""
    for v in vuelos[k + 1:]:
        if v.contacto_ini:
            return v
        if v.ini - vuelos[k].fin > 2:
            return None  # hubo un hueco: no sabemos cuándo fue el toque
    return None


def analizar(pos, fuente, red: Red, fps, cfg: Config):
    vuelos = segmentar_vuelos(pos, fuente, fps, cfg)
    for k, v in enumerate(vuelos):
        v.metricas = medir_vuelo(v, proximo_toque(vuelos, k), red, fps, cfg)
    return vuelos, elegir_armados(vuelos, fps)
