import cv2
from ultralytics import YOLO
 
ruta_video = "videoplayback.mp4" 

# cv2.VideoCapture abre el archivo de video para empezar a leerlo
cap = cv2.VideoCapture(ruta_video)

while cap.isOpened():
    
    exito, cuadro = cap.read() # .read() obtiene el siguiente cuadro (frame) del video
    
    # Si 'exito' es falso, significa que el video terminó o hay un error
    if not exito:
        print("Fin del video o no se encontró el archivo.")
        break

    # Mostramos el cuadro actual en una ventana llamada "Analizador de Voley"
    cv2.imshow("Analizador de Voley", cuadro)

    # Esperamos 25 milisegundos. Si el usuario presiona la tecla 'q', salimos del bucle.
    if cv2.waitKey(25) & 0xFF == ord('q'):
        break

# Liberamos los recursos y cerramos las ventanas para no consumir memoria
cap.release()
cv2.destroyAllWindows()