
from retrieval.retriever import Retriever


retriever = Retriever()

questions = [
    "What was ONGC Standalone's Revenue from Operations in FY 2024-25?",
    "What was ONGC Group's Revenue from Operations in FY 2024-25?",
    "Compare ONGC Standalone and Group PAT in FY 2024-25."
]

for question in questions:

    print("\n" + "=" * 80)
    print("QUESTION:", question)
    print("=" * 80)

    results = retriever.retrieve(
        query=question,
        top_k=5
    )

    for index, result in enumerate(results, start=1):

        print(f"\nRESULT {index}")
        print("File:", result.get("filename"))
        print("Page:", result.get("page"))
        print("Content type:", result.get("content_type"))
        print("Reporting scope:", result.get("reporting_scope"))
        print("Unit:", result.get("unit"))
        print("Table ID:", result.get("table_id"))
        print("Vector score:", result.get("vector_score"))
        print("Scope score:", result.get("scope_score"))
        print("Table score:", result.get("table_score"))
        print("Final score:", result.get("rerank_score"))
        print("Content:")
        print(result.get("text", "")[:700])
