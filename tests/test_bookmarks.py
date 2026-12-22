import base64
import json

from storage.bookmarks_manager import Bookmark, BookmarksManager
from ui.newtab_page import generate_newtab_html


def test_html_import_merge_into_existing_folder_is_persisted(tmp_path) -> None:
    path = tmp_path / "bookmarks.json"
    manager = BookmarksManager(str(path))
    manager.add_folder("Work")

    exported = tmp_path / "import.html"
    exported.write_text(
        '<DL><p><DT><H3>Work</H3><DL><p>'
        '<DT><A HREF="https://example.com">Example</A>'
        '</DL><p></DL><p>',
        encoding="utf-8",
    )

    added = manager.import_from_html(str(exported))
    assert [item.url for item in added if isinstance(item, Bookmark)] == [
        "https://example.com"
    ]

    reloaded = BookmarksManager(str(path))
    reloaded.load()
    assert [item.url for item in reloaded.get_folder("Work").children] == [
        "https://example.com"
    ]


def test_chrome_import_merge_into_existing_folder_is_persisted(
    tmp_path, monkeypatch
) -> None:
    path = tmp_path / "bookmarks.json"
    manager = BookmarksManager(str(path))
    manager.add_folder("Work")

    chrome_path = tmp_path / "ChromeBookmarks"
    chrome_path.write_text(
        json.dumps(
            {
                "roots": {
                    "bookmark_bar": {
                        "children": [
                            {
                                "type": "folder",
                                "name": "Work",
                                "children": [
                                    {
                                        "type": "url",
                                        "url": "https://example.com",
                                        "name": "Example",
                                    }
                                ],
                            }
                        ]
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "storage.bookmarks_manager._chrome_bookmarks_path", lambda: str(chrome_path)
    )

    added = manager.import_from_chrome()
    assert any(
        isinstance(item, Bookmark) and item.url == "https://example.com"
        for item in added
    )

    reloaded = BookmarksManager(str(path))
    reloaded.load()
    assert [item.url for item in reloaded.get_folder("Work").children] == [
        "https://example.com"
    ]


def test_unsafe_bookmark_urls_are_rejected_case_insensitively(tmp_path) -> None:
    path = tmp_path / "bookmarks.json"
    path.write_text(
        json.dumps(
            [
                {"type": "url", "url": "JaVaScRiPt:alert(1)", "title": "Bad"},
                {"type": "url", "url": "https://safe.example", "title": "Safe"},
            ]
        ),
        encoding="utf-8",
    )
    manager = BookmarksManager(str(path))
    manager.load()
    assert [item.url for item in manager.get_flat()] == ["https://safe.example"]

    manager.add("DATA:text/html,<script>alert(1)</script>", "Bad")
    assert [item.url for item in manager.get_flat()] == ["https://safe.example"]


def test_malformed_bookmark_fields_do_not_discard_valid_entries(tmp_path) -> None:
    path = tmp_path / "bookmarks.json"
    path.write_text(
        json.dumps(
            [
                {"type": "url", "url": ["not", "text"], "title": 42},
                {
                    "type": "folder",
                    "title": 42,
                    "children": [
                        None,
                        {
                            "url": "https://safe.example",
                            "title": 42,
                            "favicon_b64": [],
                        },
                    ],
                },
            ]
        ),
        encoding="utf-8",
    )

    manager = BookmarksManager(str(path))
    manager.load()

    assert [item.url for item in manager.get_flat()] == ["https://safe.example"]
    assert manager.get_folder("Folder").children[0].title == ""


def test_newtab_escapes_titles_and_rejects_active_urls() -> None:
    html = generate_newtab_html(
        [Bookmark('javascript:alert(1)', '"<script>alert(2)</script>')]
    )
    assert 'href="#"' in html
    assert "<script>alert(2)</script>" not in html
    assert "&lt;script&gt;alert(2)" in html


def test_newtab_falls_back_for_malformed_search_template() -> None:
    html = generate_newtab_html([], search_url="https://search.example/?q={}&x={")
    assert "https://www.google.com/search?q={}" in html


def test_newtab_has_one_search_surface_and_reduced_motion_support() -> None:
    html = generate_newtab_html([])
    assert 'id="search-form"' not in html
    assert 'type="text"' not in html
    assert "Start typing in the address bar" in html
    assert "prefers-reduced-motion" in html


def test_bookmark_icon_update_persists_and_blank_update_does_not_erase(tmp_path) -> None:
    path = tmp_path / "bookmarks.json"
    manager = BookmarksManager(str(path))
    manager.add("https://example.com", "Example", "first-icon")

    manager.add("https://example.com", "Renamed", "")
    assert manager.get_flat()[0].favicon_b64 == "first-icon"
    assert manager.update_favicon("https://example.com", "second-icon") is True

    reloaded = BookmarksManager(str(path))
    reloaded.load()
    assert reloaded.get_flat()[0].title == "Renamed"
    assert reloaded.get_flat()[0].favicon_b64 == "second-icon"


def test_html_import_preserves_embedded_favicon(tmp_path) -> None:
    icon = base64.b64encode(b"small imported icon").decode("ascii")
    source = tmp_path / "bookmarks.html"
    source.write_text(
        f'<DL><p><DT><A HREF="https://example.com" '
        f'ICON="data:image/png;base64,{icon}">Example</A></DL><p>',
        encoding="utf-8",
    )
    manager = BookmarksManager(str(tmp_path / "bookmarks.json"))

    manager.import_from_html(str(source))

    assert manager.get_flat()[0].favicon_b64 == icon


def test_newtab_renders_cached_favicon_and_exposes_live_update_key() -> None:
    icon = base64.b64encode(b"cached icon").decode("ascii")
    html = generate_newtab_html([
        Bookmark("https://example.com/path", "Example", icon)
    ])

    assert f"data:image/png;base64,{icon}" in html
    assert 'data-url="https://example.com/path"' in html


def test_html_import_keeps_links_around_a_nested_folder(tmp_path) -> None:
    source = tmp_path / "bookmarks.html"
    source.write_text(
        '<H1>Bookmarks</H1><DL><p><DT><H3>Bar &amp; more</H3><DL><p>'
        '<DT><A HREF="https://before.example">Before</A>'
        '<DT><H3>Nested</H3><DL><p><DT><A HREF="https://nested.example">N</A></DL><p>'
        '<DT><A HREF="https://after.example">After</A></DL><p>'
        '<DT><A HREF="https://root.example">Root</A></DL><p>',
        encoding="utf-8",
    )
    manager = BookmarksManager(str(tmp_path / "bookmarks.json"))
    manager.import_from_html(str(source))

    folders = {
        name: [child.url for child in manager.get_folder(name).children]
        for name in manager.get_folder_names()
    }
    assert folders == {
        "Bar & more": ["https://before.example", "https://after.example"],
        "Nested": ["https://nested.example"],
    }
    assert manager.get_all()[-1].url == "https://root.example"


def test_chrome_import_keeps_deeply_nested_links(tmp_path) -> None:
    def folder(name, *children):
        return {"type": "folder", "name": name, "children": list(children)}

    link = {"type": "url", "url": "https://deep.example", "name": "Deep"}
    source = tmp_path / "Bookmarks"
    source.write_text(json.dumps({"roots": {
        "bookmark_bar": folder("Bar", folder("A", folder("B", folder("C", link)))),
    }}), encoding="utf-8")
    manager = BookmarksManager(str(tmp_path / "bookmarks.json"))
    manager.import_from_chrome_path(str(source))

    assert [child.url for child in manager.get_folder("A").children] == [
        "https://deep.example"
    ]


def _damaged_profile(tmp_path):
    """Save two bookmarks one after another, then damage the file."""
    path = tmp_path / "bookmarks.json"
    manager = BookmarksManager(str(path))
    manager.add("https://first.example", "First")
    manager.add("https://second.example", "Second")
    path.write_text('[{"type": "url", "url": "https://fir', encoding="utf-8")
    return path


def test_damaged_bookmarks_are_restored_from_the_backup(tmp_path) -> None:
    manager = BookmarksManager(str(_damaged_profile(tmp_path)))
    manager.load()

    assert manager.original_unreadable is True
    assert [item.url for item in manager.get_all()] == ["https://first.example"]


def test_saving_never_overwrites_a_damaged_bookmarks_file(tmp_path) -> None:
    path = _damaged_profile(tmp_path)
    damaged = path.read_bytes()
    manager = BookmarksManager(str(path))
    manager.load()
    manager.add("https://new.example", "New")

    [kept] = tmp_path.glob("bookmarks.json.damaged-*")
    assert kept.read_bytes() == damaged
    reopened = BookmarksManager(str(path))
    reopened.load()
    assert reopened.original_unreadable is False
    assert [item.url for item in reopened.get_all()] == [
        "https://first.example", "https://new.example",
    ]


def test_missing_bookmarks_file_is_an_ordinary_empty_profile(tmp_path) -> None:
    manager = BookmarksManager(str(tmp_path / "bookmarks.json"))
    manager.load()

    assert manager.original_unreadable is False
    assert manager.get_all() == []
