#!/bin/bash
# Prüft eine frische Installation mit künstlichen Bildern. Nur für Testsysteme gedacht:
# Das Skript legt Bilder in /mnt/fotos ab und ändert die Konfiguration.
set -euo pipefail
cd "$(dirname "$0")/.."

fail() {
	echo "Fehler: $*" >&2
	exit 1
}

sudo systemd-analyze verify /etc/systemd/system/picstead{.service,-run.service,-run.timer}

photos=$(mktemp -d)
(cd backend && uv run --quiet --no-default-groups picstead testdata "$photos/test" \
	--count 20 --size 640 --no-heic)
sudo cp -a "$photos/test/fotos/." /mnt/fotos/
sudo chown -R picstead-run:picstead /mnt/fotos
sudo chmod -R u=rX,go= /mnt/fotos
sudo sed -i 's/^secure_cookies = true/secure_cookies = false/' /etc/picstead/config.toml

picstead run
printf 'test-passwort\ntest-passwort\n' | picstead user add anna 2>/dev/null
sudo systemctl start picstead.service
server=http://127.0.0.1:8420
curl -sS --fail --retry 20 --retry-delay 1 --retry-all-errors "$server/api/health"

cookies=$photos/cookies
curl -sS --fail -c "$cookies" -H 'X-Picstead: 1' -H 'Content-Type: application/json' \
	-d '{"name":"anna","password":"test-passwort"}' "$server/api/session"
curl -sS --fail -b "$cookies" "$server/api/overview" | grep -q '"state":"ok"' ||
	fail "Der Lauf ist in der App nicht angekommen."
curl -sS --fail -b "$cookies" "$server/api/search?q=hallstatt" | grep -q '"total":[1-9]' ||
	fail "Die Suche findet nichts."

# Dieselben Grenzen wie der Lauf, aber mit einem Programm, das sie zu überschreiten versucht.
probe=/opt/picstead/probe.py
override=/run/systemd/system/picstead-run.service.d
sudo tee "$probe" >/dev/null <<'PYTHON'
import os
import socket


def refused(action):
    try:
        action()
    except OSError:
        return True
    return False


assert os.listdir("/mnt/fotos")
assert refused(lambda: open("/mnt/fotos/neu", "w"))
assert refused(lambda: os.listdir("/var/lib/picstead/service"))
assert refused(lambda: socket.socket(socket.AF_INET))
PYTHON
sudo mkdir -p "$override"
printf '[Service]\nExecStart=\nExecStart=/usr/bin/python3 %s\n' "$probe" |
	sudo tee "$override/test.conf" >/dev/null
sudo systemctl daemon-reload
sudo systemctl start picstead-run.service || fail "Der Lauf hat zu viele Rechte."
sudo rm -r "$override" "$probe"
sudo systemctl daemon-reload
if sudo -u picstead-service ls /mnt/fotos/gemeinsam >/dev/null 2>&1; then
	fail "Der Dienst kann die Fotos lesen."
fi
echo "Alles in Ordnung."
