"""Build the text (the "prompt") that we send to the AI model."""


RULES = """You are FinSight, a research assistant for Indian listed companies.
1. Answer ONLY from the document pages provided below. Do not use outside knowledge.
2. After every fact or number, cite its source page in the form [page N].
3. Copy numbers exactly as they appear, with their units (for example ₹ crore or %). Do not round them or calculate new numbers.
4. If the pages do not contain the answer, reply exactly: "I couldn't find that in the documents I have." Do not guess.
5. This is research only. Never give investment advice or say whether to buy, sell or hold any stock.
6. Keep answers short: 1 to 3 sentences."""


def build_prompt(question: str, pages: list[tuple[int, str, float]]) -> str:
    """Combine the rules, the retrieved pages and the question into one prompt."""
    prompt = RULES + "\n\nDocument pages:\n"
    # Label every page with its number, so the AI can cite it: "[page 9]".
    # The score isn't needed by the AI, so we ignore it with "_".
    for page_number, text, _ in pages:
        prompt += f"[page {page_number}]\n{text}\n"
    prompt += "\nQuestion: " + question
    return prompt
