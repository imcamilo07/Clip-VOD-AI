#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $(id -u) == 0 ]] || { echo 'Ejecuta sudo bash deploy/install.sh' >&2; exit 1; }
. /etc/os-release
[[ "$ID" == ubuntu && "$VERSION_ID" == 24.04 ]] || { echo 'Instalador para Ubuntu 24.04 LTS' >&2; exit 1; }
apt-get update
apt-get install -y ffmpeg python3-venv
id clipvod >/dev/null 2>&1 || useradd --system --home-dir /var/lib/clipvod --shell /usr/sbin/nologin clipvod
install -d -m 0755 /opt/clipvod
install -d -o clipvod -g clipvod -m 0750 /var/lib/clipvod{,/biblioteca,/autorizados}
install -m 0644 clips.py kick.py importar.py enlaces.py referencias.py contexto.py editorial.py diagnostico.py informe.py montaje.py estudio.py lotes.py respaldo.py simular.py revision_escenas.py escenas.html categorias.json deploy/requirements-vm.txt deploy/requirements-asr.txt /opt/clipvod/
install -m 0755 deploy/worker.sh /opt/clipvod/
python3 -m venv /opt/clipvod/venv
/opt/clipvod/venv/bin/pip install -r deploy/requirements-vm.txt
if [[ ! -f /etc/clipvod.env ]]; then install -m 0600 deploy/clipvod.env.example /etc/clipvod.env; fi
install -m 0644 deploy/clipvod-*.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now clipvod-panel.service
systemctl restart clipvod-panel.service
