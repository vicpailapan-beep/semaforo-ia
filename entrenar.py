import shutil
from pathlib import Path
from ultralytics import YOLO


def main():
    print("Cargando YOLO...")
    modelo = YOLO("yolo26n.pt")

    print("Iniciando entrenamiento...")
    resultados = modelo.train(
        data="data.yaml",
        epochs=80,
        imgsz=640,
        batch=8,
        name="vehiculos_emergencia"
    )

    ruta_best = Path(resultados.save_dir) / "weights" / "best.pt"
    destino = Path("modelos") / "best.pt"

    if ruta_best.exists():
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ruta_best, destino)
        print(f"[OK] Modelo copiado automaticamente a: {destino}")
    else:
        print("[AVISO] No se encontro best.pt al finalizar el entrenamiento.")


if __name__ == "__main__":
    main()
