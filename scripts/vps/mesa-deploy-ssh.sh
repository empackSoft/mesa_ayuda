#!/bin/bash
# Comando forzado en authorized_keys del usuario deploy: pasa solo las palabras pedidas al script de root.
set -f
exec sudo -n /usr/local/bin/mesa-deploy $SSH_ORIGINAL_COMMAND
