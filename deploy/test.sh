#!/bin/bash
# Prüft eine frische Installation mit künstlichen Bildern. Nur für Testsysteme gedacht:
# Das Skript legt Bilder in /mnt/fotos ab und ändert die Konfiguration.
set -euo pipefail
cd "$(dirname "$0")/.."

fail() {
	echo "Fehler: $*" >&2
	exit 1
}

sudo systemd-analyze verify /etc/systemd/system/picstead{.service,-run.service,-run.timer,-run.path}

photos=$(mktemp -d)
(cd backend && uv run --quiet --no-default-groups picstead testdata "$photos/test" \
	--count 20 --size 640 --no-heic)
if command -v ffmpeg >/dev/null; then
	# Ein Format, das kein Browser kennt. Der Lauf muss es umwandeln.
	film=$photos/test/fotos/gemeinsam/2001/20010203_Filmtest
	mkdir -p "$film"
	ffmpeg -v error -f lavfi -i testsrc=duration=2 -c:v mpeg4 "$film/alt.avi"
	touch -d 2020-01-01 "$film/alt.avi" # ganz neue Dateien wartet der Lauf noch ab
fi
sudo cp -a "$photos/test/fotos/." /mnt/fotos/
sudo chown -R picstead-run:picstead /mnt/fotos
sudo chmod -R ug=rX,o= /mnt/fotos
sudo sed -i 's/^secure_cookies = true/secure_cookies = false/' /etc/picstead/config.toml
sudo sed -i 's|^# log_copy = |log_copy = |' /etc/picstead/config.toml
sudo sed -i '/^\[faces\]/,/^enabled/s/^enabled = false/enabled = true/' /etc/picstead/config.toml

picstead models
picstead run
# So, als kämen die Bilder aus einem Backup zurück. Der Dienst zeigt das Ergebnis.
sudo cp -a /mnt/fotos /mnt/probe
picstead check-backup /mnt/probe
sudo -u picstead-service grep -q '"missing": 0' /var/lib/picstead/library/restore-test.json ||
	fail "Der Dienst kann das Ergebnis der Probe-Rücksicherung nicht lesen."
sudo journalctl -u picstead-run | grep -q ' faces in ' || fail "Der Lauf hat keine Gesichter gesucht."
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

# Der Dienst liest Originale, darf sie aber nicht ändern.
first() {
	curl -sS --fail -b "$cookies" "$server/api/search?q=$1&media=$2" |
		python3 -c 'import json, sys; print(json.load(sys.stdin)["photos"][0][0])'
}
photo=$(first hallstatt image)
curl -sS --fail -b "$cookies" -o /dev/null "$server/api/photos/$photo/original" ||
	fail "Der Dienst liefert das Original nicht."
curl -sS --fail -b "$cookies" -o /dev/null "$server/api/photos/$photo/file" ||
	fail "Der Dienst gibt die Originaldatei nicht heraus."
curl -sS --fail -b "$cookies" "$server/api/photos/$photo/info" | grep -q '"metadata":\[\[' ||
	fail "Der Dienst kann die Metadaten nicht lesen."
curl -sS --fail -b "$cookies" "$server/api/towns?q=hallstatt" | grep -q '"id":' ||
	fail "Der Dienst kann die Ortsliste nicht lesen."
if command -v ffmpeg >/dev/null; then
	video=$(first filmtest video)
	curl -sS --fail -b "$cookies" -r 4-7 "$server/api/photos/$video/original" | grep -q ftyp ||
		fail "Das alte Video wurde nicht umgewandelt."
fi

# Verwaltung: ein neuer Speicherort, den ein Lauf aus der App heraus einliest.
send() {
	curl -sS --fail -b "$cookies" -H 'X-Picstead: 1' -H 'Content-Type: application/json' \
		-d "$2" "$server/api/admin/$1"
}
sudo cp -a /mnt/fotos/gemeinsam /mnt/fotos/zweitkopie
sudo chown -R picstead-run:picstead /mnt/fotos/zweitkopie
sudo systemctl start picstead-run.path
send unlock '{"password":"test-passwort"}'
send areas '{"name":"Zweitkopie","path":"/mnt/fotos/zweitkopie","members":["anna"]}'
if send areas '{"name":"Falsch","path":"/var/lib/picstead","members":["anna"]}' 2>/dev/null; then
	fail "Die App kann beliebige Ordner einlesen."
fi
send run ''
for _ in $(seq 90); do
	if curl -sS --fail -b "$cookies" "$server/api/overview" |
		python3 -c 'import json, sys; sys.exit(not json.load(sys.stdin)["areas"][-1]["images"])'; then
		found=yes
		break
	fi
	sleep 1
done
[ "${found:-}" = yes ] || fail "Der Lauf aus der App hat den neuen Speicherort nicht eingelesen."
curl -sS --fail -b "$cookies" "$server/api/admin/run" | grep -q 'The run has started' ||
	fail "Das Protokoll des Laufs fehlt in der App."
while [ "$(systemctl is-active picstead-run.service)" = activating ]; do sleep 1; done

# Einsortieren: Ohne Freigabe geht es nicht, ohne Schreibrecht wartet der Auftrag.
sorting() { curl -sS --fail -b "$cookies" "$server/api/sorting"; }
field() { python3 -c "import json, sys; print(json.load(sys.stdin)$1)"; }
confirm() {
	curl -sS --fail -b "$cookies" -H 'X-Picstead: 1' -H 'Content-Type: application/json' \
		-d "{\"id\":\"$(printf '%032d' 7)\",\"area\":\"gemeinsam\",\"digest\":\"$1\"}" "$server/api/sorting"
}
if confirm x 2>/dev/null; then fail "Einsortieren geht ohne Freigabe."; fi
printf '\n[sorting]\nareas = ["gemeinsam"]\n' | sudo tee -a /etc/picstead/config.toml >/dev/null
sudo systemctl restart picstead.service
curl -sS --fail --retry 20 --retry-delay 1 --retry-all-errors "$server/api/health"
contents() { sudo find /mnt/fotos/gemeinsam -type f -exec sha256sum {} + | cut -d' ' -f1 | sort | sha256sum; }
before=$(contents)
confirm "$(sorting | field '["open"]["gemeinsam"]["digest"]')"
picstead run
[ "$(sorting | field '["requests"][0]["blocked"]')" = read-only ] ||
	fail "Der Lauf hat ohne Schreibrecht verschoben oder den Grund nicht genannt."
writable=/run/systemd/system/picstead-run.service.d
sudo mkdir -p "$writable"
printf '[Service]\nReadWritePaths=/mnt/fotos/gemeinsam\n' | sudo tee "$writable/sorting.conf" >/dev/null
sudo chmod -R u+w /mnt/fotos/gemeinsam
sudo systemctl daemon-reload
picstead run
[ "$(sorting | field '["requests"][0]["moved"]')" -gt 0 ] || fail "Nichts wurde einsortiert."
[ "$(contents)" = "$before" ] || fail "Beim Einsortieren haben sich Dateien verändert."
sudo rm -r "$writable"
sudo systemctl daemon-reload

# Handangaben landen in der Kopie, auch wenn der Ordner erst nach dem Start verbunden wird.
sudo mount -t tmpfs -o "uid=$(id -u picstead-service),mode=0700" tmpfs /mnt/handangaben
curl -sS --fail -b "$cookies" -H 'X-Picstead: 1' -H 'Content-Type: application/json' \
	-d "{\"id\":\"$(printf '%032d' 1)\",\"photo\":\"$photo\",\"field\":\"favorite\",\"value\":1}" \
	"$server/api/changes"
for _ in $(seq 90); do
	copy=$(sudo find /mnt/handangaben -name 'changes-*.db')
	[ -z "$copy" ] || break
	sleep 1
done
[ -n "$copy" ] || fail "Die Handangaben wurden nicht kopiert."
sudo umount /mnt/handangaben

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
assert open("/var/lib/picstead/settings/areas.json").read()
assert refused(lambda: open("/var/lib/picstead/settings/neu", "w"))
assert refused(lambda: socket.socket(socket.AF_INET))
PYTHON
sudo mkdir -p "$override"
printf '[Service]\nExecStart=\nExecStart=/usr/bin/python3 %s\n' "$probe" |
	sudo tee "$override/test.conf" >/dev/null
sudo systemctl daemon-reload
sudo systemctl start picstead-run.service || fail "Der Lauf hat zu viele Rechte."
sudo rm -r "$override" "$probe"
sudo systemctl daemon-reload
if sudo -u picstead-service touch /mnt/fotos/gemeinsam/neu 2>/dev/null; then
	fail "Der Dienst kann Fotos ändern."
fi
echo "Alles in Ordnung."
