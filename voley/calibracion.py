"""Marcar la red con el mouse (se guarda junto al video para no repetirlo)."""
import json
import os

import cv2

from .analisis import Red

AYUDA = [
    "1) Click en el extremo IZQUIERDO de la faja superior de la red",
    "2) Click en el extremo DERECHO de la faja superior de la red",
    "3) (Opcional) Click en el PISO justo debajo del punto 1 -> da la escala en metros",
    "ENTER confirmar | R reiniciar | N/P avanzar/retroceder cuadros | ESC cancelar",
]


def ruta_calibracion(video):
    return os.path.splitext(video)[0] + ".red.json"


def cargar(video):
    ruta = ruta_calibracion(video)
    if os.path.exists(ruta):
        with open(ruta) as f:
            return Red(**json.load(f))
    return None


def guardar(video, red: Red):
    with open(ruta_calibracion(video), "w") as f:
        json.dump(red.__dict__, f, indent=2)


def desde_texto(txt):
    v = [float(s) for s in txt.split(",")]
    return Red(v[0], v[1], v[2], v[3], v[4] if len(v) > 4 else None)


def calibrar_interactivo(video, max_ancho=1400):
    cap = cv2.VideoCapture(video)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    idx, puntos = 0, []

    def leer(i):
        cap.set(cv2.CAP_PROP_POS_FRAMES, i)
        return cap.read()[1]

    cuadro = leer(idx)
    esc = min(1.0, max_ancho / cuadro.shape[1])

    def click(ev, x, y, *_):
        if ev == cv2.EVENT_LBUTTONDOWN and len(puntos) < 3:
            puntos.append((x / esc, y / esc))

    win = "Calibrar red"
    cv2.namedWindow(win)
    cv2.setMouseCallback(win, click)
    red = None
    while True:
        vis = cv2.resize(cuadro, None, fx=esc, fy=esc)
        for i, l in enumerate(AYUDA):
            cv2.putText(vis, l, (10, 25 + 22 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 4)
            cv2.putText(vis, l, (10, 25 + 22 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1)
        p = [(int(x * esc), int(y * esc)) for x, y in puntos]
        for q in p:
            cv2.circle(vis, q, 5, (0, 255, 255), -1)
        if len(p) >= 2:
            cv2.line(vis, p[0], p[1], (255, 255, 255), 2)
        if len(p) == 3:
            cv2.line(vis, p[0], p[2], (0, 255, 255), 1)
        cv2.imshow(win, vis)
        k = cv2.waitKey(30) & 0xFF
        if k in (13, 10) and len(puntos) >= 2:
            (x1, y1), (x2, y2) = puntos[:2]
            red = Red(x1, y1, x2, y2, puntos[2][1] if len(puntos) == 3 else None)
            break
        if k == 27:
            break
        if k in (ord("r"), ord("R")):
            puntos.clear()
        if k in (ord("n"), ord("N")):
            idx = min(n - 1, idx + 15)
            cuadro = leer(idx)
        if k in (ord("p"), ord("P")):
            idx = max(0, idx - 15)
            cuadro = leer(idx)
    cap.release()
    cv2.destroyWindow(win)
    return red
