"""Demo complaints (spec 16), filed over HTTP through the real pipeline so that every one has its own decisions and
trace. `POST /api/admin/seed/demo`, or against any running stack:
`python -m app.seed.demo_tickets http://localhost:8000 <officer token>`."""
from __future__ import annotations

import json
import logging
import sys
import time
from pathlib import Path

import httpx

from app.config import settings

log = logging.getLogger(__name__)

INPUTS = Path(__file__).with_name("demo_inputs.json")
STEP_TIMEOUT_SECONDS = 180
CLARIFICATION = "Please file it with the details I gave."


def load_inputs() -> list[dict]:
    return json.loads(INPUTS.read_text(encoding="utf-8"))["complaints"]


class DemoError(RuntimeError):
    pass


class Demo:
    """A citizen and an officer working through the public API."""

    def __init__(self, http: httpx.Client, officer_token: str) -> None:
        self.http = http
        self.officer = {"Authorization": f"Bearer {officer_token}"}

    def _call(self, method: str, path: str, headers: dict, **kwargs) -> dict:
        r = self.http.request(method, f"/api{path}", headers=headers, **kwargs)
        if r.status_code >= 400:
            raise DemoError(f"{method} {path}: HTTP {r.status_code} {r.text[:200]}")
        return r.json()

    def file(self, text: str, language: str = "en", name: str | None = None, answers: tuple[str, ...] | list[str] = ()) -> Filed:
        citizen = self._call("POST", "/citizens", {}, json={"display_name": name, "preferred_language": language})
        headers = {"X-Citizen-Id": citizen["citizen_id"]}
        session = self._call("POST", "/intake/sessions", headers, json={"language": language})["session_id"]
        reply = self._call("POST", f"/intake/{session}/message", headers, json={"text": text})
        replies = iter([*answers, CLARIFICATION, CLARIFICATION, CLARIFICATION])
        while reply["needs_clarification"]:
            answer = next(replies, None)
            if answer is None:
                raise DemoError(f"the AI keeps asking: {reply['clarifying_question']}")
            reply = self._call("POST", f"/intake/{session}/message", headers, json={"text": answer})
        ticket_id = self._call("POST", f"/intake/{session}/confirm", headers, json={})["ticket_id"]
        filed = Filed(self, ticket_id, headers, reply)
        filed.wait_until(lambda p: any(a["step"] == "decide" for a in p["audit"]))
        return filed


class Filed:
    def __init__(self, demo: Demo, ticket_id: str, headers: dict, reply: dict) -> None:
        self.demo, self.id, self.headers, self.reply = demo, ticket_id, headers, reply

    def packet(self) -> dict:
        return self.demo._call("GET", f"/review/{self.id}", self.demo.officer)

    def citizen_view(self) -> dict:
        return self.demo._call("GET", f"/grievances/{self.id}", self.headers)

    def wait_until(self, ready) -> dict:
        deadline = time.monotonic() + STEP_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            packet = self.packet()
            if ready(packet):
                return packet
            time.sleep(0.5)
        raise DemoError(f"{self.id} is still {packet['status']} after {STEP_TIMEOUT_SECONDS} seconds")

    def act(self, action: str, **body) -> dict:
        return self.demo._call("POST", f"/review/{self.id}/action", self.demo.officer, json={"action": action, **body})

    def department_completes(self) -> dict:
        return self.demo._call("POST", "/admin/simulate/department-complete", self.demo.officer, json={"ticket_id": self.id})

    def backdate(self, hours: float) -> dict:
        return self.demo._call("POST", "/admin/simulate/backdate", self.demo.officer, json={"ticket_id": self.id, "hours": hours})

    def confirm(self) -> dict:
        return self.demo._call("POST", f"/grievances/{self.id}/confirm", self.headers)

    def dispute(self, reason: str) -> dict:
        return self.demo._call("POST", f"/grievances/{self.id}/dispute", self.headers, json={"reason_text": reason})

    def assign(self, summary: str) -> None:
        """Nothing to do in the automatic lane; otherwise the officer approves."""
        packet = self.packet()
        if packet["status"] == "UNDER_REVIEW":
            self.act("approve_assignment", **({"note": summary} if packet["needs_summary"] else {}))

    def resolve(self, summary: str) -> None:
        self.assign(summary)
        if self.department_completes()["status"] != "RESOLVED_PENDING_CONFIRMATION":
            self.act("resolve", resolution_text="The department has completed the work.")


def seed(demo: Demo) -> dict[str, str]:
    """Files every demo complaint. One that fails is reported and does not stop the rest. Returns key -> ticket id."""
    done: dict[str, str] = {}
    for item in load_inputs():
        try:
            ticket = demo.file(item["text"], item["language"], item.get("name"), item.get("answers", ()))
            done[item["key"]] = ticket.id
            if "backdate_hours" in item:
                ticket.assign(item["text"])
                ticket.backdate(item["backdate_hours"])
            if item.get("outcome"):
                ticket.resolve(item["summary"])
                ticket.confirm() if item["outcome"] == "closed" else ticket.dispute(item["dispute"])
            log.info("demo complaint %s: %s", item["key"], ticket.id)
        except (DemoError, httpx.HTTPError) as exc:
            log.error("demo complaint %s failed: %s", item["key"], exc if isinstance(exc, DemoError) else type(exc).__name__)
    return done


def seed_in_background() -> None:
    with httpx.Client(base_url=settings.PUBLIC_API_BASE_URL, timeout=STEP_TIMEOUT_SECONDS) as http:
        seed(Demo(http, settings.OFFICER_API_TOKEN))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    base, token = (sys.argv[1:] + [settings.PUBLIC_API_BASE_URL, settings.OFFICER_API_TOKEN][len(sys.argv) - 1:])[:2]
    with httpx.Client(base_url=base, timeout=STEP_TIMEOUT_SECONDS) as client:
        created = seed(Demo(client, token))
    print(f"{len(created)} of {len(load_inputs())} demo complaints filed")
    sys.exit(0 if len(created) == len(load_inputs()) else 1)
