"""Floating Material 3 Snackbar / Toast overlay replacing the legacy QStatusBar."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget

from ytm_manager.ui.design.tokens import DesignTokens


class ToastOverlay(QFrame):
    """Non-blocking floating status toast anchored at the bottom-center of its parent widget."""

    def __init__(self, tokens: DesignTokens, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("toastOverlay")
        self._tokens = tokens
        self._persistent = False
        self._extra_bottom_offset = 0

        layout = QHBoxLayout(self)
        layout.setContentsMargins(tokens.space_4, tokens.space_2, tokens.space_4, tokens.space_2)
        layout.setSpacing(tokens.space_2)

        self._label = QLabel("")
        self._label.setObjectName("toastLabel")
        self._label.setWordWrap(False)
        layout.addWidget(self._label)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timeout)

        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.hide()
        parent.installEventFilter(self)

    def apply_tokens(self, tokens: DesignTokens) -> None:
        self._tokens = tokens
        layout = self.layout()
        if layout is not None:
            layout.setContentsMargins(
                tokens.space_4, tokens.space_2, tokens.space_4, tokens.space_2
            )
        if self.isVisible():
            self.reposition()

    def showMessage(  # noqa: N802 (compatible drop-in for QStatusBar.showMessage)
        self,
        message: str,
        timeout_ms: int = 4000,
        *,
        persistent: bool = False,
    ) -> None:
        """Display a transient toast (timeout_ms > 0) or a pinned busy toast (persistent=True)."""
        text = message.strip()
        if not text:
            self.clear()
            return
        self._persistent = persistent or timeout_ms <= 0
        self._label.setText(text)
        self._timer.stop()
        self.adjustSize()
        self.reposition()
        self.show()
        self.raise_()
        if not self._persistent and timeout_ms > 0:
            self._timer.start(timeout_ms)

    def clear(self) -> None:
        """Hide the toast immediately."""
        self._timer.stop()
        self._persistent = False
        self.hide()

    def current_text(self) -> str:
        return self._label.text()

    def set_bottom_offset(self, extra_px: int) -> None:
        """Lift toast above a floating bottom bar (e.g. selection bar) so they never overlap."""
        new_offset = max(0, int(extra_px))
        if new_offset != self._extra_bottom_offset:
            self._extra_bottom_offset = new_offset
            if self.isVisible():
                self.reposition()

    def reposition(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        max_w = max(200, parent.width() - self._tokens.space_6 * 2)
        self.setMaximumWidth(max_w)
        self.adjustSize()
        w = min(self.sizeHint().width(), max_w)
        h = self.sizeHint().height()
        x = max(self._tokens.space_4, (parent.width() - w) // 2)
        y = max(
            self._tokens.space_4,
            parent.height() - h - self._tokens.space_5 - self._extra_bottom_offset,
        )
        self.setGeometry(x, y, w, h)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt override)
        if (
            watched is self.parentWidget()
            and event.type() == QEvent.Type.Resize
            and self.isVisible()
        ):
            self.reposition()
        return super().eventFilter(watched, event)

    def _on_timeout(self) -> None:
        if not self._persistent:
            self.hide()
