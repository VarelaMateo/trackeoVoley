"""Servidor web del analizador de armados (Paso 2 de PLAN.md).

Levantarlo desde la raíz del repo:
    .venv-1\\Scripts\\python.exe -m uvicorn servidor.app:app

- `/api/...`: la API del contrato de PLAN.md.
- `/`: la página de `web/` como archivos estáticos.

El servidor no guarda videos: cada uno vive en `servidor/tmp/{id}/` solo mientras se
analiza, y se borra apenas termina (bien o con error). Un hilo de limpieza borra cada
minuto todo lo que tenga más de 30 min. La única excepción es cuando el usuario marca
"guardar_video_para_mejorar": ahí el video se mueve a `datos_mejora/{id}/`.
"""
import json
import logging
import queue
import shutil
import threading
import time
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import cv2
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from voley.analisis import Red

try:
    from voley.pipeline import analizar_video
except ImportError:  # el Paso 1 todavía no está: usamos el stub
    from servidor.pipeline_stub import analizar_video

log = logging.getLogger("servidor")

# --- Rutas y límites -------------------------------------------------------
SERVIDOR = Path(__file__).resolve().parent
RAIZ = SERVIDOR.parent
DIR_TMP = SERVIDOR / "tmp"
DIR_DATOS = SERVIDOR / "datos"
ARCHIVO_VOTOS = DIR_DATOS / "votos.jsonl"
DIR_MEJORA = RAIZ / "datos_mejora"
DIR_WEB = RAIZ / "web"

MAX_BYTES = 200 * 1024 * 1024       # 200 MB por video
MAX_DURACION_S = 3 * 60             # 3 minutos
VIDA_MAX_S = 30 * 60                # nada dura más de 30 min
INTERVALO_LIMPIEZA_S = 60
TROZO = 1024 * 1024
EXTENSIONES = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm"}


# --- Trabajos --------------------------------------------------------------
@dataclass
class Trabajo:
    id: str
    carpeta: Path
    video: Path
    red: Red
    opciones: dict
    creado: float = field(default_factory=time.time)
    estado: str = "en_cola"          # en_cola | procesando | listo | error
    etapa: Optional[str] = None
    progreso: float = 0.0
    resultado: Optional[dict] = None
    error: Optional[str] = None
    votado: bool = False


trabajos: dict[str, Trabajo] = {}
cola_ids: list[str] = []             # ids en cola, en orden (para posicion_en_cola)
cola: "queue.Queue[str]" = queue.Queue()
candado = threading.Lock()
candado_votos = threading.Lock()


def _borrar_carpeta(carpeta: Path):
    shutil.rmtree(carpeta, ignore_errors=True)


def _guardar_para_mejorar(t: Trabajo):
    destino = DIR_MEJORA / t.id
    destino.mkdir(parents=True, exist_ok=True)
    shutil.move(str(t.video), destino / t.video.name)
    with open(destino / "red.json", "w", encoding="utf-8") as f:
        json.dump(t.red.__dict__, f, ensure_ascii=False, indent=1)
    with open(destino / "opciones.json", "w", encoding="utf-8") as f:
        json.dump(t.opciones, f, ensure_ascii=False, indent=1)
    if t.resultado is not None:
        with open(destino / "resultado.json", "w", encoding="utf-8") as f:
            json.dump(t.resultado, f, ensure_ascii=False)


def _procesar(t: Trabajo):
    def progreso(etapa: str, fraccion: float):
        t.etapa = etapa
        t.progreso = max(0.0, min(1.0, float(fraccion)))

    opciones = {"femenino": t.opciones["femenino"], "modo": t.opciones["modo"]}
    try:
        t.resultado = analizar_video(str(t.video), t.red, opciones, progreso)
        t.estado = "listo"
        t.progreso = 1.0
    except Exception:
        log.exception("Falló el análisis %s", t.id)
        t.error = "No pudimos analizar el video. Probá con otro o marcá la red de nuevo."
        t.estado = "error"
    finally:
        try:
            if t.opciones.get("guardar_video_para_mejorar"):
                _guardar_para_mejorar(t)
        except Exception:
            log.exception("No se pudo guardar el video %s para mejorar", t.id)
        _borrar_carpeta(t.carpeta)


def _trabajador():
    while True:
        id_ = cola.get()
        with candado:
            t = trabajos.get(id_)
            if id_ in cola_ids:
                cola_ids.remove(id_)
            if t is None:            # lo borró la limpieza mientras esperaba
                continue
            t.estado = "procesando"
        _procesar(t)


def _limpiar():
    """Borra trabajos y carpetas de más de 30 min (menos el que se está procesando)."""
    ahora = time.time()
    with candado:
        en_curso = {i for i, t in trabajos.items() if t.estado == "procesando"}
        for id_, t in list(trabajos.items()):
            if ahora - t.creado > VIDA_MAX_S and id_ not in en_curso:
                del trabajos[id_]
                if id_ in cola_ids:
                    cola_ids.remove(id_)
                _borrar_carpeta(t.carpeta)
    # Carpetas huérfanas (por ejemplo, de antes de reiniciar el servidor)
    if DIR_TMP.exists():
        for carpeta in DIR_TMP.iterdir():
            if carpeta.name in en_curso:
                continue
            try:
                viejo = ahora - carpeta.stat().st_mtime > VIDA_MAX_S
            except OSError:
                continue
            if viejo:
                _borrar_carpeta(carpeta) if carpeta.is_dir() else carpeta.unlink(missing_ok=True)


def _limpiador():
    while True:
        try:
            _limpiar()
        except Exception:
            log.exception("Falló la limpieza")
        time.sleep(INTERVALO_LIMPIEZA_S)


@asynccontextmanager
async def ciclo_de_vida(_app):
    DIR_TMP.mkdir(parents=True, exist_ok=True)
    threading.Thread(target=_trabajador, name="trabajador", daemon=True).start()
    threading.Thread(target=_limpiador, name="limpiador", daemon=True).start()
    yield


app = FastAPI(title="Analizador de armados", lifespan=ciclo_de_vida)


# --- Validaciones ----------------------------------------------------------
def _leer_red(texto: str) -> Red:
    try:
        d = json.loads(texto)
        coords = [float(d[k]) for k in ("x1", "y1", "x2", "y2")]
        y_piso = d.get("y_piso")
        y_piso = None if y_piso is None else float(y_piso)
    except (ValueError, TypeError, KeyError, AttributeError):
        raise HTTPException(422, 'La red tiene que ser {"x1","y1","x2","y2","y_piso"} en píxeles del video.')
    if coords[0] == coords[2]:
        raise HTTPException(422, "Los dos extremos de la red no pueden estar en la misma x.")
    return Red(*coords, y_piso)


def _leer_opciones(texto: str) -> dict:
    try:
        d = json.loads(texto) if texto else {}
        if not isinstance(d, dict):
            raise ValueError
    except ValueError:
        raise HTTPException(422, "Las opciones no son un JSON válido.")
    modo = d.get("modo", "preciso")
    if modo not in ("rapido", "preciso"):
        raise HTTPException(422, 'El modo tiene que ser "rapido" o "preciso".')
    return {
        "femenino": bool(d.get("femenino", False)),
        "modo": modo,
        "guardar_video_para_mejorar": bool(d.get("guardar_video_para_mejorar", False)),
    }


def _duracion_s(video: Path) -> Optional[float]:
    cap = cv2.VideoCapture(str(video))
    try:
        if not cap.isOpened():
            return None
        fps = cap.get(cv2.CAP_PROP_FPS)
        cuadros = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        if not fps or fps <= 0 or cuadros <= 0:
            return None
        return cuadros / fps
    finally:
        cap.release()


async def _guardar_subida(video: UploadFile, destino: Path):
    total = 0
    with open(destino, "wb") as f:
        while trozo := await video.read(TROZO):
            total += len(trozo)
            if total > MAX_BYTES:
                raise HTTPException(413, f"El video pesa más de {MAX_BYTES // (1024 * 1024)} MB.")
            f.write(trozo)
    if total == 0:
        raise HTTPException(422, "El video está vacío.")


# --- API -------------------------------------------------------------------
class Voto(BaseModel):
    bien: bool
    comentario: Optional[str] = None


@app.post("/api/analisis", status_code=202)
async def crear_analisis(video: UploadFile = File(...), red: str = Form(...),
                         opciones: str = Form("{}")):
    red_ = _leer_red(red)
    opciones_ = _leer_opciones(opciones)
    extension = Path(video.filename or "").suffix.lower()
    if extension not in EXTENSIONES:
        extension = ".mp4"

    id_ = uuid.uuid4().hex[:12]
    carpeta = DIR_TMP / id_
    carpeta.mkdir(parents=True)
    ruta = carpeta / f"video{extension}"
    try:
        await _guardar_subida(video, ruta)
        duracion = _duracion_s(ruta)
        if duracion is None:
            raise HTTPException(422, "No pudimos leer el video. Probá con un .mp4 o .mov.")
        if duracion > MAX_DURACION_S:
            raise HTTPException(
                422, f"El video dura {duracion / 60:.1f} min; el máximo es {MAX_DURACION_S // 60} min. Recortalo y probá de nuevo.")
    except BaseException:
        await video.close()
        _borrar_carpeta(carpeta)
        raise
    await video.close()

    t = Trabajo(id=id_, carpeta=carpeta, video=ruta, red=red_, opciones=opciones_)
    with candado:
        trabajos[id_] = t
        cola_ids.append(id_)
    cola.put(id_)
    return {"id": id_}


def _buscar(id_: str) -> Trabajo:
    t = trabajos.get(id_)
    if t is None or time.time() - t.creado > VIDA_MAX_S:
        raise HTTPException(404, "No existe ese análisis o ya pasaron 30 minutos.")
    return t


@app.get("/api/analisis/{id_}")
def ver_analisis(id_: str):
    t = _buscar(id_)
    # posicion_en_cola = cuántos análisis hay antes que este (incluido el que corre ahora)
    with candado:
        posicion = 0
        if id_ in cola_ids:
            alguno_corriendo = any(x.estado == "procesando" for x in trabajos.values())
            posicion = cola_ids.index(id_) + int(alguno_corriendo)
    return {
        "estado": t.estado,
        "posicion_en_cola": posicion,
        "etapa": t.etapa,
        "progreso": round(t.progreso, 3),
        "resultado": t.resultado if t.estado == "listo" else None,
        "error": t.error,
    }


def _resumen(resultado: Optional[dict]) -> Optional[dict]:
    if not resultado:
        return None
    vuelos = resultado.get("vuelos", [])
    armados = resultado.get("armados", [])
    return {
        "n_vuelos": len(vuelos),
        "armados": armados,
        "vuelos_armados": [
            {k: vuelos[i].get(k) for k in ("tiempo_s", "sobre_red_m", "clase", "inicio_sobre_red_m")}
            for i in armados if 0 <= i < len(vuelos)
        ],
    }


@app.post("/api/analisis/{id_}/voto", status_code=204)
def votar(id_: str, voto: Voto):
    t = _buscar(id_)
    linea = {
        "id": id_,
        "fecha": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "bien": voto.bien,
        "comentario": (voto.comentario or "").strip()[:2000] or None,
        "opciones": t.opciones,
        "estado": t.estado,
        "resumen": _resumen(t.resultado),
    }
    DIR_DATOS.mkdir(parents=True, exist_ok=True)
    with candado_votos, open(ARCHIVO_VOTOS, "a", encoding="utf-8") as f:
        f.write(json.dumps(linea, ensure_ascii=False) + "\n")
    t.votado = True
    return Response(status_code=204)


@app.exception_handler(HTTPException)
async def error_http(_request, exc: HTTPException):
    return JSONResponse({"error": exc.detail}, status_code=exc.status_code)


# --- Página ----------------------------------------------------------------
# La carpeta web/ la arma el Paso 3; hasta que exista, "/" muestra un aviso.
if DIR_WEB.is_dir():
    app.mount("/", StaticFiles(directory=DIR_WEB, html=True), name="web")
else:
    @app.get("/")
    def sin_pagina():
        return JSONResponse({"error": "Todavía no está la carpeta web/. La API anda en /api."}, status_code=404)
