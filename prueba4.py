"""
En esta prueba se agrea numpy para suavizar la linea de la pelota
"""

import cv2
import numpy as np # NUEVA HERRAMIENTA: Para la matemática de la curva
from ultralytics import YOLO

modelo = YOLO('yolov8m.pt')
ruta_video = "Video Project 14.mp4" 
cap = cv2.VideoCapture(ruta_video)

trayectoria = []
trackeando_armado = False 

while cap.isOpened():
    exito, cuadro = cap.read()
    if not exito:
        break

    resultados = modelo(cuadro, conf=0.15, verbose=False)
    mejor_pelota = None
    mayor_confianza = 0

    for resultado in resultados:
        for caja in resultado.boxes:
            if modelo.names[int(caja.cls[0])] == "sports ball" and caja.conf[0] > mayor_confianza:
                mayor_confianza = float(caja.conf[0])
                mejor_pelota = caja.xyxy[0].cpu().numpy()

    tecla = cv2.waitKey(25) & 0xFF
    if tecla == ord('a'):
        trackeando_armado = not trackeando_armado
        if not trackeando_armado:
            trayectoria.clear() 

    if mejor_pelota is not None and trackeando_armado:
        x1, y1, x2, y2 = mejor_pelota
        centro_x = int((x1 + x2) / 2)
        centro_y = int((y1 + y2) / 2)
        trayectoria.append((centro_x, centro_y))

    # NUEVA LÓGICA: Suavizado de la trayectoria
    if len(trayectoria) >= 3:
        # Separamos las coordenadas X e Y
        x_vals = [p[0] for p in trayectoria]
        y_vals = [p[1] for p in trayectoria]
        
        # Calculamos la ecuación matemática de la parábola
        coeficientes = np.polyfit(x_vals, y_vals, 2)
        polinomio = np.poly1d(coeficientes)
        
        # Generamos 100 puntos nuevos a lo largo de esa parábola
        x_nuevos = np.linspace(min(x_vals), max(x_vals), 100)
        y_nuevos = polinomio(x_nuevos)
        
        # Preparamos los puntos y dibujamos la curva fluida de un solo trazo
        puntos_curva = np.array([x_nuevos, y_nuevos]).T.reshape(-1, 1, 2).astype(np.int32)
        cv2.polylines(cuadro, [puntos_curva], isClosed=False, color=(0, 255, 0), thickness=3)

    elif len(trayectoria) > 0:
        # Si recién empezamos (1 o 2 puntos), dibujamos líneas simples
        for i in range(1, len(trayectoria)):
            cv2.line(cuadro, trayectoria[i - 1], trayectoria[i], (0, 255, 0), 3)

    # Textos informativos
    estado = "TRACKEANDO ARMADO" if trackeando_armado else "ESPERANDO..."
    color_texto = (0, 255, 0) if trackeando_armado else (0, 0, 255)
    cv2.putText(cuadro, estado, (30, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color_texto, 2)

    cv2.imshow("Analizador de Armados", cuadro)

    if tecla == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()