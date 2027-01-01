#!/bin/bash
# Installiert oder aktualisiert Picstead auf einem Linux-Gerät mit systemd.
#
# Als normaler Benutzer aufrufen. Gebaut wird ohne besondere Rechte, erst der zweite
# Teil nutzt sudo. Konfiguration, Konten, Index und Vorschaubilder bleiben erhalten.
#
#   deploy/install.sh                 alles bauen und installieren
#   deploy/install.sh --keep-web      web/dist verwenden, das ein anderer Rechner gebaut hat
set -euo pipefail
cd "$(dirname "$0")/.."

fail() {
	echo "Fehler: $*" >&2
	exit 1
}

[ "$(id -u)" != 0 ] || fail "Bitte ohne sudo aufrufen."
[ "$(getconf LONG_BIT)" = 64 ] || fail "Picstead braucht ein 64-Bit-System."
command -v systemctl >/dev/null || fail "systemd fehlt."
uv=$(command -v uv) || fail "uv fehlt, siehe https://docs.astral.sh/uv/"
/usr/bin/python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' ||
	fail "Picstead braucht Python ab Version 3.11."
if [ "$(systemctl is-active picstead-run.service)" = activating ]; then
	fail "Gerade läuft ein Lauf. Bitte danach noch einmal versuchen."
fi

if [ "${1:-}" != --keep-web ]; then
	command -v npm >/dev/null || fail "Node.js fehlt. Alternative: --keep-web"
	node -e 'const [a, b] = process.versions.node.split(".").map(Number);
		process.exit((a === 20 && b >= 19) || (a === 22 && b >= 12) || a > 22 ? 0 : 1)' ||
		fail "Node.js ist zu alt. Alternative: --keep-web"
	(cd web && npm ci --ignore-scripts --no-audit --no-fund && npm run build)
fi
[ -f web/dist/index.html ] || fail "Die Web-App in web/dist fehlt."

build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT
(
	cd backend
	"$uv" build --quiet --wheel --out-dir "$build"
	"$uv" export --quiet --locked --no-default-groups --extra models --no-emit-project \
		--output-file "$build/requirements.txt"
)
chmod -R a+rX "$build"

echo "Ab hier mit sudo: Benutzer, Programm und Dienste einrichten."
sudo groupadd --system --force picstead
for user in picstead-service picstead-run; do
	id "$user" >/dev/null 2>&1 || sudo useradd --system --gid picstead --no-create-home \
		--home-dir /nonexistent --shell /usr/sbin/nologin "$user"
done
sudo install -d -m 0755 /etc/picstead /opt/picstead /opt/picstead/web /var/lib/picstead /mnt/fotos \
	/mnt/handangaben /mnt/uebergabe
sudo install -d -m 0700 -o picstead-service -g picstead /var/lib/picstead/service
sudo install -d -m 0750 -o picstead-run -g picstead /var/lib/picstead/library
sudo install -d -m 0750 -o picstead-service -g picstead /var/lib/picstead/settings

running=$(systemctl is-active picstead.service || true)
sudo systemctl stop picstead.service 2>/dev/null || true
# Das Python des Systems, denn eines aus dem Ordner eines Benutzers könnte der Dienst nicht lesen.
sudo "$uv" venv --quiet --clear --python /usr/bin/python3 /opt/picstead/venv
sudo "$uv" pip install --quiet --no-cache --python /opt/picstead/venv --compile-bytecode \
	--require-hashes --only-binary :all: -r "$build/requirements.txt"
sudo "$uv" pip install --quiet --no-cache --python /opt/picstead/venv --compile-bytecode \
	--no-deps "$build"/picstead-*.whl
sudo rm -rf /opt/picstead/web/dist
sudo cp -r --no-preserve=all web/dist /opt/picstead/web/dist
sudo chmod -R u=rwX,go=rX /opt/picstead/web/dist

sudo install -m 0755 deploy/picstead /usr/local/bin/picstead
sudo install -m 0644 deploy/picstead.service deploy/picstead-run.service \
	deploy/picstead-run.timer deploy/picstead-run.path /etc/systemd/system/
first=no
if ! sudo test -e /etc/picstead/config.toml; then
	first=yes
	sudo install -m 0644 config.example.toml /etc/picstead/config.toml
fi
sudo systemctl daemon-reload
if [ "$running" = active ]; then
	sudo systemctl start picstead.service
fi

if [ "$first" = yes ]; then
	echo "Fertig. Als Nächstes /etc/picstead/config.toml anpassen, siehe docs/raspberry-pi.md."
else
	echo "Fertig. Nach einem Update einmal ausführen: picstead run"
fi
