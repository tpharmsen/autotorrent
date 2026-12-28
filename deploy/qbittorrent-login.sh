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
    "Username": os.environ.get("QBITTORRENT_USERNAME", "admin"),
    "Password_PBKDF2": f'"@ByteArray({encoded})"',
}

# qBittorrent 5.3 reads the login from [WebUI]. It moves the older
# [Preferences] WebUI\ keys there only once, so remove those.
with open(path) as file:
    lines = file.read().splitlines()
kept = []
section = ""
for line in lines:
    if line.startswith("["):
        section = line.strip()
    key = line.split("=", 1)[0]
    if section == "[WebUI]" and key in values:
        continue
    if section == "[Preferences]" and key.removeprefix("WebUI\\") in values and key not in values:
        continue
    kept.append(line)
if "[WebUI]" not in kept:
    kept += ["", "[WebUI]"]
at = kept.index("[WebUI]") + 1
kept[at:at] = [f"{key}={value}" for key, value in values.items()]
with open(path, "w") as file:
    file.write("\n".join(kept) + "\n")
print("Applied the qBittorrent login from .env")
PY
