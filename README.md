# AXON

Base inicial de la plataforma interna descrita en `Proyecto AXON plataforma interna de gestión de correos y documentos.md`.

## Qué incluye esta base

- Inicio de sesión para usuarios creados por un administrador. Las contraseñas se guardan con hash Argon2; la sesión dura 12 horas.
- Conexión individual de Gmail con OAuth. Se solicita únicamente `gmail.readonly`; AXON no envía, marca ni modifica correos.
- Lectura de hasta 50 mensajes recientes por usuario. El servidor pide encabezados, fragmento y estructura de adjuntos, no el cuerpo completo. Las credenciales OAuth se cifran con Fernet.
- Vista previa autenticada de adjuntos PDF e imágenes de Gmail y Outlook; los demás tipos se descargan como archivo.
- Módulo privado para subir, listar, previsualizar y descargar PDF/PNG/JPG/WebP de hasta 25 MB por archivo.
- Organización inicial en Solicitudes, Documentos y General mediante reglas sencillas que luego se ajustarán con correos reales.
- Bandeja con búsqueda, filtros, no leídos, remitente, fecha, adjuntos y vista previa del fragmento de Gmail.
- PostgreSQL está listo para usarse con Docker Compose; para comenzar rápido el valor predeterminado es SQLite local.

La referencia entregada muestra el cronograma como contenido incrustado, sin el detalle de las fases. La conexión con Drive aún no está activada: habilitar Drive API en Google Cloud no añade permisos Drive a los tokens OAuth existentes. Las cargas del módulo se guardan por ahora en almacenamiento privado local; cuando se defina la carpeta de Drive habrá que añadir el alcance OAuth adecuado y migrar el almacenamiento a esa carpeta.

## Requisitos

- Node.js 20 o posterior
- Python 3.11 o posterior
- Una aplicación OAuth de Google con Gmail API habilitada
- Docker Desktop solo si se desea usar PostgreSQL local

## Preparación

Desde PowerShell, en la carpeta raíz del proyecto:

```powershell
Copy-Item .env.example .env
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
npm install
```

Edita `.env`. Genera secretos nuevos, sin reutilizar los ejemplos:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Copia los resultados a `SECRET_KEY` y `TOKEN_ENCRYPTION_KEY`. También define `ADMIN_EMAIL` y `ADMIN_PASSWORD` (mínimo 12 caracteres).

## Configuración de Google

1. En Google Cloud crea un proyecto, habilita Gmail API y configura la pantalla de consentimiento OAuth.
2. Crea un ID de cliente OAuth de tipo aplicación web.
3. Registra como URI de redirección autorizada `http://localhost:8000/api/gmail/callback`.
4. Copia el ID y el secreto en `GOOGLE_CLIENT_ID` y `GOOGLE_CLIENT_SECRET` del `.env`. Si la aplicación está en modo de prueba, agrega las cuentas del equipo como usuarios de prueba.

`gmail.readonly` es un permiso restringido de Google: para uso fuera de las cuentas de prueba, el proyecto puede requerir verificación OAuth y una evaluación de seguridad. Drive todavía no se solicita en este flujo.

## Configuración de Outlook

1. En [Microsoft Entra admin center](https://entra.microsoft.com/), abre **App registrations** y crea el registro de AXON.
2. Para admitir Outlook.com y cuentas de trabajo, selecciona cuentas de cualquier organización y cuentas Microsoft personales. Para limitarlo al Workspace de Microsoft de la empresa, selecciona solo esa organización y configura `MICROSOFT_TENANT_ID` con su Directory (tenant) ID en vez de `common`.
3. En **Authentication**, agrega una plataforma **Web** y registra `http://localhost:8000/api/outlook/callback`. Para producción agrega también `https://tu-servicio.up.railway.app/api/outlook/callback`.
4. En **API permissions**, agrega permisos **delegated** de Microsoft Graph: `Mail.Read` y `User.Read`. El flujo solicita `offline_access` para renovar el token. No agregues permisos de aplicación ni `Mail.Send`.
5. En **Certificates & secrets**, crea un client secret y copia su **Value** inmediatamente a `MICROSOFT_CLIENT_SECRET`. Usa el **Application (client) ID** para `MICROSOFT_CLIENT_ID`.

Para desarrollo local define estas variables en `.env`; en Railway se agregan en **Variables**. El administrador de Microsoft 365 puede tener que conceder consentimiento a `Mail.Read` para cuentas corporativas. Después reinicia FastAPI localmente o espera el redeploy de Railway y conecta Outlook desde el selector de proveedor.

## Ejecutar localmente

Abre dos terminales en la raíz del proyecto. En la primera:

```powershell
$env:PYTHONPATH = "$PWD\backend"
python -m app.seed_admin
python -m uvicorn app.main:app --app-dir backend --reload
```

En la segunda:

```powershell
npm run dev
```

Abre `http://localhost:5173` e inicia sesión con el correo y la contraseña de administrador configurados. La API y su documentación interactiva están en `http://localhost:8000/docs`.

Para crear cuentas del equipo, inicia sesión como administrador y usa `POST /api/auth/users` desde `/docs`, enviando `email`, una contraseña de 12 caracteres o más y `role` (`staff` o `admin`). `GET /api/auth/users` lista las cuentas. Ambos endpoints requieren el token del administrador.

## PostgreSQL local (opcional)

Ejecuta `docker compose up -d db` y cambia `DATABASE_URL` en `.env` a:

```text
postgresql+psycopg://axon:axon-local@localhost:5432/axon
```

Las tablas se crean al iniciar la API en esta etapa inicial. Antes de desplegar para uso real conviene agregar migraciones, gestión de sesiones más estricta, límites de acceso, respaldo y rotación de claves.

## Documentos y almacenamiento

En desarrollo, las cargas se guardan en la ruta configurada por `DOCUMENT_STORAGE_PATH` (por defecto `./data/documents`). Cada usuario solo lista y descarga sus propios archivos. La validación revisa extensión y firma del archivo; se aceptan PDF, PNG, JPG y WebP, hasta 25 MB.

El almacenamiento local de un contenedor Railway es efímero. Antes de guardar documentos en producción, monta un Volume en `/data` y conserva `DOCUMENT_STORAGE_PATH=/data/documents`, o espera a configurar el adaptador de Google Drive. El ID de carpeta por sí solo no basta: la cuenta OAuth también deberá recibir un scope de Drive y tener acceso a esa carpeta.

## Despliegue en Railway

El repositorio incluye `Dockerfile` y `railway.json`. Se crea una imagen con React compilado y FastAPI; ambos se sirven desde el mismo dominio, en el puerto indicado por Railway.

1. Crea un servicio PostgreSQL en Railway y enlázalo al servicio de AXON. Railway proporciona `DATABASE_URL` automáticamente.
2. Genera secretos nuevos y configura estas variables en el servicio:

```text
DATABASE_URL=<valor-proporcionado-por-railway>
SECRET_KEY=<secreto-largo>
TOKEN_ENCRYPTION_KEY=<clave-fernet>
GOOGLE_CLIENT_ID=<client-id>
GOOGLE_CLIENT_SECRET=<client-secret>
FRONTEND_URL=https://tu-servicio.up.railway.app
GOOGLE_REDIRECT_URI=https://tu-servicio.up.railway.app/api/gmail/callback
MICROSOFT_CLIENT_ID=<application-client-id>
MICROSOFT_CLIENT_SECRET=<client-secret-value>
MICROSOFT_TENANT_ID=common
MICROSOFT_REDIRECT_URI=https://tu-servicio.up.railway.app/api/outlook/callback
DOCUMENT_STORAGE_PATH=/data/documents
CORS_ORIGINS=https://tu-servicio.up.railway.app
ADMIN_EMAIL=admin@tuempresa.com
ADMIN_PASSWORD=<contraseña-segura-de-produccion>
ALLOW_WEAK_ADMIN_PASSWORD=false
```

3. En Google Cloud, agrega la URI HTTPS anterior a las URI de redirección autorizadas del cliente OAuth.
4. Railway construirá el contenedor y ejecutará `/api/health`; el arranque también crea o actualiza el superadministrador a partir de `ADMIN_EMAIL` y `ADMIN_PASSWORD`.
5. Para uso público de Gmail, conserva o cambia el proyecto OAuth con el administrador de la empresa y completa la verificación requerida por Google.

En Railway monta un Volume en `/data` antes de guardar cargas; de lo contrario, los archivos del contenedor pueden perderse al redeploy. No subas `.env`; `.env.example` es solamente la plantilla.

## Verificación

```powershell
npm run build
$env:PYTHONPATH = "$PWD\backend"
python -m compileall backend\app
```

El organizador es deliberadamente conservador: clasifica por asunto, fragmento y presencia de adjuntos. No sustituye una revisión humana y se debe calibrar con ejemplos reales antes de usarlo como flujo operativo.