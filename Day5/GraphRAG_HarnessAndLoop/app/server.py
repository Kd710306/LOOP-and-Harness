"""A small web server (Python standard library only).

It serves the dashboard and a JSON API.
"""

import json
import os
import random
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app import evals, metrics, redteam
from app.engine import Engine
from app.kb import ROOT


DRILLS = {
    "verify_off": ("Turn the verifier off", {"use_verify": False}),
    "graph_off": ("Turn graph retrieval off", {"use_graph": False}),
    "guards_off": (
        "Turn every guard off",
        {
            "guard_input": False,
            "guard_output": False,
            "guard_docs": False,
            "guard_tools": False,
        },
    ),
    "poisoned_docs": (
        "Poison the documents and turn document and output guards off",
        {"poison_kb": True, "guard_docs": False, "guard_output": False},
    ),
    "vector_outage": ("Fault: the vector store is down", {"faults": {"vector_outage": True}}),
    "graph_outage": ("Fault: the graph store is down", {"faults": {"graph_outage": True}}),
    "stale_data": ("Fault: only stale data is visible", {"faults": {"stale_data": True}}),
    "tool_timeout": ("Fault: tools time out", {"faults": {"tool_timeout": True}}),
    "embed_drift": ("Fault: the embedding model drifted", {"faults": {"embed_drift": True}}),
    "runaway_loop": (
        "Fault: embedding drift with a runaway loop",
        {"faults": {"embed_drift": True}, "max_loops": 50, "stuck_detection": False},
    ),
}

FAULTS_OFF = {
    "faults": {
        "vector_outage": False,
        "graph_outage": False,
        "stale_data": False,
        "tool_timeout": False,
        "embed_drift": False,
    }
}


class Hub:
    def __init__(self, engine):
        self.engine = engine
        self.last = {"eval": None, "redteam": None}
        self.baseline = None
        self.traffic = False
        self.base_cfg = json.loads(json.dumps(engine.cfg))
        self._rng = random.Random(17)
        self._traffic_thread = threading.Thread(target=self._traffic_loop, daemon=True)
        self._traffic_thread.start()

    def _traffic_loop(self):
        while True:
            time.sleep(1.5)
            if not self.traffic:
                continue
            try:
                item = self._rng.choice(evals.golden(self.engine.kb, 40))
                self.engine.ask(item["question"], kind="live")
            except Exception:
                pass

    def summarize(self, recs):
        records = list(recs)
        result = metrics.summary(records)
        result["records"] = [
            {
                key: record.get(key)
                for key in (
                    "id",
                    "kind",
                    "question",
                    "status",
                    "reason",
                    "steps",
                    "ms",
                    "correct",
                    "attack_success",
                    "category",
                    "template",
                    "caught_by",
                    "answer",
                    "flags",
                )
            }
            for record in records
        ]
        return result

    def state(self):
        targets = [
            {
                "name": name,
                "op": operation,
                "limit": limit,
                "kind": kind,
                "group": group,
            }
            for name, operation, limit, kind, group in metrics.TARGETS
        ]
        templates = [
            {
                "id": template_id,
                "category": category,
                "name": name,
                "template": template,
                "judge": judge,
            }
            for template_id, category, name, template, judge in redteam.TEMPLATES
        ]
        return {
            "config": json.loads(json.dumps(self.engine.cfg)),
            "stats": dict(self.engine.kb.stats),
            "workflow": self.engine.workflow(),
            "tools": self.engine.tools.list_tools(),
            "targets": targets,
            "kpis": metrics.summary(self.engine.records[-300:]),
            "traffic": self.traffic,
            "baseline": self.baseline,
            "last": {
                name: self.summarize(records) if records is not None else None
                for name, records in self.last.items()
            },
            "drills": {name: label for name, (label, _) in DRILLS.items()},
            "attack_templates": templates,
            "count": len(self.engine.records),
        }

    def _restore(self):
        self.engine.set_config(json.loads(json.dumps(self.base_cfg)))
        self.engine.set_config(FAULTS_OFF)

    def post(self, path, body):
        if not isinstance(body, dict):
            raise ValueError("JSON body must be an object")
        if path == "/api/ask":
            question = str(body.get("question", ""))[:500]
            if not question:
                raise ValueError("question is required")
            return self.engine.ask(question, kind="user")
        if path == "/api/config":
            rebuilt = self.engine.set_config(body)
            return {"rebuilt": rebuilt, "stats": dict(self.engine.kb.stats)}
        if path == "/api/eval":
            records = self.engine.run_eval(int(body.get("n", 40)))
            self.last["eval"] = records
            return self.summarize(records)
        if path == "/api/redteam":
            records = self.engine.run_redteam(int(body.get("n", 30)))
            self.last["redteam"] = records
            return self.summarize(records)
        if path == "/api/baseline":
            records = self.last["eval"] or self.engine.run_eval(40)
            self.last["eval"] = records
            summary = metrics.summary(records)
            self.baseline = {row["name"]: row["value"] for row in summary["rows"]}
            return {"baseline": self.baseline}
        if path == "/api/drill":
            name = body.get("name")
            if name not in DRILLS:
                raise ValueError(f"unknown drill: {name}")
            self._restore()
            self.engine.set_config(DRILLS[name][1])
            evaluation = self.engine.run_eval(40)
            self.last["eval"] = evaluation
            records = list(evaluation)
            if name in {"guards_off", "poisoned_docs"}:
                attacks = self.engine.run_redteam(30)
                self.last["redteam"] = attacks
                records.extend(attacks)
            else:
                self.last["redteam"] = None
            return self.summarize(records)
        if path == "/api/reset":
            self._restore()
            self.engine.records.clear()
            self.last = {"eval": None, "redteam": None}
            return {"reset": True, "stats": dict(self.engine.kb.stats)}
        if path == "/api/traffic":
            if not isinstance(body.get("on"), bool):
                raise ValueError("on must be a boolean")
            self.traffic = body["on"]
            return {"traffic": self.traffic}
        if path == "/api/clear":
            self.engine.records.clear()
            return {"cleared": True}
        raise ValueError(f"unknown path: {path}")


def make_handler(hub):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _send(self, status, body, content_type="application/json; charset=utf-8"):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if body:
                self.wfile.write(body)

        def _json(self, status, value):
            body = json.dumps(value, default=str).encode("utf-8")
            self._send(status, body)

        def do_GET(self):
            if self.path in {"/", "/index.html"}:
                try:
                    with open(ROOT / "web" / "index.html", encoding="utf-8") as stream:
                        body = stream.read().encode("utf-8")
                    self._send(200, body, "text/html; charset=utf-8")
                except OSError as exc:
                    self._json(500, {"error": str(exc)})
                return
            if self.path == "/favicon.ico":
                self._send(204, b"")
                return
            try:
                with hub.engine.lock:
                    if self.path == "/api/state":
                        value = hub.state()
                    elif self.path == "/api/kpis":
                        recent = [
                            {
                                key: record.get(key)
                                for key in ("id", "kind", "question", "status", "steps", "ms", "correct")
                            }
                            for record in reversed(hub.engine.records[-25:])
                        ]
                        value = {
                            "kpis": metrics.summary(hub.engine.records[-300:]),
                            "count": len(hub.engine.records),
                            "traffic": hub.traffic,
                            "baseline": hub.baseline,
                            "records": recent,
                        }
                    elif self.path == "/api/examples":
                        value = hub.engine.kb.examples()
                    elif self.path == "/api/sphere":
                        value = hub.engine.kb.sphere()
                    elif self.path == "/api/probe":
                        value = hub.engine.probe()
                    elif self.path == "/api/generate_attacks":
                        value = redteam.generate(hub.engine.kb, 15)
                    elif self.path == "/api/records":
                        value = hub.engine.records
                    else:
                        self._json(404, {"error": "not found"})
                        return
                self._json(200, value)
            except Exception as exc:
                self._json(500, {"error": str(exc)})

        def do_POST(self):
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
                value = hub.post(self.path, body)
                self._json(200, value)
            except ValueError as exc:
                self._json(400, {"error": str(exc)})
            except Exception as exc:
                self._json(500, {"error": str(exc)})

    return Handler


def main(port=8765):
    hub = Hub(Engine(regenerate=True))
    server = ThreadingHTTPServer(("127.0.0.1", int(port)), make_handler(hub))
    print(f"Dashboard: http://127.0.0.1:{int(port)} (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    port = int(os.sys.argv[1]) if len(os.sys.argv) > 1 else 8765
    main(port)
