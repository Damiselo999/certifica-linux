#!/bin/sh
# Punto de entrada POSIX: no requiere sudo ni cambia el Java del sistema.
set -eu
if ! command -v python3 >/dev/null 2>&1; then
    echo 'Falta Python 3. Instálalo con el gestor de paquetes de tu distribución.' >&2
    exit 1
fi
CERTIFICA_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec python3 "$CERTIFICA_DIR/lib/certifica_linux.py" "$@"
