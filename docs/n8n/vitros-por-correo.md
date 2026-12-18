# Excel del Vitros por correo

Workflow n8n: **LabResultados - Excel del Vitros por correo** (id `mKSHu1qPtsjSmpeY`, entregado INACTIVO).

```
Cada 5 minutos → POST backend /api/integraciones/vitros/revisar-correo (Header Auth = SYSTEM_API_KEY)
              → Resumir (solo conteos) → ¿archivos con problemas? → aviso al equipo técnico (canal por configurar)
Error Trigger → aviso de fallo
```

Toda la lógica está en el backend (`backend/app/services/vitros_correo.py`), que usa el servicio `ews`
(`GET /buzon/adjuntos`, `POST /buzon/marcar`) sobre el buzón `EWS_EMAIL` (inaer.resultados):

1. Lee los correos de la Bandeja de entrada con adjuntos `.xlsx`/`.xls`.
2. Remitente fuera de `VITROS_REMITENTES` → se etiqueta *LabResultados: ignorado* (no se mueve ni se borra).
3. Cada Excel con formato del Vitros se carga igual que la carga manual (`process_excel_file`). Un archivo ya
   cargado (misma huella SHA-256) se reporta como duplicado y no se vuelve a cargar.
4. Contesta al remitente con el resumen (`VITROS_RESPONDER`) y mueve el correo a *Vitros procesados*.

No envía nada a pacientes. Las tiras del UC-1000 en "Sin asignar" con la misma petición se ligan solas.

## Configuración (`.env` del servidor)

```
VITROS_REMITENTES=correo1@dominio.gob.mx,@otro-dominio.gob.mx   # vacío = no procesa ningún correo
```

## Antes de activar

1. Definir `VITROS_REMITENTES`.
2. Enviar desde un remitente autorizado un Excel **sintético** con el formato del Vitros y ejecutar el workflow a mano.
3. Revisar el lote en LabResultados, la respuesta recibida y que el correo quedó en *Vitros procesados*.
4. Configurar el canal de aviso (nodos NoOp) y activar.
