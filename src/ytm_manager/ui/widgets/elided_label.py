"""Single-line QLabel that elides with an ellipsis instead of inflating horizontal layout hints."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFontMetrics, QPainter, QPaintEvent
from PySide6.QtWidgets import QLabel, QSizePolicy, QWidget


class ElidedLabel(QLabel):
    """Single-line label that never forces parent splitters wider than available space."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self._full_text = text
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(0)

    def setText(self, text: str) -> None:  # noqa: N802 (Qt API override)
        self._full_text = text
        super().setText(text)
        self._sync_tooltip()
        self.update()

    def text(self) -> str:
        return self._full_text

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt API override)
        fm = QFontMetrics(self.font())
        return QSize(0, fm.height() + 2)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt API override)
        fm = QFontMetrics(self.font())
        return QSize(fm.horizontalAdvance(self._full_text), fm.height() + 2)

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt API override)
        super().resizeEvent(event)
        self._sync_tooltip()

    def _sync_tooltip(self) -> None:
        if not self._full_text:
            self.setToolTip("")
            return
        fm = QFontMetrics(self.font())
        avail = max(0, self.contentsRect().width())
        if avail > 0 and fm.horizontalAdvance(self._full_text) > avail:
            self.setToolTip(self._full_text)
        else:
            self.setToolTip("")

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt API override)
        painter = QPainter(self)
        rect = self.contentsRect()
        fm = QFontMetrics(self.font())
        elided = fm.elidedText(self._full_text, Qt.TextElideMode.ElideRight, max(0, rect.width()))
        painter.setPen(self.palette().color(self.foregroundRole()))
        painter.drawText(rect, self.alignment() | Qt.AlignmentFlag.AlignVCenter, elided)
