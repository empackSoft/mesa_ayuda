#!/bin/bash
# Crea o actualiza el usuario "deploy" (correr como root, una vez):
#   cd /opt/mesa_ayuda && git pull -q && bash scripts/vps/instalar_deploy.sh
# - Sin contraseña (bloqueada), entra solo con la llave de deploy_key.pub.
# - Esa llave solo puede correr /usr/local/bin/mesa-deploy (status, logs, deploy, test).
# - Los scripts se copian a /usr/local/bin (de root): un cambio en el repo no los modifica
#   hasta que root vuelva a correr este instalador.
set -euo pipefail
D="$(cd "$(dirname "$0")" && pwd)"
[ "$(id -u)" = 0 ] || { echo "Correr como root"; exit 1; }

id deploy >/dev/null 2>&1 || useradd -m -s /bin/bash -c "Despliegue mesa de ayuda" deploy
passwd -l deploy >/dev/null

install -o root -g root -m 755 "$D/mesa-deploy.sh" /usr/local/bin/mesa-deploy
install -o root -g root -m 755 "$D/mesa-deploy-ssh.sh" /usr/local/bin/mesa-deploy-ssh
touch /var/log/mesa-deploy.log && chmod 640 /var/log/mesa-deploy.log

tmp=$(mktemp)
echo 'deploy ALL=(root) NOPASSWD: /usr/local/bin/mesa-deploy' > "$tmp"
visudo -cqf "$tmp"
install -o root -g root -m 440 "$tmp" /etc/sudoers.d/mesa-deploy
rm -f "$tmp"

install -d -o deploy -g deploy -m 700 /home/deploy/.ssh
echo "restrict,command=\"/usr/local/bin/mesa-deploy-ssh\" $(cat "$D/deploy_key.pub")" > /home/deploy/.ssh/authorized_keys
chown deploy:deploy /home/deploy/.ssh/authorized_keys
chmod 600 /home/deploy/.ssh/authorized_keys

echo "--- sshd para deploy (debe decir: authenticationmethods any) ---"
sshd -T -C user=deploy,host=x,addr=1.2.3.4 | grep -E "^(authenticationmethods|allowusers|allowgroups)" || true
echo "LISTO: usuario deploy instalado"
