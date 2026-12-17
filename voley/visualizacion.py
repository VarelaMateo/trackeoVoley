"""Dibujo del análisis sobre el video, exportación y reproductor interactivo."""
import cv2
import numpy as np

from .analisis import Red
from .config import Config
from .seguimiento import DETECTADA, INTERPOLADA, REFINADA, SIN_DATO

NOMBRE_CLASE = {"rapido": "RAPIDO", "medio": "MEDIO", "alto": "ALTO"}
COLOR_FUENTE = {DETECTADA: (0, 255, 0), REFINADA: (255, 200, 0), INTERPOLADA: (0, 165, 255)}


def _texto(img, txt, org, escala=0.7, color=(255, 255, 255), grosor=2):
    cv2.putText(img, txt, org, cv2.FONT_HERSHEY_SIMPLEX, escala, (0, 0, 0), grosor + 3, cv2.LINE_AA)
    cv2.putText(img, txt, org, cv2.FONT_HERSHEY_SIMPLEX, escala, color, grosor, cv2.LINE_AA)


def _curva(v, fps, hasta=None):
    fin = v.fin if hasta is None else min(v.fin, hasta)
    fs = np.linspace(v.ini, fin, max(2, int((fin - v.ini) * 4)))
    return np.array([v.xy(f, fps) for f in fs], np.int32).reshape(-1, 1, 2)


class Dibujante:
    def __init__(self, pos, fuente, vuelos, armados, red: Red, fps, cfg: Config,
                 mostrar_vuelos=True):
        self.pos, self.fuente, self.vuelos = pos, fuente, vuelos
        self.armados, self.red, self.fps, self.cfg = list(armados), red, fps, cfg
        self.mostrar_vuelos = mostrar_vuelos
        self.contactos = [v.ini for v in vuelos if v.contacto_ini]

    def vuelo_en(self, f):
        for k, v in enumerate(self.vuelos):
            if v.ini <= f <= v.fin:
                return k
        return None

    def dibujar(self, img, f, pausado=False):
        h, w = img.shape[:2]
        esc = max(1.0, w / 1280)
        g = lambda x: max(1, int(round(x * esc)))
        red = self.red

        # red
        cv2.line(img, (int(red.x1), int(red.y1)), (int(red.x2), int(red.y2)), (255, 255, 255), g(2))
        _texto(img, "RED", (int(red.x1), int(red.y1) - g(8)), 0.5 * esc, grosor=g(1))

        # vuelos ya ocurridos (gris tenue) para ver los toques
        if self.mostrar_vuelos:
            for k, v in enumerate(self.vuelos):
                if k not in self.armados and v.ini <= f <= v.fin + self.fps * 0.5:
                    cv2.polylines(img, [_curva(v, self.fps, f)], False, (180, 180, 180), g(1), cv2.LINE_AA)
            for c in self.contactos:
                if c <= f <= c + self.fps * 0.4 and self.fuente[c] != SIN_DATO:
                    x, y = self.pos[c, :2].astype(int)
                    cv2.drawMarker(img, (int(x), int(y)), (255, 0, 255), cv2.MARKER_TILTED_CROSS, g(18), g(2))

        # estela de la pelota
        ini = max(0, f - 10)
        pts = [(int(self.pos[i, 0]), int(self.pos[i, 1])) for i in range(ini, f + 1)
               if self.fuente[i] != SIN_DATO]
        for a, b in zip(pts[:-1], pts[1:]):
            cv2.line(img, a, b, (0, 255, 255), g(2), cv2.LINE_AA)
        if f < len(self.fuente) and self.fuente[f] != SIN_DATO:
            x, y, r = self.pos[f]
            cv2.circle(img, (int(x), int(y)), int(max(r, 4) * 1.4), COLOR_FUENTE[self.fuente[f]], g(2), cv2.LINE_AA)

        # los armados
        activo = None
        for n_arm, k in enumerate(sorted(self.armados), 1):
            v = self.vuelos[k]
            m = v.metricas
            col = self.cfg.colores[m["clase"]]
            if v.ini <= f <= v.fin + self.fps * 2.0:
                activo = (n_arm, v)
                cv2.polylines(img, [_curva(v, self.fps, f)], False, col, g(4), cv2.LINE_AA)
                if f >= m["apice_frame"]:
                    xa, ya = map(int, m["apice_xy"])
                    yr = int(red.y_en(xa))
                    cv2.line(img, (xa, ya), (xa, yr), col, g(1), cv2.LINE_AA)
                    cv2.circle(img, (xa, ya), g(6), col, -1)
                    if m["sobre_red_m"] is not None:
                        _texto(img, f"{m['sobre_red_m']:+.2f} m", (xa + g(10), (ya + yr) // 2), 0.7 * esc, col, g(2))
        if activo:
            self._panel(img, *activo, esc, g)
        self._lista(img, f, esc, g)

        if pausado:
            _texto(img, "PAUSA", (w - g(120), g(35)), 0.8 * esc)
        _texto(img, f"cuadro {f}  t={f / self.fps:.2f}s", (g(15), h - g(15)), 0.5 * esc, grosor=g(1))
        return img

    def _lista(self, img, f, esc, g):
        """Resumen de los armados ya ocurridos (abajo a la derecha)."""
        hechos = [self.vuelos[k] for k in sorted(self.armados) if self.vuelos[k].ini <= f]
        w = img.shape[1]
        for i, v in enumerate(hechos[-5:]):
            m = v.metricas
            h = "?" if m["sobre_red_m"] is None else f"{m['sobre_red_m']:+.2f}m"
            _texto(img, f"{v.ini / self.fps:5.1f}s  {NOMBRE_CLASE[m['clase']]:<6} {h}  {m['tiempo_s']:.2f}s",
                   (w - g(330), g(30) + g(24) * i), 0.55 * esc, self.cfg.colores[m["clase"]], g(1))

    def _panel(self, img, n_arm, v, esc, g):
        m = v.metricas
        col = self.cfg.colores[m["clase"]]
        estado = f"ARMADO #{n_arm}"
        h_txt = "?" if m["sobre_red_m"] is None else f"{m['sobre_red_m']:+.2f} m sobre la red"
        lineas = [
            (f"{estado}: {NOMBRE_CLASE[m['clase']]}", col, 1.0),
            (f"Altura: {h_txt}", (255, 255, 255), 0.7),
            (f"Tiempo: {m['tiempo_s']:.2f} s ({m['tiempo_fuente']})", (255, 255, 255), 0.7),
        ]
        x0, y0 = g(15), g(40)
        ov = img.copy()
        cv2.rectangle(ov, (x0 - g(8), y0 - g(32)), (x0 + g(470), y0 + g(70)), (0, 0, 0), -1)
        cv2.addWeighted(ov, 0.5, img, 0.5, 0, img)
        cv2.rectangle(img, (x0 - g(8), y0 - g(32)), (x0 - g(2), y0 + g(70)), col, -1)
        for i, (t, c, s) in enumerate(lineas):
            _texto(img, t, (x0 + g(6), y0 + g(30) * i), s * esc, c, g(2))


def exportar(video, salida, dib: Dibujante, progreso=None):
    cap = cv2.VideoCapture(video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    out = None
    f = 0
    while True:
        ok, img = cap.read()
        if not ok:
            break
        if out is None:
            h, w = img.shape[:2]
            out = cv2.VideoWriter(salida, cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
        out.write(dib.dibujar(img, f))
        f += 1
        if progreso and f % 30 == 0:
            progreso(f, n)
    cap.release()
    if out:
        out.release()


AYUDA = "ESPACIO pausa | A/D cuadro -/+ | W/S vuelo -/+ | M marcar/desmarcar armado | +/- velocidad | R reiniciar | Q salir"


def reproducir(video, dib: Dibujante, al_marcar=None, max_ancho=1400):
    """Reproductor. Devuelve la lista de vuelos marcados como armado."""
    cap = cv2.VideoCapture(video)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    frames = []  # cache en memoria (videos cortos) para poder ir atrás rápido
    while True:
        ok, img = cap.read()
        if not ok:
            break
        esc = min(1.0, max_ancho / img.shape[1])
        frames.append(img)
    cap.release()
    n = len(frames)
    f, pausado, retardo = 0, False, int(1000 / dib.fps)
    win = "Analizador de armados"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(win, int(frames[0].shape[1] * esc), int(frames[0].shape[0] * esc))
    print("\n" + AYUDA)
    while True:
        img = dib.dibujar(frames[f].copy(), f, pausado)
        _texto(img, AYUDA, (10, img.shape[0] - int(40 * max(1, img.shape[1] / 1280))),
               0.45 * max(1, img.shape[1] / 1280), grosor=1)
        cv2.imshow(win, img)
        k = cv2.waitKey(0 if pausado else retardo) & 0xFF
        if k in (ord("q"), 27) or cv2.getWindowProperty(win, cv2.WND_PROP_VISIBLE) < 1:
            break
        elif k == ord(" "):
            pausado = not pausado
        elif k == ord("a"):
            pausado, f = True, max(0, f - 1)
            continue
        elif k == ord("d"):
            pausado, f = True, min(n - 1, f + 1)
            continue
        elif k in (ord("w"), ord("s")):
            starts = [v.ini for v in dib.vuelos]
            if starts:
                if k == ord("s"):
                    nxt = [s for s in starts if s > f]
                    f = nxt[0] if nxt else f
                else:
                    prv = [s for s in starts if s < f]
                    f = prv[-1] if prv else 0
                pausado = True
            continue
        elif k == ord("m"):
            kv = dib.vuelo_en(f)
            if kv is not None:
                if kv in dib.armados:
                    dib.armados.remove(kv)
                else:
                    dib.armados.append(kv)
                if al_marcar:
                    al_marcar(kv, kv in dib.armados)
        elif k in (ord("+"), ord("=")):
            retardo = max(1, retardo // 2)
        elif k == ord("-"):
            retardo = min(500, retardo * 2)
        elif k == ord("r"):
            f = 0
            continue
        if not pausado:
            f += 1
            if f >= n:
                f, pausado = n - 1, True
    cv2.destroyAllWindows()
    return sorted(dib.armados)
