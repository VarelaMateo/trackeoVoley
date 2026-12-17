"""Convierte candidatos sueltos por cuadro en UNA trayectoria de la pelota.

1. Arma "tracklets": cadenas cortas de detecciones cercanas cuadro a cuadro.
2. Descarta tracklets estáticos (pelotas quietas en el piso, cabezas, luces...).
3. Elige la mejor secuencia de tracklets compatible en el tiempo (programación dinámica).
4. Rellena huecos: primero buscando en un recorte con un modelo más grande y,
   si no aparece, interpolando con una parábola.
"""
import numpy as np

from .config import Config

SIN_DATO, DETECTADA, REFINADA, INTERPOLADA = 0, 1, 2, 3


class Tracklet:
    def __init__(self, f, c):
        self.frames = [f]
        self.pts = [c]  # [x, y, r, conf]

    @property
    def ini(self):
        return self.frames[0]

    @property
    def fin(self):
        return self.frames[-1]

    def radio(self):
        return float(np.median([p[2] for p in self.pts]))

    def predecir(self, f):
        x, y = self.pts[-1][:2]
        if len(self.pts) >= 2:
            df = self.frames[-1] - self.frames[-2]
            vx = (self.pts[-1][0] - self.pts[-2][0]) / df
            vy = (self.pts[-1][1] - self.pts[-2][1]) / df
            dt = f - self.frames[-1]
            return x + vx * dt, y + vy * dt, np.hypot(vx, vy)
        return x, y, 0.0

    def agregar(self, f, c):
        self.frames.append(f)
        self.pts.append(c)

    def es_estatico(self, cfg):
        if len(self.pts) < 6:
            return False
        p = np.array([q[:4] for q in self.pts])
        extension = max(np.ptp(p[:, 0]), np.ptp(p[:, 1]))
        return extension < cfg.estatico_px * 2 * self.radio()

    def velocidad_media(self):
        """Velocidad media en radios por cuadro."""
        if len(self.pts) < 2:
            return None
        p = np.array([q[:4] for q in self.pts])
        pasos = np.hypot(*np.diff(p[:, :2], axis=0).T) / np.diff(self.frames)
        return float(np.median(pasos) / max(self.radio(), 3))

    def puntaje(self, cfg):
        if self.es_estatico(cfg):
            return 0.0
        confs = np.array([p[3] for p in self.pts])
        solo_movimiento = all(len(p) > 4 for p in self.pts)
        if solo_movimiento and len(confs) < cfg.mov_min_largo:
            return 0.0  # manchas de movimiento sueltas: demasiado ruido
        s = confs.sum() * (1.0 if len(confs) >= 3 else 0.5)
        # ¿se mueve como una pelota en el aire? (x ~ recta, y ~ parábola)
        # (solo para candidatos de movimiento: un tracklet de YOLO puede cruzar un toque)
        if solo_movimiento and len(self.pts) >= 5:
            p = np.array([q[:4] for q in self.pts])
            t = np.array(self.frames, float)
            ex = p[:, 0] - np.polyval(np.polyfit(t, p[:, 0], 1), t)
            ey = p[:, 1] - np.polyval(np.polyfit(t, p[:, 1], 2), t)
            err = float(np.median(np.hypot(ex, ey))) / max(self.radio(), 3)
            s *= float(np.clip(1.5 - err, 0.1, 1.3))
        # la pelota en juego casi siempre se mueve rápido; cabezas/manos/carteles no
        v = self.velocidad_media()
        if v is not None:
            s *= float(np.clip(v / 1.0, 0.25, 1.0))
        return float(s)


def armar_tracklets(cuadros, cfg: Config):
    activos, terminados = [], []
    for f, cands in enumerate(cuadros):
        # cerrar los que llevan demasiado sin datos
        vivos = []
        for t in activos:
            (vivos if f - t.fin <= cfg.hueco_max_tracklet else terminados).append(t)
        activos = vivos

        pares = []
        for i, t in enumerate(activos):
            px, py, vel = t.predecir(f)
            r, dt = max(t.radio(), 3), f - t.fin
            if len(t.pts) == 1:  # sin velocidad conocida: cualquier movimiento plausible
                gate = cfg.vel_max_radios_por_cuadro * r * dt
            else:
                gate = cfg.gate_radios * r + 0.5 * vel * dt
            for j, c in enumerate(cands):
                d = np.hypot(c[0] - px, c[1] - py)
                if d < gate:
                    pares.append((d, i, j))
        pares.sort()
        usados_t, usados_c = set(), set()
        for d, i, j in pares:
            if i in usados_t or j in usados_c:
                continue
            activos[i].agregar(f, cands[j])
            usados_t.add(i)
            usados_c.add(j)
        for j, c in enumerate(cands):
            if j not in usados_c:
                activos.append(Tracklet(f, c))
    return terminados + activos


def elegir_cadena(tracklets, cfg: Config):
    ts = [t for t in tracklets if t.puntaje(cfg) > 0]
    ts.sort(key=lambda t: t.ini)
    n = len(ts)
    mejor = np.zeros(n)
    previo = [None] * n  # (j, cuantos puntos de tj se conservan)
    for i, ti in enumerate(ts):
        s = ti.puntaje(cfg)
        mejor[i] = s
        x0, y0 = ti.pts[0][:2]
        r = max(ti.radio(), 3)
        for j in range(i - 1, -1, -1):
            tj = ts[j]
            if ti.ini - tj.ini > 400:  # nada tan viejo puede encadenar
                break
            # Si se solapan (típico en un toque: el tracklet viejo se "pega" a una
            # mano o cabeza unos cuadros), se recorta el final del anterior.
            keep = int(np.searchsorted(tj.frames, ti.ini))
            if keep == 0 or len(tj.frames) - keep > cfg.solape_max:
                continue
            hueco = ti.ini - tj.frames[keep - 1]
            if hueco > cfg.hueco_max_union:
                continue
            x1, y1 = tj.pts[keep - 1][:2]
            if np.hypot(x0 - x1, y0 - y1) > cfg.vel_max_radios_por_cuadro * r * hueco + 2 * r:
                continue
            perdido = sum(p[3] for p in tj.pts[keep:])
            total = mejor[j] - perdido + s - cfg.penal_hueco * hueco
            if total > mejor[i]:
                mejor[i] = total
                previo[i] = (j, keep)
    cadena = []
    if n:
        i, keep = int(np.argmax(mejor)), None
        while i is not None:
            t = ts[i]
            if keep is not None and keep < len(t.frames):
                recortado = Tracklet(t.frames[0], t.pts[0])
                recortado.frames, recortado.pts = t.frames[:keep], t.pts[:keep]
                t = recortado
            cadena.append(t)
            i, keep = previo[i] if previo[i] is not None else (None, None)
    return cadena[::-1]


def _rellenar_desde_cadena(cadena, n):
    pos = np.full((n, 3), np.nan)
    fuente = np.zeros(n, dtype=int)
    for t in cadena:
        for f, p in zip(t.frames, t.pts):
            pos[f] = p[:3]
            fuente[f] = DETECTADA
    return pos, fuente


def _huecos(fuente):
    """Pares (a, b): a y b son cuadros con dato y entre ellos no hay."""
    con = np.flatnonzero(fuente != SIN_DATO)
    for a, b in zip(con[:-1], con[1:]):
        if b - a > 1:
            yield int(a), int(b)


def _predecir(pos, fuente, f, desde, n_puntos=6):
    """Predice la posición en f con una parábola sobre los últimos datos (desde un lado)."""
    idx = np.flatnonzero(fuente != SIN_DATO)
    lado = idx[idx < f][-n_puntos:] if desde == "izq" else idx[idx > f][:n_puntos]
    if len(lado) < 3 or abs(lado[-1 if desde == "izq" else 0] - f) > 15:
        return None
    gy = 2 if len(lado) >= 4 else 1
    return (np.polyval(np.polyfit(lado, pos[lado, 0], 1), f),
            np.polyval(np.polyfit(lado, pos[lado, 1], gy), f))


def refinar_huecos(pos, fuente, detector, cfg: Config):
    """Busca la pelota en los huecos con un recorte alrededor de la posición esperada.

    La posición esperada sale de extrapolar la parábola de cada lado del hueco
    (y del promedio ponderado de ambas si existen). Se avanza desde los dos bordes.
    """
    for a, b in list(_huecos(fuente)):
        if b - a - 1 > cfg.hueco_max_refino:
            continue
        r = max(float(np.nanmedian([pos[a, 2], pos[b, 2]])), 3)
        pendientes = list(range(a + 1, b))
        while pendientes:
            # alternar: el cuadro más cercano a un dato conocido primero
            izq, der = pendientes[0], pendientes[-1]
            f = izq if (izq - a) <= (b - der) else der
            pendientes.remove(f)
            pi = _predecir(pos, fuente, f, "izq")
            pd = _predecir(pos, fuente, f, "der")
            if pi is None and pd is None:
                w = (f - a) / (b - a)
                ex = pos[a, :2] * (1 - w) + pos[b, :2] * w
            elif pi is None or pd is None:
                ex = np.array(pi if pd is None else pd)
            else:
                ex = (np.array(pi) + np.array(pd)) / 2
            cands = detector.buscar(f, ex[0], ex[1], lado=max(20 * r, 200))
            if not cands:
                continue
            d = [np.hypot(c[0] - ex[0], c[1] - ex[1]) for c in cands]
            k = int(np.argmin(d))
            if d[k] < cfg.gate_refino_radios * r:
                pos[f] = cands[k][:3]
                fuente[f] = REFINADA
    return pos, fuente


def interpolar(pos, fuente, cfg: Config, fps):
    for a, b in list(_huecos(fuente)):
        if b - a - 1 > cfg.hueco_max_interp:
            continue
        idx = np.flatnonzero(fuente != SIN_DATO)
        izq = idx[(idx <= a)][-5:]
        der = idx[(idx >= b)][:5]
        base = np.concatenate([izq, der])
        t = base / fps
        tt = np.arange(a + 1, b) / fps
        grado_y = 2 if len(base) >= 5 else 1
        py = np.polyfit(t, pos[base, 1], grado_y)
        px = np.polyfit(t, pos[base, 0], 1)
        pos[a + 1:b, 0] = np.polyval(px, tt)
        pos[a + 1:b, 1] = np.polyval(py, tt)
        pos[a + 1:b, 2] = np.nanmedian(pos[base, 2])
        fuente[a + 1:b] = INTERPOLADA
    return pos, fuente


def rellenar_con_movimiento(pos, fuente, mov, cfg: Config):
    """Usa candidatos de movimiento SOLO cerca de donde se espera la pelota."""
    for a, b in list(_huecos(fuente)):
        if b - a - 1 > cfg.hueco_max_refino:
            continue
        r = max(float(np.nanmedian([pos[a, 2], pos[b, 2]])), 3)
        for f in range(a + 1, b):
            pi = _predecir(pos, fuente, f, "izq")
            pd = _predecir(pos, fuente, f, "der")
            preds = [np.array(p) for p in (pi, pd) if p is not None]
            if not preds or not mov[f]:
                continue
            ex = sum(preds) / len(preds)
            d = [np.hypot(c[0] - ex[0], c[1] - ex[1]) for c in mov[f]]
            k = int(np.argmin(d))
            if d[k] < 3 * r:
                pos[f] = mov[f][k][:3]
                fuente[f] = REFINADA
    return pos, fuente


def seguir_pelota(cuadros, cfg: Config, fps, detector=None, mov=None, log=print):
    n = len(cuadros)
    tracklets = armar_tracklets(cuadros, cfg)
    cadena = elegir_cadena(tracklets, cfg)
    pos, fuente = _rellenar_desde_cadena(cadena, n)
    log(f"  tracklets: {len(tracklets)}  usados: {len(cadena)}  "
        f"cuadros con pelota: {(fuente > 0).sum()}/{n}")
    if mov is not None:
        if (fuente > 0).mean() < cfg.cobertura_min_yolo:
            from .deteccion import combinar
            log("  YOLO ve poco la pelota: se usan también los candidatos por movimiento")
            radio = float(np.median([c[2] for cs in cuadros for c in cs])) if any(cuadros) else 10
            todos = combinar(cuadros, mov, radio)
            cadena = elegir_cadena(armar_tracklets(todos, cfg), cfg)
            pos, fuente = _rellenar_desde_cadena(cadena, n)
            log(f"  con movimiento: {(fuente > 0).sum()}/{n}")
        pos, fuente = rellenar_con_movimiento(pos, fuente, mov, cfg)
        log(f"  tras rellenar con movimiento: {(fuente > 0).sum()}/{n}")
    if detector is not None:
        pos, fuente = refinar_huecos(pos, fuente, detector, cfg)
        log(f"  tras refinar huecos: {(fuente > 0).sum()}/{n}")
    pos, fuente = interpolar(pos, fuente, cfg, fps)
    log(f"  tras interpolar: {(fuente > 0).sum()}/{n}")
    return pos, fuente
