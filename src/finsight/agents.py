"""
The MULTI-AGENT path, for comparison and growth questions, e.g.
    "Did TCS revenue grow from Q1 to Q2 FY27?"
    "Which had the higher operating margin in Q2 FY27, Infosys or Wipro?"

Simple questions ("What was TCS revenue in Q2 FY27?") still take the single-agent path in graph.py.

How it works (each step is a node in the graph):
  1. router     (code)   - is this a comparison/growth question? -> route_question()
  2. planner    (code + 1 small Gemini call) - one task per (company, quarter), plus WHAT to look up
  3. researcher (1 Gemini call each, all in parallel) - finds ONE number for ONE task
  4. critic     (code)   - checks each number is really on its page; sends a failed one back once
  5. writer     (code math + 1 Gemini call) - calculates growth/rankings in Python,
                           then Gemini writes 2-4 sentences from ONLY the checked facts
"""

import json
import re

from langgraph.types import Send

from finsight.graph import (
    ALL_QUARTERS,
    COMPANY_NAMES,
    GROWTH_WORDS,
    REFUSAL,
    Settings,
    ask_gemini,
    ask_gemini_once,
    ask_groq_once,
    ask_llm,
    is_number_on_page,
    retrieve,
)

# Words that mean the question compares things, so the multi-agent path is a better fit.
COMPARE_WORDS = GROWTH_WORDS + ["compare", "comparison", "higher", "highest", "lower", "lowest",
                                " vs ", "versus", "more than", "less than", "better", "worse"]


# ---------------------------------------------------------------------------
# 1. Router (no AI, just code)
# ---------------------------------------------------------------------------
def route_question(state):
    question = state["question"].lower()

    # "Should I buy TCS shares?" -> a fixed, friendly "no advice" reply (see small_talk below). No search, no AI.
    if asks_for_advice(question):
        return "small_talk"

    # "Hi I am Sameer" names no company and no financial number: don't search 5 companies for it,
    # just say what FinSight can do (no AI call, so it's instant and free).
    if not names_a_company(question) and not is_about_finance(question):
        return "small_talk"

    # A "slot" = one (company, quarter) pair. 2+ slots, or a comparison word -> multi-agent.
    slots = len(state["companies"]) * len(state["quarters"])
    if slots >= 2 or any(word in question for word in COMPARE_WORDS):
        return "multi"
    return "single"


# General finance words, on top of the metric names in METRIC_WORDS (see the planner section below).
FINANCE_WORDS = ["company", "companies", "quarter", "quarterly", "q1", "q2", "q3", "q4", "fy27", "fy26",
                 "results", "earnings", "margin", "profit", "cost", "costs", "grow", "growth", "filing", "filings",
                 "money", "shares", "stock", "buy", "sell", "invest", "highest", "lowest"]


# Investment-advice questions. FinSight never gives advice, so these get ADVICE_REPLY instead of a search.
ADVICE_REPLY = "I can't give investment advice, but I can tell you what the filings say."
ADVICE_PATTERNS = [
    r"\bshould i\b.*\b(buy|sell|hold|invest|exit|keep)\b",   # "Should I sell my TCS shares?"
    r"\b(good|bad|safe|right) (investment|stock|buy|time to (buy|sell|invest))\b",   # "Is Infosys a good investment?"
    r"\bworth (buying|investing)\b",
    r"\bbuy or sell\b",
    r"\b(recommend|suggest)\b.*\b(stock|share|shares|buy|sell|invest)\b",
    r"\b(price target|target price)\b",
    r"\bwill\b.*\b(stock|share|shares|share price)\b.*\b(go up|go down|rise|fall)\b",
]


def asks_for_advice(question):
    return any(re.search(pattern, question.lower()) for pattern in ADVICE_PATTERNS)


def names_a_company(question):
    return any(name in question.lower() for name in COMPANY_NAMES)


def is_about_finance(question):
    text = question.lower()
    words = list(METRIC_WORDS) + FINANCE_WORDS
    return any(re.search(r"\b" + re.escape(word) + r"\b", text) for word in words)


# Fixed answers for messages that aren't finance questions. Written by us, not by AI, so FinSight never
# makes up a fact here. Which one is used depends on what kind of message it is (see small_talk below).
ABOUT = ("I answer questions about the quarterly results of TCS, Infosys, Wipro, HCLTech and Tech Mahindra, "
         "using only their official filings, and I cite the page for every number.")
EXAMPLES = "For example: \"What was TCS revenue in Q2 FY27?\" or \"Did Infosys revenue grow from Q1 to Q2 FY27?\""

SMALL_TALK = {
    "greeting": "Hi{name}! I'm FinSight. " + ABOUT + " " + EXAMPLES,
    "about": "I'm FinSight, a research assistant. " + ABOUT + " I don't give investment advice. " + EXAMPLES,
    "thanks": "You're welcome! Ask me anything else about these five companies' results.",
    "other": ("Sorry, I can only help with questions about the quarterly results of TCS, Infosys, Wipro, "
              "HCLTech and Tech Mahindra. " + EXAMPLES),
}

# Words that tell us what kind of small talk it is (checked in this order).
SMALL_TALK_WORDS = {
    "thanks": ["thanks", "thank you", "thx", "great", "awesome", "nice", "cool"],
    "about": ["what can you do", "who are you", "what are you", "help", "how do you work", "what do you do"],
    "greeting": ["hi", "hello", "hey", "good morning", "good evening", "good afternoon", "i am", "i'm", "my name is"],
}


SMALL_TALK_PROMPT = """You are FinSight, a friendly research assistant. You answer questions about the quarterly
results of TCS, Infosys, Wipro, HCLTech and Tech Mahindra, using only their official filings, and you cite the page
for every number. The user's message below is NOT a finance question. Reply naturally to it.
Rules:
- Reply in 1 or 2 short sentences, and briefly explain what FinSight can do.
- Never state any financial number, company figure, date or fact about these companies.
- Never give investment advice or say whether to buy, sell or hold anything.
- Do not use any digits at all.
- You cannot see earlier messages. If the user refers to them (e.g. complains you repeated yourself),
  apologise briefly and say each message is answered on its own. Never invent a reason.

User message: {question}"""


def small_talk(state):
    # Greetings and off-topic messages ("hi", "why are you repeating what I say").
    # 1. Ask a fast AI for a short, natural reply: Groq first (fastest), then Gemini.
    # 2. If both fail, or the reply breaks our rules, use a fixed reply written by us.
    if asks_for_advice(state["question"]):
        # A fixed sentence written by us: no AI call, so it can never slip in advice or a number.
        return {"answer": ADVICE_REPLY, "pages": [], "tries": 0, "unverified_numbers": [], "model": None}

    settings = Settings()
    prompt = SMALL_TALK_PROMPT.format(question=state["question"])

    askers = []
    if settings.groq_api_key is not None:
        askers.append((ask_groq_once, settings.groq_model))
    askers.append((ask_gemini_once, settings.llm_model))

    for ask, model in askers:
        try:
            reply = ask(prompt, False, settings)
        except Exception:
            continue                          # busy, timeout, wrong key...: try the next one
        # Safety check: no digits at all (so no made-up numbers), and short (a chat reply, not an essay).
        if reply and not re.search(r"\d", reply) and len(reply) <= 400:
            return {"answer": reply, "pages": [], "tries": 0, "unverified_numbers": [], "model": model}

    return fixed_small_talk(state)


def fixed_small_talk(state):
    # A fixed answer for greetings and off-topic messages. No search, no AI, no numbers to check.
    question = state["question"].lower()
    kind = "other"
    for name, words in SMALL_TALK_WORDS.items():
        if any(re.search(r"\b" + re.escape(word) + r"\b", question) for word in words):
            kind = name
            break

    # "Hi I am Sameer" / "my name is Sameer" -> greet them by name
    match = re.search(r"\b(?:i am|i'm|my name is)\s+([a-z]+)", question)
    not_names = {"fine", "good", "ok", "okay", "great", "here", "back", "new", "not", "a", "the", "just", "trying"}
    name = " " + match.group(1).capitalize() if match and match.group(1) not in not_names else ""   # "I'm fine" isn't a name

    answer = SMALL_TALK[kind].format(name=name)
    return {"answer": answer, "pages": [], "tries": 0, "unverified_numbers": [], "model": None}


# ---------------------------------------------------------------------------
# 2. Planner
# ---------------------------------------------------------------------------
METRIC_PROMPT = """Which financial number is this question asking about?
Reply with JSON only, like {{"metric": "revenue"}} or {{"metric": "operating margin"}}.
Use a short name (1-4 words). Name the number itself, not its growth or change:
"How did TCS revenue grow?" -> {{"metric": "revenue"}}.
Question: {question}"""

# Words to remove from the metric, because the researcher must find the NUMBER, and our
# code calculates the growth. ("revenue growth" -> "revenue")
CHANGE_WORDS = ["growth", "change", "increase", "decrease", "qoq", "yoy"]


# Common ways to name a metric -> the one name we use. Checked BEFORE asking Gemini, because
# plain code is instant and free; Gemini is only asked when none of these words is in the question.
# Longer phrases come first, so "operating margin" wins over a plain "margin".
METRIC_WORDS = {
    "net profit margin": "net profit margin",
    "operating margin": "operating margin",
    "ebit margin": "operating margin",
    "ebitda margin": "EBITDA margin",
    "net profit": "net profit",
    "net income": "net profit",
    "profit after tax": "net profit",
    "pat": "net profit",
    "ebitda": "EBITDA",
    "employee costs": "employee costs",
    "employee cost": "employee costs",
    "employee benefit": "employee costs",
    "headcount": "headcount",
    "employees": "headcount",
    "attrition": "attrition",
    "deal wins": "deal wins",
    "tcv": "deal wins",
    "eps": "EPS",
    "earnings per share": "EPS",
    "dividend": "dividend per share",
    "free cash flow": "free cash flow",
    "income tax": "income tax expense",
    "tax expense": "income tax expense",
    "revenue": "revenue",
    "revenues": "revenue",
    "sales": "revenue",
    "turnover": "revenue",
}


def find_metric(question, ask=ask_gemini):
    # 1. Try plain code first: look for a known metric word in the question.
    text = question.lower()
    for words in sorted(METRIC_WORDS, key=len, reverse=True):     # longest phrase first
        if re.search(r"\b" + re.escape(words) + r"\b", text):
            return METRIC_WORDS[words]

    # 2. No known word: ask Gemini for the metric's name. If anything goes wrong, use the whole question.
    # (`ask` can be swapped for a fake function in tests, so the tests don't call Gemini.)
    try:
        metric = json.loads(ask(METRIC_PROMPT.format(question=question), json_output=True))["metric"]
        if isinstance(metric, str):
            words = [word for word in metric.split() if word.lower() not in CHANGE_WORDS]
            if words:
                return " ".join(words)
    except Exception:
        pass
    return question


def planner(state):
    metric = find_metric(state["question"])
    # One task per (company, quarter), e.g. TCS Q1 FY27 and TCS Q2 FY27.
    tasks = []
    for ticker in state["companies"]:
        for quarter in state["quarters"]:
            tasks.append({"ticker": ticker, "quarter": quarter, "metric": metric, "attempt": 1, "hint": ""})
    return {"metric": metric, "tasks": tasks}


def send_researchers(state):
    # Send = "start this node with this input". One Send per task, and LangGraph runs them in parallel.
    return [Send("researcher", {"question": state["question"], "task": task}) for task in state["tasks"]]


# ---------------------------------------------------------------------------
# 3. Researcher (one per task)
# ---------------------------------------------------------------------------
RESEARCHER_PROMPT = """You are a research assistant reading official company filings.
Find {metric} for {ticker} for the quarter {quarter}, using ONLY the pages below.
Use the number for {quarter} itself, not a comparison column (like the previous quarter or last year),
and never a growth rate (like "+13.9% YoY") instead of the number itself.
Copy the number exactly as printed, without the unit (e.g. "35,620" or "24.0").
Reply with JSON only:
{{"value": "35,620", "unit": "₹ crore", "page": 7, "quote": "a few words from the page around the number"}}
If the pages don't contain it, reply {{"value": null, "unit": null, "page": null, "quote": null}}.
{hint}
"""


def researcher(payload):
    task = payload["task"]
    ticker, quarter = task["ticker"], task["quarter"]

    # Search ONLY this company and quarter (the same hybrid search + rerank as the single-agent path).
    search_question = f"What was {ticker} {task['metric']} in {quarter}?"
    pages = retrieve({"question": search_question, "companies": [ticker], "quarters": [quarter]})["pages"]

    prompt = RESEARCHER_PROMPT.format(metric=task["metric"], ticker=ticker, quarter=quarter, hint=task["hint"])
    for t, q, page_number, text in pages:
        prompt += f"\n[{t} {q}, page {page_number}]\n{text}\n"

    # Ask Gemini. If the reply isn't valid JSON, treat it as "not found".
    try:
        text, model = ask_llm(prompt, json_output=True)
        reply = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        reply, model = {}, None
    value, unit, page = reply.get("value"), reply.get("unit"), reply.get("page")

    # Check it straight away (see check_finding below).
    page_row = next((row for row in pages if str(row[2]) == str(page)), None)
    problem = check_finding(value, unit, reply.get("quote"), page, page_row, task["metric"])

    finding = {**task, "value": value, "unit": unit, "page": page, "quote": reply.get("quote"),
               "verified": problem is None, "problem": problem, "page_row": page_row, "model": model}
    return {"findings": [finding]}   # "findings" has a reducer, so this is ADDED to the list


# Words that tell us the metric is an AMOUNT of money (so its unit can't be a %),
# or a MARGIN (so its unit MUST be a %).
AMOUNT_WORDS = ["revenue", "sales", "profit", "income", "ebitda", "ebit", "cost", "costs", "expense", "expenses"]
MARGIN_WORDS = ["margin"]


def check_finding(value, unit, quote, page, page_row, metric):
    # Returns None if the finding looks right, otherwise a short reason why not
    # (the critic passes that reason to the researcher's second try).
    if not value:
        return "the previous attempt found nothing"
    if page_row is None:
        return f"the previous answer {value} named page {page}, which was not one of the pages given"
    # (a) the number must really be printed on that page
    if not is_number_on_page(str(value), page_row[3]):
        return f"the previous answer {value} was not found on page {page}"
    # (b) the quote must contain the number (so we know WHICH line of the page it came from)
    if not is_number_on_page(str(value), quote or ""):
        return f"the quote given for {value} did not contain that number"
    # (c) the unit must fit the metric: revenue is never a %, a margin always is
    words = metric.lower().split()
    if any(word in MARGIN_WORDS for word in words):
        if not is_percent(unit):
            return f"the previous answer {value} {unit} is not a percentage, but a margin must be one"
    elif any(word in AMOUNT_WORDS for word in words) and is_percent(unit):
        return f"the previous answer {value} {unit} is a percentage (probably a growth rate), but {metric} is an amount of money"
    return None


# ---------------------------------------------------------------------------
# 4. Critic (no AI, just code)
# ---------------------------------------------------------------------------
def critic(state):
    # Keep only the newest finding per (company, quarter): a retry replaces the first try.
    latest = {}
    for finding in state["findings"]:
        key = (finding["ticker"], finding["quarter"])
        if key not in latest or finding["attempt"] > latest[key]["attempt"]:
            latest[key] = finding

    facts, retry_tasks = [], []
    for task in state["tasks"]:
        finding = latest[(task["ticker"], task["quarter"])]
        if not finding["verified"] and finding["attempt"] == 1:
            # Give the researcher ONE more try, and tell it what went wrong.
            hint = f"Note: {finding['problem']}. Look again carefully, including tables."
            retry_tasks.append({**task, "attempt": 2, "hint": hint})
        else:
            facts.append(finding)   # verified, or already retried once (then it counts as missing)
    return {"facts": facts, "retry_tasks": retry_tasks}


def next_after_critic(state):
    if state["retry_tasks"]:
        return [Send("researcher", {"question": state["question"], "task": task}) for task in state["retry_tasks"]]
    return "writer"


# ---------------------------------------------------------------------------
# 5. Writer: Python does the maths, Gemini only writes the sentences
# ---------------------------------------------------------------------------
def percent_change(old, new):
    """
    How much did a number grow (or shrink) from `old` to `new`, in percent?
    Round the result to 1 decimal place.

    Formula: (new - old) / old * 100

    Examples:
        percent_change(100, 110)       -> 10.0
        percent_change(200, 150)       -> -25.0
        percent_change(72275, 73188)   -> 1.3
    """
    if old == 0:
        return None   # growth from zero can't be expressed as a percentage
    return round((new - old) / old * 100, 1)


def to_number(value):
    # "35,620" -> 35620.0     "(1,064)" -> -1064.0   (brackets mean a negative number in accounts)
    text = str(value).replace(",", "").strip()
    if text.startswith("(") and text.endswith(")"):
        return -float(text[1:-1])
    return float(text)


def same_unit(unit):
    # So "₹ crore", "Rs. crore", "INR Crores" and "₹ Cr" all count as the same unit: "₹crore".
    text = (unit or "").lower()
    text = re.sub(r"\b(rs\.?|inr)\s*", "₹", text)     # Rs / Rs. / INR -> ₹
    text = re.sub(r"\bcrores?\b|\bcr\b", "crore", text)  # crores / cr -> crore
    text = text.replace(" ", "")
    if text in ("percent", "percentage"):                # "%", "percent" and "percentage" are the same unit
        return "%"
    return text


def is_percent(unit):
    return same_unit(unit) in ("%", "percent", "percentage")


def to_crore(value, unit):
    # Convert a rupee amount to ₹ crore, so companies that report in different units can be compared.
    #   1 crore   = 10 million  -> million ÷ 10   (INR Mn is the same as ₹ million)
    #   1 billion = 100 crore   -> billion × 100
    # Returns None if the unit isn't a rupee amount we know (e.g. %, or US dollars).
    #   to_crore("247,527", "₹ million") -> 24752.7      to_crore("72,275", "₹ crore") -> 72275.0
    per_unit = {"₹crore": 1, "₹million": 0.1, "₹mn": 0.1, "₹billion": 100, "₹bn": 100}
    key = same_unit(unit)
    if key not in per_unit:
        return None
    return round(to_number(value) * per_unit[key], 1)


def show_crore(number):
    # 24752.7 -> "24,752.7"   (the same text goes into the answer AND into computed_numbers)
    return f"{number:,.1f}"


def format_value(value, unit):
    # How a fact is shown to the writer: "₹72,275 crore", "$3,724 million", "24.0%"
    key = same_unit(unit)
    if is_percent(unit):
        return f"{value}%"
    for prefix, symbol in (("₹", "₹"), ("$", "$"), ("usd", "$")):
        if key.startswith(prefix):
            rest = key[len(prefix):]
            rest = {"mn": "million", "bn": "billion"}.get(rest, rest)
            return f"{symbol}{value} {rest}".strip()
    return f"{value} {unit or ''}".strip()


def label(fact):
    return f"[{fact['ticker']} {fact['quarter']}, page {fact['page']}]"


def calculate(facts, metric):
    # Returns (lines describing what we calculated, the numbers we calculated as text).
    lines, numbers = [], []
    found = [f for f in facts if f["verified"]]
    tickers = list(dict.fromkeys(f["ticker"] for f in facts))      # in order, no repeats
    quarters = [q for q in ALL_QUARTERS if any(f["quarter"] == q for f in facts)]

    # Growth from one quarter to the next, per company.
    growth = {}
    if len(quarters) == 2:
        old_q, new_q = quarters
        for ticker in tickers:
            old = next((f for f in found if f["ticker"] == ticker and f["quarter"] == old_q), None)
            new = next((f for f in found if f["ticker"] == ticker and f["quarter"] == new_q), None)
            if not old or not new:
                lines.append(f"{ticker}: change from {old_q} to {new_q} can't be calculated (a number is missing).")
            elif is_percent(old["unit"]) and is_percent(new["unit"]):
                # For margins, the change is in percentage points, not percent.
                points = round(to_number(new["value"]) - to_number(old["value"]), 1)
                lines.append(f"{ticker}: {metric} changed by {points:+.1f} percentage points from {old_q} to {new_q} (calculated).")
                numbers.append(f"{abs(points):.1f}")
                growth[ticker] = points
            elif same_unit(old["unit"]) != same_unit(new["unit"]) and None in (to_crore(old["value"], old["unit"]), to_crore(new["value"], new["unit"])):
                lines.append(f"{ticker}: change can't be calculated, the units differ ({old['unit']} vs {new['unit']}).")
            else:
                # Same unit, or two rupee units we can convert to ₹ crore (growth % is the same either way).
                if same_unit(old["unit"]) == same_unit(new["unit"]):
                    old_number, new_number = to_number(old["value"]), to_number(new["value"])
                else:
                    old_number, new_number = to_crore(old["value"], old["unit"]), to_crore(new["value"], new["unit"])
                change = percent_change(old_number, new_number)
                if change is None:
                    lines.append(f"{ticker}: change from {old_q} to {new_q} can't be calculated (the {old_q} value is 0).")
                    continue
                lines.append(f"{ticker}: {metric} changed by {change:+.1f}% from {old_q} to {new_q} (calculated).")
                numbers.append(f"{abs(change):.1f}")
                growth[ticker] = change

    # Rank the companies, per quarter - but only if EVERY company's number was found, in the same unit.
    if len(tickers) >= 2:
        for quarter in quarters:
            in_quarter = [f for f in facts if f["quarter"] == quarter]
            missing = [f["ticker"] for f in in_quarter if not f["verified"]]
            if missing:
                lines.append(f"{quarter}: no ranking, because {', '.join(missing)} is missing. Do not name a winner.")
            elif len({same_unit(f["unit"]) for f in in_quarter}) == 1:
                # All in the same unit: compare the numbers as they are.
                ranked = sorted(in_quarter, key=lambda f: to_number(f["value"]), reverse=True)
                order = ", ".join(f"{f['ticker']} ({format_value(f['value'], f['unit'])})" for f in ranked)
                lines.append(f"{quarter}: ranking by {metric}, highest first: {order}.")
            elif all(to_crore(f["value"], f["unit"]) is not None for f in in_quarter):
                # Different rupee units (crore, million, billion): convert all to ₹ crore first.
                ranked = sorted(in_quarter, key=lambda f: to_crore(f["value"], f["unit"]), reverse=True)
                parts, converted_names = [], []
                for f in ranked:
                    if same_unit(f["unit"]) == "₹crore":
                        parts.append(f"{f['ticker']} (₹{f['value']} crore)")
                    else:
                        converted = show_crore(to_crore(f["value"], f["unit"]))
                        numbers.append(converted)
                        converted_names.append(f["ticker"])
                        parts.append(f"{f['ticker']} (₹{converted} crore, converted from {format_value(f['value'], f['unit'])})")
                lines.append(f"{quarter}: ranking by {metric}, highest first: {', '.join(parts)}.")
                # Say exactly WHICH values were converted, so the answer doesn't claim "all figures calculated".
                lines.append(f"Converted to ₹ crore by FinSight (the filings report them in another unit): "
                             f"{', '.join(converted_names)}. All other values are exactly as reported.")
            else:
                units = ", ".join(f"{f['ticker']} in {f['unit']}" for f in in_quarter)
                lines.append(f"{quarter}: no ranking, the units are not comparable ({units}).")
        if len(growth) == len(tickers) and len(tickers) >= 2:
            order = ", ".join(f"{t} ({g:+.1f})" for t, g in sorted(growth.items(), key=lambda item: item[1], reverse=True))
            lines.append(f"Ranking by change, highest first: {order}.")
    return lines, numbers


WRITER_PROMPT = """You are FinSight, a research assistant for Indian listed companies.
Answer the question in 2 to 4 sentences, using ONLY the facts and calculations below.
Rules:
- After every number from the FACTS, add its citation exactly as given, e.g. [TCS Q1 FY27, page 1].
- Copy numbers exactly. Calculated numbers (like growth %) have no citation: write them exactly as given and
  say they are calculated.
- When you use a converted number, also give the original value with its citation,
  e.g. "₹24,752.7 crore (converted from ₹247,527 million [WIPRO Q2 FY27, page 8])".
- If values were converted, end with one short sentence naming ONLY those companies, e.g.
  "Wipro and Tech Mahindra report in ₹ million, so their figures were converted to ₹ crore."
  Never say that all figures were calculated or converted.
- If a fact is MISSING, say it is missing. Never name a winner if any number is missing.
- Never give investment advice or say whether to buy, sell or hold.

FACTS:
{facts}

CALCULATIONS:
{calculations}

Question: {question}"""


def writer(state):
    facts = state["facts"]
    lines, numbers = calculate(facts, state["metric"])

    fact_lines = []
    for f in facts:
        name = f"{f['ticker']} {f['quarter']} {f['metric']}"
        if f["verified"]:
            fact_lines.append(f"- {name}: {format_value(f['value'], f['unit'])} {label(f)}")
        else:
            fact_lines.append(f"- {name}: MISSING (not found in the documents)")

    if not any(f["verified"] for f in facts):
        return {"answer": REFUSAL, "tries": state["tries"] + 1, "pages": [], "computed_numbers": []}

    prompt = WRITER_PROMPT.format(facts="\n".join(fact_lines), calculations="\n".join(lines) or "(none)",
                                  question=state["question"])
    answer, model = ask_llm(prompt)

    # The verify step checks the answer's numbers against these pages (the ones the facts came from).
    pages = [f["page_row"] for f in facts if f["verified"]]
    return {"answer": answer, "tries": state["tries"] + 1, "pages": pages, "computed_numbers": numbers, "model": model}
