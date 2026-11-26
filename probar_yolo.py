import cv2
from ultralytics import YOLO


modelo = YOLO("yolo26n.pt")

camara = cv2.VideoCapture(0)


vehiculos_permitidos = [
    "car",
    "truck",
    "bus",
    "motorcycle"
]


while True:

    ret, frame = camara.read()

    if not ret:
        break


    resultados = modelo.predict(
        frame,
        conf=0.40,
        verbose=False
    )


    cantidad_vehiculos = 0


    for resultado in resultados:

        for caja in resultado.boxes:

            id_clase = int(caja.cls[0])

            confianza = float(caja.conf[0])

            nombre = modelo.names[id_clase]


            if nombre in vehiculos_permitidos:

                cantidad_vehiculos += 1


                x1, y1, x2, y2 = map(
                    int,
                    caja.xyxy[0]
                )


                cv2.rectangle(
                    frame,
                    (x1, y1),
                    (x2, y2),
                    (0, 255, 0),
                    2
                )


                cv2.putText(
                    frame,
                    f"{nombre} {confianza:.2f}",
                    (x1, y1 - 10),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.6,
                    (0, 255, 0),
                    2
                )


    cv2.putText(
        frame,
        f"Vehiculos: {cantidad_vehiculos}",
        (20, 40),
        cv2.FONT_HERSHEY_SIMPLEX,
        1,
        (255, 255, 255),
        2
    )


    if cantidad_vehiculos >= 5:

        cv2.putText(
            frame,
            "ATASCO",
            (20, 80),
            cv2.FONT_HERSHEY_SIMPLEX,
            1,
            (0, 0, 255),
            3
        )


    cv2.imshow(
        "Sistema de Trafico",
        frame
    )


    if cv2.waitKey(1) & 0xFF == ord("q"):
        break


camara.release()

cv2.destroyAllWindows()