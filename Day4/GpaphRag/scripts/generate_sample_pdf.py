import json
from datetime import date, timedelta
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
PAGE_COUNT = 220

STORES = [
    ("store-1001", "Walmart Supercenter 1001", "Bentonville", "Arkansas"),
    ("store-2048", "Walmart Supercenter 2048", "Dallas", "Texas"),
    ("store-3012", "Walmart Supercenter 3012", "Phoenix", "Arizona"),
    ("store-4177", "Walmart Supercenter 4177", "Tampa", "Florida"),
    ("store-5230", "Walmart Supercenter 5230", "Columbus", "Ohio"),
    ("store-6381", "Walmart Supercenter 6381", "Denver", "Colorado"),
]

DEPARTMENTS = [
    ("department-grocery", "Grocery"),
    ("department-electronics", "Electronics"),
    ("department-home", "Home"),
    ("department-apparel", "Apparel"),
    ("department-health", "Health and Wellness"),
    ("department-toys", "Toys"),
    ("department-garden", "Garden Center"),
]

SUPPLIERS = [
    ("supplier-ozark", "Ozark Valley Foods", "Arkansas"),
    ("supplier-electrohub", "ElectroHub Distribution", "Texas"),
    ("supplier-homestead", "Homestead Home Goods", "Missouri"),
    ("supplier-northstar", "Northstar Apparel Supply", "Ohio"),
    ("supplier-wellsource", "WellSource Partners", "Tennessee"),
    ("supplier-playwell", "Playwell Manufacturing", "Georgia"),
    ("supplier-greenfield", "Greenfield Outdoor Supply", "Colorado"),
]

PRODUCTS = [
    ("product-milk-001", "Great Value Whole Milk, 1 gallon", "GV-MILK-1G", "department-grocery", "supplier-ozark", 3.48),
    ("product-coffee-014", "Great Value Ground Coffee, 24 oz", "GV-COFFEE-24", "department-grocery", "supplier-ozark", 8.96),
    ("product-cereal-031", "Great Value Honey Oats Cereal, 18 oz", "GV-CEREAL-18", "department-grocery", "supplier-ozark", 4.28),
    ("product-tv-220", "Onn 55 inch 4K Roku Smart TV", "ONN-TV-55-4K", "department-electronics", "supplier-electrohub", 248.00),
    ("product-tablet-105", "Onn 10 inch Android Tablet, 64 GB", "ONN-TAB-64", "department-electronics", "supplier-electrohub", 89.00),
    ("product-lamp-071", "Mainstays Ceramic Table Lamp", "MS-LAMP-CER", "department-home", "supplier-homestead", 19.84),
    ("product-sheet-042", "Mainstays Cotton Sheet Set, Queen", "MS-SHEET-QN", "department-home", "supplier-homestead", 34.96),
    ("product-shirt-018", "George Mens Crew Neck T Shirt", "GEORGE-TEE-M", "department-apparel", "supplier-northstar", 8.98),
    ("product-jacket-055", "Time and Tru Womens Packable Jacket", "TT-JACKET-W", "department-apparel", "supplier-northstar", 29.98),
    ("product-vitamins-009", "Spring Valley Vitamin D3, 100 count", "SV-D3-100", "department-health", "supplier-wellsource", 6.48),
    ("product-bandages-026", "Equate Flexible Fabric Bandages, 100 count", "EQ-BAND-100", "department-health", "supplier-wellsource", 5.24),
    ("product-blocks-113", "Mega Bloks First Builders Playset", "MB-BLOCK-80", "department-toys", "supplier-playwell", 14.97),
    ("product-doll-086", "My Life As Everyday Fashion Doll", "MLA-DOLL-12", "department-toys", "supplier-playwell", 19.97),
    ("product-hose-033", "Expert Gardener Expandable Garden Hose", "EG-HOSE-50", "department-garden", "supplier-greenfield", 24.88),
]

INVENTORY_ACTIONS = [
    "Review the shelf count during the morning walk and reconcile it with the handheld inventory record.",
    "Stage replenishment before the afternoon demand window and verify the receiving appointment.",
    "Check the backroom location first, then update the shelf quantity after the next cycle count.",
    "Use the department's standard rotation practice and record any damaged units before replenishing.",
]

SEASONAL_NOTES = [
    "Local demand was steady compared with the prior review period.",
    "The team noted a modest weekend lift and kept the next order within the normal cadence.",
    "A scheduled cycle count confirmed the reported on-hand quantity for this sample.",
    "The replenishment plan prioritizes shelf availability while avoiding excess backroom stock.",
]


def build_records():
    records = []
    for index in range(PAGE_COUNT):
        store = STORES[(index * 3 + 1) % len(STORES)]
        product = PRODUCTS[index % len(PRODUCTS)]
        department = next(item for item in DEPARTMENTS if item[0] == product[3])
        supplier = next(item for item in SUPPLIERS if item[0] == product[4])
        records.append(
            {
                "id": f"report-{index + 1:04d}",
                "record_id": f"R-{index + 1:04d}",
                "page": index + 1,
                "date": (date(2026, 1, 1) + timedelta(days=index)).isoformat(),
                "store_id": store[0],
                "store_name": store[1],
                "city": store[2],
                "state": store[3],
                "department_id": department[0],
                "department_name": department[1],
                "product_id": product[0],
                "product_name": product[1],
                "sku": product[2],
                "supplier_id": supplier[0],
                "supplier_name": supplier[1],
                "supplier_region": supplier[2],
                "price_usd": product[5],
                "inventory_units": 18 + ((index * 17 + 23) % 119),
                "weekly_sales_units": 12 + ((index * 11 + 9) % 87),
                "reorder_point_units": 22 + ((index * 7 + 4) % 58),
                "lead_time_days": 2 + ((index * 3 + 1) % 12),
                "fill_rate_percent": 92 + ((index * 5 + 2) % 8),
                "action": INVENTORY_ACTIONS[index % len(INVENTORY_ACTIONS)],
                "note": SEASONAL_NOTES[index % len(SEASONAL_NOTES)],
            }
        )
    return records


def graph_data(records):
    nodes = []
    for node_id, name, city, state in STORES:
        nodes.append(
            {
                "id": node_id,
                "type": "store",
                "properties": {"name": name, "city": city, "state": state},
            }
        )
    for node_id, name in DEPARTMENTS:
        nodes.append(
            {
                "id": node_id,
                "type": "department",
                "properties": {"name": name},
            }
        )
    for node_id, name, region in SUPPLIERS:
        nodes.append(
            {
                "id": node_id,
                "type": "supplier",
                "properties": {"name": name, "region": region},
            }
        )
    for node_id, name, sku, department_id, supplier_id, price in PRODUCTS:
        nodes.append(
            {
                "id": node_id,
                "type": "product",
                "properties": {
                    "name": name,
                    "sku": sku,
                    "department": department_id.removeprefix("department-"),
                    "supplier": supplier_id.removeprefix("supplier-"),
                    "price_usd": price,
                },
            }
        )

    edges = set()
    record_entities = {}
    for record in records:
        entity_ids = [
            record["store_id"],
            record["department_id"],
            record["product_id"],
            record["supplier_id"],
        ]
        record_entities[record["record_id"]] = entity_ids
        nodes.append(
            {
                "id": record["record_id"],
                "type": "document",
                "properties": {
                    "name": f"Inventory Report {record['record_id']}",
                    "page": record["page"],
                    "date": record["date"],
                    "store": record["store_name"],
                    "department": record["department_name"],
                    "product": record["product_name"],
                    "sku": record["sku"],
                    "supplier": record["supplier_name"],
                    "inventory_units": record["inventory_units"],
                    "weekly_sales_units": record["weekly_sales_units"],
                    "reorder_point_units": record["reorder_point_units"],
                    "lead_time_days": record["lead_time_days"],
                    "fill_rate_percent": record["fill_rate_percent"],
                    "price_usd": record["price_usd"],
                },
            }
        )
        edges.add((record["record_id"], record["store_id"], "located_at"))
        edges.add((record["record_id"], record["department_id"], "covers_department"))
        edges.add((record["record_id"], record["product_id"], "documents_product"))
        edges.add((record["record_id"], record["supplier_id"], "names_supplier"))
        edges.add((record["store_id"], record["department_id"], "has_department"))
        edges.add((record["store_id"], record["product_id"], "stocks"))
        edges.add((record["department_id"], record["product_id"], "contains"))
        edges.add((record["supplier_id"], record["product_id"], "supplies"))

    return {
        "nodes": nodes,
        "edges": [
            {"source": source, "target": target, "relation": relation}
            for source, target, relation in sorted(edges)
        ],
        "record_entities": record_entities,
        "records": records,
    }


def benchmark_questions(records):
    questions = []
    for index in [0, 5, 10, 15, 20, 25, 30, 35]:
        record = records[index]
        questions.append(
            {
                "id": f"inventory-{record['record_id']}",
                "question": (
                    f"In report {record['record_id']}, what is the on-hand inventory "
                    f"for {record['product_name']} at {record['store_name']}?"
                ),
                "reference_answer": (
                    f"{record['product_name']} has {record['inventory_units']} units "
                    f"on hand at {record['store_name']} in report {record['record_id']}."
                ),
                "expected_terms": [
                    record["product_name"],
                    str(record["inventory_units"]),
                    record["store_name"],
                ],
                "relevant_pages": [record["page"]],
            }
        )
    return questions


def page_story(record):
    return [
        f"<b>Report ID:</b> {escape(record['record_id'])} &nbsp;&nbsp; "
        f"<b>Review date:</b> {record['date']}<br/>"
        f"<b>Store:</b> {escape(record['store_name'])}, {escape(record['city'])}, "
        f"{escape(record['state'])}<br/>"
        f"<b>Department:</b> {escape(record['department_name'])}<br/>"
        f"<b>Product:</b> {escape(record['product_name'])} "
        f"(SKU {escape(record['sku'])})",
        f"The sample review records {record['inventory_units']} units on hand, "
        f"{record['weekly_sales_units']} units sold during the last seven days, and "
        f"a reorder point of {record['reorder_point_units']} units. The reported retail "
        f"price is ${record['price_usd']:.2f}. The supplier is "
        f"{escape(record['supplier_name'])}, with a planning lead time of "
        f"{record['lead_time_days']} days and a sample fill rate of "
        f"{record['fill_rate_percent']} percent.",
        f"{escape(record['note'])} {escape(record['action'])} If the on-hand quantity "
        f"falls below the reorder point, the department should review the next order "
        f"window against weekly sales and the stated supplier lead time. If inventory "
        f"remains above the reorder point, continue routine shelf checks and avoid "
        f"placing an unnecessary supplemental order.",
        f"This is fictional prototype content created for local retrieval testing. "
        f"It does not represent actual Walmart stores, suppliers, inventory, sales, "
        f"prices, policies, or operations. Similar sample records are included to "
        f"exercise text search, chunk retrieval, entity linking, and evidence citations.",
    ]


def on_page(canvas, document):
    canvas.saveState()
    canvas.setStrokeColor(colors.HexColor("#dce5ed"))
    canvas.line(0.7 * inch, 0.55 * inch, 7.8 * inch, 0.55 * inch)
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.HexColor("#627588"))
    canvas.drawString(0.72 * inch, 0.38 * inch, "Synthetic retail sample - not real Walmart data")
    canvas.drawRightString(7.78 * inch, 0.38 * inch, f"Sample page {document.page}")
    canvas.restoreState()


def create_pdf(records):
    output_path = DATA_DIR / "walmart_retail_sample.pdf"
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Title"],
        alignment=TA_CENTER,
        fontName="Helvetica-Bold",
        fontSize=15,
        leading=19,
        textColor=colors.HexColor("#0057a5"),
        spaceAfter=8,
    )
    section_style = ParagraphStyle(
        "SectionHeading",
        parent=styles["Heading2"],
        fontSize=10,
        leading=13,
        textColor=colors.HexColor("#0071ce"),
        spaceBefore=4,
        spaceAfter=3,
    )
    body_style = ParagraphStyle(
        "ReportBody",
        parent=styles["BodyText"],
        fontName="Helvetica",
        fontSize=9,
        leading=13,
        spaceAfter=7,
    )
    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=letter,
        rightMargin=0.72 * inch,
        leftMargin=0.72 * inch,
        topMargin=0.62 * inch,
        bottomMargin=0.78 * inch,
        title="Synthetic Walmart-Style Retail Operations Sample",
        author="Local GraphRAG Prototype",
    )
    story = []
    for record_index, record in enumerate(records):
        if record_index:
            story.append(PageBreak())
        story.append(
            Paragraph(
                f"Synthetic Retail Operations Case {record['record_id']}",
                title_style,
            )
        )
        story.append(Paragraph("Store and product profile", section_style))
        story.append(Paragraph(page_story(record)[0], body_style))
        detail_rows = [
            ["Inventory on hand", f"{record['inventory_units']} units"],
            ["Weekly sales", f"{record['weekly_sales_units']} units"],
            ["Reorder point", f"{record['reorder_point_units']} units"],
            ["Supplier lead time", f"{record['lead_time_days']} days"],
            ["Sample retail price", f"${record['price_usd']:.2f}"],
        ]
        table = Table(detail_rows, colWidths=[2.0 * inch, 4.9 * inch])
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eff6fc")),
                    ("TEXTCOLOR", (0, 0), (-1, -1), colors.HexColor("#24384c")),
                    ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                    ("FONTNAME", (1, 0), (1, -1), "Helvetica"),
                    ("FONTSIZE", (0, 0), (-1, -1), 9),
                    ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#dce5ed")),
                    ("LEFTPADDING", (0, 0), (-1, -1), 7),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.extend([Spacer(1, 3), table, Spacer(1, 7)])
        story.append(Paragraph("Inventory and replenishment notes", section_style))
        story.append(Paragraph(page_story(record)[1], body_style))
        story.append(Paragraph("Store operations guidance", section_style))
        story.append(Paragraph(page_story(record)[2], body_style))
        story.append(Paragraph(page_story(record)[3], body_style))

    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return output_path


def main():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    records = build_records()
    graph = graph_data(records)
    questions = benchmark_questions(records)
    pdf_path = create_pdf(records)
    (DATA_DIR / "walmart_retail_graph.json").write_text(
        json.dumps({key: value for key, value in graph.items() if key != "records"}, indent=2),
        encoding="utf-8",
    )
    (DATA_DIR / "benchmark_questions.json").write_text(
        json.dumps(questions, indent=2),
        encoding="utf-8",
    )
    print(f"Generated {PAGE_COUNT} synthetic PDF pages: {pdf_path}")
    print(f"Generated {len(graph['nodes'])} graph nodes and {len(graph['edges'])} relationships.")
    print(f"Generated {len(questions)} grounded benchmark questions.")


if __name__ == "__main__":
    main()
