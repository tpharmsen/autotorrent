"""Command line: `python -m autotorrent [serve|hash-password|openapi]`."""

import argparse
import getpass
import json
import secrets

import uvicorn

from autotorrent.auth import hash_password


def _hash_password() -> None:
    password = getpass.getpass("New AutoTorrent login password: ")
    if not password or password != getpass.getpass("Repeat password: "):
        raise SystemExit("The passwords are empty or do not match")
    # Single quotes stop Docker Compose from expanding the $ signs.
    print(f"AUTOTORRENT_PASSWORD_HASH='{hash_password(password)}'")
    print(f"AUTOTORRENT_SESSION_SECRET='{secrets.token_urlsafe(32)}'")


def _openapi() -> None:
    from autotorrent.app import create_app
    from autotorrent.config import Settings

    # The schema does not depend on any setting, so no .env is needed.
    names = ("password_hash", "qbittorrent_password", "tmdb_token", "scraper_url")
    values = {name: "unused" for name in names}
    placeholder = Settings.model_validate({**values, "session_secret": "unused" * 6})
    print(json.dumps(create_app(placeholder).openapi(), indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(prog="autotorrent")
    commands = parser.add_subparsers(dest="command")
    serve = commands.add_parser("serve", help="run the web server (default)")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=5000)
    commands.add_parser("hash-password", help="create the login settings for .env")
    commands.add_parser("openapi", help="print the API schema")
    args = parser.parse_args()
    if args.command == "hash-password":
        _hash_password()
    elif args.command == "openapi":
        _openapi()
    else:
        uvicorn.run(
            "autotorrent.app:create_app",
            factory=True,
            host=getattr(args, "host", "127.0.0.1"),
            port=getattr(args, "port", 5000),
        )


if __name__ == "__main__":
    main()
