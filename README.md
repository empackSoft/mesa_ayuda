# Mesa de Ayuda EmPack — Manual de programador

Sistema de tickets de soporte de EmPack. Este manual explica cómo prepararlo, arrancarlo y mantenerlo, tanto en una PC como en un servidor nuevo.

- **Producción:** https://empacksoporte.mx/mesa_ayuda
- **Código:** GitHub, repositorio `empackSoft/mesa_ayuda`, rama `main`
- **Manuales de uso** (usuario, soporte y administrador): carpeta `documentacion/`, fuera del repositorio

**¿Qué necesitas hacer?**

| Situación | Ve a |
|---|---|
| Trabajar en el código desde una PC nueva | Secciones 2, 3 y 4 |
| Mudar el sistema a otro servidor, con sus datos | Secciones 5 y 6 (opción A) |
| Montarlo desde cero, sin datos | Secciones 5 y 6 (opción B) |
| Publicar un cambio | Sección 7 |
| Restaurar un respaldo | Sección 8 |
| Algo falla | Sección 10 |

## 1. Cómo está armado

| Parte | Tecnología | Dónde está |
|---|---|---|
| Página (frontend) | Vue 3, Vite, Vuetify 4, Pinia | `frontend/` |
| API (backend) | Python 3.11, FastAPI, SQLAlchemy 2.0 | `backend/app/` |
| Base de datos | PostgreSQL 15 | Volumen de Docker `vol_mesa_final` |
| Límite de intentos de inicio de sesión | Redis 7 | Contenedor `redis` |
| Servidor web interno | Nginx | `nginx/` |
| Entrada desde internet | Apache de DirectAdmin, con https | Solo en el servidor |

Todo corre en cuatro contenedores de Docker: `nginx`, `backend`, `postgres` y `redis`. Así viaja una petición:

```text
Navegador -> https -> Apache (DirectAdmin) -> 127.0.0.1:8080 -> nginx
                                                                 |- /mesa_ayuda/      página ya compilada
                                                                 `- /mesa_ayuda/api/  backend -> postgres, redis
```

Carpetas principales:

```text
mesa_ayuda/
|- docker-compose.yml      los 4 contenedores y sus topes de memoria
|- .env                    contraseñas y ajustes (no está en git)
|- .env.example            plantilla del .env
|- backend/app/
|  |- main.py              arranque, creación de tablas y cambios de esquema
|  |- routers/             direcciones de la API (solo reciben y responden)
|  |- services/            toda la lógica de negocio
|  |- models/              tablas
|  |- schemas/             validación de datos
|  |- scripts/             tareas manuales (primer admin, importaciones)
|  |- test/                pruebas
|  `- uploads/             archivos adjuntos (no están en git)
|- frontend/src/           views/, components/, stores/, utils/
|- nginx/                  configuración y compilación de la página
`- scripts/                respaldos y despliegue
```

## 2. Requisitos previos

### En tu PC

| Programa | Para qué | Cómo revisar |
|---|---|---|
| Git (en Windows incluye Git Bash) | Código y conexión SSH | `git --version` |
| Docker Desktop | Correr todo el sistema | `docker compose version` |
| Node.js 24 | Solo para cambiar la página | `node -v` |

No hace falta instalar Python, PostgreSQL ni Redis: van dentro de los contenedores. Las librerías tampoco se instalan a mano: Docker lee `backend/requirements.txt` y `frontend/package-lock.json` al construir.

### Accesos que debes pedir

- Cuenta de GitHub con permiso en el repositorio `empackSoft/mesa_ayuda`.
- Acceso SSH al servidor y al panel del proveedor (Neubox).
- Los valores del `.env`: pídelos a Sistemas. No se mandan por correo ni por chat.
- El respaldo más reciente, si vas a mover los datos.

## 3. GitHub y SSH

Los comandos de esta sección se corren en **Git Bash**. En la PC de Sistemas, el antivirus ESET bloquea el SSH propio de Windows.

### 3.1 Llave para GitHub

1. Crea la llave. Ponle contraseña cuando la pida:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519_github_mesa -C "mesa-ayuda-TU-EQUIPO"
cat ~/.ssh/id_ed25519_github_mesa.pub
```

2. Copia el texto que muestra el segundo comando. En GitHub entra a **Settings > SSH and GPG keys > New SSH key** y pégalo.
3. Agrega esto al archivo `~/.ssh/config`:

```text
Host github.com-mesa-ayuda
    HostName github.com
    User git
    IdentityFile ~/.ssh/id_ed25519_github_mesa
    IdentitiesOnly yes
```

4. Prueba la conexión. Debe saludarte con tu usuario:

```bash
ssh -T git@github.com-mesa-ayuda
```

### 3.2 Llave para el servidor

1. Crea otra llave, distinta de la de GitHub:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519_vps_mesa -C "TU-EQUIPO"
```

2. Agrega el contenido de `~/.ssh/id_ed25519_vps_mesa.pub` al archivo `/root/.ssh/authorized_keys` del servidor, desde una sesión ya abierta o desde la consola del panel de Neubox.
3. Agrega el acceso a `~/.ssh/config`:

```text
Host vps-mesa
    HostName IP_DEL_SERVIDOR
    User root
    IdentityFile ~/.ssh/id_ed25519_vps_mesa
    IdentitiesOnly yes
    ServerAliveInterval 60
```

4. Entra con `ssh vps-mesa`. En el servidor actual también pide el código de Google Authenticator.

### 3.3 Accesos del servidor actual

| Comando | Usuario | Qué permite |
|---|---|---|
| `ssh vps-mesa` | root | Todo. Pide llave y código del celular |
| `ssh vps-deploy status` | deploy | Solo `status`, `logs`, `deploy` y `test` |
| `ssh vps-respaldo list` | respaldo | Solo listar y descargar respaldos |

> Después de varios intentos fallidos, el servidor bloquea tu IP unos 15 minutos ("Not allowed at this time"). Espera sin reintentar. Si te quedas fuera, entra por la consola del panel de Neubox.

## 4. Arrancar en tu PC

1. Descarga el código:

```bash
git clone git@github.com-mesa-ayuda:empackSoft/mesa_ayuda.git
cd mesa_ayuda
```

2. Crea el `.env` y llénalo (la sección 9 explica cada valor):

```bash
cp .env.example .env
```

3. Con Docker Desktop abierto, construye y arranca. La primera vez tarda varios minutos:

```bash
docker compose up -d --build
docker compose ps
```

4. Los cuatro contenedores deben decir `Up`, y `postgres` además `healthy`. Las tablas se crean solas.
5. Crea tu administrador. La contraseña se pide en pantalla:

```bash
docker compose exec -it backend python scripts/set_password.py tu.correo@empack.com.mx --admin "Tu Nombre"
```

6. Abre http://localhost:8080/mesa_ayuda y entra.

> En Git Bash, si `exec -it` responde "the input device is not a TTY", pon `winpty` antes del comando o usa PowerShell.

Para probar con un usuario de cada rol (solo en tu PC, la contraseña es conocida):

```bash
docker compose exec backend python -m test.seed_test_users
```

### Trabajar en el código

El código viaja **dentro** de las imágenes: `docker compose restart` no toma los cambios. Usa el comando según lo que cambiaste:

| Cambiaste | Corre |
|---|---|
| Backend o `requirements.txt` | `docker compose up -d --build backend` |
| Frontend o `nginx/` | `docker compose up -d --build nginx` |
| `.env` | `docker compose up -d` |

Para ver los cambios de la página al instante, con los contenedores arriba:

```bash
cd frontend
npm ci
npm run dev
```

Abre http://localhost:5173/mesa_ayuda/. La API la toma de los contenedores.

## 5. Preparar un servidor nuevo

El servidor actual usa AlmaLinux 9 con DirectAdmin. Corre todo como root.

### 5.1 Docker y Git

```bash
dnf -y remove podman buildah runc
dnf -y install git dnf-plugins-core
dnf config-manager --add-repo https://download.docker.com/linux/rhel/docker-ce.repo
dnf -y install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
systemctl enable --now docker
docker compose version
```

### 5.2 Descargar el código con una llave de solo lectura

1. En el servidor:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/github_mesa -N "" -C "vps-mesa-ayuda"
cat ~/.ssh/github_mesa.pub
```

2. En GitHub, dentro del repositorio: **Settings > Deploy keys > Add deploy key**. Pega la llave y deja apagado "Allow write access".
3. En el servidor, agrega a `~/.ssh/config`:

```text
Host github.com-mesa-ayuda
    HostName github.com
    User git
    IdentityFile ~/.ssh/github_mesa
    IdentitiesOnly yes
```

4. Descarga el proyecto en esta ruta exacta, porque los scripts de despliegue la usan:

```bash
git clone git@github.com-mesa-ayuda:empackSoft/mesa_ayuda.git /opt/mesa_ayuda
cd /opt/mesa_ayuda
```

### 5.3 Crear el .env

```bash
cp .env.example .env
chmod 600 .env
openssl rand -hex 32      # valor para JWT_SECRET_KEY
nano .env
```

En un servidor, revisa estos cuatro puntos:

- `ENABLE_DOCS=false`
- Borra la línea `COOKIE_SECURE`: solo es para http en Local.
- `FRONTEND_URL` con el dominio real y https.
- Deja `NOTIFICATIONS_ENABLED=false` hasta terminar las pruebas, para no mandar correos reales.

### 5.4 Publicar con Apache (DirectAdmin)

Nginx solo escucha dentro del servidor, en `127.0.0.1:8080`. Apache recibe el dominio y le pasa `/mesa_ayuda/`.

En DirectAdmin: **Server Manager > Custom HTTPD Configurations > el dominio**. Agrega lo siguiente y guarda:

```text
ProxyPreserveHost On
ProxyPass        /mesa_ayuda/ http://127.0.0.1:8080/mesa_ayuda/
ProxyPassReverse /mesa_ayuda/ http://127.0.0.1:8080/mesa_ayuda/
RedirectMatch 301 ^/mesa_ayuda$ /mesa_ayuda/
```

Si mudas el servidor, copia mejor el bloque que ya funciona en el anterior. El dominio necesita certificado https: sin él, la sesión no se guarda.

```bash
httpd -t && systemctl reload httpd
```

## 6. Arrancar en el servidor

### Opción A: con los datos del servidor anterior

Necesitas dos archivos del mismo respaldo: `mesa_db_FECHA.sql.gz` (base) y `uploads_FECHA.tar.gz` (adjuntos). Están en `/opt/mesa_ayuda/backups/` del servidor anterior y, como copia, en `respaldos_vps/` en la PC de Sistemas.

1. Avisa a los usuarios y genera un respaldo final. Detener `nginx` evita tickets nuevos que se quedarían atrás:

```bash
cd /opt/mesa_ayuda              # servidor ANTERIOR
docker compose stop nginx
bash scripts/backup.sh
```

2. Pasa los dos archivos con `scp` a `/opt/mesa_ayuda/backups/` del servidor nuevo (créala con `mkdir -p`).
3. En el servidor nuevo, arranca **solo la base**. Si el backend arranca antes, crea sus tablas y la restauración choca con ellas:

```bash
cd /opt/mesa_ayuda              # servidor NUEVO
docker compose up -d postgres
docker compose ps               # espera a que diga healthy
```

4. Restaura la base y los adjuntos. Cambia `FECHA` por la de tus archivos:

```bash
gunzip -c backups/mesa_db_FECHA.sql.gz | docker compose exec -T postgres psql -q -v ON_ERROR_STOP=1 -U admin_mesa -d mesa_db
tar -xzf backups/uploads_FECHA.tar.gz -C backend/app
```

5. Arranca todo:

```bash
docker compose up -d --build
```

Los usuarios entran con su misma contraseña. Si cambiaste `JWT_SECRET_KEY`, solo tendrán que iniciar sesión otra vez.

### Opción B: desde cero, sin datos

1. Arranca y crea el primer administrador:

```bash
cd /opt/mesa_ayuda
docker compose up -d --build
docker compose exec -it backend python scripts/set_password.py correo@empack.com.mx --admin "Nombre Apellido"
```

2. Entra y captura lo que el sistema no trae, en este orden:
   - **Catálogos > Ubicaciones** y **Categorías** con sus subcategorías. Empiezan vacías.
   - **Catálogos > Grupos de aviso.** Vienen con correos de Sistemas: revisa que sigan vigentes.
   - **Usuarios.** Cada uno necesita ubicación y departamento. Los departamentos ya vienen cargados.
   - En Usuarios, activa **Puede autorizar tickets** y la **Supervisión** a quien corresponda.

### Revisar que quedó bien

```bash
docker compose ps
docker compose logs backend --tail 30     # debe decir "Application startup complete"
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8080/mesa_ayuda/      # 200
curl -s -o /dev/null -w "%{http_code}\n" https://empacksoporte.mx/mesa_ayuda/   # 200
```

1. Inicia sesión, levanta un ticket con un adjunto y ábrelo desde otra cuenta.
2. Prueba el correo. Muestra la conversación con el servidor SMTP:

```bash
docker compose exec backend python -m test.test_email tu.correo@empack.com.mx
```

3. Cuando llegue, pon `NOTIFICATIONS_ENABLED=true`, revisa que `EMAIL_TEST_RECIPIENT` esté vacío y corre `docker compose up -d`.
4. Programa los respaldos (sección 8) e instala el usuario de despliegue (sección 7).

### Si cambia la IP o el dominio

- **IP:** actualiza el registro A del dominio, el SPF y el DNS inverso (PTR, se pide al proveedor). Cambia también `HostName` en `~/.ssh/config` de cada PC.
- **Dominio:** cambia `FRONTEND_URL` en el `.env` y los datos `SMTP_*` si cambia el correo.
- **Ruta `/mesa_ayuda`:** está escrita en `frontend/vite.config.js`, `nginx/default.conf`, `backend/app/main.py` y en la cookie de sesión. Conviene no cambiarla.

## 7. Publicar cambios

Flujo: probar en Local, commit y push, desplegar y revisar.

```bash
git add ARCHIVOS
git commit -m "feat(tickets): qué cambia"
git push
ssh vps-deploy deploy
ssh vps-deploy status
```

`deploy` respalda la base, baja el código, reconstruye backend y nginx, y revisa que el sitio responda. Si el respaldo falla, no actualiza nada.

Sin el usuario `deploy`, hazlo como root:

```bash
cd /opt/mesa_ayuda
bash scripts/backup.sh
git pull --ff-only
docker compose up -d --build backend nginx
```

### Instalar el usuario deploy en un servidor nuevo

1. En tu PC, crea su llave y copia la parte pública a `scripts/vps/deploy_key.pub`. Súbela al repositorio.

```bash
ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519_vps_deploy -C "deploy-mesa-ayuda"
```

2. En el servidor, como root:

```bash
cd /opt/mesa_ayuda && git pull && bash scripts/vps/instalar_deploy.sh
```

3. En tu PC, agrega a `~/.ssh/config` un acceso `vps-deploy` como el de la sección 3.2, con `User deploy` y esa llave.

Si cambias algo en `scripts/vps/`, vuelve a correr el instalador: el servidor usa una copia en `/usr/local/bin`.

### Regresar a una versión anterior

```bash
git revert COMMIT
git push
ssh vps-deploy deploy
```

Para deshacer también datos, restaura el respaldo previo, que queda en `/root/predeploy_FECHA.sql.gz`.

### Cambios en la base de datos

No hay Alembic. Al arrancar, `main.py` crea las **tablas** nuevas. Para agregar una **columna** a una tabla que ya existe, escribe en `main.py` un `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`: se ejecuta en cada arranque, así que debe poder repetirse sin daño.

## 8. Respaldos

| Qué | Cuándo | Dónde | Se conserva |
|---|---|---|---|
| `scripts/backup.sh` (base y adjuntos) | Diario, 12:00 a. m. | Servidor, `/opt/mesa_ayuda/backups/` | 14 días |
| `scripts/pull_backups.ps1` (copia fuera del servidor) | Cada 2 días, 10:30 a. m. | PC de Sistemas, `respaldos_vps/` | 30 días |
| Antes de cada `deploy` | Al desplegar | Servidor, `/root/predeploy_*.sql.gz` | Últimos 10 |

Programar el diario en un servidor nuevo, con `crontab -e`:

```text
0 0 * * * bash /opt/mesa_ayuda/scripts/backup.sh >> /var/log/mesa_ayuda_backup.log 2>&1
```

La copia a la PC corre con la tarea de Windows `RESPALDO_MESA_AYUDA_VPS` y el acceso `vps-respaldo`.

> El `.env` **no** está en los respaldos ni en git. Guarda una copia en un lugar seguro, como un gestor de contraseñas.

> En una mudanza, copia también del servidor anterior `/usr/local/bin/respaldo-mesa` y `/root/activar_2fa.sh`. No están en el repositorio y dan acceso a `vps-respaldo` y al código de Google Authenticator.

### Restaurar en un servidor que ya está en uso

**Esto reemplaza todos los datos actuales.** Haz primero un respaldo con `bash scripts/backup.sh`.

```bash
docker compose stop backend
docker compose exec postgres psql -U admin_mesa -d postgres -c "DROP DATABASE mesa_db" -c "CREATE DATABASE mesa_db"
gunzip -c backups/mesa_db_FECHA.sql.gz | docker compose exec -T postgres psql -q -v ON_ERROR_STOP=1 -U admin_mesa -d mesa_db
tar -xzf backups/uploads_FECHA.tar.gz -C backend/app
docker compose start backend
```

## 9. Variables del .env

| Variable | Qué es |
|---|---|
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Base, usuario y contraseña. Solo se aplican cuando la base se crea por primera vez |
| `DATABASE_URL` | Los mismos datos en una sola línea. El host es `postgres` |
| `JWT_SECRET_KEY` | Firma las sesiones. Obligatoria: sin ella cualquiera podría falsificarlas |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Opcional. Duración de la sesión; 60 si no se pone |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_USE_TLS` | Cuenta que envía los avisos |
| `NOTIFICATIONS_ENABLED` | `false` apaga todos los correos |
| `EMAIL_TEST_RECIPIENT` | Con un correo, todos los avisos llegan solo ahí. Vacío en producción |
| `FRONTEND_URL` | Dirección que se usa en los links de los correos |
| `ENABLE_DOCS` | `true` muestra la documentación de la API en `/mesa_ayuda/api/docs`. `false` en producción |
| `COOKIE_SECURE` | `false` solo en Local. No ponerla en producción |

Usa contraseñas de solo letras y números. El signo `$`, la ñ y los acentos causan errores. Después de editar el archivo corre `docker compose up -d`; `restart` no lo vuelve a leer.

## 10. Operación y problemas comunes

```bash
docker compose ps                          # estado
docker compose logs backend --tail 100 -f  # ver qué pasa en vivo
docker compose restart backend             # reiniciar un servicio
docker compose down                        # apagar; los datos se conservan
```

> **Nunca** uses `docker compose down -v` en producción: la `-v` borra la base de datos.

| Síntoma | Causa probable | Solución |
|---|---|---|
| Un cambio de código no se ve | El código va dentro de la imagen | `docker compose up -d --build backend` o `nginx` |
| Un cambio del `.env` no se aplica | `restart` no lo relee | `docker compose up -d` |
| Error 502 después de actualizar | Nginx guardó la dirección anterior del backend | `docker compose restart nginx` |
| Error 503 | Más de 100 peticiones a la vez, o Apache no llega a Docker | Revisa `docker compose ps` y que el puerto 8080 responda |
| Inicia sesión y regresa al login | Sitio en http sin `COOKIE_SECURE=false` | Usa https. En Local, agrega la variable |
| El backend no conecta a la base | La contraseña cambió en el `.env` después de crear la base | Cámbiala también con `ALTER USER admin_mesa PASSWORD '...'` |
| Correo con error 535 | Contraseña SMTP incorrecta | Corrígela. No insistas: el firewall puede bloquear la IP |
| Error de certificado al enviar correo | `SMTP_HOST` no coincide con el certificado | Usa el nombre que aparece en el certificado del servidor de correo |
| `iptables: No chain/target/match` al arrancar | El firewall borró las reglas de Docker | `systemctl restart docker` y luego `docker compose up -d` |
| Sitio caído con los contenedores bien | Apache no arrancó | `httpd -t` y `systemctl status httpd` |
| "Demasiados intentos fallidos" al iniciar sesión | 5 intentos fallidos | Espera 15 minutos o restablece la contraseña |

### Scripts

| Script | Para qué |
|---|---|
| `scripts/set_password.py CORREO` | Asignar contraseña desde la terminal. Con `--admin "Nombre"` crea un administrador |
| `scripts/import_legacy.py` | Importar los tickets del sistema anterior (PHP) |
| `scripts/import_email_tickets.py` | Cargar tickets que llegaron por correo |
| `scripts/normalize_emails.py` | Unificar los correos a `@empack.com.mx` |

Se corren así: `docker compose exec -it backend python scripts/NOMBRE.py`. El inicio de cada archivo explica sus opciones.

### Pruebas

No mandan correos y borran los datos que crean:

```bash
docker compose exec backend pip install -q httpx2
docker compose exec backend python test/test_menciones.py      # 53/53
docker compose exec backend python test/test_supervision.py    # 36/36
```

En el servidor: `ssh vps-deploy test`. La librería `httpx2` se pierde al reconstruir el contenedor.

## 11. Reglas del proyecto

- **Router, Service, Model.** La lógica va en `services/`; los routers solo reciben y responden.
- El backend devuelve datos crudos (`open`, `in_progress`); la página los traduce en `frontend/src/utils/labels.js`.
- Por auditoría no se borran ni editan tickets, comentarios ni archivos. Cada acción se registra en `ticket_history`.
- Los permisos se revisan siempre en el backend, aunque la página oculte el botón.
- Solo librerías con licencia MIT o similar. PrimeVue 5, por ejemplo, es de pago.
- Un solo correo por evento. Las reglas de a quién avisar están en `services/ticketNotifyService.py`.
- Si agregas una pantalla, agrega su visita guiada en `frontend/src/utils/tour.js` y marca sus elementos con `data-tour`.
