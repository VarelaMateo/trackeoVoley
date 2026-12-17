import cv2
from ultralytics import YOLO

# Cargamos el modelo
modelo = YOLO('yolov8n.pt')

# Tu video
ruta_video = "videoplayback.mp4"
cap = cv2.VideoCapture(ruta_video)

trayectoria = []

while cap.isOpened():
    exito, cuadro = cap.read()
    if not exito:
        break

    # Obtenemos las dimensiones del video para saber dónde es "arriba" y "abajo"
    alto_pantalla, ancho_pantalla, _ = cuadro.shape

    # Subimos un poco la confianza mínima a 0.30 para evitar falsos positivos
    resultados = modelo(cuadro, conf=0.10, verbose=False)

    mejor_pelota = None
    mayor_confianza = 0

    for resultado in resultados:
        cajas = resultado.boxes
        for caja in cajas:
            clase_id = int(caja.cls[0])
            nombre_clase = modelo.names[clase_id]
            confianza = float(caja.conf[0])

            # MEJORA 1: Nos quedamos solo con la pelota que nos dé mayor seguridad
            if nombre_clase == "sports ball":
                if confianza > mayor_confianza:
                    mayor_confianza = confianza
                    mejor_pelota = caja.xyxy[0].cpu().numpy()

    # Si encontramos una pelota confiable en este cuadro...
    if mejor_pelota is not None:
        x1, y1, x2, y2 = mejor_pelota
        centro_x = int((x1 + x2) / 2)
        centro_y = int((y1 + y2) / 2)
        
        # MEJORA 2: Filtro de espacio aéreo
        # Calculamos dónde está el 70% de la pantalla hacia abajo. 
        # Solo guardamos puntos si la pelota está más arriba de ese límite.
        limite_inferior = alto_pantalla * 1
        
        if centro_y < limite_inferior:
            trayectoria.append((centro_x, centro_y))

    # Dibujamos la curva real uniendo los puntos en el aire
    for i in range(1, len(trayectoria)):
        # Esto conectará el punto anterior con el actual, dibujando la parábola
        cv2.line(cuadro, trayectoria[i - 1], trayectoria[i], (0, 255, 0), 3)

    cv2.imshow("Analizador de Armados", cuadro)

    if cv2.waitKey(25) & 0xFF == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()