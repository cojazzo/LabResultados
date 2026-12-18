# UC-1000 en línea → LabResultados

Cadena: **UC-1000** (salida host "Formato UC-3500", 9600 8N1, HANDSHAKE) → cable null-modem → **USR-W610**
(192.168.1.20:8899, TCP Server) → **listener** (`uc1000-listener`, este directorio) →
`POST /api/integraciones/uc1000` → bandeja **Equipo UC-1000** en LabResultados.

## Qué hace cada parte

| Parte | Archivo | Responsabilidad |
|---|---|---|
| Listener | `uc1000_listener.py` | Conexión TCP con el W610, ACK inmediato al equipo, respaldo JSONL diario, cola con reintento cada minuto. **No interpreta** el mensaje: manda el texto crudo. |
| Decodificador y bandeja | `backend/app/services/uc1000_host.py` | Decodifica el mensaje, lo guarda en `lecturas_equipo` (idempotente) y sugiere el paciente con las mismas reglas que el CSV (17 + petición, folio, CURP). |
| API | `backend/app/routes/equipos.py` | Recepción (token `X-UC1000-Token`) y bandeja (listar, aplicar, reasignar, rechazar; requiere sesión). |
| Pantalla | `frontend/src/pages/EquipoUc1000Page.jsx` | Menú **Equipo UC-1000**. |

**Guardar no carga resultados.** Una persona aplica cada lectura; aplicar hace lo mismo que una fila del CSV
del UC-1000: ALB/CRE de tira (sin pisar Vitros), ACR y precarga del examen químico del EGO (que sigue
requiriendo que el químico guarde el EGO).

Estados: `pendiente` (paciente encontrado) · `sin_asignar` (sin ID o ID sin paciente; se asigna a mano) ·
`control` (serie C; nunca se liga a pacientes) · `error` (código del equipo ≠ 0000 o mensaje ilegible; no se
aplica) · `aplicada` · `rechazada`.

## Instalación en el servidor (VM del laboratorio)

1. En `.env` agregar un token nuevo (no reutilizar `SYSTEM_API_KEY`):
   ```
   UC1000_TOKEN=<python -c "import secrets; print(secrets.token_urlsafe(32))">
   ```
2. Migrar la base y reiniciar el backend:
   ```
   docker compose exec backend alembic upgrade head
   docker compose up -d --build backend frontend
   ```
3. Arrancar el listener (perfil `uc1000`, solo en la red donde está el W610):
   ```
   docker compose --profile uc1000 up -d uc1000-listener
   docker compose logs -f uc1000-listener
   ```
4. Cerrar cualquier otro programa conectado al W610 (`uc1000_captura.py`, `uc1000_servicio.py`): el W610
   acepta **una sola** conexión.

`integraciones/uc1000/data/` guarda el respaldo crudo y la cola (excluido de Git). Las lecturas en sí quedan en
PostgreSQL y entran en el respaldo diario de la base.

## Probar sin el equipo

```
python uc1000_listener.py --simular-w610 18899            # terminal 1: finge ser el W610
UC1000_HOST=127.0.0.1 UC1000_PORT=18899 UC1000_API_URL=http://127.0.0.1:8000/api/integraciones/uc1000 \
UC1000_TOKEN=... python uc1000_listener.py                 # terminal 2
```
El simulador manda un mensaje sintético cada 15 s e informa si recibió el ACK.

Pruebas automáticas: `backend/tests/test_uc1000_host.py` (datos ficticios).

## Pendientes por confirmar con el equipo real

- Significado de los campos 1, 2 (color/turbidez), 4 (código) y 22–23. Hoy un código ≠ `0000` bloquea la lectura.
- Formato de la tira UC-10S (se asume que trae los primeros 10 parámetros).
- Seguridad del W610: apagar AP+STA y cambiar la contraseña de admin (el tráfico va en texto plano por la LAN).
