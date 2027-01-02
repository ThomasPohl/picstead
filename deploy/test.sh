#!/bin/bash
# Checks a fresh installation with artificial photos. Only meant for test systems:
# The script puts photos into /mnt/photos and changes the configuration.
set -euo pipefail
cd "$(dirname "$0")/.."

fail() {
	echo "Error: $*" >&2
	exit 1
}

sudo systemd-analyze verify /etc/systemd/system/picstead{,-run,-send,-share,-publish}.service \
	/etc/systemd/system/picstead-{run,send,publish}.{timer,path}

photos=$(mktemp -d)
(cd backend && uv run --quiet --no-default-groups picstead testdata "$photos/test" \
	--count 20 --size 640 --no-heic)
if command -v ffmpeg >/dev/null; then
	# A format that no browser knows. The run has to convert it.
	film=$photos/test/photos/shared/2001/20010203_Old_film
	mkdir -p "$film"
	ffmpeg -v error -f lavfi -i testsrc=duration=2 -c:v mpeg4 "$film/old.avi"
	touch -d 2020-01-01 "$film/old.avi" # the run does not take brand-new files yet
fi
sudo cp -a "$photos/test/photos/." /mnt/photos/
sudo chown -R picstead-run:picstead /mnt/photos
sudo chmod -R ug=rX,o= /mnt/photos
sudo sed -i 's/^secure_cookies = true/secure_cookies = false/' /etc/picstead/config.toml
sudo sed -i 's|^# log_copy = |log_copy = |' /etc/picstead/config.toml
sudo sed -i '/^\[faces\]/,/^enabled/s/^enabled = false/enabled = true/' /etc/picstead/config.toml

picstead models
picstead run
# As if the photos came back from a backup. The service shows the result.
sudo cp -a /mnt/photos /mnt/restored
picstead check-backup /mnt/restored
sudo -u picstead-service grep -q '"missing": 0' /var/lib/picstead/library/restore-test.json ||
	fail "The service cannot read the result of the trial restore."
sudo journalctl -u picstead-run | grep -q ' faces in ' || fail "The run has not looked for faces."
printf 'test-password\ntest-password\n' | picstead user add anna 2>/dev/null
sudo systemctl start picstead.service
server=http://127.0.0.1:8420
curl -sS --fail --retry 20 --retry-delay 1 --retry-all-errors "$server/api/health"

cookies=$photos/cookies
curl -sS --fail -c "$cookies" -H 'X-Picstead: 1' -H 'Content-Type: application/json' \
	-d '{"name":"anna","password":"test-password"}' "$server/api/session"
curl -sS --fail -b "$cookies" "$server/api/overview" | grep -q '"state":"ok"' ||
	fail "The app does not show the run."
curl -sS --fail -b "$cookies" "$server/api/search?q=hallstatt" | grep -q '"total":[1-9]' ||
	fail "The search finds nothing."

# The service reads originals, but may not change them.
first() {
	curl -sS --fail -b "$cookies" "$server/api/search?q=$1&media=$2" |
		python3 -c 'import json, sys; print(json.load(sys.stdin)["photos"][0][0])'
}
photo=$(first hallstatt image)
curl -sS --fail -b "$cookies" -o /dev/null "$server/api/photos/$photo/original" ||
	fail "The service does not deliver the original."
curl -sS --fail -b "$cookies" -o /dev/null "$server/api/photos/$photo/file" ||
	fail "The service does not hand out the original file."
curl -sS --fail -b "$cookies" "$server/api/photos/$photo/info" | grep -q '"metadata":\[\[' ||
	fail "The service cannot read the metadata."
curl -sS --fail -b "$cookies" "$server/api/towns?q=hallstatt" | grep -q '"id":' ||
	fail "The service cannot read the list of towns."
if command -v ffmpeg >/dev/null; then
	video=$(first film video)
	curl -sS --fail -b "$cookies" -r 4-7 "$server/api/photos/$video/original" | grep -q ftyp ||
		fail "The old video was not converted."
fi

# Administration: a new storage location that a run requested in the app reads.
send() {
	curl -sS --fail -b "$cookies" -H 'X-Picstead: 1' -H 'Content-Type: application/json' \
		-d "$2" "$server/api/admin/$1"
}
sudo cp -a /mnt/photos/shared /mnt/photos/second-copy
sudo chown -R picstead-run:picstead /mnt/photos/second-copy
sudo systemctl start picstead-run.path
send unlock '{"password":"test-password"}'
send areas '{"name":"Second copy","path":"/mnt/photos/second-copy","members":["anna"]}'
if send areas '{"name":"Wrong","path":"/var/lib/picstead","members":["anna"]}' 2>/dev/null; then
	fail "The app can index any folder."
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
[ "${found:-}" = yes ] || fail "The run from the app has not indexed the new storage location."
curl -sS --fail -b "$cookies" "$server/api/admin/run" | grep -q 'The run has started' ||
	fail "The log of the run is missing in the app."
while [ "$(systemctl is-active picstead-run.service)" = activating ]; do sleep 1; done

# Sorting: impossible unless allowed, and without the right to write the request waits.
sorting() { curl -sS --fail -b "$cookies" "$server/api/sorting"; }
field() { python3 -c "import json, sys; print(json.load(sys.stdin)$1)"; }
confirm() {
	curl -sS --fail -b "$cookies" -H 'X-Picstead: 1' -H 'Content-Type: application/json' \
		-d "{\"id\":\"$(printf '%032d' 7)\",\"area\":\"shared\",\"digest\":\"$1\"}" "$server/api/sorting"
}
if confirm x 2>/dev/null; then fail "Sorting works without being allowed."; fi
printf '\n[sorting]\nareas = ["shared"]\n' | sudo tee -a /etc/picstead/config.toml >/dev/null
sudo systemctl restart picstead.service
curl -sS --fail --retry 20 --retry-delay 1 --retry-all-errors "$server/api/health"
contents() { sudo find /mnt/photos/shared -type f -exec sha256sum {} + | cut -d' ' -f1 | sort | sha256sum; }
before=$(contents)
confirm "$(sorting | field '["open"]["shared"]["digest"]')"
picstead run
[ "$(sorting | field '["requests"][0]["blocked"]')" = read-only ] ||
	fail "The run has moved files without the right to write, or has not named the reason."
writable=/run/systemd/system/picstead-run.service.d
sudo mkdir -p "$writable"
printf '[Service]\nReadWritePaths=/mnt/photos/shared\n' | sudo tee "$writable/sorting.conf" >/dev/null
sudo chmod -R u+w /mnt/photos/shared
sudo systemctl daemon-reload
picstead run
[ "$(sorting | field '["requests"][0]["moved"]')" -gt 0 ] || fail "Nothing was sorted."
[ "$(contents)" = "$before" ] || fail "Files have changed while sorting."

# Entries by hand reach the copy, even if the folder is only connected after the start.
sudo mount -t tmpfs -o "uid=$(id -u picstead-service),mode=0700" tmpfs /mnt/entries
curl -sS --fail -b "$cookies" -H 'X-Picstead: 1' -H 'Content-Type: application/json' \
	-d "{\"id\":\"$(printf '%032d' 1)\",\"photo\":\"$photo\",\"field\":\"favorite\",\"value\":1}" \
	"$server/api/changes"
for _ in $(seq 90); do
	copy=$(sudo find /mnt/entries -name 'changes-*.db')
	[ -z "$copy" ] || break
	sleep 1
done
[ -n "$copy" ] || fail "The entries were not copied."
sudo umount /mnt/entries

# Entries by hand lie next to the photos and can be read back.
curl -sS --fail -b "$cookies" -H 'X-Picstead: 1' -H 'Content-Type: application/json' \
	-d "{\"id\":\"$(printf '%032d' 8)\",\"photos\":[\"$photo\"],\"tag\":\"Deployed\",\"present\":true}" \
	"$server/api/tags"
printf '\n[entries]\nareas = ["shared"]\n' | sudo tee -a /etc/picstead/config.toml >/dev/null
sudo systemctl restart picstead.service
curl -sS --fail --retry 20 --retry-delay 1 --retry-all-errors "$server/api/health"
for _ in $(seq 30); do
	if sudo grep -q Deployed /var/lib/picstead/settings/entries.json 2>/dev/null; then break; fi
	sleep 1
done
picstead run
sudo grep -rq --include=.picstead.json Deployed /mnt/photos/shared ||
	fail "The entries are not next to the photos."
if picstead read-entries 2>/dev/null; then fail "Entries were read while the service is active."; fi
sudo systemctl stop picstead.service
case $(picstead read-entries) in *"for 0 photos"*) ;; *) fail "Known entries were read again." ;; esac
sudo systemctl start picstead.service
curl -sS --fail --retry 20 --retry-delay 1 --retry-all-errors "$server/api/health"
sudo rm -r "$writable"
sudo systemctl daemon-reload

# Notifications: the service leaves them, another program without access to the rest sends them.
sudo sed -i '/^\[notifications\]/,/^enabled/s/^enabled = false/enabled = true/' /etc/picstead/config.toml
sudo systemctl restart picstead.service
curl -sS --fail --retry 20 --retry-delay 1 --retry-all-errors "$server/api/health"
# The example of RFC 8291. This device does not exist.
curl -sS --fail -b "$cookies" -X PUT -H 'X-Picstead: 1' -H 'Content-Type: application/json' -d '{
	"address": "https://fcm.googleapis.com/fcm/send/example", "auth": "BTBZMqHH6r4Tts7J_aSIgg",
	"p256dh": "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
	"kinds": ["run"], "language": "en"}' "$server/api/notifications"
curl -sS --fail -b "$cookies" -X POST -H 'X-Picstead: 1' "$server/api/notifications/test"
outbox=/var/lib/picstead/outbox
waiting() { sudo find "$outbox/waiting" -name '*.json'; }
[ -n "$(waiting)" ] || fail "The service has not left a notification."
# Damaged, so that nothing really goes out from here
sudo truncate -s 0 "$(waiting)"
sudo systemctl start picstead-send.path
sudo -u picstead-service touch "$outbox/ready"
for _ in $(seq 30); do
	[ -n "$(waiting)" ] || break
	sleep 1
done
[ -z "$(waiting)" ] || fail "The notification was not picked up."
sudo systemctl stop picstead-send.path

# Sharing: guests get one album from a program that sees nothing else.
sudo sed -i '/^\[sharing\]/,/^enabled/s/^enabled = false/enabled = true/' /etc/picstead/config.toml
sudo systemctl restart picstead.service
sudo systemctl start picstead-share.service
guests=http://127.0.0.1:8421/s
for address in "$server/api" "$guests"; do
	curl -sS --fail --retry 20 --retry-delay 1 --retry-all-errors "$address/health"
done
album=$(curl -sS --fail -b "$cookies" "$server/api/albums" | field '["albums"][0]["id"]')
curl -sS --fail -b "$cookies" -H 'X-Picstead: 1' -H 'Content-Type: application/json' \
	-d "{\"id\":\"$(printf '%032d' 9)\",\"album\":\"$album\",\"days\":1}" "$server/api/shares"
link=$(curl -sS --fail -b "$cookies" "$server/api/shares" | field '[0]["address"]')
link=$guests/${link##*/}
curl -sS --fail -o /dev/null "$link" || fail "Guests do not get the page."
image=$(curl -sS --fail "$link/album" | field '["photos"][0]["name"]')
curl -sS --fail -o /dev/null "$link/$image.jpg" || fail "Guests do not get the photos."
sudo systemctl stop picstead-share.service

# The same limits as the run, but with a program that tries to exceed them.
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


assert os.listdir("/mnt/photos")
assert refused(lambda: open("/mnt/photos/new", "w"))
assert refused(lambda: os.listdir("/var/lib/picstead/service"))
assert open("/var/lib/picstead/settings/areas.json").read()
assert refused(lambda: open("/var/lib/picstead/settings/new", "w"))
assert refused(lambda: socket.socket(socket.AF_INET))
PYTHON
sudo mkdir -p "$override"
printf '[Service]\nExecStart=\nExecStart=/usr/bin/python3 %s\n' "$probe" |
	sudo tee "$override/test.conf" >/dev/null
sudo systemctl daemon-reload
sudo systemctl start picstead-run.service || fail "The run has too many rights."
sudo rm -r "$override" "$probe"
sudo systemctl daemon-reload
if sudo -u picstead-service touch /mnt/photos/shared/new 2>/dev/null; then
	fail "The service can change photos."
fi
sudo tee "$probe" >/dev/null <<'PYTHON'
import os
import socket

assert os.listdir("/var/lib/picstead") == ["outbox"]
try:
    photos = os.listdir("/mnt")
except OSError:
    photos = []
assert not photos
open("/var/lib/picstead/outbox/probe", "w").close()
socket.socket(socket.AF_INET).close()
PYTHON
override=/run/systemd/system/picstead-send.service.d
sudo mkdir -p "$override"
printf '[Service]\nExecStart=\nExecStart=/usr/bin/python3 %s\n' "$probe" |
	sudo tee "$override/test.conf" >/dev/null
sudo systemctl daemon-reload
sudo -u picstead-service touch "$outbox/waiting/probe"
sudo systemctl start picstead-send.service || fail "The sending of notifications sees too much."
sudo test -e "$outbox/probe" || fail "The program for notifications did not start."
sudo rm -r "$override" "$probe" "$outbox/probe" "$outbox/waiting/probe"
sudo systemctl daemon-reload

# Sharing, the only part that can be reached from the internet
sudo tee "$probe" >/dev/null <<'PYTHON'
import os
import socket


def refused(action):
    try:
        action()
    except OSError:
        return True
    return False


assert os.listdir("/var/lib/picstead") == ["shared"]
assert os.listdir("/var/lib/picstead/shared")
assert refused(lambda: open("/var/lib/picstead/shared/new", "w"))
assert refused(lambda: os.listdir("/mnt")) or not os.listdir("/mnt")
assert refused(lambda: socket.create_connection(("1.1.1.1", 443), timeout=3))
PYTHON
override=/run/systemd/system/picstead-share.service.d
sudo mkdir -p "$override"
printf '[Service]\nType=oneshot\nRestart=no\nExecStart=\nExecStart=/usr/bin/python3 %s\n' "$probe" |
	sudo tee "$override/test.conf" >/dev/null
sudo systemctl daemon-reload
sudo systemctl start picstead-share.service || fail "The program for guests sees too much."
sudo rm -r "$override" "$probe"
sudo systemctl daemon-reload

# Meter readings: a file that waits goes to a broker, here a very small one.
sudo sed -i '/^\[\(contents\|meters\|mqtt\)\]/,/^enabled/s/^enabled = false/enabled = true/' \
	/etc/picstead/config.toml
sudo sed -i '/^\[mqtt\]/,/^host/s/^host = .*/host = "127.0.0.1"/' /etc/picstead/config.toml
sudo systemctl stop picstead.service
python3 - >"$photos/broker" <<'PYTHON' &
import socket

with socket.create_server(("127.0.0.1", 1883)) as server:
    server.settimeout(60)
    connection, _ = server.accept()
    connection.recv(1000)
    connection.sendall(b"\x20\x02\x00\x00")
    print(connection.recv(1000), flush=True)
    connection.sendall(b"\x40\x02\x00\x01")
PYTHON
readings=/var/lib/picstead/readings
sudo systemctl start picstead-publish.path
echo '{"picstead/meters/gas/1/value": "12.5"}' |
	sudo -u picstead-service tee "$readings/waiting.json" >/dev/null
for _ in $(seq 30); do
	if sudo test -e "$readings/sent.json"; then break; fi
	sleep 1
done
sudo test -e "$readings/sent.json" || fail "The readings were not passed on."
grep -q 'gas/1/value.*12.5' "$photos/broker" || fail "The broker did not get the reading."
echo "Everything is fine."
