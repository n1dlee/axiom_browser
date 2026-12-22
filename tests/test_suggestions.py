from core.suggestions import OmniboxCandidate, rank_omnibox_suggestions


def test_open_tab_wins_duplicate_url_and_search_stays_last() -> None:
    candidates = [
        OmniboxCandidate("history", "Python", "https://python.org", 20),
        OmniboxCandidate("bookmark", "Python", "https://python.org/", 10),
        OmniboxCandidate("tab", "Python docs", "https://python.org", 5, tab_id=7),
    ]

    suggestions = rank_omnibox_suggestions("python", candidates)

    assert [item.kind for item in suggestions] == ["tab", "search"]
    assert suggestions[0].tab_id == 7
    assert suggestions[-1].value == "python"


def test_ranking_prefers_host_prefix_over_title_substring() -> None:
    candidates = [
        OmniboxCandidate("history", "GitHub notes", "https://example.com/notes"),
        OmniboxCandidate("history", "Projects", "https://github.com/openai"),
    ]

    suggestions = rank_omnibox_suggestions("git", candidates)

    assert suggestions[0].value == "https://github.com/openai"


def test_ranking_requires_every_query_token() -> None:
    candidates = [
        OmniboxCandidate("history", "Python docs", "https://docs.python.org"),
        OmniboxCandidate("history", "Python news", "https://example.com"),
    ]

    suggestions = rank_omnibox_suggestions("python docs", candidates)

    assert [item.value for item in suggestions] == [
        "https://docs.python.org",
        "python docs",
    ]


def test_ranking_filters_script_and_internal_page_values() -> None:
    candidates = [
        OmniboxCandidate("history", "Unsafe", "javascript:alert(1)"),
        OmniboxCandidate("history", "Internal", "data:text/html,secret"),
    ]

    suggestions = rank_omnibox_suggestions("secret", candidates)

    assert len(suggestions) == 1
    assert suggestions[0].kind == "search"


def test_ranking_respects_limit_and_empty_query() -> None:
    candidates = [
        OmniboxCandidate("history", f"Example {index}", f"https://example{index}.com")
        for index in range(10)
    ]

    assert rank_omnibox_suggestions("", candidates) == []
    assert len(rank_omnibox_suggestions("example", candidates, limit=3)) == 3
