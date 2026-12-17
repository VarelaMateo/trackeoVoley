"""Analizador de armados de vóley.

Uso:
    python analizar.py VIDEO [opciones]

Ejemplos:
    python analizar.py IMG2.mov                      # marca la red con el mouse la 1ra vez
    python analizar.py video4.mp4 --femenino
    python analizar.py video4.mp4 --red 120,300,1800,290 --sin-ventana

Genera:
    VIDEO_analizado.mp4   video con la pelota, la red y el armado coloreado
    VIDEO.resultado.json  datos de todos los vuelos y del armado
"""
import argparse
import json
import os
import sys

import numpy as np

from voley import calibracion
from voley.analisis import analizar, medir_vuelo
from voley.config import Config
from voley.deteccion import (DetectorRecorte, detectar_movimiento, detectar_video,
                             info_video, radio_tipico)
from voley.seguimiento import seguir_pelota
from voley.visualizacion import Dibujante, NOMBRE_CLASE, exportar, reproducir


def barra(hechos, total, seg=None):
    p = hechos / max(total, 1)
    extra = f"  {seg:5.0f}s  (~{seg / max(p, 1e-6) - seg:4.0f}s restantes)" if seg else ""
    sys.stdout.write(f"\r  [{'#' * int(30 * p):<30}] {hechos}/{total}{extra}")
    sys.stdout.flush()
    if hechos >= total:
        print()


def resumen_vuelo(k, v, fps, marca=""):
    m = v.metricas
    h = "   ?  " if m["sobre_red_m"] is None else f"{m['sobre_red_m']:+5.2f}m"
    toque = f"toque {v.toque}" if v.toque else "toque ?"
    return (f"  {marca}vuelo {k:2d}  t={v.ini / fps:5.2f}-{v.fin / fps:5.2f}s  {toque}  "
            f"{'sube ' if v.sube_al_inicio else 'baja '} altura/red {h}  "
            f"tiempo {m['tiempo_s']:.2f}s  -> {NOMBRE_CLASE[m['clase']]}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("--red", help="x1,y1,x2,y2[,y_piso] de la faja superior de la red (px del video)")
    ap.add_argument("--recalibrar", action="store_true", help="volver a marcar la red")
    ap.add_argument("--femenino", action="store_true", help="red de 2.24 m")
    ap.add_argument("--modelo", help="pesos YOLO para la pasada completa (def: yolov8n.pt)")
    ap.add_argument("--imgsz", type=int, help="resolución de inferencia (def: 1280)")
    ap.add_argument("--sin-refino", action="store_true", help="no buscar en recortes (más rápido)")
    ap.add_argument("--sin-movimiento", action="store_true", help="solo YOLO, sin candidatos por movimiento")
    ap.add_argument("--sin-ventana", action="store_true", help="no abrir el reproductor")
    ap.add_argument("--salida", help="ruta del video de salida")
    args = ap.parse_args()

    cfg = Config()
    if args.femenino:
        cfg.altura_red_m = 2.24
    if args.modelo:
        cfg.modelo = args.modelo
    if args.imgsz:
        cfg.imgsz = args.imgsz

    video = args.video
    info = info_video(video)
    fps = info["fps"]
    print(f"Video: {video}  {info['w']}x{info['h']}  {fps:.1f} fps  {info['n']} cuadros")

    # 1) Red
    if args.red:
        red = calibracion.desde_texto(args.red)
        calibracion.guardar(video, red)
    else:
        red = None if args.recalibrar else calibracion.cargar(video)
        if red is None:
            if args.sin_ventana:
                sys.exit("Falta la red: usá --red x1,y1,x2,y2 o corré sin --sin-ventana para marcarla.")
            print("Marcá la red en la ventana...")
            red = calibracion.calibrar_interactivo(video)
            if red is None:
                sys.exit("Calibración cancelada.")
            calibracion.guardar(video, red)
    print(f"Red: ({red.x1:.0f},{red.y1:.0f}) -> ({red.x2:.0f},{red.y2:.0f})"
          f"{'' if red.y_piso is None else f'  piso y={red.y_piso:.0f}'}")

    # 2) Detección
    print(f"Detectando pelota con {cfg.modelo} @ {cfg.imgsz}px (se guarda en caché)...")
    cuadros = detectar_video(video, cfg, progreso=barra)
    mov = None
    if cfg.usar_movimiento and not args.sin_movimiento:
        radio = radio_tipico(cuadros, info["w"])
        print(f"Buscando candidatos por movimiento (radio pelota ~{radio:.0f}px)...")
        mov = detectar_movimiento(video, radio, cfg, progreso=barra)

    # 3) Seguimiento
    print("Siguiendo la pelota...")
    detector = None if args.sin_refino else DetectorRecorte(video, cfg)
    pos, fuente = seguir_pelota(cuadros, cfg, fps, detector, mov)
    if detector:
        detector.cerrar()

    # 4) Análisis
    vuelos, armados = analizar(pos, fuente, red, fps, cfg)
    print(f"\nVuelos detectados: {len(vuelos)}   (-> = armado)")
    for k, v in enumerate(vuelos):
        print(resumen_vuelo(k, v, fps, "-> " if k in armados else "   "))
    if not armados:
        print("\nNo se identificó el armado automáticamente. En el reproductor: W/S para ir "
              "a cada vuelo y M para marcarlo.")

    base = os.path.splitext(video)[0]

    def guardar_json(ks):
        datos = {
            "video": video, "fps": fps, "red": red.__dict__, "armados": ks,
            "vuelos": [{
                "ini": v.ini, "fin": v.fin, "t_ini": v.ini / fps, "t_fin": v.fin / fps,
                "toque": v.toque, "es_armado": k in ks,
                **{c: (list(x) if isinstance(x, tuple) else x) for c, x in v.metricas.items()},
            } for k, v in enumerate(vuelos)],
            "trayectoria": [[None if np.isnan(p[0]) else round(float(p[0]), 1),
                             None if np.isnan(p[1]) else round(float(p[1]), 1), int(s)]
                            for p, s in zip(pos, fuente)],
        }
        with open(base + ".resultado.json", "w") as f:
            json.dump(datos, f, indent=1)

    guardar_json(armados)

    # 5) Video de salida
    dib = Dibujante(pos, fuente, vuelos, armados, red, fps, cfg)
    salida = args.salida or base + "_analizado.mp4"
    print(f"Exportando {salida}...")
    exportar(video, salida, dib, progreso=barra)
    print()

    # 6) Reproductor
    if not args.sin_ventana:
        def al_marcar(k, marcado):
            print(resumen_vuelo(k, vuelos[k], fps, "MARCADO    " if marcado else "DESMARCADO "))

        elegidos = reproducir(video, dib, al_marcar=al_marcar)
        if elegidos != sorted(armados):
            guardar_json(elegidos)
            print(f"Re-exportando con los armados elegidos {elegidos}...")
            exportar(video, salida, dib, progreso=barra)
    print("Listo.")


if __name__ == "__main__":
    main()
