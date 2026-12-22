#!/usr/bin/with-contenv bash
# Runs inside the qBittorrent container before it starts. Applies the login from
# .env, because the image otherwise invents a new password on every start.
exec python3 - <<'PY'
import base64, hashlib, os, secrets, sys

path = "/config/qBittorrent/qBittorrent.conf"
password = os.environ.get("QBITTORRENT_PASSWORD")
if not password:
    sys.exit("QBITTORRENT_PASSWORD is not set")

salt = secrets.token_bytes(16)
digest = hashlib.pbkdf2_hmac("sha512", password.encode(), salt, 100_000)
encoded = ":".join(base64.b64encode(part).decode() for part in (salt, digest))
values = {
    r"WebUI\Username": os.environ.get("QBITTORRENT_USERNAME", "admin"),
    r"WebUI\Password_PBKDF2": f'"@ByteArray({encoded})"',
}

with open(path) as file:
    lines = file.read().splitlines()
lines = [line for line in lines if line.split("=", 1)[0] not in values]
if "[Preferences]" not in lines:
    lines += ["", "[Preferences]"]
at = lines.index("[Preferences]") + 1
lines[at:at] = [f"{key}={value}" for key, value in values.items()]
with open(path, "w") as file:
    file.write("\n".join(lines) + "\n")
print("Applied the qBittorrent login from .env")
PY
