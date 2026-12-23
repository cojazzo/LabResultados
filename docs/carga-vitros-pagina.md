# Página de carga del Excel del Vitros

Los químicos del CHMH suben el Excel que exportan de su sistema en una página propia, publicada por el túnel de
Cloudflare y protegida con Cloudflare Access (entran con su correo y un código de un solo uso).

- Página: `https://<subdominio>/carga-vitros`
- Solo se publica esa página y `/api/carga-vitros/` (nginx del frontend, puerto **8081**). El panel de LabResultados
  y el resto de la API no existen en ese subdominio.
- El backend verifica por su cuenta el JWT de Access (firma, audiencia, emisor y vigencia) y que el correo esté en
  `VITROS_CARGA_CORREOS`. Si falta la configuración, la página responde 503.
- El Excel se procesa igual que la carga manual: solo si tiene el formato del Vitros (columnas NTS / sexo / edad) y
  si ese mismo archivo no se cargó antes. Las tiras del UC-1000 que esperaban esa petición se ligan solas.
- La respuesta muestra cuántas filas se cargaron y los errores por fila, sin valores de celdas.
- El lote queda con la descripción `Página de carga del Vitros — <correo>` (quién subió qué).
- Límites: 15 MB por archivo, 30 cargas por hora por correo y 30 peticiones por minuto por IP (nginx).
- No se envía nada a pacientes.

## Configuración en Cloudflare (una vez)

1. **Zero Trust → Access → Applications → Add an application → Self-hosted**
   - Application domain: el subdominio de carga, por ejemplo `vitros.<dominio>`.
   - Session duration: 8 h (o lo que prefiera el laboratorio).
2. **Policy** (Action: Allow) → Include → *Emails*: los correos de los químicos autorizados
   (o *Emails ending in* `@<dominio-del-chmh>`).
3. **Login methods**: *One-time PIN*.
4. Copiar de la aplicación el **Application Audience (AUD) Tag**, y de *Settings → Custom pages* el
   **team domain** (`<equipo>.cloudflareaccess.com`).
5. **Networks → Tunnels → (túnel de LabResultados) → Public Hostname → Add**
   - Subdomain/Domain: el mismo de la aplicación de Access.
   - Service: `HTTP` → `frontend:8081`.

> Crear primero la aplicación de Access y después el hostname público, para que el subdominio nunca quede abierto.

## Configuración en el servidor (`~/LabResultados/.env`)

```
CF_ACCESS_TEAM_DOMAIN=<equipo>.cloudflareaccess.com
CF_ACCESS_AUD=<AUD tag de la aplicación>
VITROS_CARGA_CORREOS=quimico1@<dominio>,quimico2@<dominio>     # o @<dominio> para todo el dominio
```

Después: `docker compose up -d --no-deps --force-recreate backend`.

La lista de correos se revisa dos veces (política de Access y `VITROS_CARGA_CORREOS`). Para dar de baja a alguien,
quitarlo de ambas.

## Prueba antes de dar el enlace

1. Abrir el subdominio en una ventana privada: debe pedir el correo (Access).
2. Entrar con un correo autorizado y subir un Excel **con datos ficticios**: debe aparecer el resumen y el lote en
   LabResultados → Carga.
3. Volver a subir el mismo archivo: debe decir que ya se había cargado.
4. Entrar con un correo no autorizado: Access no debe dejar pasar.
5. `https://<subdominio>/login` y `https://<subdominio>/api/resultados` deben responder 404.
