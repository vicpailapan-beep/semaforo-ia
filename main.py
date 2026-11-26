import os
import time
import threading
import queue
from pathlib import Path

import cv2
import requests
import serial
from dotenv import load_dotenv
from ultralytics import YOLO
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError
from supabase import create_client, Client

# Cargar variables de entorno desde el archivo .env
load_dotenv()

# ============================================================
# CONFIGURACION
# ============================================================

SLACK_BOT_TOKEN = os.getenv("SLACK_BOT_TOKEN", "")
SLACK_CHANNEL_ID = os.getenv("SLACK_CHANNEL_ID", "C0C7R4645PV")
SLACK_ACTIVO = os.getenv("SLACK_ACTIVO", "True").lower() == "true"

# Supabase
SUPABASE_URL = os.getenv("SUPABASE_URL", "https://wicmwwvrettumtepznmm.supabase.co")
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "")
SUPABASE_ACTIVO = os.getenv("SUPABASE_ACTIVO", "True").lower() == "true"
SUPABASE_TABLA = os.getenv("SUPABASE_TABLA", "alertas")

# GitHub para actualizacion automatica del modelo (formato: usuario/repositorio)
GITHUB_REPO = os.getenv("GITHUB_REPO", "")

# Hardware y video
CAMARA = int(os.getenv("CAMARA", "0"))
PUERTO_ARDUINO = os.getenv("PUERTO_ARDUINO", "COM3")
BAUDIOS = int(os.getenv("BAUDIOS", "115200"))

# En Docker sin pantalla, pon MOSTRAR_VENTANA=False en el .env
MOSTRAR_VENTANA = os.getenv("MOSTRAR_VENTANA", "True").lower() == "true"

# Parametros de deteccion
MINIMO_VEHICULOS_ATASCO = 5
CONFIANZA_VEHICULOS = 0.40
CONFIANZA_EMERGENCIA = 0.60
FRAMES_CONFIRMACION = 3
COOLDOWN_EMERGENCIA = 10

MODELO_GENERAL = "yolo26n.pt"
MODELO_EMERGENCIA = Path("modelos") / "best.pt"
VERSION_FILE = Path("modelos") / "version.txt"

# ============================================================
# CLASES
# ============================================================

CLASES_VEHICULOS = {
    "car",
    "truck",
    "bus",
    "motorcycle",
}

CLASES_EMERGENCIA = {
    "ambulancia",
    "ambulance",
    "policia",
    "police",
    "bomberos",
    "firetruck",
    "fire truck",
    "fire_truck",
    "emergency vehicle",
    "vehiculo emergencia",
    "vehiculo de emergencia",
}

# ============================================================
# ACTUALIZACION AUTOMATICA DESDE GITHUB RELEASES
# ============================================================

def actualizar_modelo_desde_github():
    if not GITHUB_REPO:
        print("[UPDATER] GITHUB_REPO no configurado. Omitiendo busqueda de actualizaciones.")
        return

    url_api = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
    print(f"[UPDATER] Verificando actualizaciones en GitHub ({GITHUB_REPO})...")

    try:
        resp = requests.get(url_api, timeout=10)
        if resp.status_code != 200:
            print(f"[UPDATER] No se pudo consultar GitHub (HTTP {resp.status_code}).")
            return

        data = resp.json()
        ultima_version = data.get("tag_name", "").strip()
        version_local = VERSION_FILE.read_text().strip() if VERSION_FILE.exists() else ""

        if ultima_version and ultima_version == version_local and MODELO_EMERGENCIA.exists():
            print(f"[UPDATER] El modelo ya esta en su ultima version ({ultima_version}).")
            return

        url_descarga = None
        for asset in data.get("assets", []):
            if asset.get("name") == "best.pt":
                url_descarga = asset.get("browser_download_url")
                break

        if not url_descarga:
            print("[UPDATER] No se encontro 'best.pt' adjunto en el ultimo Release.")
            return

        print(f"[UPDATER] Descargando nueva version del modelo ({ultima_version})...")
        MODELO_EMERGENCIA.parent.mkdir(parents=True, exist_ok=True)
        archivo_temporal = MODELO_EMERGENCIA.with_suffix(".pt.tmp")

        with requests.get(url_descarga, stream=True, timeout=120) as r:
            r.raise_for_status()
            with open(archivo_temporal, "wb") as f:
                for chunk in r.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)

        archivo_temporal.replace(MODELO_EMERGENCIA)
        VERSION_FILE.write_text(ultima_version)
        print(f"[UPDATER] Modelo actualizado correctamente a la version {ultima_version}.")

    except Exception as error:
        print(f"[UPDATER ERROR] {error}. Se continuara con el modelo local si existe.")

# ============================================================
# FUNCIONES AUXILIARES Y HARDWARE
# ============================================================

def nombre_clase(modelo, clase_id):
    nombres = modelo.names
    if isinstance(nombres, dict):
        return str(nombres.get(clase_id, clase_id))
    return str(nombres[clase_id])


def normalizar_nombre(nombre):
    return nombre.lower().strip().replace("_", " ")


def conectar_arduino():
    try:
        conexion = serial.Serial(
            PUERTO_ARDUINO,
            BAUDIOS,
            timeout=0.1
        )
        time.sleep(2)
        print(f"[OK] Arduino conectado en {PUERTO_ARDUINO}")
        return conexion
    except Exception as error:
        print("")
        print("[AVISO] No se pudo conectar con el Arduino.")
        print(f"Detalle: {error}")
        print("El programa continuara sin Arduino.")
        print("Puedes probar la deteccion igualmente.")
        print("")
        return None


def enviar_comando(arduino, comando):
    if arduino is None:
        print(f"[SIMULACION] Comando Arduino: {comando}")
        return

    try:
        arduino.write((comando + "\n").encode("utf-8"))
        arduino.flush()
        print(f"[ARDUINO] {comando}")
    except Exception as error:
        print(f"[ERROR SERIAL] {error}")


def conectar_slack():
    if not SLACK_ACTIVO:
        print("[SLACK] Desactivado.")
        return None

    if not SLACK_BOT_TOKEN:
        print("[AVISO] SLACK_BOT_TOKEN no configurado en .env. Slack desactivado.")
        return None

    try:
        cliente = WebClient(
            token=SLACK_BOT_TOKEN,
            timeout=5
        )
        print("[OK] Slack configurado para segundo plano.")
        return cliente
    except Exception as error:
        print("")
        print("[AVISO] No se pudo configurar Slack.")
        print(f"Detalle: {error}")
        print("El programa continuara sin alertas de Slack.")
        print("")
        return None


def enviar_alerta_slack(
    slack,
    tipo_emergencia,
    cantidad_vehiculos,
    origen="DETECCION AUTOMATICA"
):
    if slack is None:
        print("[SLACK] Alerta no enviada porque Slack no esta conectado.")
        return False

    mensaje = (
        ":rotating_light: *ALERTA DE EMERGENCIA* :rotating_light:\n\n"
        f"*Vehiculo detectado:* {tipo_emergencia}\n"
        f"*Vehiculos visibles:* {cantidad_vehiculos}\n"
        "*Ubicacion:* Calle Antonio Varas\n"
        "*Estado:* ATASCO DETECTADO\n"
        "*Accion:* PRIORIDAD SEMAFORICA ACTIVADA\n"
        f"*Origen:* {origen}\n\n"
        "El sistema envio la orden de prioridad al Arduino."
    )

    try:
        respuesta = slack.chat_postMessage(
            channel=SLACK_CHANNEL_ID,
            text=mensaje
        )

        if respuesta.get("ok"):
            print("[SLACK] Alerta enviada correctamente.")
            return True

        print("[SLACK] Slack respondio sin confirmar el envio.")
        return False

    except SlackApiError as error:
        codigo = error.response.get("error", "error_desconocido")
        print(f"[SLACK ERROR] {codigo}")

        if codigo == "not_in_channel":
            print("[SLACK] Agrega el bot al canal y vuelve a ejecutar.")

        if codigo == "missing_scope":
            print("[SLACK] El bot necesita el permiso chat:write.")

        return False

    except Exception as error:
        print(f"[SLACK ERROR] {error}")
        return False


def conectar_supabase():
    if not SUPABASE_ACTIVO:
        print("[SUPABASE] Desactivado.")
        return None

    if not SUPABASE_URL or not SUPABASE_KEY:
        print("")
        print("[AVISO] Supabase aun no tiene credenciales configuradas en .env.")
        print("El programa continuara sin guardar en Supabase.")
        print("")
        return None

    try:
        cliente: Client = create_client(
            SUPABASE_URL,
            SUPABASE_KEY
        )
        print("[OK] Supabase configurado.")
        return cliente
    except Exception as error:
        print("")
        print("[AVISO] No se pudo iniciar Supabase.")
        print(f"Detalle: {error}")
        print("El programa continuara sin guardar alertas en la base de datos.")
        print("")
        return None


def guardar_alerta_supabase(
    supabase,
    tipo_emergencia,
    cantidad_vehiculos,
    origen="DETECCION AUTOMATICA"
):
    if supabase is None:
        print("[SUPABASE] Alerta no guardada porque Supabase no esta conectado.")
        return False

    datos = {
        "tipo_emergencia": str(tipo_emergencia),
        "cantidad_vehiculos": int(cantidad_vehiculos),
        "ubicacion": "Calle Antonio Varas",
        "estado_trafico": "ATASCO DETECTADO",
        "accion": "PRIORIDAD SEMAFORICA ACTIVADA",
        "origen": str(origen),
    }

    try:
        supabase.table(SUPABASE_TABLA).insert(datos).execute()
        print("[SUPABASE] Alerta guardada correctamente.")
        return True
    except Exception as error:
        print(f"[SUPABASE ERROR] {error}")
        return False

# ============================================================
# ALERTAS EN SEGUNDO PLANO
# ============================================================

cola_alertas = queue.Queue(maxsize=100)


def encolar_alerta(
    tipo_emergencia,
    cantidad_vehiculos,
    origen="DETECCION AUTOMATICA",
    enviar_slack=True,
    guardar_supabase=True
):
    tarea = {
        "tipo_emergencia": str(tipo_emergencia),
        "cantidad_vehiculos": int(cantidad_vehiculos),
        "origen": str(origen),
        "enviar_slack": bool(enviar_slack),
        "guardar_supabase": bool(guardar_supabase),
    }

    try:
        cola_alertas.put_nowait(tarea)
        print("[ALERTAS] Enviando en segundo plano...")
        return True
    except queue.Full:
        print("[ALERTAS] Cola llena. La alerta no se pudo encolar.")
        return False


def trabajador_alertas(slack, supabase):
    while True:
        tarea = cola_alertas.get()

        try:
            if tarea is None:
                return

            if tarea["enviar_slack"]:
                enviar_alerta_slack(
                    slack,
                    tarea["tipo_emergencia"],
                    tarea["cantidad_vehiculos"],
                    origen=tarea["origen"]
                )

            if tarea["guardar_supabase"]:
                guardar_alerta_supabase(
                    supabase,
                    tarea["tipo_emergencia"],
                    tarea["cantidad_vehiculos"],
                    origen=tarea["origen"]
                )

        except Exception as error:
            print(f"[ALERTAS ERROR] {error}")

        finally:
            cola_alertas.task_done()

# ============================================================
# INICIO
# ============================================================

print("==============================================")
print(" SISTEMA INTELIGENTE DE PRIORIDAD SEMAFORICA")
print("==============================================")
print("")

# Buscar actualizacion del modelo antes de cargarlo
actualizar_modelo_desde_github()

print("Cargando modelo general...")
modelo_general = YOLO(MODELO_GENERAL)
print("[OK] Modelo general cargado.")

modelo_emergencia = None

if MODELO_EMERGENCIA.exists():
    print("Cargando modelo personalizado de emergencias...")
    modelo_emergencia = YOLO(str(MODELO_EMERGENCIA))
    print("[OK] Modelo de emergencias cargado.")
else:
    print("")
    print("[AVISO] No existe modelos/best.pt")
    print("La deteccion automatica de emergencias aun no estara disponible.")
    print("")

arduino = conectar_arduino()
slack = conectar_slack()
supabase = conectar_supabase()

hilo_alertas = threading.Thread(
    target=trabajador_alertas,
    args=(slack, supabase),
    daemon=True,
    name="hilo_alertas"
)
hilo_alertas.start()

print("[OK] Hilo de alertas en segundo plano iniciado.")

camara = cv2.VideoCapture(CAMARA)

if not camara.isOpened():
    print("[ERROR] No se pudo abrir la camara.")
    print("Prueba cambiando CAMARA=0 por CAMARA=1 en el archivo .env.")
    raise SystemExit

camara.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
camara.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

frames_emergencia = 0
ultima_emergencia_enviada = 0.0

if MOSTRAR_VENTANA:
    print("")
    print("CONTROLES")
    print("Q = salir")
    print("E = simular emergencia + Arduino + Slack + Supabase")
    print("N = enviar NORMAL al Arduino")
    print("S = probar solamente Slack")
    print("")

# ============================================================
# BUCLE PRINCIPAL
# ============================================================

try:
    while True:
        ok, frame = camara.read()

        if not ok:
            print("[ERROR] No se pudo leer la imagen de la camara.")
            break

        cantidad_vehiculos = 0
        emergencia_detectada = False
        tipo_emergencia = ""

        # --------------------------------------------------------
        # 1. DETECCION DE VEHICULOS GENERALES
        # --------------------------------------------------------
        resultados_vehiculos = modelo_general.predict(
            source=frame,
            conf=CONFIANZA_VEHICULOS,
            imgsz=640,
            verbose=False
        )

        for resultado in resultados_vehiculos:
            for caja in resultado.boxes:
                clase_id = int(caja.cls[0].item())
                confianza = float(caja.conf[0].item())
                nombre = normalizar_nombre(nombre_clase(modelo_general, clase_id))

                if nombre not in CLASES_VEHICULOS:
                    continue

                cantidad_vehiculos += 1

                if MOSTRAR_VENTANA:
                    x1, y1, x2, y2 = map(int, caja.xyxy[0].tolist())
                    cv2.rectangle(frame, (x1, y1), (x2, y2), (255, 255, 255), 2)
                    cv2.putText(
                        frame,
                        f"{nombre} {confianza:.2f}",
                        (x1, max(20, y1 - 8)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.55,
                        (255, 255, 255),
                        2
                    )

        # --------------------------------------------------------
        # 2. DETECCION AUTOMATICA DE VEHICULO DE EMERGENCIA
        # --------------------------------------------------------
        if modelo_emergencia is not None:
            resultados_emergencia = modelo_emergencia.predict(
                source=frame,
                conf=CONFIANZA_EMERGENCIA,
                imgsz=640,
                verbose=False
            )

            for resultado in resultados_emergencia:
                for caja in resultado.boxes:
                    clase_id = int(caja.cls[0].item())
                    confianza = float(caja.conf[0].item())
                    nombre_original = nombre_clase(modelo_emergencia, clase_id)
                    nombre = normalizar_nombre(nombre_original)

                    if nombre not in CLASES_EMERGENCIA:
                        continue

                    emergencia_detectada = True
                    tipo_emergencia = nombre_original

                    if MOSTRAR_VENTANA:
                        x1, y1, x2, y2 = map(int, caja.xyxy[0].tolist())
                        cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 0, 255), 4)
                        cv2.putText(
                            frame,
                            f"EMERGENCIA: {nombre_original} {confianza:.2f}",
                            (x1, max(30, y1 - 12)),
                            cv2.FONT_HERSHEY_SIMPLEX,
                            0.7,
                            (0, 0, 255),
                            2
                        )

        # --------------------------------------------------------
        # 3. DETECCION SIMPLE DE ATASCO
        # --------------------------------------------------------
        atasco = cantidad_vehiculos >= MINIMO_VEHICULOS_ATASCO

        # --------------------------------------------------------
        # 4. CONFIRMACION Y PRIORIDAD
        # --------------------------------------------------------
        if atasco and emergencia_detectada:
            frames_emergencia += 1
        else:
            frames_emergencia = 0

        ahora = time.time()

        if (
            frames_emergencia >= FRAMES_CONFIRMACION
            and ahora - ultima_emergencia_enviada >= COOLDOWN_EMERGENCIA
        ):
            print("")
            print("==============================================")
            print(" VEHICULO DE EMERGENCIA DETECTADO EN ATASCO")
            print(f" Tipo: {tipo_emergencia}")
            print(f" Vehiculos visibles: {cantidad_vehiculos}")
            print(" ACTIVANDO PRIORIDAD SEMAFORICA")
            print("==============================================")
            print("")

            enviar_comando(arduino, "EMERGENCIA_A")

            encolar_alerta(
                tipo_emergencia,
                cantidad_vehiculos,
                origen="DETECCION AUTOMATICA",
                enviar_slack=True,
                guardar_supabase=True
            )

            ultima_emergencia_enviada = ahora
            frames_emergencia = 0

        # --------------------------------------------------------
        # 5. INTERFAZ GRAFICA Y TECLADO (SOLO SI HAY PANTALLA)
        # --------------------------------------------------------
        if MOSTRAR_VENTANA:
            cv2.rectangle(frame, (10, 10), (680, 210), (0, 0, 0), -1)

            cv2.putText(
                frame,
                f"Vehiculos detectados: {cantidad_vehiculos}",
                (25, 40),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.70,
                (255, 255, 255),
                2
            )

            estado_trafico = "ATASCO" if atasco else "NORMAL"
            cv2.putText(
                frame,
                f"Trafico: {estado_trafico}",
                (25, 75),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.70,
                (0, 0, 255) if atasco else (0, 255, 0),
                2
            )

            if emergencia_detectada:
                texto_emergencia = f"Emergencia: {tipo_emergencia}"
                color_emergencia = (0, 0, 255)
            elif modelo_emergencia is None:
                texto_emergencia = "Emergencia: modelo best.pt no instalado"
                color_emergencia = (0, 255, 255)
            else:
                texto_emergencia = "Emergencia: NO"
                color_emergencia = (0, 255, 0)

            cv2.putText(
                frame,
                texto_emergencia,
                (25, 110),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.60,
                color_emergencia,
                2
            )

            estado_arduino = "CONECTADO" if arduino is not None else "SIN CONEXION"
            cv2.putText(
                frame,
                f"Arduino: {estado_arduino}",
                (25, 140),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (255, 255, 255),
                2
            )

            estado_slack = "CONECTADO" if slack is not None else "SIN CONEXION"
            cv2.putText(
                frame,
                f"Slack: {estado_slack}",
                (25, 170),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (255, 255, 255),
                2
            )

            estado_supabase = "CONECTADO" if supabase is not None else "SIN CONEXION"
            cv2.putText(
                frame,
                f"Supabase: {estado_supabase}",
                (25, 200),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (255, 255, 255),
                2
            )

            cv2.putText(
                frame,
                "Q=Salir | E=Emergencia | N=Normal | S=Slack",
                (20, frame.shape[0] - 20),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (255, 255, 255),
                2
            )

            cv2.imshow("Sistema IA - Prioridad Semaforica", frame)

            tecla = cv2.waitKey(1) & 0xFF

            if tecla == ord("q"):
                break

            if tecla == ord("e"):
                print("[PRUEBA] Emergencia simulada manualmente.")
                enviar_comando(arduino, "EMERGENCIA_A")
                encolar_alerta(
                    "EMERGENCIA DE PRUEBA",
                    cantidad_vehiculos,
                    origen="PRUEBA MANUAL",
                    enviar_slack=True,
                    guardar_supabase=True
                )
                ultima_emergencia_enviada = time.time()

            if tecla == ord("n"):
                print("[PRUEBA] Volviendo a modo normal.")
                enviar_comando(arduino, "NORMAL")

            if tecla == ord("s"):
                print("[PRUEBA] Enviando mensaje de prueba a Slack.")
                encolar_alerta(
                    "PRUEBA DE SLACK",
                    cantidad_vehiculos,
                    origen="PRUEBA MANUAL DE SLACK",
                    enviar_slack=True,
                    guardar_supabase=False
                )

except KeyboardInterrupt:
    print("\nDeteniendo programa por interrupcion de teclado...")

# ============================================================
# CIERRE
# ============================================================

camara.release()

if MOSTRAR_VENTANA:
    cv2.destroyAllWindows()

if arduino is not None:
    arduino.close()

try:
    cola_alertas.put_nowait(None)
except queue.Full:
    pass

hilo_alertas.join(timeout=2.0)

print("Programa terminado.")
