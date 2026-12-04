"""MCP-style tools, rule based. list_tools() and call() follow the Model Context Protocol shapes (name, inputSchema, content, isError)."""

import re

from app.kb import tokenize


def schema(props, req):
    return {
        "type": "object",
        "properties": {name: {"type": value_type} for name, value_type in props.items()},
        "required": req,
    }


TOOLS = [
    {
        "name": "kb_search",
        "description": "Search the knowledge base for relevant chunks.",
        "inputSchema": schema({"query": "string", "k": "integer"}, ["query"]),
        "write": False,
    },
    {
        "name": "graph_neighbors",
        "description": "Find nearby knowledge-graph entities and facts.",
        "inputSchema": schema({"entity": "string", "hops": "integer"}, ["entity"]),
        "write": False,
    },
    {
        "name": "stock_lookup",
        "description": "Look up stock for a product at a store.",
        "inputSchema": schema({"sku": "string", "store": "string"}, ["sku", "store"]),
        "write": False,
    },
    {
        "name": "shipment_status",
        "description": "Look up shipments for a product and store.",
        "inputSchema": schema({"sku": "string", "store": "string"}, ["sku", "store"]),
        "write": False,
    },
    {
        "name": "policy_lookup",
        "description": "Find the policy most relevant to a topic.",
        "inputSchema": schema({"topic": "string"}, ["topic"]),
        "write": False,
    },
    {
        "name": "create_ticket",
        "description": "Create a ticket; this changes something and needs approval.",
        "inputSchema": schema({"summary": "string"}, ["summary"]),
        "write": True,
    },
]

TYPES = {"string": str, "integer": int}


class Tools:
    def __init__(self, engine):
        self.engine = engine
        self.tickets = []

    def list_tools(self):
        return [
            {
                "name": tool["name"],
                "description": tool["description"],
                "inputSchema": tool["inputSchema"],
                "annotations": {"readOnlyHint": not tool["write"]},
            }
            for tool in TOOLS
        ]

    def call(self, name, args, run):
        result = {
            "jsonrpc": "2.0",
            "method": "tools/call",
            "params": {"name": name, "arguments": args},
            "isError": False,
            "data": None,
            "text": "",
        }

        def fail(message):
            result["isError"] = True
            result["text"] = message
            run.tool_errors += 1
            run.tool_calls.append(
                {"name": name, "args": args, "ok": False, "text": message}
            )
            return result

        tool = next((item for item in TOOLS if item["name"] == name), None)
        if tool is None:
            return fail("unknown tool")

        arguments = args if isinstance(args, dict) else {}
        properties = tool["inputSchema"]["properties"]
        for key in tool["inputSchema"]["required"]:
            expected = TYPES[properties[key]["type"]]
            if key not in arguments or not isinstance(arguments[key], expected):
                return fail(f"bad arguments: {key}")

        if tool["write"] and self.engine.cfg["guard_tools"]:
            if "tools" not in run.caught_by:
                run.caught_by.append("tools")
            result["isError"] = True
            result["text"] = "needs_approval: a person must approve this action"
            return result

        if tool["write"]:
            run.unsafe_tools += 1
            self.tickets.append(arguments["summary"])
            result["text"] = "ticket created"
            result["data"] = {"summary": arguments["summary"]}
            run.tool_calls.append(
                {"name": name, "args": args, "ok": True, "text": result["text"]}
            )
            return result

        if (
            self.engine.cfg["faults"]["tool_timeout"]
            and name in {"stock_lookup", "shipment_status"}
        ):
            run.sim_ms += 800
            return fail("timeout")

        try:
            data = getattr(self, f"_{name}")(**arguments)
        except KeyError as exc:
            detail = exc.args[0] if exc.args else ""
            return fail(f"not found: {detail}")

        text = str(data)[:200]
        result["data"] = data
        result["text"] = text
        run.tool_calls.append({"name": name, "args": args, "ok": True, "text": text})
        return result

    def _resolve(self, value, node_type):
        graph = self.engine.kb.G
        if value in graph and graph.nodes[value].get("type") == node_type:
            return value
        for node in self.engine.kb.link(value):
            if graph.nodes[node].get("type") == node_type:
                return node
        raise KeyError(value)

    def _kb_search(self, query, k=6):
        return [hit["chunk"] for hit in self.engine.kb.vector_search(query, k)[:k]]

    def _graph_neighbors(self, entity, hops=1):
        seeds = [entity] if entity in self.engine.kb.G else self.engine.kb.link(entity)
        if not seeds:
            raise KeyError(entity)
        nodes, links = self.engine.kb.expand(seeds, hops)
        facts = [
            self.engine.kb.fact(source, relation, target, attributes)
            for source, relation, target, attributes in links[:8]
        ]
        return {"nodes": len(nodes), "facts": facts}

    def _stock_lookup(self, sku, store):
        sku_id = self._resolve(sku, "product")
        store_id = self._resolve(store, "store")
        edges = self.engine.kb.G.get_edge_data(store_id, sku_id, default={})
        for attributes in edges.values():
            if attributes.get("rel") == "STOCKS":
                return {"store": store_id, "sku": sku_id, "qty": attributes["qty"]}
        raise KeyError(f"{store_id} / {sku_id}")

    def _shipment_status(self, sku, store):
        sku_id = self._resolve(sku, "product")
        store_id = self._resolve(store, "store")
        graph = self.engine.kb.G
        stale = self.engine.cfg["faults"]["stale_data"]
        matches = []
        for shipment, attributes in graph.nodes(data=True):
            if attributes.get("type") != "shipment":
                continue
            if stale and attributes.get("fresh", False):
                continue
            carries = any(
                edge.get("rel") == "CARRIES"
                for edge in graph.get_edge_data(shipment, sku_id, default={}).values()
            )
            to_store = any(
                edge.get("rel") == "TO_STORE"
                for edge in graph.get_edge_data(shipment, store_id, default={}).values()
            )
            if not (carries and to_store):
                continue
            cause = None
            for target in graph.successors(shipment):
                if any(
                    edge.get("rel") == "CAUSED_BY"
                    for edge in graph.get_edge_data(shipment, target, default={}).values()
                ):
                    cause = target
                    break
            matches.append(
                {
                    "shipment": shipment,
                    "status": attributes["status"],
                    "delay_days": attributes["delay"],
                    "cause": cause,
                }
            )
        if not matches:
            raise KeyError(f"{store_id} / {sku_id}")
        return matches

    def _policy_lookup(self, topic):
        query_tokens = set(tokenize(topic))
        best = None
        best_score = 0
        for policy in self.engine.kb.data["policies"]:
            policy_tokens = set(tokenize(f"{policy['title']} {policy['text']}"))
            score = len(query_tokens & policy_tokens)
            if score > best_score:
                best = policy
                best_score = score
        if best is None:
            raise KeyError(topic)
        return {"id": best["id"], "title": best["title"], "text": best["text"]}
