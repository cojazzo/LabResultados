# Página de carga del Excel del Vitros

Los químicos suben el Excel que exportan del sistema del CHMH en una página propia, publicada por el túnel de
Cloudflare. Entran con su usuario de LabResultados de rol **Químico**.

- Página: `https://vitros.inaer.app/carga-vitros`
- Solo se publica esa página y `/api/carga-vitros/` (nginx del frontend, puerto **8081**). El panel de LabResultados
  y el resto de la API no existen en ese subdominio.
- Por esta página solo entran usuarios activos con rol Químico; admin y técnicos no, así que esas cuentas no quedan
  expuestas a internet.
- La sesión de la página dura 8 horas, vive solo en esa pestaña y solo sirve para subir el Excel y ver sus cargas: no
  sirve en el panel, y la del panel no sirve aquí. Los químicos siguen entrando al panel como siempre.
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
- Contraseña de al menos 10 caracteres para los químicos cada vez que se asigna una (las que ya existían no se
  validan: conviene cambiarlas).
- Límite de 15 MB por archivo y 30 cargas por hora por usuario.

## Dar acceso a un químico

En LabResultados → **Usuarios**, un usuario activo con rol **Químico** y contraseña de 10 caracteres o más. Para
quitarle el acceso, desactivarlo (su sesión deja de servir de inmediato) o cambiarle el rol.

## Subdominio (ya configurado)

Cloudflare → **Networking → Tunnels** → túnel `labresultados` → **Routes**: `vitros.inaer.app` →
`http://frontend:8081` (además de `registro.inaer.app` → `http://frontend:8080`).

Opcional: Cloudflare Access delante del subdominio como segunda capa (no es necesario para que funcione).

## Prueba antes de dar el enlace

1. Abrir `https://vitros.inaer.app/carga-vitros`: debe pedir usuario y contraseña.
2. Entrar con un químico y subir un Excel **con datos ficticios**: debe aparecer el
   resumen, y el lote en LabResultados → Carga.
3. Volver a subir el mismo archivo: debe decir que ya se había cargado.
4. Intentar entrar con un técnico o el admin: debe rechazarlo.
5. `https://vitros.inaer.app/login` y `https://vitros.inaer.app/api/resultados` deben responder 404.
