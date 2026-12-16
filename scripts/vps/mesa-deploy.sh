#!/bin/bash
# Comandos permitidos al usuario "deploy" (llave sin root ni código del iPhone).
# Se instala en /usr/local/bin/mesa-deploy (de root) y deploy lo corre con sudo.
# Solo acepta estas palabras; no ejecuta nada que venga del cliente.
#   status                      estado de Docker, código, disco y servicios
#   logs [backend|nginx|postgres]   últimas 200 líneas
#   deploy                      respaldo de la base -> git pull -> rebuild backend y nginx
#   test                        pruebas automáticas (no mandan correos, borran sus datos)
set -u
set -f
cd /opt/mesa_ayuda || exit 1
cmd="${1:-}"
arg="${2:-}"
echo "$(date '+%F %T') ${SUDO_USER:-?} $cmd $arg" >> /var/log/mesa-deploy.log

case "$cmd" in
  status)
    git log --oneline -3
    git status --short
    docker compose ps
    df -h / | tail -1
    free -m | head -2
    echo "httpd: $(systemctl is-active httpd)  sshd: $(systemctl is-active sshd)"
    curl -s -o /dev/null -w "sitio local: %{http_code}\n" -m 10 http://127.0.0.1:8080/mesa_ayuda/
    ;;
  logs)
    svc="${arg:-backend}"
    case "$svc" in backend|nginx|postgres) ;; *) echo "Servicio no permitido: $svc"; exit 2 ;; esac
    docker compose logs --tail 200 "$svc" 2>&1
    ;;
  deploy)
    f="/root/predeploy_$(date +%F_%H%M%S).sql.gz"
    docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' | gzip > "$f"
    if [ "$(stat -c%s "$f" 2>/dev/null || echo 0)" -lt 1000 ]; then
      echo "El respaldo previo falló; no se actualiza nada."; rm -f "$f"; exit 3
    fi
    echo "Respaldo previo: $f ($(du -h "$f" | cut -f1))"
    ls -1t /root/predeploy_*.sql.gz | tail -n +11 | xargs -r rm -f   # guarda los últimos 10
    git pull --ff-only || { echo "git pull falló; no se reconstruye."; exit 4; }
    git log --oneline -1
    docker compose up -d --build backend nginx || exit 5
    for i in $(seq 1 45); do
      docker compose logs backend --tail 30 2>&1 | grep -q "Application startup complete" && break
      sleep 2
    done
    docker compose logs backend --tail 5 2>&1
    curl -s -o /dev/null -w "sitio local: %{http_code}\n" -m 10 http://127.0.0.1:8080/mesa_ayuda/
    ;;
  test)
    docker compose exec -T backend pip install -q httpx2 >/dev/null 2>&1
    for t in menciones supervision carga_usuarios carga_catalogos; do
      echo -n "$t: "
      docker compose exec -T backend python "test/test_$t.py" 2>/dev/null | tail -1
    done
    ;;
  *)
    echo "Uso: status | logs [backend|nginx|postgres] | deploy | test"
    exit 2
    ;;
esac
