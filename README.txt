PROYECTO SEMAFORO IA

1. Instala Python.
2. Abre esta carpeta en Visual Studio Code.
3. En una terminal ejecuta:
   python -m pip install -r requirements.txt

4. Conecta el Arduino.
5. Ejecuta:
   python -m serial.tools.list_ports
6. Abre main.py y cambia PUERTO_ARDUINO = "COM3" por el COM correcto.
7. Carga arduino/semaforo_arduino/semaforo_arduino.ino al Arduino.
8. Cierra el Monitor Serie del Arduino IDE.
9. Ejecuta:
   python main.py

Controles:
Q = salir
E = simular emergencia
N = volver a modo normal

Para deteccion automatica de ambulancia/bomberos/policia:
coloca el modelo entrenado en:
modelos/best.pt
