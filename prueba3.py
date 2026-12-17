"""
En esta prueba, cambiamos de modelo de ia a uno medium, y cambiamos el video a utilzar
"""

import cv2
from ultralytics import YOLO

# 1. MEJORA: Cambiamos 'yolov8n.pt' por 'yolov8m.pt' para mayor precisión
modelo = YOLO('yolov8m.pt')

# Asegúrate de poner el nombre exacto de este nuevo video de prueba
ruta_video = "(238) Argentina vs. Brazil - Pool Play _ Boys' U17 World Championship - 2026 - YouTube y 8 páginas más - Personal_ Microsoft​ Edge 2026-08-27 17-20-08.mp4" 
cap = cv2.VideoCapture(ruta_video)

trayectoria = []
# Esta variable actuará como nuestro interruptor para el 2do toque
trackeando_armado = False 

while cap.isOpened():
    exito, cuadro = cap.read()
    if not exito:
        break

    # Bajamos la confianza a 0.15 porque la pelota se ve más pequeña
    resultados = modelo(cuadro, conf=0.15, verbose=False)

    mejor_pelota = None
    mayor_confianza = 0

    for resultado in resultados:
        for caja in resultado.boxes:
            clase_id = int(caja.cls[0])
            nombre_clase = modelo.names[clase_id]
            confianza = float(caja.conf[0])

            if nombre_clase == "sports ball" and confianza > mayor_confianza:
                mayor_confianza = confianza
                mejor_pelota = caja.xyxy[0].cpu().numpy()

    # 2. MEJORA: Lógica para aislar el armado
    tecla = cv2.waitKey(25) & 0xFF
    
    # Si presionamos la tecla 'a', cambiamos el estado del interruptor
    if tecla == ord('a'):
        trackeando_armado = not trackeando_armado
        # Si apagamos el rastreo, limpiamos la línea anterior para el siguiente armado
        if not trackeando_armado:
            trayectoria.clear() 

    # Solo guardamos los puntos si encontramos la pelota Y el interruptor está encendido
    if mejor_pelota is not None and trackeando_armado:
        x1, y1, x2, y2 = mejor_pelota
        centro_x = int((x1 + x2) / 2)
        centro_y = int((y1 + y2) / 2)
        trayectoria.append((centro_x, centro_y))

    # Dibujamos la trayectoria
    for i in range(1, len(trayectoria)):
        cv2.line(cuadro, trayectoria[i - 1], trayectoria[i], (0, 255, 0), 3)

    # 3. MEJORA: Texto en pantalla para saber qué está haciendo el código
    estado = "TRACKEANDO ARMADO (Presiona 'a' para detener)" if trackeando_armado else "ESPERANDO... (Presiona 'a' para iniciar)"
    color_texto = (0, 255, 0) if trackeando_armado else (0, 0, 255)
    cv2.putText(cuadro, estado, (30, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color_texto, 2)

    cv2.imshow("Analizador de Armados", cuadro)

    if tecla == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()