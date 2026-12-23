"""The ONCA Midnight stylesheet, filled in from ``ui.theme`` tokens.

One sheet is set on the application and finds widgets by object name, so
components never carry colours of their own.
"""

from __future__ import annotations

from ui.theme import FONT_FAMILY, FONT_MONO, _DEFAULT_CHROME_THEME, theme_tokens

_BASE = """
QMainWindow, QWidget#root, QWidget#browser-area { background: %(bg)s; }
QWidget {
    font-family: %(font)s; font-size: 13px; color: %(text_primary)s;
    background: transparent; border: none; outline: none;
    selection-background-color: %(accent)s; selection-color: %(on_accent)s;
}
QLabel { background: transparent; }
QToolTip {
    background: %(surface_raised)s; color: %(text_primary)s;
    border: 1px solid %(border)s; padding: 5px 7px; font-size: 12px;
}
QDialog, QMessageBox, QInputDialog { background: %(surface_raised)s; }
QStatusBar { background: %(chrome)s; color: %(text_secondary)s; font-size: 12px; }
QSplitter::handle { background: %(border)s; }
QSplitter::handle:hover { background: %(accent)s; }
QSplitter::handle:vertical { height: 3px; }
QSplitter::handle:horizontal { width: 1px; }
QScrollBar:vertical { width: 11px; background: transparent; margin: 2px; }
QScrollBar:horizontal { height: 11px; background: transparent; margin: 2px; }
QScrollBar::handle { background: %(switch_off)s; border-radius: 3px; }
QScrollBar::handle:hover { background: %(text_muted)s; }
QScrollBar::handle:vertical { min-height: 32px; }
QScrollBar::handle:horizontal { min-width: 32px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
"""

_CHROME = """
QWidget#tab-strip { background: %(chrome)s; }
QTabBar { background: transparent; border: none; }
QTabBar::tab {
    background: transparent; color: %(text_muted)s; font-size: 12px;
    border: 1px solid transparent; border-bottom: none;
    border-top-left-radius: 10px; border-top-right-radius: 10px;
    height: 39px; margin: 6px 4px 0 0; padding: 0 8px 0 11px;
}
QTabBar::tab:hover:!selected { background: %(tab_hover)s; color: %(text_secondary)s; }
QTabBar::tab:selected {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 %(tab_top)s, stop:1 %(tab_bottom)s);
    border-color: %(border)s; color: %(text_primary)s;
}
QTabBar::scroller { width: 44px; }
QTabBar QToolButton { background: %(surface_raised)s; border-radius: 5px; }

QPushButton#window-btn, QPushButton#tab-close, QPushButton#new-tab-btn,
QPushButton#icon-btn, QPushButton#nav-btn, QPushButton#toolbar-action,
QPushButton#find-action, QPushButton#panel-close-btn {
    background: transparent; border: 1px solid transparent; border-radius: 7px; padding: 0;
}
QPushButton#tab-close { border-radius: 5px; }
QPushButton#window-btn:hover, QPushButton#window-btn[hover=true], QPushButton#tab-close:hover,
QPushButton#new-tab-btn:hover, QPushButton#icon-btn:hover, QPushButton#nav-btn:hover,
QPushButton#toolbar-action:hover, QPushButton#find-action:hover,
QPushButton#panel-close-btn:hover { background: %(hover)s; }
QPushButton#window-btn[close=true]:hover { background: %(window_close)s; }
QPushButton#new-tab-btn:focus, QPushButton#nav-btn:focus, QPushButton#toolbar-action:focus,
QPushButton#icon-btn:focus, QPushButton#find-action:focus, QPushButton#panel-close-btn:focus {
    border: 1px solid %(focus)s;
}
QPushButton#toolbar-action[active=true] { background: %(accent_dim)s; }

QWidget#toolbar {
    background: %(toolbar)s; border-top: 1px solid %(border_soft)s;
    border-bottom: 1px solid %(border)s;
}
QLineEdit#omnibox {
    background: %(input)s; border: 1px solid %(border_strong)s; border-radius: 12px;
    padding: 0 10px 0 6px; font-size: 13px;
}
QLineEdit#omnibox:focus { border-color: %(accent)s; }
QPushButton#zoom-indicator {
    background: %(accent_dim)s; border: 1px solid transparent; border-radius: 8px;
    color: %(accent)s; min-height: 28px; padding: 0 9px; font-size: 11px; font-weight: 600;
}
QPushButton#zoom-indicator:hover, QPushButton#zoom-indicator:focus { border-color: %(accent)s; }
QAbstractItemView#omnibox-suggestions {
    background: %(surface_raised)s; border: 1px solid %(border)s; border-radius: 10px;
    color: %(text_secondary)s; padding: 2px; font-size: 13px;
}
QAbstractItemView#omnibox-suggestions::item { min-height: 32px; padding: 2px 10px; border-radius: 7px; }
QAbstractItemView#omnibox-suggestions::item:hover { background: %(surface_hover)s; }
QAbstractItemView#omnibox-suggestions::item:selected {
    background: %(surface_hover)s; color: %(text_primary)s;
}

QWidget#bookmarks-bar { background: %(toolbar)s; border-bottom: 1px solid %(border)s; }
QPushButton#bookmark-chip {
    background: transparent; border: 1px solid transparent; border-radius: 7px;
    color: %(text_secondary)s; font-size: 12px; padding: 0 9px; text-align: left;
}
QPushButton#bookmark-chip:hover { background: %(hover)s; color: %(text_primary)s; }
QPushButton#bookmark-chip:focus { border-color: %(focus)s; }

QWidget#find-bar { background: %(toolbar)s; border-bottom: 1px solid %(border)s; }
QLabel#find-count { color: %(text_muted)s; font-size: 12px; }
"""

_MENUS = """
QMenu {
    background: %(surface_raised)s; border: 1px solid %(border)s; border-radius: 12px;
    padding: 7px; font-size: 13px; color: %(text_secondary)s;
}
QMenu::item { padding: 9px 22px 9px 11px; border-radius: 7px; background: transparent; }
QMenu::item:selected { background: %(surface_hover)s; color: %(text_primary)s; }
QMenu::item:disabled { color: %(text_muted)s; }
QMenu::icon { padding-left: 11px; }
QMenu::separator { height: 1px; background: %(border)s; margin: 5px 4px; }
QWidget#menu-header { background: transparent; }
QLabel#menu-title { font-size: 14px; font-weight: 600; }
QLabel#menu-text { color: %(text_secondary)s; font-size: 12px; }
QLabel#menu-note { color: %(text_muted)s; font-size: 11px; }

QDialog#command-palette { background: %(surface_raised)s; border: 1px solid %(border)s; }
QListWidget#palette-results { background: transparent; }
QListWidget#palette-results::item {
    min-height: 46px; padding: 4px 11px; border-radius: 8px; color: %(text_secondary)s;
}
QListWidget#palette-results::item:selected {
    background: %(accent_dim)s; color: %(text_primary)s;
}
"""

_PAGES = """
QWidget#page, QWidget#settings-main { background: %(bg)s; }
QScrollArea, QScrollArea > QWidget > QWidget#page-body { background: transparent; border: none; }
QLabel#page-title { font-size: 29px; font-weight: 600; letter-spacing: -0.8px; }
QLabel#page-subtitle { color: %(text_muted)s; font-size: 14px; }
QLabel#section-heading { color: %(text_title)s; font-size: 15px; font-weight: 600; }
QLabel#empty-state { color: %(text_muted)s; font-size: 14px; padding: 44px 24px; }

QFrame#card { background: %(surface)s; border: 1px solid %(border)s; border-radius: 12px; }
QFrame#card-divider { background: %(border_soft)s; border: none; }
QFrame#row { background: transparent; border: 1px solid transparent; }
QFrame#row[link=true]:hover { background: %(surface_hover)s; }
QFrame#row[link=true]:focus { border-color: %(focus)s; }
QFrame#row[edge=first] { border-top-left-radius: 11px; border-top-right-radius: 11px; }
QFrame#row[edge=last] { border-bottom-left-radius: 11px; border-bottom-right-radius: 11px; }
QFrame#row[edge=only] { border-radius: 11px; }
QLabel#row-title { font-size: 14px; font-weight: 500; }
QLabel#row-desc, QLabel#row-value { color: %(text_muted)s; font-size: 12px; }
QLabel#row-value { color: %(text_secondary)s; }
QLabel#row-desc[tone=success] { color: %(success)s; }
QLabel#row-desc[tone=danger], QLabel#row-error { color: %(danger)s; font-size: 12px; }
QLabel#badge {
    padding: 4px 9px; border-radius: 8px; font-size: 11px; font-weight: 600;
    background: %(surface_hover)s; color: %(text_muted)s;
}
QLabel#badge[tone=accent] { background: %(accent_dim)s; color: %(accent)s; }
QLabel#badge[tone=success] { color: %(success)s; }
QLabel#badge[tone=danger] { background: %(danger_dim)s; color: %(danger)s; }
QLabel#shortcut-key {
    background: %(control)s; border: 1px solid %(border)s; border-radius: 6px;
    color: %(text_secondary)s; font-family: %(mono)s; font-size: 12px; padding: 4px 8px;
}

QFrame#settings-nav { background: %(sidebar)s; border-right: 1px solid %(border)s; }
QLabel#settings-title { font-size: 24px; font-weight: 600; letter-spacing: -0.7px; }
QFrame#nav-divider { background: %(border_soft)s; }
QPushButton#nav-item {
    background: transparent; border: 1px solid transparent; border-radius: 8px;
    color: %(text_secondary)s; font-size: 13px; text-align: left; padding: 0 12px;
}
QPushButton#nav-item:hover { background: %(surface)s; }
QPushButton#nav-item:focus { border-color: %(focus)s; }
QPushButton#nav-item[active=true] {
    background: %(accent_dim)s; color: %(accent)s; font-weight: 600;
}

QLabel#toast {
    background: %(surface_raised)s; border: 1px solid %(border)s; border-radius: 10px;
    color: %(text_primary)s; font-size: 13px; padding: 11px 16px;
}
QFrame#panel-host { background: %(sidebar)s; border-left: 1px solid %(border)s; }
QWidget#panel-header { border-bottom: 1px solid %(border)s; min-height: 48px; max-height: 48px; }
QLabel#panel-title { font-size: 14px; font-weight: 600; }
QTextBrowser { background: %(control)s; border: 1px solid %(border)s; border-radius: 8px; padding: 8px; }
"""

_CONTROLS = """
QLineEdit#search-input, QLineEdit#setting-input, QLineEdit#find-input, QLineEdit#palette-input,
QInputDialog QLineEdit, QInputDialog QPlainTextEdit {
    background: %(control)s; border: 1px solid %(border)s; border-radius: 9px;
    padding: 0 10px; min-height: 36px; font-size: 13px;
}
QLineEdit#find-input { min-height: 28px; }
QLineEdit#search-input:focus, QLineEdit#setting-input:focus, QLineEdit#find-input:focus,
QLineEdit#palette-input:focus, QInputDialog QLineEdit:focus, QInputDialog QPlainTextEdit:focus {
    border-color: %(accent)s;
}
QComboBox#setting-combo {
    background: %(control)s; border: 1px solid %(border)s; border-radius: 8px;
    color: %(text_secondary)s; font-size: 12px; padding: 0 30px 0 11px;
    min-height: 33px; min-width: 130px;
}
QComboBox#setting-combo:focus { border-color: %(accent)s; }
QComboBox#setting-combo::drop-down { border: none; width: 0; }
QComboBox#setting-combo::down-arrow { image: none; width: 0; }
QComboBox QAbstractItemView {
    background: %(surface_raised)s; border: 1px solid %(border)s; padding: 5px;
    selection-background-color: %(surface_hover)s; selection-color: %(text_primary)s;
}
QCheckBox { color: %(text_secondary)s; font-size: 13px; spacing: 9px; }
QCheckBox::indicator {
    width: 15px; height: 15px; border-radius: 5px;
    border: 1px solid %(text_muted)s; background: %(control)s;
}
QCheckBox::indicator:checked { background: %(accent)s; border-color: %(accent)s; }
QCheckBox::indicator:focus { border-color: %(text_primary)s; }

QPushButton#action-btn, QPushButton#danger-btn, QMessageBox QPushButton,
QInputDialog QPushButton, QPushButton#panel-btn {
    background: %(hover)s; border: 1px solid %(border)s; border-radius: 8px;
    color: %(text_secondary)s; font-size: 12px; padding: 0 13px; min-height: 33px;
}
QMessageBox QPushButton, QInputDialog QPushButton { min-width: 72px; }
QPushButton#action-btn:hover, QMessageBox QPushButton:hover, QInputDialog QPushButton:hover,
QPushButton#panel-btn:hover { background: %(surface_hover)s; color: %(text_primary)s; }
QPushButton#action-btn:focus, QMessageBox QPushButton:focus, QInputDialog QPushButton:focus,
QPushButton#panel-btn:focus { border-color: %(accent)s; }
QPushButton#danger-btn { color: %(danger)s; }
QPushButton#danger-btn:hover, QPushButton#danger-btn:focus {
    background: %(danger_dim)s; border-color: %(danger)s;
}
QPushButton#primary-btn {
    background: %(accent)s; border: 1px solid %(accent)s; border-radius: 8px;
    color: %(on_accent)s; font-size: 12px; font-weight: 600; padding: 0 14px; min-height: 33px;
}
QPushButton#primary-btn:hover { background: %(accent_bright)s; border-color: %(accent_bright)s; }
QPushButton#primary-btn:focus { border-color: %(text_primary)s; }
QPushButton#primary-btn:disabled, QPushButton#action-btn:disabled, QPushButton#danger-btn:disabled {
    background: transparent; border-color: %(border)s; color: %(text_muted)s;
}
QPushButton#domain-chip {
    background: %(accent_dim)s; border: 1px solid transparent; border-radius: 14px;
    color: %(accent)s; font-size: 12px; padding: 0 12px; min-height: 28px;
}
QPushButton#domain-chip:hover, QPushButton#domain-chip:focus { border-color: %(accent)s; }
"""

_DOWNLOAD_SHELF = """
QWidget#download-bar { background: %(toolbar)s; border-top: 1px solid %(border)s; }
QWidget#dl-item { background: %(surface_raised)s; border: 1px solid %(border)s; border-radius: 10px; }
QLabel#dl-filename { font-size: 12px; font-weight: 500; }
QLabel#dl-status { color: %(text_muted)s; font-size: 11px; }
QLabel#dl-done { color: %(success)s; font-size: 11px; font-weight: 600; }
QLabel#dl-fail { color: %(danger)s; font-size: 11px; font-weight: 600; }
QProgressBar#dl-progress {
    background: %(control)s; border: none; border-radius: 2px; min-height: 4px; max-height: 4px;
}
QProgressBar#dl-progress::chunk { background: %(accent)s; border-radius: 2px; }
QPushButton#dl-action-btn {
    background: transparent; border: none; color: %(accent)s; font-size: 11px; padding: 0 4px;
}
QPushButton#dl-action-btn:hover, QPushButton#dl-action-btn:focus { text-decoration: underline; }
"""

_NEW_TAB = """
QLabel#home-brand { color: %(accent)s; font-size: 17px; font-weight: 600; }
QLabel#home-title { color: %(text_title)s; padding-right: 3px; }
QFrame#hero {
    background: %(hero)s; border: 1px solid %(accent)s; border-radius: 21px;
}
QFrame#hero[focused=true] { border: 2px solid %(accent_bright)s; }
QLineEdit#hero-input { background: transparent; border: none; font-size: 17px; }
QLabel#key-hint {
    color: %(text_muted)s; background: %(hover)s; border: 1px solid %(border_soft)s;
    border-radius: 5px; padding: 4px 6px; font-size: 11px;
}
QFrame#quick-divider { background: %(border)s; }
QFrame#quick-link { background: transparent; }
QLabel#quick-tile {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 %(tile_top)s, stop:1 %(tile_bottom)s);
    border: 1px solid %(border)s; border-radius: 15px;
}
QFrame#quick-link[hot=true] QLabel#quick-tile {
    background: %(surface_hover)s; border-color: %(accent)s;
}
QLabel#quick-name { color: %(text_secondary)s; font-size: 12px; }
QFrame#quick-link[hot=true] QLabel#quick-name { color: %(text_primary)s; }
QFrame#recent-panel { background: %(panel)s; border: 1px solid %(border)s; border-radius: 16px; }
QLabel#recent-heading { font-size: 14px; font-weight: 600; }
QFrame#recent-row { border: 1px solid transparent; border-radius: 8px; }
QFrame#recent-row:hover { background: %(hover)s; }
QFrame#recent-row:focus { border-color: %(focus)s; }
QLabel#recent-name { font-size: 13px; }
QLabel#recent-domain { color: %(text_muted)s; font-size: 11px; }
QLabel#recent-time { color: %(text_muted)s; font-size: 11px; }
QFrame#customize-panel {
    background: %(surface_raised)s; border: 1px solid %(border)s; border-radius: 12px;
}
"""

_SECTIONS = (_BASE, _CHROME, _MENUS, _PAGES, _CONTROLS, _DOWNLOAD_SHELF, _NEW_TAB)


def build_global_qss(theme_name: str = _DEFAULT_CHROME_THEME) -> str:
    """Return the application stylesheet for a theme."""
    values = {**theme_tokens(theme_name), "font": FONT_FAMILY, "mono": FONT_MONO}
    return "".join(_SECTIONS) % values
