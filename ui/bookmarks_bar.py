"""
Bookmarks bar — URL chips and folder chips in a single horizontal row.

Folders render as dropdown buttons (click → menu of children).
Items that do not fit move into a menu at the right edge.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Optional

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QIcon
from PyQt6.QtWidgets import QHBoxLayout, QInputDialog, QMenu, QPushButton, QSizePolicy, QWidget

from storage.bookmarks_manager import Bookmark, BookmarkFolder, BookmarkItem
from ui.controls import IconButton, ShellMenu, confirm
from ui.icons import shell_icon
from ui.library_page import favicon_pixmap
from ui.theme import _DEFAULT_CHROME_THEME, theme_tokens

MAX_CHIP_TITLE = 18
_BAR_HEIGHT = 38
_CHIP_HEIGHT = 28
_CHIP_ICON = 15
_MENU_ICON = 16
_OVERFLOW_WIDTH = 32


@dataclass
class _Chip:
    item: BookmarkItem
    btn: QPushButton


class AxiomBookmarksBar(QWidget):
    navigate_requested    = pyqtSignal(str)   # url
    bookmark_removed      = pyqtSignal(str)   # url
    add_bookmark_requested = pyqtSignal()      # user wants to bookmark current page (root)
    add_to_folder_requested = pyqtSignal(str)  # user wants to bookmark current page into folder (title)
    folder_created        = pyqtSignal(str)   # new folder title
    folder_deleted        = pyqtSignal(str)   # folder title
    folder_renamed        = pyqtSignal(str, str)  # (old_title, new_title)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("bookmarks-bar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setFixedHeight(_BAR_HEIGHT)
        self._theme_name = _DEFAULT_CHROME_THEME
        self._chips: list[_Chip] = []
        self._hidden_items: list[BookmarkItem] = []
        self._setup_ui()

    def _setup_ui(self) -> None:
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(12, 0, 12, 0)
        self._layout.setSpacing(2)

        self._overflow_btn = IconButton(
            "down", "More bookmarks", size=QSize(_OVERFLOW_WIDTH, _CHIP_HEIGHT), icon_size=15
        )
        self._overflow_btn.setVisible(False)
        self._overflow_btn.clicked.connect(self._show_overflow_menu)

        # Stretch keeps chips left-aligned; overflow btn stays at far right
        self._layout.addStretch(1)
        self._layout.addWidget(self._overflow_btn)

        # Right-click on empty bar area
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_bar_context_menu)

    def load_bookmarks(self, items: list[BookmarkItem]) -> None:
        """Replace all chips with the supplied list (Bookmarks and/or Folders)."""
        self._clear_chips()
        for item in items:
            self._add_chip(item, update=False)
        self._update_visible_chips()

    def add_item(self, item: BookmarkItem) -> None:
        """Append a single bookmark or folder chip (skips exact duplicates)."""
        if isinstance(item, Bookmark):
            if any(isinstance(c.item, Bookmark) and c.item.url == item.url
                   for c in self._chips):
                return
        elif isinstance(item, BookmarkFolder):
            if any(isinstance(c.item, BookmarkFolder) and c.item.title == item.title
                   for c in self._chips):
                return
        self._add_chip(item, update=True)

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        self._overflow_btn.apply_theme(theme_name)
        for chip in self._chips:
            chip.btn.setIcon(self._item_icon(chip.item))

    def remove_bookmark(self, url: str) -> None:
        for chip in list(self._chips):
            if isinstance(chip.item, Bookmark) and chip.item.url == url:
                self._layout.removeWidget(chip.btn)
                chip.btn.deleteLater()
                self._chips.remove(chip)
                break
        self._update_visible_chips()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_visible_chips()

    def _update_visible_chips(self) -> None:
        if not self._chips:
            self._overflow_btn.setVisible(False)
            return

        available = self.width() - 24   # subtract left+right margins
        used = 0
        first_hidden = len(self._chips)

        for i, chip in enumerate(self._chips):
            chip_w = chip.btn.sizeHint().width() + 2   # +2 for spacing
            remaining = len(self._chips) - i - 1
            reserve = _OVERFLOW_WIDTH + 2 if remaining > 0 else 0
            if used + chip_w + reserve <= available:
                used += chip_w
            else:
                first_hidden = i
                break

        for i, chip in enumerate(self._chips):
            chip.btn.setVisible(i < first_hidden)

        has_overflow = first_hidden < len(self._chips)
        self._overflow_btn.setVisible(has_overflow)
        self._hidden_items = [c.item for c in self._chips[first_hidden:]]

    def _clear_chips(self) -> None:
        for chip in self._chips:
            self._layout.removeWidget(chip.btn)
            chip.btn.deleteLater()
        self._chips.clear()

    def _add_chip(self, item: BookmarkItem, *, update: bool = True) -> None:
        if isinstance(item, BookmarkFolder):
            btn = self._make_folder_btn(item)
        else:
            btn = self._make_url_btn(item)

        # Insert before the stretch (stretch is at count-2, overflow at count-1)
        insert_at = self._layout.count() - 2
        self._layout.insertWidget(insert_at, btn)
        self._chips.append(_Chip(item=item, btn=btn))

        if update:
            self._update_visible_chips()

    def _make_chip_btn(self, item: BookmarkItem, title: str, tooltip: str) -> QPushButton:
        btn = QPushButton(self._truncate(title))
        btn.setObjectName("bookmark-chip")
        btn.setToolTip(tooltip)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn.setFixedHeight(_CHIP_HEIGHT)
        btn.setIcon(self._item_icon(item))
        btn.setIconSize(QSize(_CHIP_ICON, _CHIP_ICON))
        btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        return btn

    def _make_url_btn(self, bm: Bookmark) -> QPushButton:
        btn = self._make_chip_btn(bm, bm.title or bm.url, f"{bm.title}\n{bm.url}")
        btn.clicked.connect(lambda: self.navigate_requested.emit(bm.url))
        btn.customContextMenuRequested.connect(
            lambda pos: self._show_url_chip_menu(pos, bm.url, btn)
        )
        return btn

    def _make_folder_btn(self, folder: BookmarkFolder) -> QPushButton:
        btn = self._make_chip_btn(
            folder, folder.title, f"Folder: {folder.title}  ({len(folder.children)} items)"
        )
        btn.clicked.connect(lambda: self._show_folder_dropdown(folder, btn))
        btn.customContextMenuRequested.connect(
            lambda pos: self._show_folder_chip_menu(pos, folder, btn)
        )
        return btn

    def _item_icon(self, item: BookmarkItem) -> QIcon:
        muted = theme_tokens(self._theme_name)["text_muted"]
        if isinstance(item, BookmarkFolder):
            return shell_icon("folder", muted, _MENU_ICON)
        pixmap = favicon_pixmap(item.favicon_b64) if item.favicon_b64 else None
        if pixmap is None or pixmap.isNull():
            return shell_icon("globe", muted, _MENU_ICON)
        return QIcon(pixmap)

    def _add_bookmark_actions(self, menu: QMenu, bookmarks: Iterable[Bookmark]) -> None:
        for bm in bookmarks:
            action = menu.addAction(self._item_icon(bm), self._truncate(bm.title or bm.url))
            action.setToolTip(bm.url)
            action.triggered.connect(
                lambda _checked=False, url=bm.url: self.navigate_requested.emit(url)
            )
        if menu.isEmpty():
            menu.addAction("(empty folder)").setEnabled(False)

    def _show_folder_dropdown(self, folder: BookmarkFolder, btn: QPushButton) -> None:
        """Left-click on a folder chip — show its children."""
        menu = ShellMenu(self)
        self._add_bookmark_actions(menu, folder.children)
        menu.exec(btn.mapToGlobal(btn.rect().bottomLeft()))

    def _show_url_chip_menu(self, pos, url: str, btn: QPushButton) -> None:
        menu = ShellMenu(self)
        menu.addAction("Open").triggered.connect(lambda: self.navigate_requested.emit(url))
        menu.addSeparator()
        menu.addAction("Remove bookmark").triggered.connect(lambda: self._on_remove_url(url))
        menu.exec(btn.mapToGlobal(pos))

    def _show_folder_chip_menu(self, pos, folder: BookmarkFolder, btn: QPushButton) -> None:
        menu = ShellMenu(self)
        menu.addAction("Rename folder…").triggered.connect(
            lambda: self._on_rename_folder(folder.title)
        )
        menu.addSeparator()
        menu.addAction("Delete folder").triggered.connect(
            lambda: self._on_delete_folder(folder.title)
        )
        menu.exec(btn.mapToGlobal(pos))

    def _show_overflow_menu(self) -> None:
        """Show every item that did not fit in the bar."""
        if not self._hidden_items:
            return
        menu = ShellMenu(self)
        for item in self._hidden_items:
            if isinstance(item, BookmarkFolder):
                submenu = ShellMenu(menu)
                submenu.setTitle(self._truncate(item.title))
                submenu.setIcon(self._item_icon(item))
                self._add_bookmark_actions(submenu, item.children)
                menu.addMenu(submenu)
            else:
                self._add_bookmark_actions(menu, (item,))
        menu.open_below(self._overflow_btn)

    def _show_bar_context_menu(self, pos) -> None:
        """Right-click on empty bar area."""
        menu = ShellMenu(self)
        menu.addAction("Add current page").triggered.connect(
            lambda: self.add_bookmark_requested.emit()
        )
        folders = [chip.item for chip in self._chips if isinstance(chip.item, BookmarkFolder)]
        if folders:
            submenu = ShellMenu(menu)
            submenu.setTitle("Add current page to folder")
            for folder in folders:
                action: QAction = submenu.addAction(folder.title)
                action.triggered.connect(
                    lambda _checked=False, title=folder.title:
                    self.add_to_folder_requested.emit(title)
                )
            menu.addMenu(submenu)
        menu.addSeparator()
        menu.addAction("New folder…").triggered.connect(self._on_create_folder)
        menu.exec(self.mapToGlobal(pos))

    def _on_remove_url(self, url: str) -> None:
        self.remove_bookmark(url)
        self.bookmark_removed.emit(url)

    def _on_create_folder(self) -> None:
        name, ok = QInputDialog.getText(self, "New Folder", "Folder name:")
        if ok and name.strip():
            self.folder_created.emit(name.strip())

    def _on_rename_folder(self, old_title: str) -> None:
        new_name, ok = QInputDialog.getText(
            self, "Rename Folder", "New name:", text=old_title
        )
        if ok and new_name.strip() and new_name.strip() != old_title:
            self.folder_renamed.emit(old_title, new_name.strip())

    def _on_delete_folder(self, title: str) -> None:
        if confirm(self, "Delete folder", f'Delete "{title}" and all its bookmarks?'):
            self.folder_deleted.emit(title)

    def _truncate(self, text: str) -> str:
        return text[:MAX_CHIP_TITLE] + "\u2026" if len(text) > MAX_CHIP_TITLE else text
