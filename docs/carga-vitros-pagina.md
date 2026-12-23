# Página de carga del Excel del Vitros

Los químicos del CHMH suben el Excel que exportan de su sistema en una página propia, publicada por el túnel de
Cloudflare. Entran con un usuario de LabResultados de rol **Carga Vitros (externo)**.

- Página: `https://<subdominio>/carga-vitros`
- Solo se publica esa página y `/api/carga-vitros/` (nginx del frontend, puerto **8081**). El panel de LabResultados
  y el resto de la API no existen en ese subdominio.
- El rol `carga_vitros` solo sirve en esta página: no entra al panel ni al resto de la API. Y por esta página no entra
  ningún otro rol, así que las cuentas del laboratorio (admin, técnicos, químicos) no quedan expuestas a internet.
- La sesión dura 8 horas y vive solo en esa pestaña. Su token no sirve en el panel, y el del panel no sirve aquí.
- El Excel se procesa igual que la carga manual: solo si tiene el formato del Vitros (columnas NTS / sexo / edad) y
  si ese mismo archivo no se cargó antes. Las tiras del UC-1000 que esperaban esa petición se ligan solas.
- La respuesta muestra cuántas filas se cargaron y los errores por fila, sin valores de celdas.
- El lote queda a nombre del usuario que lo subió (descripción `Página de carga del Vitros — <usuario>`).
- No se envía nada a pacientes.

## Protección del inicio de sesión

- Mismo mensaje para usuario inexistente, contraseña mala, usuario inactivo o rol distinto.
- 5 intentos fallidos bloquean ese usuario 15 minutos; 20 intentos fallidos bloquean la IP 15 minutos.
  (Los contadores están en memoria: se reinician si se reinicia el backend.)
- nginx limita a 30 peticiones por minuto por IP.
- Contraseña de al menos 10 caracteres para este rol.
- Límite de 15 MB por archivo y 30 cargas por hora por usuario.

## Dar de alta a un químico

En LabResultados → **Usuarios** → Nuevo usuario, con rol **Carga Vitros (externo)** y una contraseña de 10 caracteres
o más. Para quitarle el acceso, desactivarlo: su sesión deja de servir de inmediato.

## Publicar el subdominio (una vez)

Cloudflare Zero Trust → **Networks → Tunnels** → túnel de LabResultados → **Public Hostname → Add**:

- Subdomain / Domain: el subdominio de carga, por ejemplo `vitros.<dominio>`.
- Service: `HTTP` → `frontend:8081`.

Opcional: Cloudflare Access delante del subdominio como segunda capa (no es necesario para que funcione).

## Prueba antes de dar el enlace

1. Abrir `https://<subdominio>/carga-vitros`: debe pedir usuario y contraseña.
2. Entrar con un usuario de prueba de rol Carga Vitros y subir un Excel **con datos ficticios**: debe aparecer el
   resumen, y el lote en LabResultados → Carga.
3. Volver a subir el mismo archivo: debe decir que ya se había cargado.
4. Intentar entrar con un usuario del laboratorio (técnico/admin): debe rechazarlo.
5. `https://<subdominio>/login` y `https://<subdominio>/api/resultados` deben responder 404.
6. Desactivar el usuario de prueba al terminar.
