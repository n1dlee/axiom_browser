"""ONCA emblem and the light-plane backdrop of the new-tab page."""

from __future__ import annotations

import math
import random
from functools import lru_cache

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import (
    QColor, QFont, QFontMetricsF, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
    QPixmap, QPolygonF, QRadialGradient,
)
from PyQt6.QtWidgets import QSizePolicy, QWidget

from ui.theme import _DEFAULT_CHROME_THEME, theme_tokens, token_color

_GRAIN_SIZE = 256

# Emblem geometry in a unit square: the left ear, mirrored for the right one,
# and the muzzle below them.
_EAR = ((0.0, 0.0), (0.39, 0.22), (0.50, 0.48), (0.25, 0.42), (0.08, 0.26))
_MUZZLE = (
    (0.11, 0.39), (0.50, 0.73), (0.89, 0.39), (0.81, 0.69), (0.50, 1.0), (0.19, 0.69),
)


def paint_emblem(painter: QPainter, rect: QRectF, color: QColor) -> None:
    """Draw the angular feline emblem inside ``rect``."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    mirrored = tuple((1.0 - x, y) for x, y in _EAR)
    for shape in (_EAR, mirrored, _MUZZLE):
        painter.drawPolygon(QPolygonF([
            QPointF(rect.x() + x * rect.width(), rect.y() + y * rect.height())
            for x, y in shape
        ]))
    painter.restore()


class BrandMark(QWidget):
    """Emblem and wordmark at the start of the tab strip."""

    _EMBLEM = 19
    _GAP = 10

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._color = QColor(theme_tokens()["accent"])
        self._font = QFont("Segoe UI")
        self._font.setPixelSize(12)
        self._font.setWeight(QFont.Weight.DemiBold)
        self._font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 3.4)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setAccessibleName("ONCA")

    def sizeHint(self) -> QSize:
        text = math.ceil(QFontMetricsF(self._font).horizontalAdvance("ONCA"))
        return QSize(self._EMBLEM + self._GAP + text, 22)

    def apply_theme(self, theme_name: str) -> None:
        self._color = QColor(theme_tokens(theme_name)["accent"])
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        top = (self.height() - self._EMBLEM) / 2
        paint_emblem(painter, QRectF(0, top, self._EMBLEM, self._EMBLEM), self._color)
        painter.setFont(self._font)
        painter.setPen(self._color)
        painter.drawText(
            self.rect().adjusted(self._EMBLEM + self._GAP, 0, 0, 0),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            "ONCA",
        )


def _faded(color: QColor, alpha: float) -> QColor:
    result = QColor(color)
    result.setAlphaF(max(0.0, min(alpha, 1.0)))
    return result


def _paint_glow(
    painter: QPainter, bounds: QRectF, x: float, y: float, radius: tuple[float, float],
    color: QColor,
) -> None:
    """Paint an elliptical glow; positions and radii are fractions of ``bounds``."""
    glow = QRadialGradient(QPointF(0, 0), 1.0)
    glow.setColorAt(0.0, color)
    glow.setColorAt(1.0, _faded(color, 0.0))
    painter.save()
    painter.setClipRect(bounds)
    painter.translate(bounds.width() * x, bounds.height() * y)
    painter.scale(bounds.width() * radius[0], bounds.height() * radius[1])
    painter.fillRect(QRectF(-1, -1, 2, 2), glow)
    painter.restore()


@lru_cache(maxsize=1)
def _grain() -> QPixmap:
    """Almost invisible noise that hides colour steps in the soft gradients."""
    source = random.Random(7)
    image = QImage(_GRAIN_SIZE, _GRAIN_SIZE, QImage.Format.Format_ARGB32)
    for y in range(_GRAIN_SIZE):
        for x in range(_GRAIN_SIZE):
            shade = source.choice((0, 255))
            image.setPixelColor(x, y, QColor(shade, shade, shade, source.randrange(4)))
    return QPixmap.fromImage(image)


def paint_launchpad(
    painter: QPainter, bounds: QRectF, theme_name: str = _DEFAULT_CHROME_THEME
) -> None:
    """Paint the angled light planes behind the new-tab content."""
    tokens = theme_tokens(theme_name)
    accent = QColor(tokens["accent"])
    width, height = bounds.width(), bounds.height()
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.fillRect(bounds, token_color(tokens["launch_base"]))
    _paint_glow(
        painter, bounds, 0.09, 0.90, (0.71, 0.70), token_color(tokens["launch_shade"]),
    )
    _paint_glow(
        painter, bounds, 0.76, 0.35, (0.63, 0.54), token_color(tokens["launch_glow"]),
    )
    painter.setPen(Qt.PenStyle.NoPen)

    upper = QPainterPath(QPointF(width * 0.175, 0))
    for x, y in ((0.60, 0), (0.05, 1), (0, 1), (0, 0.305)):
        upper.lineTo(width * x, height * y)
    upper.closeSubpath()
    shade = QLinearGradient(QPointF(0, height * 0.12), QPointF(width * 0.42, height * 0.62))
    shade.setColorAt(0.0, _faded(accent, 0.055))
    shade.setColorAt(1.0, _faded(accent, 0.012))
    painter.fillPath(upper, shade)

    lower = QPainterPath(QPointF(width, height * 0.015))
    for x, y in ((1, 1), (0.052, 1)):
        lower.lineTo(width * x, height * y)
    lower.closeSubpath()
    beam = QLinearGradient(QPointF(width * 0.50, height * 0.46), QPointF(width * 0.78, height * 1.02))
    beam.setColorAt(0.0, _faded(accent, 0.085))
    beam.setColorAt(1.0, _faded(accent, 0.0))
    painter.fillPath(lower, beam)

    arc = QPainterPath(QPointF(0, height * 0.265))
    arc.cubicTo(
        QPointF(width * 0.05, height * 0.13), QPointF(width * 0.11, height * 0.05),
        QPointF(width * 0.175, 0),
    )
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(_faded(accent, 0.09), 1.0))
    painter.drawPath(arc)
    painter.drawTiledPixmap(bounds, _grain())
    painter.restore()
