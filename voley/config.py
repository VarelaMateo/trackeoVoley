"""Parámetros ajustables del analizador de armados."""
from dataclasses import dataclass, field


@dataclass
class Config:
    # --- Detección (YOLO) ---
    modelo: str = "yolov8n.pt"          # modelo para la pasada completa (rápido)
    modelo_refino: str = "yolov8m.pt"   # modelo para buscar la pelota en recortes donde se perdió
    imgsz: int = 1280                   # resolución de inferencia (la pelota es chica: más = mejor)
    conf_min: float = 0.05              # confianza mínima para aceptar candidatos
    clase_pelota: int = 32              # "sports ball" en COCO
    lote: int = 8                       # cuadros por lote de inferencia

    # --- Detección por movimiento (complementa a YOLO) ---
    usar_movimiento: bool = True
    mov_umbral: int = 18                # diferencia de gris mínima
    mov_conf: float = 0.12              # "confianza" asignada a estos candidatos
    mov_max_por_cuadro: int = 12
    cobertura_min_yolo: float = 0.35    # si YOLO sigue menos que esto, se usa movimiento completo
    mov_min_largo: int = 5             # tracklets solo de movimiento más cortos se ignoran

    # --- Seguimiento ---
    hueco_max_tracklet: int = 6         # cuadros sin detección que tolera un tracklet
    gate_radios: float = 6.0            # distancia máx (en radios de pelota) a la predicción
    vel_max_radios_por_cuadro: float = 7.0  # velocidad máx plausible para unir tracklets
    hueco_max_union: int = 20           # cuadros máx entre tracklets unidos
    solape_max: int = 12                # cuadros que se pueden recortar al unir tracklets solapados
    penal_hueco: float = 0.03          # castigo por cada cuadro de hueco al unir tracklets
    hueco_max_refino: int = 30          # huecos más largos no se buscan en recortes
    gate_refino_radios: float = 5.0     # distancia máx a la predicción al refinar
    estatico_px: float = 2.0            # desplazamiento medio (en radios) bajo el cual es pelota quieta
    hueco_max_interp: int = 12          # huecos más largos no se interpolan

    # --- Segmentación en vuelos ---
    tol_parabola_radios: float = 0.9    # error máx del ajuste parabólico (en radios)
    min_cuadros_vuelo: int = 5
    tol_fusion_radios: float = 1.5      # error máx para fusionar dos vuelos contiguos
    golpe_radios: float = 1.2           # aceleración (px/cuadro^2, en radios) que indica un toque
    toque_salto_vel: float = 0.3        # cambio relativo de velocidad que cuenta como toque
    toque_angulo: float = 25.0          # cambio de dirección (grados) que cuenta como toque

    # --- Red y medidas ---
    altura_red_m: float = 2.43          # 2.43 masculino / 2.24 femenino
    g: float = 9.81

    # --- Clasificación del armado ---
    # Rojo = rápido / bajo ; Verde = alto ; Amarillo = intermedio
    altura_rapida_m: float = 0.8        # por debajo de esto sobre la red => rápido
    altura_alta_m: float = 2.0          # por encima => alto
    tiempo_rapido_s: float = 0.6        # tiempo de armado menor => rápido
    tiempo_alto_s: float = 1.2          # tiempo de armado mayor => alto

    colores: dict = field(default_factory=lambda: {
        "rapido": (0, 0, 255),      # BGR rojo
        "medio": (0, 220, 255),     # amarillo
        "alto": (0, 200, 0),        # verde
    })
