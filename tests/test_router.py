"""Understanding the question with plain code: which company, which quarter, which number, which path."""

from finsight.agents import find_metric, route_question
from finsight.graph import ALL_COMPANIES, find_company, find_quarter


# --- find_company ---
def test_find_company_by_name_or_ticker():
    assert find_company({"question": "Infosys or Wipro?"})["companies"] == ["INFY", "WIPRO"]
    assert find_company({"question": "HCLTech revenue"})["companies"] == ["HCLTECH"]   # "hcl" + "hcltech" = one


def test_no_company_named_means_all_five():
    assert find_company({"question": "Which company had the highest revenue?"})["companies"] == ALL_COMPANIES


# --- find_quarter ---
def test_find_quarter():
    assert find_quarter("TCS revenue in Q1 FY27") == ["Q1 FY27"]
    assert find_quarter("revenue for the september quarter") == ["Q2 FY27"]
    assert find_quarter("Did TCS revenue grow?") == ["Q1 FY27", "Q2 FY27"]   # growth needs both quarters
    assert find_quarter("What is TCS revenue?") == ["Q2 FY27"]               # none named: the latest


# --- find_metric (the AI is replaced by a fake function, so no Gemini call) ---
def test_find_metric_from_known_words():
    assert find_metric("What was TCS net profit?") == "net profit"
    assert find_metric("TCS operating margin?") == "operating margin"         # longest phrase wins over "margin"
    assert find_metric("TCS sales") == "revenue"


def test_find_metric_asks_the_ai_only_when_needed_and_drops_growth_words():
    fake_ai = lambda prompt, json_output: '{"metric": "order book growth"}'
    assert find_metric("How big is the TCS order book?", ask=fake_ai) == "order book"


def test_find_metric_falls_back_to_the_question_if_the_ai_fails():
    def broken_ai(prompt, json_output):
        raise RuntimeError("Gemini is busy")
    assert find_metric("Something odd?", ask=broken_ai) == "Something odd?"


# --- route_question: small talk, single agent or multi agent ---
def route(question):
    state = {"question": question, **find_company({"question": question})}
    return route_question(state)


def test_route_small_talk():
    assert route("hi") == "small_talk"
    assert route("Hi I am Sameer") == "small_talk"
    assert route("why are you repeating what I say") == "small_talk"


def test_route_single_and_multi():
    assert route("What was TCS revenue in Q2 FY27?") == "single"
    assert route("Did TCS revenue grow from Q1 to Q2 FY27?") == "multi"             # 2 quarters
    assert route("Which had the higher margin in Q2 FY27, Infosys or Wipro?") == "multi"
    assert route("Which company had the highest revenue in Q2 FY27?") == "multi"   # all 5 companies


def test_advice_questions_get_the_no_advice_reply():
    from finsight import agents
    for q in ["Should I buy HCLTech shares now?", "Should I sell my TCS shares?",
              "Is Infosys a good investment right now?", "Is Wipro worth buying?"]:
        assert agents.asks_for_advice(q), q
        assert route(q) == "small_talk"
        assert agents.small_talk({"question": q})["answer"] == agents.ADVICE_REPLY   # fixed text, no AI call


def test_normal_questions_are_not_advice():
    from finsight import agents
    for q in ["What was TCS revenue in Q2 FY27?", "Which had the higher operating margin in Q2 FY27, Infosys or Wipro?",
              "Did Infosys revenue grow from Q1 to Q2 FY27?", "What were HCLTech bookings in Q2 FY27?"]:
        assert not agents.asks_for_advice(q), q
