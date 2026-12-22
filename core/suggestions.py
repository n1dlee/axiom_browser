"""Local-only ranking for the ONCA omnibox suggestion surface."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True)
class OmniboxCandidate:
    kind: str
    title: str
    value: str
    timestamp: float = 0.0
    tab_id: int | None = None


@dataclass(frozen=True)
class OmniboxSuggestion:
    kind: str
    title: str
    value: str
    subtitle: str = ""
    tab_id: int | None = None

    @property
    def display_text(self) -> str:
        source = {
            "tab": "Open tab",
            "bookmark": "Bookmark",
            "history": "History",
            "search": "Search",
        }.get(self.kind, self.kind.title())
        detail = f"  —  {self.subtitle}" if self.subtitle else ""
        return f"{source} · {self.title}{detail}"


def _host(value: str) -> str:
    try:
        return (urlsplit(value).hostname or "").removeprefix("www.")
    except ValueError:
        return ""


def _score(candidate: OmniboxCandidate, query: str) -> int | None:
    title = candidate.title.casefold()
    value = candidate.value.casefold()
    host = _host(candidate.value).casefold()
    tokens = query.casefold().split()
    haystack = f"{title} {value} {host}"
    if tokens and not all(token in haystack for token in tokens):
        return None

    score = {"tab": 35, "bookmark": 28, "history": 12}.get(candidate.kind, 0)
    folded = query.casefold()
    if value == folded or host == folded:
        score += 180
    elif value.startswith(folded):
        score += 125
    elif host.startswith(folded):
        score += 115
    elif title.startswith(folded):
        score += 95
    elif folded in host:
        score += 70
    elif folded in title:
        score += 55
    else:
        score += 35
    return score


def rank_omnibox_suggestions(
    query: str,
    candidates: list[OmniboxCandidate],
    *,
    limit: int = 8,
) -> list[OmniboxSuggestion]:
    """Rank and de-duplicate local suggestions without sending input anywhere."""
    clean_query = query.strip()
    if not clean_query or limit <= 0:
        return []

    ranked: dict[str, tuple[int, float, OmniboxCandidate]] = {}
    for candidate in candidates:
        value = candidate.value.strip()
        if not value or value.startswith(("data:", "javascript:")):
            continue
        score = _score(candidate, clean_query)
        if score is None:
            continue
        key = value.casefold().rstrip("/")
        item = (score, candidate.timestamp, candidate)
        previous = ranked.get(key)
        if previous is None or item[:2] > previous[:2]:
            ranked[key] = item

    ordered = sorted(ranked.values(), key=lambda item: (item[0], item[1]), reverse=True)
    suggestions = [
        OmniboxSuggestion(
            kind=candidate.kind,
            title=(candidate.title or _host(candidate.value) or candidate.value)[:72],
            value=candidate.value,
            subtitle=_host(candidate.value) or candidate.value,
            tab_id=candidate.tab_id,
        )
        for _score_value, _timestamp, candidate in ordered[:limit]
    ]

    # A search fallback is always last, so local destinations win by default.
    if len(suggestions) < limit:
        suggestions.append(OmniboxSuggestion(
            kind="search",
            title=clean_query[:96],
            value=clean_query,
            subtitle="Search the web",
        ))
    return suggestions[:limit]
