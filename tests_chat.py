"""Offline tests for the chat loop in main.py (no Ollama, no network)."""
import builtins
import contextlib
import io

import agent_tools
import main


def test_ctrl_c_during_agent_send_rolls_back_history():
    original_send = agent_tools.ChatAgent.send
    original_input = builtins.input
    agents = []
    before_lengths = []

    def fake_send(self, user_message):
        agents.append(self)
        before_lengths.append(len(self.messages))
        # Simulate a partial turn: a user message and an unfinished tool call.
        self.messages.append({"role": "user", "content": user_message})
        self.messages.append({
            "role": "assistant",
            "content": "",
            "tool_calls": [{"function": {"name": "fetch_page", "arguments": {}}}],
        })
        raise KeyboardInterrupt

    answers = iter(["hello", "/help", "exit"])
    agent_tools.ChatAgent.send = fake_send
    builtins.input = lambda prompt="": next(answers)
    buffer = io.StringIO()
    try:
        with contextlib.redirect_stdout(buffer):
            main.run_chat()
    finally:
        agent_tools.ChatAgent.send = original_send
        builtins.input = original_input

    output = buffer.getvalue()
    assert len(agents) == 1, output
    assert len(agents[0].messages) == before_lengths[0], len(agents[0].messages)
    assert "Cancelled." in output, output
    assert "/auto" in output, output  # /help was reached after the interrupt


def test_french_help_lists_commands():
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        main._print_help("fr")
    help_text = buffer.getvalue()
    assert "/auto" in help_text, help_text
    assert "/extract" in help_text, help_text


if __name__ == "__main__":
    test_ctrl_c_during_agent_send_rolls_back_history()
    test_french_help_lists_commands()
    print("All chat tests passed.")
