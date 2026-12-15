from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BASE_URL = "https://api.infrai.cc/v1"
# canonical: base_url="https://api.infrai.cc/v1"


@dataclass(frozen=True)
class ShipmentWatchRequest:
    tracking_number: str
    page_url: str
    event: str
    exception: str | None
    proof_of_delivery_files: tuple[str, ...]


@dataclass(frozen=True)
class AlertDecision:
    state: str
    digest: str


def page_digest(page_text: str) -> str:
    return hashlib.sha256(page_text.strip().encode("utf-8")).hexdigest()


def decide_alert(previous_digest: str | None, page_text: str) -> AlertDecision:
    digest = page_digest(page_text)
    if previous_digest is None:
        return AlertDecision("first_snapshot", digest)
    if previous_digest == digest:
        return AlertDecision("unchanged", digest)
    return AlertDecision("changed", digest)


class InfraiError(RuntimeError):
    """An API envelope reported a business error."""


class InfraiClient:
    def __init__(self, key: str, base_url: str = BASE_URL) -> None:
        self.key = key
        self.base_url = base_url.rstrip("/")

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        request = Request(
            self.base_url + path,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"},
            method="POST",
        )
        for attempt in range(3):
            try:
                with urlopen(request, timeout=30) as response:
                    status = response.status
                    envelope = json.loads(response.read().decode("utf-8"))
            except HTTPError as error:
                status = error.code
                envelope = json.loads(error.read().decode("utf-8"))
                if status == 429 and attempt < 2:
                    retry_after = error.headers.get("Retry-After")
                    delay = float(retry_after) if retry_after else 2**attempt
                    time.sleep(delay)
                    continue
                if status >= 500:
                    raise InfraiError(f"transport status {status}") from error
                raise InfraiError(_error_text(envelope))
            except (URLError, TimeoutError) as error:
                raise InfraiError(f"transport error: {error}") from error
            if not envelope.get("ok"):
                raise InfraiError(_error_text(envelope))
            if status >= 400:
                raise InfraiError(f"request status {status}")
            return envelope.get("data", {})
        raise InfraiError("retry budget exhausted")

    def scrape(self, url: str) -> str:
        data = self._post("/web/scrape", {"url": url, "format": "text"})
        return str(data.get("content", data.get("text", "")))

    def send_alert(self, request: ShipmentWatchRequest, decision: AlertDecision) -> str:
        body = json.dumps({"shipment": asdict(request), "decision": asdict(decision)}, indent=2)
        data = self._post("/email/send", {"to": os.environ["ALERT_TO"], "subject": f"Shipment {request.tracking_number} changed", "body": body})
        return str(data.get("message_id", ""))


def _error_text(envelope: dict[str, Any]) -> str:
    error = envelope.get("error", {})
    return f"{error.get('code', 'API_ERROR')}: {error.get('message', 'request rejected')}"


def watch(request: ShipmentWatchRequest, snapshot_dir: Path, client: InfraiClient) -> AlertDecision:
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    snapshot = snapshot_dir / f"{request.tracking_number}.json"
    previous = json.loads(snapshot.read_text()).get("digest") if snapshot.exists() else None
    content = client.scrape(request.page_url)
    decision = decide_alert(previous, content)
    snapshot.write_text(json.dumps({"digest": decision.digest}, indent=2))
    if decision.state == "changed":
        client.send_alert(request, decision)
    return decision


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit("usage: python3 -m src.shipment_watch URL TRACKING_NUMBER")
    key = os.environ["INFRAI_API_KEY"]
    request = ShipmentWatchRequest(sys.argv[2], sys.argv[1], "in_transit", None, ())
    print(watch(request, Path(".shipment-snapshots"), InfraiClient(key)).state)


if __name__ == "__main__":
    main()
