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

from voley import calibracion
from voley.config import Config
from voley.deteccion import info_video
from voley.pipeline import procesar, resultado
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

    # 2-4) Detección, movimiento, seguimiento y análisis
    analisis = procesar(video, red, cfg, refinar=not args.sin_refino,
                        movimiento=not args.sin_movimiento, cache=True, barra=barra, log=print)
    vuelos, armados, pos, fuente = analisis.vuelos, analisis.armados, analisis.pos, analisis.fuente
    print(f"\nVuelos detectados: {len(vuelos)}   (-> = armado)")
    for k, v in enumerate(vuelos):
        print(resumen_vuelo(k, v, fps, "-> " if k in armados else "   "))
    if not armados:
        print("\nNo se identificó el armado automáticamente. En el reproductor: W/S para ir "
              "a cada vuelo y M para marcarlo.")

    base = os.path.splitext(video)[0]

    def guardar_json(ks):
        datos = resultado(analisis, ks)
        datos["video"] = video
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
