import cv2
import numpy as np
from ultralytics import YOLO

modelo = YOLO('yolov8m.pt')
# Recuerda poner el nombre de tu archivo de video aquí
ruta_video = "IMG_5976.MOV" 
cap = cv2.VideoCapture(ruta_video)

trayectoria = []
trackeando_armado = False
rastreador = None 
altura_red_y = 380

while cap.isOpened():
    exito, cuadro = cap.read()
    if not exito:
        break

    # Aumentamos los milisegundos a 25 para asegurar que lea la tecla 'a'
    tecla = cv2.waitKey(25) & 0xFF
    
    if tecla == ord('a'):
        trackeando_armado = not trackeando_armado
        if not trackeando_armado:
            trayectoria.clear() 
            rastreador = None 

    # NUEVA LÓGICA: Si estamos en modo armado pero no tenemos rastreador, YOLO busca sin parar
    if trackeando_armado and rastreador is None:
        resultados = modelo(cuadro, conf=0.10, verbose=False) 
        mayor_confianza = 0
        mejor_caja = None
        
        for resultado in resultados:
            for caja in resultado.boxes:
                if modelo.names[int(caja.cls[0])] == "sports ball" and caja.conf[0] > mayor_confianza:
                    mayor_confianza = float(caja.conf[0])
                    mejor_caja = caja.xyxy[0].cpu().numpy()
        
        # En cuanto YOLO la encuentra, activamos el rastreador
        if mejor_caja is not None:
            x1, y1, x2, y2 = map(int, mejor_caja)
            rastreador = cv2.TrackerCSRT_create()
            caja_inicial = (x1, y1, x2 - x1, y2 - y1) 
            rastreador.init(cuadro, caja_inicial)

    # Si ya tenemos el rastreador funcionando, lo actualizamos cuadro a cuadro
    if trackeando_armado and rastreador is not None:
        exito_rastreo, caja_rastreo = rastreador.update(cuadro)
        if exito_rastreo:
            x, y, ancho, alto = map(int, caja_rastreo)
            centro_x = int(x + ancho / 2)
            centro_y = int(y + alto / 2)
            trayectoria.append((centro_x, centro_y))
        else:
            # Si se pierde la pelota, apagamos el rastreador para que YOLO la busque de nuevo
            rastreador = None

    # Lógica de dibujo matemático y colores
    if len(trayectoria) >= 3:
        x_vals = [p[0] for p in trayectoria]
        y_vals = [p[1] for p in trayectoria]
        
        coeficientes = np.polyfit(x_vals, y_vals, 2)
        polinomio = np.poly1d(coeficientes)
        
        x_nuevos = np.linspace(min(x_vals), max(x_vals), 100)
        y_nuevos = polinomio(x_nuevos)
        
        puntos_curva = np.array([x_nuevos, y_nuevos]).T.reshape(-1, 1, 2).astype(np.int32)
        
        for j in range(1, len(puntos_curva)):
            pto_anterior = tuple(puntos_curva[j - 1][0])
            pto_actual = tuple(puntos_curva[j][0])
            
            altura_y_pelota = pto_actual[1]
            distancia_a_red = altura_red_y - altura_y_pelota 
            
            if distancia_a_red > 150: 
                color = (0, 255, 0)
            elif distancia_a_red > 50: 
                color = (0, 255, 255)
            else: 
                color = (0, 0, 255)
                
            cv2.line(cuadro, pto_anterior, pto_actual, color, 3)

    # Dibujamos la línea de la red
    cv2.line(cuadro, (0, altura_red_y), (cuadro.shape[1], altura_red_y), (255, 255, 255), 1)
    cv2.putText(cuadro, "LINEA DE RED (Ajustar en codigo)", (10, altura_red_y - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)

    # Textos de estado
    if trackeando_armado:
        if rastreador is not None:
            estado = "TRACKEANDO ARMADO"
            color_texto = (0, 255, 0)
        else:
            estado = "BUSCANDO PELOTA..."
            color_texto = (0, 255, 255)
    else:
        estado = "ESPERANDO..."
        color_texto = (0, 0, 255)
        
    cv2.putText(cuadro, estado, (30, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color_texto, 2)

    cv2.imshow("Analizador de Armados", cuadro)

    if tecla == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()