"""Offline tests for agent_tools (no network, no Ollama)."""
import agent_tools


def _with_fake_fetch_page(fake, check):
    original = agent_tools.fetch_page
    agent_tools.fetch_page = fake
    try:
        check()
    finally:
        agent_tools.fetch_page = original


def test_blocked_redirect():
    def fake(url):
        return {
            "url": "https://example.com/x",
            "text": "external secret content",
            "fetched_at": "test",
            "content_hash": "0" * 64,
        }

    def check():
        known_urls = {agent_tools._url_key("https://cnas.dz")}
        cache = {}
        result = agent_tools.run_tool(
            "fetch_page",
            {"url": "https://cnas.dz"},
            known_urls=known_urls,
            cache=cache,
        )
        assert result.startswith("Blocked redirect:"), result
        assert "https://example.com/x" in result, result
        assert "external secret content" not in result, result
        assert agent_tools._url_key("https://example.com/x") not in known_urls
        assert not cache, cache

    _with_fake_fetch_page(fake, check)


def test_truncation_note():
    def fake_long(url):
        return {
            "url": url,
            "text": "a" * 6000,
            "fetched_at": "test",
            "content_hash": "0" * 64,
        }

    def fake_short(url):
        return {
            "url": url,
            "text": "b" * 100,
            "fetched_at": "test",
            "content_hash": "0" * 64,
        }

    def check_long():
        known_urls = {agent_tools._url_key("https://cnas.dz")}
        cache = {}
        result = agent_tools.run_tool(
            "fetch_page",
            {"url": "https://cnas.dz"},
            known_urls=known_urls,
            cache=cache,
        )
        assert "[truncated: showing the first 4000 of 6000 characters." in result, result[-300:]
        assert "Use get_links to find a more specific page if the answer is missing.]" in result

    def check_short():
        known_urls = {agent_tools._url_key("https://cnas.dz")}
        cache = {}
        result = agent_tools.run_tool(
            "fetch_page",
            {"url": "https://cnas.dz"},
            known_urls=known_urls,
            cache=cache,
        )
        assert "[truncated" not in result, result
        assert "b" * 100 in result

    _with_fake_fetch_page(fake_long, check_long)
    _with_fake_fetch_page(fake_short, check_short)


def test_extract_reply_text_ignores_thinking():
    result = agent_tools._extract_reply_text(
        {"content": "", "thinking": "secret reasoning"}
    )
    assert result == "", result
    assert "secret reasoning" not in result


if __name__ == "__main__":
    test_blocked_redirect()
    test_truncation_note()
    test_extract_reply_text_ignores_thinking()
    print("All agent tests passed.")
