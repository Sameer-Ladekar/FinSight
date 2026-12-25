"""Small talk: a short AI reply, but never with numbers in it. The AI is faked, so nothing goes online."""

from finsight import agents


def use_fake_ai(monkeypatch, groq_reply, gemini_reply="Gemini says hello."):
    # monkeypatch swaps a function for the length of ONE test, then puts the real one back.
    def fake_groq(prompt, json_output, settings):
        if isinstance(groq_reply, Exception):
            raise groq_reply
        return groq_reply
    monkeypatch.setattr(agents, "ask_groq_once", fake_groq)
    monkeypatch.setattr(agents, "ask_gemini_once", lambda prompt, json_output, settings: gemini_reply)


def test_groq_reply_is_used(monkeypatch):
    use_fake_ai(monkeypatch, "Hi! I answer questions about five IT companies' results.")
    result = agents.small_talk({"question": "hi"})
    assert result["answer"] == "Hi! I answer questions about five IT companies' results."
    assert result["pages"] == []


def test_reply_with_a_digit_is_rejected(monkeypatch):
    # A digit could be a made-up figure, so that reply is thrown away and Gemini is tried next.
    use_fake_ai(monkeypatch, "TCS made ₹73,188 crore!")
    assert agents.small_talk({"question": "hi"})["answer"] == "Gemini says hello."


def test_too_long_reply_is_rejected(monkeypatch):
    use_fake_ai(monkeypatch, "blah " * 100)
    assert agents.small_talk({"question": "hi"})["answer"] == "Gemini says hello."


def test_both_fail_gives_the_fixed_reply_with_the_name(monkeypatch):
    use_fake_ai(monkeypatch, RuntimeError("Groq is down"), gemini_reply="We made 5 crore")
    answer = agents.small_talk({"question": "Hi I am Sameer"})["answer"]
    assert answer.startswith("Hi Sameer! I'm FinSight.")


def test_fixed_reply_does_not_treat_fine_as_a_name():
    assert agents.fixed_small_talk({"question": "I'm fine"})["answer"].startswith("Hi! I'm FinSight.")
