# Primera prueba en Ubuntu 24.04 LTS

Este procedimiento presupone una VM que el propietario decida crear. El instalador configura Linux dentro de ella. No llama a Google Cloud ni activa APIs. Antes de crearla comprueba créditos, vencimiento, cuota y región en tu cuenta. Una VM detenida puede seguir generando costes por disco o IP reservada; un aviso de presupuesto no impone un límite.

1. Cuando decidas iniciar la prueba, elige Compute Engine, Ubuntu 24.04 LTS, por ejemplo e2-standard-4 (4 vCPU, 16 GB), disco persistente de 50 GB y sin GPU. Conserva el disco si deseas retener la biblioteca. Permite SSH desde tu dirección o mediante IAP. Mantén cerrado el puerto 3000 en el firewall.
2. Entra por SSH, instala Git si falta y ejecuta lo siguiente con una cuenta que tenga acceso al repositorio.

```sh
sudo apt-get update && sudo apt-get install -y git
git clone --branch main https://github.com/imcamilo07/Clip-VOD-AI.git
cd Clip-VOD-AI
sudo bash deploy/install.sh
```

El instalador crea un usuario de servicio sin shell, instala Python 3.12 de Ubuntu en un entorno virtual, paquetes fijados en deploy/requirements-vm.txt y el FFmpeg de la distribución. Inicia el panel en loopback. Los tres servicios escriben en el diario de systemd y tienen límites de CPU y RAM. La configuración inicial permite pruebas sin credenciales.

3. Genera una muestra de diez segundos dentro de la VM y ejecuta un lote.

```sh
sudo -u clipvod ffmpeg -n -v error -f lavfi -i testsrc2=size=320x180:rate=24:duration=10 -c:v libx264 /var/lib/clipvod/autorizados/00000000-0000-4000-8000-000000000001.mp4
sudo systemctl start clipvod-batch
sudo journalctl -u clipvod-batch -n 40 --no-pager
```

4. Desde una terminal de tu ordenador, abre un túnel. Sustituye NOMBRE_VM y ZONA. Mantén esa terminal abierta mientras usas el panel. Un navegador en otro dispositivo también puede usar un túnel SSH propio. Cerrar el túnel termina el acceso de ese dispositivo; el worker continúa.

```sh
gcloud compute ssh NOMBRE_VM --zone=ZONA -- -N -L 3000:127.0.0.1:3000
```

Abre http://127.0.0.1:3000 y reproduce el corte pendiente. Para datos reales entrega archivos completos mediante movimiento atómico a /var/lib/clipvod/autorizados con permisos de lectura para clipvod. El archivo de configuración se edita con `sudoedit /etc/clipvod.env`. Para sondear Kick selecciona DISCOVERY=kick y añade credenciales de lectura. Si cambia la configuración, reinicia el monitor.

5. Para trabajar mientras tu PC está apagado, inicia `sudo systemctl enable --now clipvod-monitor`. El monitor retoma el examen de la entrada tras reiniciar la VM. Para detenerlo y quitar el arranque automático usa `sudo systemctl disable --now clipvod-monitor`. Puedes arrancar o parar el panel con `sudo systemctl start clipvod-panel` o `sudo systemctl stop clipvod-panel`. El lote es una alternativa al monitor. Detén el monitor antes de iniciar un lote con apagado automático.

6. Para **apagar la VM al terminar un lote correctamente**, configura una sola vez `sudo systemctl edit clipvod-batch` con estas líneas y arranca el lote. Esta opción está desactivada de fábrica. Incluso un lote vacío puede terminar correctamente y apagar la VM. Para desactivarla elimina esas líneas del override y ejecuta `sudo systemctl daemon-reload`. Comprueba el estado detenido en la consola de Compute Engine. Arrancar y detener la VM se controla desde esa consola.

```ini
[Unit]
SuccessAction=poweroff
```

## Persistencia y diagnóstico

Conserva /var/lib/clipvod en disco persistente. Ahí residen clips.sqlite, MP4, datos de reanudación y originales autorizados. Comprueba el espacio con `df -h /var/lib/clipvod`; 50 GB pueden resultar insuficientes para grabaciones largas. Para copiar la biblioteca de forma consistente, detén panel y worker antes de hacer una copia del directorio o una instantánea del disco. Los ZIP de referencia también deben conservarse.

Consulta `journalctl -u clipvod-monitor -f` para seguir el análisis y `systemctl status clipvod-batch` para el último lote. Para actualizar detén los servicios activos, ejecuta `git pull --ff-only`, repite el instalador y reactiva el monitor si lo usabas. Reinstalar conserva los datos y /etc/clipvod.env. El autoapagado y el arranque systemd se deben validar en la VM elegida. En Codex se prueba la lógica con archivos de muestra.

Para una emisión en curso, una fuente autorizada puede entregar segmentos ya cerrados en `autorizados/<UUID-de-la-sesión>/<segundo-inicial>.mp4`. Usa un nombre temporal mientras se escribe y renómbralo al terminar. El monitor analiza cada segmento disponible en el siguiente sondeo. Los intervalos del clip son relativos a ese archivo. La fuente que proporciona los bytes y la continuidad entre segmentos se deben verificar con el proveedor autorizado. Una edición posterior del VOD completo puede volver a proponer escenas presentes en segmentos con bytes diferentes.

FFmpeg elimina al salir sus temporales de renderizado. Si se corta la alimentación y quedan restos, detén panel, lote y monitor y ejecuta `sudo find /var/lib/clipvod/biblioteca -maxdepth 1 -type f -name '.clipvod-render-*.mp4' -delete`. Conserva la base SQLite para reanudar el trabajo.

### Credenciales para la primera prueba real de Westcol

1. En tu propia cuenta de Kick activa 2FA y registra una aplicación en [Settings → Developer](https://kick.com/settings/developer). Obtén **Client ID** y **Client Secret**. El worker usa el flujo de aplicación OAuth `client_credentials`; no requiere iniciar sesión como Westcol. Si optas por un token ya emitido, debe admitir lectura del canal (`channel:read` para un token con scopes).
2. En la VM, abre `sudoedit /etc/clipvod.env` y configura `DISCOVERY=kick`, `KICK_CLIENT_ID` y `KICK_CLIENT_SECRET`. Como alternativa, configura `KICK_ACCESS_TOKEN`; tiene prioridad sobre el par de aplicación. Mantén el archivo con permisos 0600. No envíes los valores al chat ni los guardes en Git.
3. Con el monitor detenido y el apagado de lote desactivado, inicia `sudo systemctl start clipvod-batch` y consulta `sudo journalctl -u clipvod-batch -n 50 --no-pager`. Busca la respuesta específica del canal (en directo con hora de inicio, o fuera de línea). La página de grabaciones se consulta por separado y puede fallar con 403 aun con una consulta de canal correcta. Un 401 requiere revisar el token; un 403 requiere distinguir el catálogo web del endpoint que denegó acceso.
4. Para comprobar la selección de vídeo consigue también una **grabación de Westcol con autorización para procesarla**, su UUID de VOD o una entrega autorizada de segmentos cerrados de una sesión. Deposítala en la entrada descrita arriba. Para medir la calidad editorial identifica una referencia del mismo directo. La credencial de la aplicación solo resuelve el acceso a metadatos.

[Alta oficial](https://github.com/KickEngineering/KickDevDocs/blob/main/getting-started/kick-apps-setup.md) · [OAuth de Kick](https://github.com/KickEngineering/KickDevDocs/blob/main/getting-started/generating-tokens-oauth2-flow.md)

## Diagnóstico sin iniciar servicios

Después de actualizar el instalador, ejecuta como el usuario del servicio:

```sh
sudo -u clipvod /opt/clipvod/venv/bin/python /opt/clipvod/diagnostico.py --vm
```

Comprueba las versiones de cálculo, módulos del proyecto, escritura SQLite y enlaces físicos en la biblioteca, espacio libre, codificación H.264/AAC, ffprobe, análisis de escenas, unidades systemd y permisos de entrada. Para el perfil completo instala OCR español y ASR:

```sh
sudo apt-get install -y tesseract-ocr tesseract-ocr-spa
sudo /opt/clipvod/venv/bin/pip install -r /opt/clipvod/requirements-asr.txt
sudo -u clipvod /opt/clipvod/venv/bin/python /opt/clipvod/diagnostico.py --vm --completo --modelo /ruta/al/modelo
```

El código de salida es distinto de cero si falla un requisito del perfil elegido. Ejecuta el diagnóstico en la VM para verificar sus unidades reales y el modelo local. No consulta credenciales, crea infraestructura ni prueba el acceso remoto al canal.
