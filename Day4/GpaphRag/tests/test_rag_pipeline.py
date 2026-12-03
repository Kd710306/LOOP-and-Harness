import json
import unittest
from io import BytesIO

from fastapi.testclient import TestClient
from langchain_core.documents import Document

from app import app
from rag_pipeline import (
    GRAPH,
    build_query_graph,
    evaluate_answer,
    visual_graph_data,
    word_error_rate,
)
from pypdf import PdfReader


class FakeVectorStore:
    def __init__(self, hits):
        self.hits = hits

    def similarity_search_with_score(self, question, k):
        return self.hits[:k]


class RagPipelineTests(unittest.TestCase):
    def test_graph_mode_expands_related_evidence_and_simple_mode_does_not(self):
        milk_ids = ["product-milk-001"]
        related_ids = ["supplier-ozark"]
        hits = [
            (
                Document(
                    page_content=f"Milk evidence {index}",
                    metadata={
                        "page": index,
                        "record_id": f"R-{index:04d}",
                        "entity_ids_json": json.dumps(milk_ids),
                    },
                ),
                float(index),
            )
            for index in range(1, 4)
        ]
        for page_number in (4, 5):
            hits.append(
                (
                    Document(
                        page_content=f"Unrelated vector match {page_number}",
                        metadata={
                            "page": page_number,
                            "record_id": f"R-{page_number:04d}",
                            "entity_ids_json": json.dumps(["product-tv-220"]),
                        },
                    ),
                    float(page_number),
                )
            )
        hits.append(
            (
                Document(
                    page_content="Supplier evidence",
                    metadata={
                        "page": 7,
                        "record_id": "R-0007",
                        "entity_ids_json": json.dumps(related_ids),
                    },
                ),
                6.0,
            )
        )
        store = FakeVectorStore(hits)

        graph_result = build_query_graph(
            "graph",
            graph_expansion=True,
            llm_synthesis=False,
            store=store,
        ).invoke({"question": "Who supplies milk?"})
        simple_result = build_query_graph(
            "simple",
            graph_expansion=True,
            llm_synthesis=False,
            store=store,
        ).invoke({"question": "Who supplies milk?"})

        self.assertIn("graph_expansion", graph_result["trace"])
        self.assertIn("Ozark Valley Foods", graph_result["context"])
        self.assertIn("Supplier evidence", graph_result["context"])
        self.assertNotIn("graph_expansion", simple_result["trace"])
        self.assertNotIn("Supplier evidence", simple_result["context"])
        self.assertNotIn("Related graph relationships", simple_result["context"])
        self.assertEqual(len(GRAPH["nodes"]), 254)

    def test_graph_visual_contains_every_pdf_report_node(self):
        graph = visual_graph_data(include_chunks=False)

        self.assertEqual(graph["statistics"]["documents"], 220)
        self.assertEqual(graph["statistics"]["nodes"], 254)
        self.assertEqual(graph["statistics"]["edges"], 935)

    def test_word_error_rate_uses_words_not_punctuation(self):
        self.assertEqual(word_error_rate("Great Value milk.", "great value milk"), 0)
        self.assertEqual(word_error_rate("great value milk", "great milk"), 1 / 3)

    def test_answer_metrics_check_terms_and_relevant_pages(self):
        result = evaluate_answer(
            {
                "answer": "Great Value milk has 84 units at Walmart Supercenter 1001.",
                "pages": [2, 4],
                "latency_ms": 150,
            },
            {
                "expected_terms": ["Great Value milk", "84"],
                "reference_answer": "Great Value milk has 84 units.",
                "relevant_pages": [2],
            },
        )

        self.assertEqual(result["accuracy"], 1.0)
        self.assertEqual(result["recall"], 1.0)
        self.assertGreaterEqual(result["wer"], 0)

    def test_sample_pdf_has_at_least_two_hundred_pages(self):
        with TestClient(app) as client:
            response = client.get("/api/sample-pdf")

        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(len(PdfReader(BytesIO(response.content)).pages), 200)

    def test_sample_graph_includes_all_synthetic_report_nodes(self):
        with TestClient(app) as client:
            response = client.get("/api/sample")

        self.assertEqual(response.status_code, 200)
        graph = response.json()
        self.assertEqual(graph["statistics"]["documents"], 220)
        self.assertGreaterEqual(graph["statistics"]["nodes"], 254)
        self.assertGreaterEqual(graph["statistics"]["edges"], 935)


if __name__ == "__main__":
    unittest.main()
