"""
Finding details from the TSS AI bulk-analysis API (tss-bulk-analysis).

Fills, per finding:
    task_description       — Description of the task
    vendor_recommendation  — Recommendation of the vendor
    verification_cli       — Suggested verification CLI (one command per line)

API limits: 20000 input chars, 2048 output tokens, 10 calls/min, 1 call at a
time. So findings are sent in small batches, one call after another.

Settings in .env: TSS_AI_URL, TSS_AI_API_KEY.
"""

import asyncio
import json
import logging
import os
import re
import time
import urllib.error
import urllib.request
from typing import Dict, List

from dotenv import load_dotenv

load_dotenv()

TSS_AI_URL = os.getenv("TSS_AI_URL", "http://10.24.40.174:5050/api/ai/tss-bulk-analysis")
TSS_AI_API_KEY = os.getenv("TSS_AI_API_KEY", "")

# proposed_cli (nodes page "Proposed CLI") gets the same AI-suggested commands.
ENRICH_FIELDS = ("task_description", "vendor_recommendation", "verification_cli", "proposed_cli")

BATCH_LINES = 5            # keeps the answer under 2048 output tokens
MAX_FINDING_CHARS = 3000   # per finding text sent
MAX_MESSAGE_CHARS = 18000  # API limit is 20000
MIN_GAP_SECONDS = 7        # 10 calls/min
HTTP_TIMEOUT = 300         # primary + fallback model, 120 s each

log = logging.getLogger("uvicorn.error")

_lock = asyncio.Lock()     # API allows 1 concurrent call
_last_call = 0.0


def _post(message: str) -> dict:
    body = json.dumps({"message": message, "new": False, "stream": False}).encode()
    req = urllib.request.Request(
        TSS_AI_URL,
        data=body,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {TSS_AI_API_KEY}"},
        method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=HTTP_TIMEOUT) as resp:
        return json.loads(resp.read().decode())


def _parse_model_json(text: str) -> dict:
    """The model output is JSON as text; strip code fences / extra text."""
    text = re.sub(r"^```(?:json)?|```$", "", (text or "").strip(), flags=re.M).strip()
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start:end + 1]) if start >= 0 else {}


async def _call(lines: List[dict]) -> Dict[str, Dict[str, str]]:
    """One API call for a batch. Returns line_id -> fields."""
    global _last_call
    message = json.dumps({"request_id": f"tss-{int(time.time())}", "lines": lines})

    async with _lock:
        for attempt in range(3):
            wait = MIN_GAP_SECONDS - (time.monotonic() - _last_call)
            if wait > 0:
                await asyncio.sleep(wait)
            _last_call = time.monotonic()
            try:
                envelope = await asyncio.to_thread(_post, message)
                break
            except urllib.error.HTTPError as e:
                if e.code in (429, 503) and attempt < 2:
                    await asyncio.sleep(30)
                    continue
                raise

    if not envelope.get("ok", True):
        raise RuntimeError(f"AI API error: {envelope}")
    data = _parse_model_json(envelope.get("response", ""))

    out = {}
    for r in data.get("results") or []:
        cli = r.get("suggested_verification_cli") or []
        if isinstance(cli, str):
            cli = [cli]
        commands = "\n".join(c.strip() for c in cli if c and c.strip())
        out[str(r.get("line_id"))] = {
            "task_description": (r.get("task_description") or "").strip(),
            "vendor_recommendation": (r.get("vendor_recommendation") or "").strip(),
            "verification_cli": commands,
            "proposed_cli": commands,
        }
    return out


def _line_id(f: dict) -> str:
    """The finding's ID column (e.g. "4.1"); DB id if it has none."""
    return (f.get("finding_ref") or "").strip() or str(f["id"])


def _line(f: dict) -> dict:
    text = f"{f.get('lcs_recommendation', '')}\n{f.get('finding_text', '')}".strip()
    return {
        "line_id": _line_id(f),
        "vendor": f.get("vendor") or "Juniper",
        "os": None,
        "tss_finding": text[:MAX_FINDING_CHARS],
    }


def _batches(findings: List[dict]):
    """Yield (lines, line_id -> DB id). A line_id never repeats inside a batch,
    since the same ID (e.g. "4.1") exists in every uploaded report."""
    batch, ids, size = [], {}, 0
    for f in findings:
        line = _line(f)
        n = len(json.dumps(line))
        if batch and (len(batch) >= BATCH_LINES or size + n > MAX_MESSAGE_CHARS
                      or line["line_id"] in ids):
            yield batch, ids
            batch, ids, size = [], {}, 0
        batch.append(line)
        ids[line["line_id"]] = f["id"]
        size += n
    if batch:
        yield batch, ids


async def analyze_findings(findings: List[dict], on_batch=None) -> int:
    """
    `findings`: dicts with id, finding_ref, vendor, lcs_recommendation, finding_text.
    `on_batch(results)` is awaited after each batch (results: DB id -> fields),
    so the caller can save progress. Returns how many findings got details.
    """
    if not TSS_AI_API_KEY:
        log.warning("TSS_AI_API_KEY not set; skipping AI analysis")
        return 0

    done = 0
    for batch, ids in _batches(findings):
        try:
            by_line = await _call(batch)
        except Exception as e:
            log.warning("AI analysis failed for %s: %s", list(ids), e)
            continue
        results = {str(ids[k]): v for k, v in by_line.items() if k in ids}
        done += len(results)
        if on_batch and results:
            await on_batch(results)
    return done
