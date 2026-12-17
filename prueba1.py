import cv2
from ultralytics import YOLO

# 1. Cargamos el modelo de IA. La "n" es de "nano", ideal para que corra rápido
modelo = YOLO('yolov8n.pt')

# 2. Abrimos tu video
ruta_video = "videoplayback.mp4" 
cap = cv2.VideoCapture(ruta_video)

# Aquí guardaremos las posiciones (x, y) de la pelota a lo largo del tiempo
trayectoria = []

while cap.isOpened():
    exito, cuadro = cap.read()
    if not exito:
        break

    # la IA que analice el cuadro actual
    # conf=0.25 significa que solo queremos detecciones con al menos 25% de seguridad
    resultados = modelo(cuadro, conf=0.25, verbose=False)

    # 4. Revisamos lo que encontró la IA
    for resultado in resultados:
        cajas = resultado.boxes
        for caja in cajas:
            # Obtenemos la categoría del objeto detectado
            clase_id = int(caja.cls[0])
            nombre_clase = modelo.names[clase_id]

            # Si es una "sports ball" (pelota deportiva), guardamos su posición
            if nombre_clase == "sports ball":
                # Obtenemos las coordenadas del rectángulo que encierra la pelota
                x1, y1, x2, y2 = caja.xyxy[0].cpu().numpy()
                
                # Calculamos el centro de la pelota
                centro_x = int((x1 + x2) / 2)
                centro_y = int((y1 + y2) / 2)
                
                # Añadimos el punto a nuestra lista de trayectoria
                trayectoria.append((centro_x, centro_y))

    # 5. Dibujamos la trayectoria en el video
    # Recorremos nuestra lista de puntos y dibujamos una línea entre ellos
    for i in range(1, len(trayectoria)):
        # cv2.line dibuja una línea. El color es (Verde, Azul, Rojo) -> (0, 255, 0) es Verde puro
        cv2.line(cuadro, trayectoria[i - 1], trayectoria[i], (0, 255, 0), 3)

    # Mostramos el resultado
    cv2.imshow("Analizador de Armados", cuadro)

    # Presiona 'q' para salir
    if cv2.waitKey(25) & 0xFF == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()