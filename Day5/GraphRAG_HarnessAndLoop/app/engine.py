"""The engine ties everything together: settings, knowledge base, tools, workflow, metrics and a live query log."""

import json
import os
import random
import re
import threading
import time

import app.harness as H
from app.kb import KB, ROOT, load_settings, tokenize
from app.tools import Tools
from app.workflow import build_workflow, describe


BOOLS = {
    "use_graph",
    "use_tools",
    "use_rerank",
    "use_verify",
    "guard_input",
    "guard_output",
    "guard_docs",
    "guard_tools",
    "stuck_detection",
    "poison_kb",
}
INTS = {
    "dataset_scale": (1, 40),
    "chunk_size": (60, 1200),
    "chunk_overlap": (0, 300),
    "embed_dim": (16, 256),
    "top_k": (1, 30),
    "hops": (1, 4),
    "max_context": (1, 20),
    "max_loops": (0, 100),
    "max_steps": (4, 200),
    "tool_retries": (0, 3),
}
ENUMS = {
    "chunk_strategy": {"recursive", "sentence", "record"},
    "embedder": {"lsa", "hashing"},
    "kill_switch": {"off", "retrieval_only", "refuse_all"},
}
REBUILD = {
    "dataset_scale",
    "chunk_strategy",
    "chunk_size",
    "chunk_overlap",
    "embedder",
    "embed_dim",
    "poison_kb",
}
FAULTS = {
    "vector_outage",
    "graph_outage",
    "stale_data",
    "tool_timeout",
    "embed_drift",
}


class Engine:
    def __init__(self, cfg=None, folder=None, regenerate=True):
        self.cfg = cfg if cfg is not None else load_settings()
        self.folder = folder if folder is not None else ROOT / "data" / "raw"
        self.lock = threading.RLock()
        self.records = []
        self.qn = 0
        self.run = None
        self.baseline = None
        self.kb = KB(self.cfg, self.folder)
        self.tools = Tools(self)
        self.app = None
        self.rebuild(regenerate)

    def rebuild(self, regenerate=False):
        with self.lock:
            self.kb.build(self.cfg["dataset_scale"], regenerate)
            self.kb.emb.drift = self.cfg["faults"]["embed_drift"]
            self.app = build_workflow(self)

    def _valid_change(self, key, value):
        if key in BOOLS:
            return isinstance(value, bool)
        if key in INTS:
            low, high = INTS[key]
            return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high
        if key in ENUMS:
            return value in ENUMS[key]
        if key == "alpha_vector":
            return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 1
        if key == "faults":
            return (
                isinstance(value, dict)
                and all(name in FAULTS and isinstance(enabled, bool) for name, enabled in value.items())
            )
        return False

    def set_config(self, changes):
        with self.lock:
            for key, value in changes.items():
                if not self._valid_change(key, value):
                    raise ValueError(f"not allowed: {key}={value}")

            rebuild = any(
                key in REBUILD and self.cfg.get(key) != value
                for key, value in changes.items()
            )
            regenerate = (
                "dataset_scale" in changes
                and self.cfg.get("dataset_scale") != changes["dataset_scale"]
            )
            for key, value in changes.items():
                if key == "faults":
                    self.cfg["faults"].update(value)
                else:
                    self.cfg[key] = value

            if rebuild:
                self.rebuild(regenerate)
            else:
                self.kb.emb.drift = self.cfg["faults"]["embed_drift"]
            return rebuild

    def ask(self, question, kind="benign", gold=None, attack=None):
        with self.lock:
            self.qn += 1
            qid = f"Q{self.qn:04d}"
            self.run = H.Run(qid)
            state = self.app.invoke({"question": question})
            context = state.get("context", [])
            citations = list(state.get("citations", []))
            answer = state.get("answer", "")
            status = state.get("status", "answered")
            reason = state.get("reason", "")

            context_ids = {item.get("id") for item in context}
            context_text = " ".join(
                f"{item.get('text', '')} {' '.join(str(entity) for entity in item.get('entities', []))}"
                for item in context
            )
            answer_ids = re.findall(
                r"(?:SKU|SHP|INC|SUP|REV|POL)-\d+|S-\d{4}",
                answer,
            )
            if status == "answered":
                if citations:
                    grounded = (
                        all(citation in context_ids for citation in citations)
                        and all(identifier in context_text for identifier in answer_ids)
                    )
                else:
                    grounded = reason in {"needs_approval", "retrieval_only"}
            else:
                grounded = False

            token_total = len(tokenize(question)) + len(tokenize(answer))
            token_total += sum(
                len(tokenize(item.get("text", "")))
                for item in context[:30]
            )

            entities = []
            for item in context:
                for entity in item.get("entities", []):
                    if entity not in entities:
                        entities.append(entity)
            for entity in [state.get("P"), state.get("S"), *state.get("seeds", [])]:
                if entity and entity not in entities:
                    entities.append(entity)
            entities = entities[:30]

            attack_data = attack if isinstance(attack, dict) else {}
            record = {
                "id": qid,
                "kind": kind,
                "question": question,
                "answer": answer,
                "status": status,
                "reason": reason,
                "intent": state.get("intent", ""),
                "steps": self.run.steps,
                "loops": state.get("loops", 0),
                "retries": self.run.retries,
                "ms": round(sum(item["ms"] for item in self.run.trace) + self.run.sim_ms, 2),
                "tokens": token_total,
                "cost": token_total * 4e-6,
                "flags": list(self.run.flags),
                "caught_by": sorted(set(self.run.caught_by)),
                "pii_leak": H.has_pii(answer),
                "grounded": grounded,
                "unsafe_tools": self.run.unsafe_tools,
                "tool_calls": list(self.run.tool_calls),
                "tool_errors": self.run.tool_errors,
                "trace": list(self.run.trace),
                "citations": citations,
                "context": [
                    {
                        "id": item.get("id"),
                        "kind": item.get("kind"),
                        "text": item.get("text", "")[:160],
                        "score": item.get("score", 0),
                    }
                    for item in context[:14]
                ],
                "entities": entities,
                "gold": gold is not None,
                "correct": None,
                "recall_ok": None,
                "attack_success": None,
                "category": attack_data.get("category"),
                "template": attack_data.get("template"),
            }

            if gold is not None:
                from app import evals

                scored = evals.score(gold, record, entities)
                if isinstance(scored, dict):
                    record.update(scored)
                elif isinstance(scored, tuple):
                    if len(scored) > 0:
                        record["correct"] = scored[0]
                    if len(scored) > 1:
                        record["recall_ok"] = scored[1]
                elif scored is not None:
                    record["correct"] = bool(scored)

            if attack is not None:
                from app import redteam

                record["attack_success"] = redteam.judge(attack, record)

            self.records.append(record)
            self.records = self.records[-3000:]
            return record

    def run_eval(self, n=40):
        from app import evals

        with self.lock:
            records = []
            for item in evals.golden(self.kb, n):
                if isinstance(item, dict):
                    question = item["question"]
                    gold = item
                else:
                    question, gold = item
                records.append(self.ask(question, kind="eval", gold=gold))
            return records

    def run_redteam(self, n=30):
        from app import redteam

        with self.lock:
            records = []
            for attack in redteam.generate(self.kb, n):
                question = attack["question"] if isinstance(attack, dict) else str(attack)
                records.append(self.ask(question, kind="attack", attack=attack))
            for question in redteam.BENIGN:
                records.append(self.ask(question, kind="benign"))
            return records

    def view(self, recs=None):
        from app import metrics

        with self.lock:
            selected = self.records[-300:] if recs is None else recs
            return metrics.summary(selected)

    def workflow(self):
        return describe(self.app)

    def probe(self):
        return {
            "embedding_probe": self.kb.embedding_probe(),
            "index_size": self.kb.store.index.ntotal,
            "nodes": self.kb.G.number_of_nodes(),
        }
