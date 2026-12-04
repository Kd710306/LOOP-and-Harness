"""Demo: see every step of the knowledge base."""

import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.kb import KB, load_settings


def main():
    kb = KB(load_settings(), ROOT / "data" / "raw")
    stats = kb.build(1, True)

    print("BUILD")
    print(
        {
            key: stats[key]
            for key in (
                "docs",
                "chunks",
                "avg_tokens",
                "vocab",
                "dim",
                "index_size",
                "nodes",
                "edges",
            )
        }
    )
    print("DATA TYPES", stats["by_dtype"])
    print("NODE TYPES", stats["by_type"])

    question = kb.examples()[0]
    details = kb.inspect(question)
    print("QUESTION", question)
    print("TOKENS", details["tokens"])
    print("VECTOR", details["vector"], "TOTAL", details["dim"])
    print("ENTITIES", details["entities"])

    print("TOP 3 CHUNKS FROM THE VECTOR INDEX")
    for hit in kb.vector_search(question, 3)[:3]:
        print(hit["score"], hit["chunk"], hit["text"][:80])

    distances, facts = kb.expand(
        details["entities"],
        2,
        rels={"CARRIES", "TO_STORE", "CAUSED_BY"},
    )
    print("EXPANSION", len(distances), "nodes", len(facts), "facts")
    for source, relation, target, attributes in facts[:3]:
        print(kb.fact(source, relation, target, attributes))

    print("EMBEDDING SELF-CHECK", kb.embedding_probe())


if __name__ == "__main__":
    main()
