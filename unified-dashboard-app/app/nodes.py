"""
Node services shared by both dashboards:

- `lookup_ips(names)`  → node name → IP, via the COAP get_device_ip API.
- `run_on_node(ip, cmd)` → SSH to the jump server, then tunnel to the node,
  run the command and return its output.

Settings come from .env (JUMP_*, DEVICE_*, NODE_IP_API_URL, SSH_TIMEOUT).
"""

import asyncio
import json
import logging
import os
import urllib.request
from typing import Dict, List, Tuple

import asyncssh
from dotenv import load_dotenv

load_dotenv()

JUMP_HOST = os.getenv("JUMP_HOST", "")
JUMP_PORT = int(os.getenv("JUMP_PORT", "22"))
JUMP_USER = os.getenv("JUMP_USER", "")
JUMP_PASSWORD = os.getenv("JUMP_PASSWORD", "")

DEVICE_USER = os.getenv("DEVICE_USER", "")
DEVICE_PASSWORD = os.getenv("DEVICE_PASSWORD", "")

NODE_IP_API_URL = os.getenv(
    "NODE_IP_API_URL", "http://10.23.68.138:5051/api/ExternalService/get_device_ip"
)
SSH_TIMEOUT = int(os.getenv("SSH_TIMEOUT", "60"))

log = logging.getLogger("uvicorn.error")

# The API accepts up to 500 names per call.
_IP_BATCH = 500


# ─── Node name → IP ──────────────────────────────────────────────────
def _post_json(url: str, body: dict) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    # Internal API: skip any http(s)_proxy set in the environment.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=20) as resp:
        return json.loads(resp.read().decode())


async def lookup_ips(names: List[str]) -> Dict[str, str]:
    """
    Map each node name to its IP ("" when not found).
    Never raises: on any API error the names just stay unresolved.
    """
    result: Dict[str, str] = {}
    if not NODE_IP_API_URL or not names:
        return result

    unique = list(dict.fromkeys(n for n in names if n))
    for i in range(0, len(unique), _IP_BATCH):
        batch = unique[i:i + _IP_BATCH]
        try:
            payload = await asyncio.to_thread(
                _post_json, NODE_IP_API_URL,
                {"action": "get_device_ip", "device_names": batch},
            )
            returned = (payload.get("Data") or {}).get("returned_data") or {}
            if returned.get("status_code") != 0:
                log.warning("get_device_ip: %s", returned.get("status_message"))
                continue
            for row in returned.get("data") or []:
                if row.get("found") and row.get("ip"):
                    result[row["device_name"]] = row["ip"]
        except Exception as e:  # network / JSON errors
            log.warning("get_device_ip failed: %s", e)
    return result


# ─── Run a command ───────────────────────────────────────────────────
async def _run_via_jump(ip: str, commands: List[str]) -> str:
    """One SSH session to the node; each command runs in turn."""
    async with asyncssh.connect(
        JUMP_HOST, port=JUMP_PORT,
        username=JUMP_USER, password=JUMP_PASSWORD,
        known_hosts=None,
    ) as jump:
        async with asyncssh.connect(
            ip, tunnel=jump,
            username=DEVICE_USER, password=DEVICE_PASSWORD,
            known_hosts=None,
        ) as node:
            parts = []
            for cmd in commands:
                result = await node.run(cmd, check=False)
                out = (result.stdout or "") + (result.stderr or "")
                parts.append(f"> {cmd}\n{out}" if len(commands) > 1 else out)
            return "\n".join(parts)


async def run_on_node(ip: str, command: str) -> Tuple[bool, str]:
    """Run `command` (one command per line) on the node at `ip`.
    Returns (ok, output_or_error)."""
    if not JUMP_HOST:
        return False, "JUMP_HOST is not set in .env."
    commands = [c.strip() for c in command.splitlines() if c.strip()]
    try:
        output = await asyncio.wait_for(
            _run_via_jump(ip, commands), timeout=SSH_TIMEOUT * max(1, len(commands))
        )
        return True, output or "(no output)"
    except asyncio.TimeoutError:
        return False, f"Timed out after {SSH_TIMEOUT}s."
    except (asyncssh.Error, OSError) as e:
        return False, f"SSH failed: {e}"
