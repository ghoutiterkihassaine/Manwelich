"""End-to-end test: the real ChatAgent loop, answered by a FAKE Gemini server that enforces Gemini 3's rules
(thought signatures, one result per call, same ids). No internet, no real key.

Run:  uv run tests_gemini_agent.py
"""
import json
import os

import agent_tools
from fake_gemini import TEST_KEY, FakeGemini, call_answer, check_conversation, error_answer, text_answer

PASSPORT_URL = "https://passeport.interieur.gov.dz"
FINAL = "Voici les documents : une demande signée. Source : " + PASSPORT_URL


def fake_model(fake: FakeGemini):
    """Calls each tool the agent offers, one per step, then answers. Rejects broken conversations like Gemini 3."""
    wanted = ["lookup_verified_procedure", "find_official_source", "fetch_page"]

    def respond(body, number):
        broken = check_conversation(body["contents"])
        if broken:
            fake.violations += broken
            return error_answer(400, "Function call is missing a thought_signature: " + "; ".join(broken), state="INVALID_ARGUMENT")
        declared = [d["name"] for tool in body.get("tools", []) for d in tool["functionDeclarations"]]
        results = sum(1 for c in body["contents"] for p in c["parts"] if "functionResponse" in p)
        last_user_text = max(i for i, c in enumerate(body["contents"]) if c["role"] == "user" and any("text" in p for p in c["parts"]))
        done_this_turn = sum(1 for c in body["contents"][last_user_text:] for p in c["parts"]
                             if "functionResponse" in p or p.get("text", "").startswith("[Result of the tool"))
        sequence = [name for name in wanted if name in declared]
        if declared and done_this_turn < len(sequence):
            name = sequence[done_this_turn]
            args = {"url": PASSPORT_URL} if name == "fetch_page" else {"topic": "passport"}
            return 200, call_answer(name, args, number)
        return 200, text_answer(FINAL)

    return respond


def setup(fake):
    os.environ.update(GEMINI_API_KEY=TEST_KEY, MANWELICH_PROVIDER="gemini", GEMINI_MODEL="gemini-test",
                      GEMINI_FALLBACK_MODELS="", GEMINI_BASE_URL=fake.base_url, GEMINI_TIMEOUT="5")
    import llm
    llm._cooldown.clear()
    llm.models_used.clear()
    agent_tools.VERBOSE = False
    agent_tools.fetch_page = lambda url: {"url": url, "text": "Pièces à fournir : une demande signée.", "fetched_at": "x", "content_hash": "0"}


def test_full_conversation_with_tools_over_several_turns():
    fake = FakeGemini()
    fake.respond = fake_model(fake)
    setup(fake)
    try:
        agent = agent_tools.ChatAgent(max_steps=8, language="auto")
        reply = agent.send("What documents do I need for a passport?")
        assert reply == FINAL
        used = [e["name"] for e in agent.trace if e["type"] == "tool_call"]
        assert used[-1] == "fetch_page" and len(used) >= 1, used
        assert len(fake.requests) == len(used) + 1  # one request per tool step, then the answer
        assert fake.violations == [], fake.violations
        assert all(r["key"] == TEST_KEY and TEST_KEY not in json.dumps(r["body"]) for r in fake.requests)
        assert "tools" in fake.requests[0]["body"] and "systemInstruction" in fake.requests[0]["body"]
        # the agent's own history keeps the original Gemini part (it holds the thought signature)
        saved = [c for m in agent.messages if m.get("role") == "assistant" for c in m.get("tool_calls", [])]
        assert saved and all(c["_gemini_part"]["thoughtSignature"].startswith("SIG-") for c in saved)

        # a second question: the history now contains earlier function calls and results
        before = len(fake.requests)
        assert agent.send("And for a minor?") == FINAL
        assert len(fake.requests) > before and fake.violations == [], fake.violations
        assert agent.messages[-1] == {"role": "assistant", "content": FINAL}
    finally:
        fake.stop()


def test_a_model_that_becomes_busy_mid_conversation_hands_over_to_the_next_one():
    fake = FakeGemini()
    normal = fake_model(fake)

    def respond(body, number):
        model = fake.requests[-1]["path"].split("/models/")[1].split(":")[0]
        has_results = any("functionResponse" in p for c in body["contents"] for p in c["parts"])
        if model == "model-a" and has_results:  # model-a answers the first step, then gets overloaded
            return error_answer(503, "This model is currently experiencing high demand.", state="UNAVAILABLE")
        return normal(body, number)

    fake.respond = respond
    setup(fake)
    os.environ.update(GEMINI_MODEL="model-a", GEMINI_FALLBACK_MODELS="model-b")
    try:
        agent = agent_tools.ChatAgent(max_steps=8, language="auto")
        assert agent.send("What documents do I need for a passport?") == FINAL
        models = [r["path"].split("/models/")[1].split(":")[0] for r in fake.requests]
        assert models[0] == "model-a" and models[-1] == "model-b" and "model-b" in models, models
        assert fake.violations == [], fake.violations  # the new model never received the old model's signatures
        assert not any(e["type"] == "error" for e in agent.trace)
        import llm
        assert llm.models_used == ["model-a", "model-b"]
    finally:
        fake.stop()


def test_step_limit_still_gives_an_answer_without_tools():
    fake = FakeGemini()
    fake.respond = fake_model(fake)
    setup(fake)
    try:
        agent = agent_tools.ChatAgent(max_steps=1, language="auto")
        assert agent.send("What documents do I need for a passport?") == FINAL
        last = fake.requests[-1]["body"]
        assert "tools" not in last  # the closing request declares no tools...
        assert all("functionCall" not in p and "functionResponse" not in p for c in last["contents"] for p in c["parts"])  # ...so history is plain text
        assert "Stop calling tools now" in last["contents"][-1]["parts"][-1]["text"]
        assert fake.violations == []
    finally:
        fake.stop()


def test_a_bad_key_gives_a_clear_message_and_never_shows_the_key():
    fake = FakeGemini()
    setup(fake)
    os.environ["GEMINI_API_KEY"] = "AIzaWRONG_KEY_0123456789abcdefghijkl"
    try:
        agent = agent_tools.ChatAgent(max_steps=4, language="auto")
        reply = agent.send("Hello!")
        assert "Could not get an answer from Gemini" in reply and "API key is not valid" in reply
        assert "WRONG_KEY" not in reply and "11434" not in reply and "Ollama" not in reply
        assert any(e["type"] == "error" for e in agent.trace)
        arabic = agent_tools.ChatAgent(max_steps=4, language="ar").send("مرحبا")
        assert "تعذر الحصول على إجابة من Gemini" in arabic
    finally:
        fake.stop()


def test_extraction_through_gemini():
    import extractor
    from schema import Procedure, RequiredDocument

    page = "Passeport biométrique\nUne demande signée par l'intéressé.\nTimbre fiscal : 6 000 DA.\n" * 8
    answer = Procedure(title="Passeport", fees="6 000 DA",
                       required_documents=[RequiredDocument(name="Demande", source_quote="Une demande signée par l'intéressé.")]).model_dump_json()
    fake = FakeGemini(lambda body, n: (200, text_answer(answer)))
    setup(fake)
    try:
        procedure, warnings = extractor.extract_with_report(page)
        assert procedure.title == "Passeport" and warnings == [], warnings
        config = fake.requests[0]["body"]["generationConfig"]
        assert config["responseMimeType"] == "application/json" and "$defs" in config["responseJsonSchema"]
        assert "tools" not in fake.requests[0]["body"] and fake.requests[0]["key"] == TEST_KEY
    finally:
        fake.stop()


def test_ollama_is_still_the_default_without_a_key():
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "MANWELICH_PROVIDER"):
        os.environ.pop(name, None)
    import llm
    assert llm.provider() == "ollama" and llm.model_name() == "qwen3.5:4b"


if __name__ == "__main__":
    test_full_conversation_with_tools_over_several_turns()
    test_a_model_that_becomes_busy_mid_conversation_hands_over_to_the_next_one()
    test_step_limit_still_gives_an_answer_without_tools()
    test_a_bad_key_gives_a_clear_message_and_never_shows_the_key()
    test_extraction_through_gemini()
    test_ollama_is_still_the_default_without_a_key()
    print("All Gemini agent tests passed.")
