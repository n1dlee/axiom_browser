"""Subtle ONCA contour artwork for native browser-chrome surfaces only."""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget

from ui.theme import _DEFAULT_CHROME_THEME, theme_tokens


def paint_onca_contours(
    painter: QPainter,
    rect: QRectF,
    theme_name: str = _DEFAULT_CHROME_THEME,
    *,
    variant: str = "page",
) -> None:
    """Paint sparse oxblood contour lines without filling the host surface."""
    if rect.width() <= 0 or rect.height() <= 0:
        return
    tokens = theme_tokens(theme_name)
    color = QColor(tokens["brand_line"])
    soft = QColor(tokens["brand_line_soft"])
    dark = tokens["mode"] == "dark"
    color.setAlphaF(0.22 if dark else 0.14)
    soft.setAlphaF(0.15 if dark else 0.10)

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setClipRect(rect)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    w, h = rect.width(), rect.height()
    if variant == "strip":
        paths = (
            (soft, 0.8, (-0.08*w, 0.74*h, 0.22*w, 0.18*h, 0.68*w, 1.05*h, 1.08*w, 0.36*h)),
            (color, 1.0, (0.42*w, 1.08*h, 0.62*w, 0.34*h, 0.84*w, 0.78*h, 1.04*w, 0.20*h)),
        )
    elif variant == "rail":
        paths = (
            (soft, 0.9, (-0.25*w, 0.18*h, 0.72*w, 0.26*h, -0.12*w, 0.72*h, 1.16*w, 0.84*h)),
            (color, 1.05, (-0.42*w, 0.31*h, 0.92*w, 0.42*h, -0.22*w, 0.66*h, 1.26*w, 0.73*h)),
            (soft, 0.8, (0.18*w, -0.06*h, 0.88*w, 0.12*h, 0.18*w, 0.38*h, 1.20*w, 0.48*h)),
        )
    else:
        paths = (
            (soft, 1.0, (0.34*w, -0.08*h, 0.70*w, 0.16*h, 0.63*w, 0.44*h, 1.06*w, 0.52*h)),
            (color, 1.2, (0.52*w, -0.10*h, 0.90*w, 0.20*h, 0.62*w, 0.58*h, 1.08*w, 0.69*h)),
            (soft, 0.9, (-0.06*w, 0.78*h, 0.28*w, 0.54*h, 0.64*w, 1.02*h, 1.06*w, 0.76*h)),
        )

    for tone, width, points in paths:
        x0, y0, c1x, c1y, c2x, c2y, x1, y1 = points
        path = QPainterPath()
        path.moveTo(x0, y0)
        path.cubicTo(c1x, c1y, c2x, c2y, x1, y1)
        painter.setPen(QPen(tone, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawPath(path)
    painter.restore()


class OncaContourOverlay(QWidget):
    """Mouse-transparent contour layer for native internal pages."""

    def __init__(self, host: QWidget, *, variant: str = "page") -> None:
        super().__init__(host)
        self._host = host
        self._variant = variant
        self._theme_name = _DEFAULT_CHROME_THEME
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        host.installEventFilter(self)
        self.setGeometry(host.rect())
        self.show()
        self.raise_()

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        self.update()

    def eventFilter(self, watched, event) -> bool:
        if watched is self._host and event.type() in {
            QEvent.Type.Resize,
            QEvent.Type.Show,
            QEvent.Type.LayoutRequest,
        }:
            self.setGeometry(self._host.rect())
            self.raise_()
        return False

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        paint_onca_contours(
            painter, QRectF(self.rect()), self._theme_name, variant=self._variant
        )

