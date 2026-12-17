"""
En esta prueba, vamos a poner lineas de varios colores, el video por ahora de la linea va bien, hay que hacer que el video vaya en x4

"""

import cv2
import numpy as np
from ultralytics import YOLO

modelo = YOLO('yolov8m.pt')
#ruta_video = "Video Project 12.mp4" 
#ruta_video = "video6.mp4" 
#ruta_video = "videoplayback2.mp4" 
ruta_video = "IMG5.mov"
cap = cv2.VideoCapture(ruta_video)

trayectoria = []
trackeando_armado = False 

while cap.isOpened():
    exito, cuadro = cap.read()
    if not exito:
        break

    alto_pantalla, ancho_pantalla, _ = cuadro.shape

    # OPTIMIZACIÓN: Reducimos el tamaño de la imagen solo para que la IA la lea más rápido
    # Esto mejorará la fluidez del video original
    cuadro_reducido = cv2.resize(cuadro, (640, 480))
    
    # La IA analiza la imagen pequeña
    resultados = modelo(cuadro_reducido, conf=0.05, verbose=False)
    mejor_pelota = None
    mayor_confianza = 0

    for resultado in resultados:
        for caja in resultado.boxes:
            if modelo.names[int(caja.cls[0])] == "sports ball" and caja.conf[0] > mayor_confianza:
                mayor_confianza = float(caja.conf[0])
                # Multiplicamos para adaptar las coordenadas de la imagen pequeña a la grande
                escala_x = ancho_pantalla / 640.0
                escala_y = alto_pantalla / 480.0
                x1, y1, x2, y2 = caja.xyxy[0].cpu().numpy()
                mejor_pelota = [x1 * escala_x, y1 * escala_y, x2 * escala_x, y2 * escala_y]

    tecla = cv2.waitKey(1) & 0xFF
    if tecla == ord('a'):
        trackeando_armado = not trackeando_armado
        if not trackeando_armado:
            trayectoria.clear() 

    if mejor_pelota is not None and trackeando_armado:
        x1, y1, x2, y2 = mejor_pelota
        centro_x = int((x1 + x2) / 2)
        centro_y = int((y1 + y2) / 2)
        trayectoria.append((centro_x, centro_y))

    if len(trayectoria) >= 3:
        x_vals = [p[0] for p in trayectoria]
        y_vals = [p[1] for p in trayectoria]
        
        coeficientes = np.polyfit(x_vals, y_vals, 2)
        polinomio = np.poly1d(coeficientes)
        
        x_nuevos = np.linspace(min(x_vals), max(x_vals), 100)
        y_nuevos = polinomio(x_nuevos)
        
        puntos_curva = np.array([x_nuevos, y_nuevos]).T.reshape(-1, 1, 2).astype(np.int32)
        
        # NUEVA LÓGICA: Dibujamos la curva segmento por segmento para cambiar el color
        for j in range(1, len(puntos_curva)):
            pto_anterior = tuple(puntos_curva[j - 1][0])
            pto_actual = tuple(puntos_curva[j][0])
            
            # Obtenemos la altura actual (Recuerda: Y=0 es la parte más alta de la pantalla)
            altura_y = pto_actual[1]
            
            # VARIABLES AJUSTABLES: Definimos las zonas (Rojo, Amarillo, Verde)
            # Verde: El tercio superior de la pantalla
            if altura_y < alto_pantalla * 0.33:
                color = (0, 255, 0) # Verde en formato BGR
            # Amarillo: El tercio medio de la pantalla
            elif altura_y < alto_pantalla * 0.66:
                color = (0, 255, 255) # Amarillo en formato BGR
            # Rojo: El tercio inferior de la pantalla
            else:
                color = (0, 0, 255) # Rojo en formato BGR
                
            cv2.line(cuadro, pto_anterior, pto_actual, color, 3)

    elif len(trayectoria) > 0:
        for i in range(1, len(trayectoria)):
            cv2.line(cuadro, trayectoria[i - 1], trayectoria[i], (0, 255, 0), 3)

    estado = "TRACKEANDO ARMADO" if trackeando_armado else "ESPERANDO..."
    color_texto = (0, 255, 0) if trackeando_armado else (0, 0, 255)
    cv2.putText(cuadro, estado, (30, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color_texto, 2)

    cv2.imshow("Analizador de Armados", cuadro)

    if tecla == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()