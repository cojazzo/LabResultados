#!/usr/bin/env python3
"""
Listener UC-1000 -> USR-W610 -> LabResultados.

Basado en uc1000_servicio.py (probado con el equipo el 18/12/2026). Diferencia: no interpreta el mensaje;
manda el texto crudo a LabResultados, que lo decodifica y lo deja en la bandeja "Equipo UC-1000" para que
una persona lo aplique. Así el formato vive en un solo lugar (backend/app/services/uc1000_host.py).

- Cliente TCP del W610 (modo TCP Server, puerto 8899); se reconecta solo cada 5 s.
- Responde ACK (0x06) a cada bloque (ETX/ETB) y a ENQ ANTES de procesar: el equipo espera < 5 s.
- Guarda cada mensaje en un JSONL diario (respaldo local) y en una cola si el backend no responde;
  reintenta la cola cada minuto. El backend es idempotente: reenviar no duplica.

Solo librería estándar (Python 3.8+).

Variables de entorno:
  UC1000_HOST      IP del W610                            (default 192.168.1.20)
  UC1000_PORT      puerto del W610                        (default 8899)
  UC1000_API_URL   endpoint de LabResultados              (default http://backend:8000/api/integraciones/uc1000)
  UC1000_TOKEN     se manda en X-UC1000-Token             (obligatorio para enviar)
  UC1000_DATA_DIR  carpeta de respaldo y cola             (default ./uc1000_data)
  UC1000_EQUIPO    nombre del equipo                      (default UC-1000 INAER)

Simular el equipo sin W610 (otra terminal):  python uc1000_listener.py --simular-w610 8899
  y arrancar el listener con UC1000_HOST=127.0.0.1.
"""

import datetime as dt
import json
import os
import socket
import sys
import time
import urllib.error
import urllib.request

HOST = os.environ.get("UC1000_HOST", "192.168.1.20")
PORT = int(os.environ.get("UC1000_PORT", "8899"))
API_URL = os.environ.get("UC1000_API_URL", "http://backend:8000/api/integraciones/uc1000").strip()
TOKEN = os.environ.get("UC1000_TOKEN", "").strip()
DATA_DIR = os.environ.get("UC1000_DATA_DIR", "./uc1000_data")
EQUIPO = os.environ.get("UC1000_EQUIPO", "UC-1000 INAER")

STX, ETX, EOT, ENQ, ACK, ETB = 0x02, 0x03, 0x04, 0x05, 0x06, 0x17
COLA = os.path.join(DATA_DIR, "pendientes.jsonl")


def log(msg):
    print(f"{dt.datetime.now():%Y-%m-%d %H:%M:%S}  {msg}", flush=True)


# ------------------------------------------------------------------ envío y cola
def enviar(m: dict) -> bool:
    if not TOKEN:
        log("UC1000_TOKEN vacío: no se envía (queda en cola)")
        return False
    datos = json.dumps({"crudo": m["crudo"], "equipo": m["equipo"]}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(API_URL, data=datos, method="POST", headers={
        "Content-Type": "application/json", "X-UC1000-Token": TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            r = json.loads(resp.read() or b"{}")
            log(f"LabResultados: lectura {r.get('id')} estado={r.get('estado')}"
                + (" (ya existía)" if r.get("duplicado") else ""))
            return True
    except urllib.error.HTTPError as e:
        log(f"LabResultados respondió {e.code}; queda en cola")
    except Exception as e:
        log(f"LabResultados no respondió ({e}); queda en cola")
    return False


def _anexar(ruta, m):
    with open(ruta, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(m, ensure_ascii=False) + "\n")


def reintentar_cola():
    if not os.path.exists(COLA):
        return
    with open(COLA, encoding="utf-8") as fh:
        pendientes = [json.loads(l) for l in fh if l.strip()]
    if not pendientes:
        return
    restantes = []
    for m in pendientes:
        if restantes or not enviar(m):  # si uno falla, no insistir con el resto en esta vuelta
            restantes.append(m)
    with open(COLA, "w", encoding="utf-8") as fh:
        for m in restantes:
            fh.write(json.dumps(m, ensure_ascii=False) + "\n")
    if len(restantes) < len(pendientes):
        log(f"cola: {len(pendientes) - len(restantes)} enviados, {len(restantes)} pendientes")


def procesar(crudo: str):
    m = {"equipo": EQUIPO, "crudo": crudo, "recibido": dt.datetime.now().isoformat(timespec="seconds")}
    _anexar(os.path.join(DATA_DIR, f"mensajes_{dt.date.today():%Y%m%d}.jsonl"), m)
    log(f"mensaje recibido ({len(crudo)} caracteres) ID '{crudo.split(',', 1)[0].strip() or '(sin ID)'}'")
    if not enviar(m):
        _anexar(COLA, m)


# ------------------------------------------------------------------ conexión con el W610
def conectar():
    while True:
        try:
            s = socket.create_connection((HOST, PORT), timeout=5)
            s.settimeout(1.0)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            log(f"conectado a {HOST}:{PORT}")
            return s
        except OSError as e:
            log(f"sin conexión con el W610 ({e}); reintento en 5 s")
            time.sleep(5)


def bucle():
    s = conectar()
    bloque, en_bloque = bytearray(), False
    ultimo_reintento = 0.0
    while True:
        if time.time() - ultimo_reintento > 60:
            reintentar_cola()
            ultimo_reintento = time.time()
        try:
            data = s.recv(512)
            if data == b"":
                raise ConnectionError("el W610 cerró la conexión")
        except socket.timeout:
            continue
        except OSError as e:
            log(f"conexión perdida ({e}); reconectando")
            s.close()
            s = conectar()
            bloque, en_bloque = bytearray(), False
            continue

        for b in data:
            try:
                if b == ENQ:
                    s.sendall(bytes([ACK]))
                elif b == STX:
                    bloque, en_bloque = bytearray(), True
                elif b in (ETX, ETB) and en_bloque:
                    en_bloque = False
                    s.sendall(bytes([ACK]))  # primero el ACK, luego procesar
                    procesar(bloque.decode("ascii", errors="replace"))
                elif b == EOT:
                    pass
                elif en_bloque:
                    bloque.append(b)
            except OSError as e:
                log(f"no se pudo responder ACK ({e})")


# ------------------------------------------------------------------ simulador (pruebas sin equipo)
EJEMPLO_SINTETICO = (
    "1799900001    ,    ,  ,N00000001,0000, Strip 12S,2026/12/18,09:15:00,"
    + ",".join(f"{p:<31}" for p in ["0 normal", "0  -", "0  -", "0  -", "0  -", "0  -", "0 6.0", "0  -",
                                     "0  -", "0 1.015", "0 100", "0 30"])
    + ",0 normal      ,0 normal      ,1             ,1                   "
)


def simular_w610(puerto: int):
    """Servidor TCP que se comporta como el W610: manda un mensaje sintético cada 15 s y espera el ACK."""
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", puerto))
    srv.listen(1)
    log(f"simulador W610 en 127.0.0.1:{puerto}")
    n = 0
    while True:
        conn, _ = srv.accept()
        log("listener conectado")
        try:
            while True:
                n += 1
                texto = EJEMPLO_SINTETICO.replace("N00000001", f"N{n:08d}")
                conn.sendall(bytes([STX]) + texto.encode("ascii") + bytes([ETX]))
                conn.settimeout(5)
                ack = conn.recv(1)
                log(f"mensaje {n}: {'ACK recibido' if ack == bytes([ACK]) else 'SIN ACK (R003 en el equipo)'}")
                conn.sendall(bytes([EOT]))
                time.sleep(15)
        except OSError:
            log("listener desconectado")
            conn.close()


if __name__ == "__main__":
    if "--simular-w610" in sys.argv:
        simular_w610(int(sys.argv[sys.argv.index("--simular-w610") + 1]))
        sys.exit(0)
    os.makedirs(DATA_DIR, exist_ok=True)
    log(f"listener UC-1000 iniciado; W610 {HOST}:{PORT}; destino {API_URL}"
        + ("" if TOKEN else " (SIN TOKEN: todo queda en cola)"))
    try:
        bucle()
    except KeyboardInterrupt:
        log("detenido")
