"""Helpers for talking to Showdown servers.

Everything goes through ``local_server``, which only accepts loopback hosts. (The release's
copy: the private repository's helpers for the official server and for accepting a challenge,
which only its client for the public server calls, are left out.)
"""

from pathlib import Path

from poke_env import AccountConfiguration, ServerConfiguration

ROOT = Path(__file__).resolve().parents[2]

LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def local_server(port: int = 8000, host: str = "localhost") -> ServerConfiguration:
    """A local no-security server (``scripts/start_showdown.sh <port>``)."""
    if host not in LOOPBACK_HOSTS:
        raise ValueError(f"refusing to connect to non-local host {host!r}")
    return ServerConfiguration(f"ws://{host}:{port}/showdown/websocket", None)


def account(name: str) -> AccountConfiguration:
    """Account for a local no-security server; no password required."""
    return AccountConfiguration(name[:18], None)


def load_env(path: Path = ROOT / ".env") -> dict[str, str]:
    """The KEY=value lines of .env (secrets: never printed or logged)."""
    env = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env
