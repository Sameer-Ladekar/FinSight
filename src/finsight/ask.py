"""
    uv run python -m finsight.ask "What was TCS revenue in Q2 FY27?"

The plain version, without LangGraph and without the citation check.
Kept as a baseline to compare against graph.py.
"""

import sys
import time

from finsight.graph import find_company, generate, retrieve

if __name__ == "__main__":
    question = " ".join(sys.argv[1:]) or "What was TCS revenue in Q2 FY27?"
    state = {"question": question, "tries": 0}

    state.update(find_company(state))

    start = time.perf_counter()
    state.update(retrieve(state))
    print(f"Search took {time.perf_counter() - start:.2f}s")

    start = time.perf_counter()
    state.update(generate(state))
    print(f"Gemini took {time.perf_counter() - start:.2f}s")

    print("Question:", question)
    print("Company:", state["company"] or "(none named, searched all)")
    print("Pages:", [f"{ticker} p{page_number}" for ticker, quarter, page_number, text in state["pages"]])
    print("Answer:", state["answer"])
