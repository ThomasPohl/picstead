#!/bin/bash
# Installs or updates Picstead on a Linux device with systemd.
#
# Call it as a normal user. Building needs no special rights, only the second part uses
# sudo. Configuration, accounts, index and previews are kept.
#
#   deploy/install.sh                 build and install everything
#   deploy/install.sh --keep-web      use web/dist as another computer has built it
set -euo pipefail
cd "$(dirname "$0")/.."

fail() {
	echo "Error: $*" >&2
	exit 1
}

[ "$(id -u)" != 0 ] || fail "Please call this without sudo."
[ "$(getconf LONG_BIT)" = 64 ] || fail "Picstead needs a 64-bit system."
command -v systemctl >/dev/null || fail "systemd is missing."
uv=$(command -v uv) || fail "uv is missing, see https://docs.astral.sh/uv/"
/usr/bin/python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' ||
	fail "Picstead needs Python 3.11 or newer."
if [ "$(systemctl is-active picstead-run.service)" = activating ]; then
	fail "A run is active. Please try again when it has finished."
fi

if [ "${1:-}" != --keep-web ]; then
	command -v npm >/dev/null || fail "Node.js is missing. Alternative: --keep-web"
	node -e 'const [a, b] = process.versions.node.split(".").map(Number);
		process.exit((a === 20 && b >= 19) || (a === 22 && b >= 12) || a > 22 ? 0 : 1)' ||
		fail "Node.js is too old. Alternative: --keep-web"
	(cd web && npm ci --ignore-scripts --no-audit --no-fund && npm run build)
fi
[ -f web/dist/index.html ] || fail "The web app in web/dist is missing."

build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT
(
	cd backend
	"$uv" build --quiet --wheel --out-dir "$build"
	"$uv" export --quiet --locked --no-default-groups --extra models --no-emit-project \
		--output-file "$build/requirements.txt"
)
chmod -R a+rX "$build"

echo "From here on with sudo: set up users, program and services."
sudo groupadd --system --force picstead
for user in picstead-service picstead-run; do
	id "$user" >/dev/null 2>&1 || sudo useradd --system --gid picstead --no-create-home \
		--home-dir /nonexistent --shell /usr/sbin/nologin "$user"
done
# Shows shared albums to guests. It is in no group that can read anything else.
sudo groupadd --system --force picstead-share
id picstead-share >/dev/null 2>&1 || sudo useradd --system --gid picstead-share --no-create-home \
	--home-dir /nonexistent --shell /usr/sbin/nologin picstead-share
sudo install -d -m 0755 /etc/picstead /opt/picstead /opt/picstead/web /var/lib/picstead \
	/mnt/photos /mnt/entries /mnt/handover
sudo install -d -m 0700 -o picstead-service -g picstead /var/lib/picstead/service \
	/var/lib/picstead/outbox /var/lib/picstead/readings
# New files in there belong to the group of the program for guests.
sudo install -d -m 2750 -o picstead-service -g picstead-share /var/lib/picstead/shared
sudo install -d -m 0750 -o picstead-run -g picstead /var/lib/picstead/library
sudo install -d -m 0750 -o picstead-service -g picstead /var/lib/picstead/settings

running=$(systemctl is-active picstead.service || true)
sharing=$(systemctl is-active picstead-share.service || true)
sudo systemctl stop picstead.service picstead-share.service 2>/dev/null || true
# The Python of the system, because the service could not read one in the folder of a user.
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
	deploy/picstead-run.timer deploy/picstead-run.path deploy/picstead-send.service \
	deploy/picstead-send.timer deploy/picstead-send.path deploy/picstead-share.service \
	deploy/picstead-publish.service deploy/picstead-publish.timer deploy/picstead-publish.path \
	/etc/systemd/system/
first=no
if ! sudo test -e /etc/picstead/config.toml; then
	first=yes
	sudo install -m 0644 config.example.toml /etc/picstead/config.toml
fi
sudo systemctl daemon-reload
if [ "$running" = active ]; then
	sudo systemctl start picstead.service
fi
if [ "$sharing" = active ]; then
	sudo systemctl start picstead-share.service
fi

if [ "$first" = yes ]; then
	echo "Done. Next, adapt /etc/picstead/config.toml, see docs/raspberry-pi.md."
else
	echo "Done. After an update, run this once: picstead run"
fi
