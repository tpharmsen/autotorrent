"""Magnet link parsing."""

import base64
import re
from urllib.parse import parse_qs, urlencode, urlsplit

from autotorrent.errors import InvalidInputError

_HEX = re.compile(r"[0-9a-fA-F]{40}")
_BASE32 = re.compile(r"[A-Za-z2-7]{32}")


def normalize_hash(value: str) -> str | None:
    """Return a v1 info hash as lowercase hex, the form qBittorrent uses."""
    if _HEX.fullmatch(value):
        return value.lower()
    if _BASE32.fullmatch(value):
        return base64.b32decode(value.upper()).hex()
    return None


def info_hash(magnet: str) -> str:
    parts = urlsplit(magnet)
    if parts.scheme == "magnet":
        for topic in parse_qs(parts.query).get("xt", []):
            if topic.lower().startswith("urn:btih:"):
                normalized = normalize_hash(topic[len("urn:btih:") :])
                if normalized:
                    return normalized
    raise InvalidInputError("Not a valid magnet link with a BitTorrent v1 hash")


def build_magnet(torrent_hash: str, name: str) -> str:
    return f"magnet:?xt=urn:btih:{torrent_hash}&{urlencode({'dn': name})}"
