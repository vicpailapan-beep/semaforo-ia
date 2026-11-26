const int ROJO_A = 2;
const int AMARILLO_A = 3;
const int VERDE_A = 4;

const int ROJO_B = 5;
const int AMARILLO_B = 6;
const int VERDE_B = 7;

const unsigned long TIEMPO_VERDE = 5000;
const unsigned long TIEMPO_AMARILLO = 2000;
const unsigned long TIEMPO_TODO_ROJO = 1000;
const unsigned long TIEMPO_PRIORIDAD = 8000;

enum Estado {
  A_VERDE,
  A_AMARILLO,
  TODO_ROJO_A_B,
  B_VERDE,
  B_AMARILLO,
  TODO_ROJO_B_A,
  PRIORIDAD_A
};

Estado estado = A_VERDE;

unsigned long inicioEstado = 0;
String comando = "";

void apagarTodo() {
  digitalWrite(ROJO_A, LOW);
  digitalWrite(AMARILLO_A, LOW);
  digitalWrite(VERDE_A, LOW);

  digitalWrite(ROJO_B, LOW);
  digitalWrite(AMARILLO_B, LOW);
  digitalWrite(VERDE_B, LOW);
}

void mostrarAVerde() {
  apagarTodo();

  digitalWrite(VERDE_A, HIGH);
  digitalWrite(ROJO_B, HIGH);
}

void mostrarAAmarillo() {
  apagarTodo();

  digitalWrite(AMARILLO_A, HIGH);
  digitalWrite(ROJO_B, HIGH);
}

void mostrarBVerde() {
  apagarTodo();

  digitalWrite(ROJO_A, HIGH);
  digitalWrite(VERDE_B, HIGH);
}

void mostrarBAmarillo() {
  apagarTodo();

  digitalWrite(ROJO_A, HIGH);
  digitalWrite(AMARILLO_B, HIGH);
}

void mostrarTodoRojo() {
  apagarTodo();

  digitalWrite(ROJO_A, HIGH);
  digitalWrite(ROJO_B, HIGH);
}

void activarPrioridadA() {
  Serial.println("PRIORIDAD_A_RECIBIDA");

  // Transicion segura:
  // primero ambos rojos por 1 segundo.
  mostrarTodoRojo();
  delay(TIEMPO_TODO_ROJO);

  // Luego verde para el carril A.
  mostrarAVerde();

  estado = PRIORIDAD_A;
  inicioEstado = millis();

  Serial.println("PRIORIDAD_A_ACTIVA");
}

void volverNormal() {
  mostrarTodoRojo();
  delay(TIEMPO_TODO_ROJO);

  estado = A_VERDE;
  mostrarAVerde();
  inicioEstado = millis();

  Serial.println("MODO_NORMAL");
}

void leerSerial() {
  if (Serial.available() <= 0) {
    return;
  }

  comando = Serial.readStringUntil('\n');
  comando.trim();

  if (comando == "EMERGENCIA_A") {
    activarPrioridadA();
  }

  if (comando == "NORMAL") {
    volverNormal();
  }
}

void cicloSemaforo() {
  unsigned long ahora = millis();

  switch (estado) {

    case A_VERDE:
      if (ahora - inicioEstado >= TIEMPO_VERDE) {
        estado = A_AMARILLO;
        mostrarAAmarillo();
        inicioEstado = ahora;
      }
      break;

    case A_AMARILLO:
      if (ahora - inicioEstado >= TIEMPO_AMARILLO) {
        estado = TODO_ROJO_A_B;
        mostrarTodoRojo();
        inicioEstado = ahora;
      }
      break;

    case TODO_ROJO_A_B:
      if (ahora - inicioEstado >= TIEMPO_TODO_ROJO) {
        estado = B_VERDE;
        mostrarBVerde();
        inicioEstado = ahora;
      }
      break;

    case B_VERDE:
      if (ahora - inicioEstado >= TIEMPO_VERDE) {
        estado = B_AMARILLO;
        mostrarBAmarillo();
        inicioEstado = ahora;
      }
      break;

    case B_AMARILLO:
      if (ahora - inicioEstado >= TIEMPO_AMARILLO) {
        estado = TODO_ROJO_B_A;
        mostrarTodoRojo();
        inicioEstado = ahora;
      }
      break;

    case TODO_ROJO_B_A:
      if (ahora - inicioEstado >= TIEMPO_TODO_ROJO) {
        estado = A_VERDE;
        mostrarAVerde();
        inicioEstado = ahora;
      }
      break;

    case PRIORIDAD_A:
      if (ahora - inicioEstado >= TIEMPO_PRIORIDAD) {
        mostrarAAmarillo();
        delay(TIEMPO_AMARILLO);

        mostrarTodoRojo();
        delay(TIEMPO_TODO_ROJO);

        estado = B_VERDE;
        mostrarBVerde();
        inicioEstado = millis();

        Serial.println("PRIORIDAD_FINALIZADA");
      }
      break;
  }
}

void setup() {
  Serial.begin(115200);
  Serial.setTimeout(50);

  pinMode(ROJO_A, OUTPUT);
  pinMode(AMARILLO_A, OUTPUT);
  pinMode(VERDE_A, OUTPUT);

  pinMode(ROJO_B, OUTPUT);
  pinMode(AMARILLO_B, OUTPUT);
  pinMode(VERDE_B, OUTPUT);

  mostrarAVerde();
  inicioEstado = millis();

  Serial.println("ARDUINO_LISTO");
}

void loop() {
  leerSerial();
  cicloSemaforo();
}
