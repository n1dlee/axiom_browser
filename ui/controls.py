"""Themed building blocks shared by every ONCA surface."""

from __future__ import annotations

from PyQt6.QtCore import QPoint, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QKeyEvent, QMouseEvent, QPainter, QPen, QResizeEvent
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QFrame, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton,
    QSizePolicy, QStyle, QStyleOptionButton, QWidget,
)

from ui.icons import shell_icon
from ui.theme import _DEFAULT_CHROME_THEME, theme_tokens


def repolish(widget: QWidget) -> None:
    """Re-evaluate stylesheet rules after a dynamic property changed."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def confirm(parent: QWidget, title: str, text: str) -> bool:
    """Ask before a destructive action; Cancel is the default answer."""
    answer = QMessageBox.question(
        parent, title, text,
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
        QMessageBox.StandardButton.Cancel,
    )
    return answer == QMessageBox.StandardButton.Yes


class IconLabel(QLabel):
    """A decorative icon tinted by a colour token."""

    def __init__(
        self, name: str, size: int = 18, role: str = "text_secondary",
        theme_name: str = _DEFAULT_CHROME_THEME, parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._name = name
        self._size = size
        self._role = role
        self.setFixedSize(size, size)
        self.apply_theme(theme_name)

    def apply_theme(self, theme_name: str) -> None:
        color = theme_tokens(theme_name)[self._role]
        icon = shell_icon(self._name, color, self._size)
        self.setPixmap(icon.pixmap(QSize(self._size, self._size), self.devicePixelRatioF()))


class IconButton(QPushButton):
    """An icon-only button with an accessible name and a tooltip."""

    def __init__(
        self, name: str, label: str, shortcut: str = "", *, object_name: str = "icon-btn",
        size: QSize = QSize(32, 32), icon_size: int = 17, role: str = "text_secondary",
        theme_name: str = _DEFAULT_CHROME_THEME, parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setFixedSize(size)
        self.setIconSize(QSize(icon_size, icon_size))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._name = name
        self._role = role
        self._theme_name = theme_name
        self.set_label(label, shortcut)
        self._refresh_icon()

    def set_label(self, label: str, shortcut: str = "") -> None:
        self.setAccessibleName(label)
        self.setToolTip(f"{label}  ({shortcut})" if shortcut else label)

    def set_icon(self, name: str, role: str | None = None) -> None:
        self._name = name
        self._role = role or self._role
        self._refresh_icon()

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        self._refresh_icon()

    def _refresh_icon(self) -> None:
        tokens = theme_tokens(self._theme_name)
        self.setIcon(shell_icon(
            self._name, tokens[self._role], self.iconSize().width(), tokens["switch_off"]
        ))


class TextIconButton(QPushButton):
    """A labelled button with a leading icon."""

    def __init__(
        self, name: str, label: str, object_name: str = "action-btn", icon_size: int = 15,
        role: str = "text_secondary", parent: QWidget | None = None,
    ) -> None:
        # Qt has no setting for the gap between a button's icon and its text.
        super().__init__(f" {label}", parent)
        self.setAccessibleName(label)
        self.setObjectName(object_name)
        self.setIconSize(QSize(icon_size, icon_size))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._name = name
        self._role = role
        self.apply_theme(_DEFAULT_CHROME_THEME)

    def set_role(self, role: str, theme_name: str) -> None:
        self._role = role
        self.apply_theme(theme_name)

    def apply_theme(self, theme_name: str) -> None:
        color = theme_tokens(theme_name)[self._role]
        self.setIcon(shell_icon(self._name, color, self.iconSize().width()))


class ToggleSwitch(QCheckBox):
    """A checkbox drawn as a switch; keeps native keyboard and accessibility."""

    _TRACK = QSize(40, 23)
    _RING = 2

    def __init__(self, label: str, checked: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._tokens = theme_tokens()
        self.setAccessibleName(label)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(self.sizeHint())

    def sizeHint(self) -> QSize:
        return self._TRACK + QSize(2 * self._RING, 2 * self._RING)

    def hitButton(self, pos: QPoint) -> bool:
        return self.rect().contains(pos)

    def set_checked_silently(self, checked: bool) -> None:
        self.blockSignals(True)
        self.setChecked(checked)
        self.blockSignals(False)
        self.update()

    def apply_theme(self, theme_name: str) -> None:
        self._tokens = theme_tokens(theme_name)
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(self._RING, self._RING, self._TRACK.width(), self._TRACK.height())
        on = self.isChecked()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(self._tokens["accent" if on else "switch_off"]))
        painter.drawRoundedRect(track, track.height() / 2, track.height() / 2)
        knob = 17.0
        left = track.right() - knob - 3 if on else track.left() + 3
        painter.setBrush(QColor(self._tokens["on_accent" if on else "switch_knob"]))
        painter.drawEllipse(QRectF(left, track.top() + 3, knob, knob))
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(self._tokens["text_primary"]), 1.4))
            ring = track.adjusted(-1.2, -1.2, 1.2, 1.2)
            painter.drawRoundedRect(ring, ring.height() / 2, ring.height() / 2)


class CheckBox(QCheckBox):
    """A checkbox whose check mark is drawn from the shell icon set."""

    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(label, parent)
        self._mark = theme_tokens()["on_accent"]

    def apply_theme(self, theme_name: str) -> None:
        self._mark = theme_tokens(theme_name)["on_accent"]
        self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not self.isChecked():
            return
        option = QStyleOptionButton()
        self.initStyleOption(option)
        box = self.style().subElementRect(
            QStyle.SubElement.SE_CheckBoxIndicator, option, self
        )
        shell_icon("check", self._mark, 13).paint(QPainter(self), box.adjusted(1, 1, -1, -1))


class SearchField(QLineEdit):
    """A filter input with a leading search icon."""

    def __init__(self, placeholder: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("search-input")
        self.setPlaceholderText(placeholder)
        self.setAccessibleName(placeholder)
        self.setClearButtonEnabled(True)
        self._icon = self.addAction(QIcon(), QLineEdit.ActionPosition.LeadingPosition)
        self._icon.triggered.connect(lambda _checked=False: self.setFocus())
        self.apply_theme(_DEFAULT_CHROME_THEME)

    def apply_theme(self, theme_name: str) -> None:
        self._icon.setIcon(shell_icon("search", theme_tokens(theme_name)["text_muted"], 16))


class SelectBox(QComboBox):
    """A combo box with the shell chevron that never steals page scrolling."""

    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("setting-combo")
        self.setAccessibleName(label)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._color = theme_tokens()["text_muted"]

    def apply_theme(self, theme_name: str) -> None:
        self._color = theme_tokens(theme_name)["text_muted"]
        self.update()

    def wheelEvent(self, event) -> None:
        event.ignore()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        shell_icon("down", self._color, 14).paint(
            painter, self.width() - 24, (self.height() - 14) // 2, 14, 14
        )


def round_corners(popup: QWidget) -> None:
    """Make the area outside a popup's rounded corners really transparent."""
    popup.setWindowFlags(
        popup.windowFlags()
        | Qt.WindowType.FramelessWindowHint
        | Qt.WindowType.NoDropShadowWindowHint
    )
    popup.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)


class ShellMenu(QMenu):
    """A menu in the shell style."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        round_corners(self)

    def open_below(self, button: QWidget) -> None:
        """Pop up under ``button``, aligned with its right edge."""
        point = button.mapToGlobal(button.rect().bottomRight())
        self.popup(point - QPoint(self.sizeHint().width() - 6, -8))


class ElidedLabel(QLabel):
    """A one-line plain-text label that shortens its text to the space it has."""

    def __init__(self, text: str, object_name: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._full_text = " ".join(text.split())
        self.setAccessibleName(self._full_text)
        self.setText(self._full_text)

    def full_text(self) -> str:
        return self._full_text

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.setText(self.fontMetrics().elidedText(
            self._full_text, Qt.TextElideMode.ElideRight, max(1, event.size().width())
        ))


class ClickableFrame(QFrame):
    """A frame that behaves like a button for mouse, keyboard and assistive tools."""

    activated = pyqtSignal()

    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAccessibleName(label)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        inside = self.rect().contains(event.position().toPoint())
        if event.button() == Qt.MouseButton.LeftButton and inside:
            self.activated.emit()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.activated.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class Swatch(QPushButton):
    """A round accent sample with a ring around the selected one."""

    def __init__(self, theme_name: str) -> None:
        super().__init__()
        tokens = theme_tokens(theme_name)
        self._color = QColor(tokens["accent"])
        # A light theme shows its page colour in one half of the sample.
        self._half = QColor(tokens["bg"]) if tokens["mode"] == "light" else self._color
        self._selected = False
        self.setFixedSize(42, 42)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(theme_name)
        self.setAccessibleName(f"{theme_name} accent")

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self.setAccessibleDescription("Selected" if selected else "")
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._color)
        sample = area.adjusted(5, 5, -5, -5)
        painter.drawEllipse(sample)
        painter.setBrush(self._half)
        painter.drawChord(sample, 45 * 16, 180 * 16)
        if self._selected or self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            pen = painter.pen()
            pen.setStyle(Qt.PenStyle.SolidLine)
            pen.setColor(self._color.lighter(115))
            pen.setWidthF(2.0 if self._selected else 1.0)
            painter.setPen(pen)
            painter.drawEllipse(area.adjusted(1.5, 1.5, -1.5, -1.5))


_THEMED = (
    IconLabel, IconButton, TextIconButton, ToggleSwitch, CheckBox, SearchField, SelectBox,
)


def retint(root: QWidget, theme_name: str) -> None:
    """Apply a theme to every themed control below ``root``."""
    for control in root.findChildren(_THEMED):
        control.apply_theme(theme_name)
