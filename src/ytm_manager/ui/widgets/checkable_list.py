"""Material 3 checkable list widget with exact 1-click checkbox hit-testing."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QPoint, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
)
from PySide6.QtWidgets import (
    QListWidget,
    QListWidgetItem,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QWidget,
)

from ytm_manager.ui.design.icons import icon
from ytm_manager.ui.design.tokens import DesignTokens


class _CheckableListDelegate(QStyledItemDelegate):
    """Paints a rounded row with a crisp Material 3 18px checkbox matching QCheckBox."""

    def __init__(self, tokens: DesignTokens, parent: Any = None) -> None:
        super().__init__(parent)
        self._tokens = tokens

    def set_tokens(self, tokens: DesignTokens) -> None:
        self._tokens = tokens

    def checkbox_rect(self, item_rect: QRectF) -> QRectF:
        t = self._tokens
        box = float(t.px(18))
        x = item_rect.left() + t.space_3
        y = item_rect.top() + (item_rect.height() - box) / 2.0
        return QRectF(x, y, box, box)

    def checkbox_hit_right(self, item_rect: QRectF) -> float:
        """Generous horizontal hit zone covering the checkbox and its immediate padding."""
        t = self._tokens
        return item_rect.left() + t.space_3 + t.px(18) + t.space_3

    def sizeHint(
        self,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> QSize:
        return QSize(option.rect.width(), self._tokens.px(42))

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        t = self._tokens
        c = t.colors
        is_selected = bool(option.state & QStyle.StateFlag.State_Selected)
        is_hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)

        row_rect = QRectF(option.rect).adjusted(0, t.px(2), 0, -t.px(2))
        bg_path = QPainterPath()
        bg_path.addRoundedRect(row_rect, t.radius_md, t.radius_md)

        if is_selected:
            painter.fillPath(bg_path, QColor(c.primary_container))
        elif is_hovered:
            painter.fillPath(bg_path, QColor(c.surface_container_high))

        check_data = index.data(Qt.ItemDataRole.CheckStateRole)
        is_checked = check_data == Qt.CheckState.Checked or check_data == int(
            Qt.CheckState.Checked.value
        )

        # Material 3 18x18 rounded checkbox with crisp vector checkmark
        cb_rect = self.checkbox_rect(row_rect)
        cb_path = QPainterPath()
        cb_path.addRoundedRect(cb_rect, t.px(4), t.px(4))

        if is_checked:
            painter.fillPath(cb_path, QColor(c.primary))
            ic_size = t.px(14)
            ic_x = int(cb_rect.left() + (cb_rect.width() - ic_size) / 2.0)
            ic_y = int(cb_rect.top() + (cb_rect.height() - ic_size) / 2.0)
            icon("check", c.on_primary, ic_size).paint(painter, ic_x, ic_y, ic_size, ic_size)
        else:
            painter.fillPath(cb_path, QColor(c.surface))
            pen_color = QColor(c.primary if is_hovered else c.outline)
            pen = painter.pen()
            pen.setColor(pen_color)
            pen.setWidthF(1.5)
            painter.setPen(pen)
            painter.drawPath(cb_path)

        # Row text
        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        text_left = cb_rect.right() + t.space_3
        text_right = row_rect.right() - t.space_3
        text_w = max(20, int(text_right - text_left))

        font = QFont(option.font)
        font.setPointSizeF(t.typography.body_medium)
        font.setWeight(QFont.Weight.DemiBold if is_selected else QFont.Weight.Normal)
        fm = QFontMetrics(font)
        elided = fm.elidedText(text, Qt.TextElideMode.ElideRight, text_w)

        painter.setFont(font)
        painter.setPen(QColor(c.on_primary_container if is_selected else c.on_surface))
        painter.drawText(
            QRectF(text_left, row_rect.top(), text_w, row_rect.height()),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            elided,
        )

        painter.restore()


class CheckableListWidget(QListWidget):
    """QListWidget with a unified Material 3 checkbox that toggles reliably on the first click."""

    def __init__(
        self,
        tokens: DesignTokens,
        *,
        toggle_on_row_click: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("checkableList")
        self._tokens = tokens
        self._toggle_on_row_click = toggle_on_row_click
        self._delegate = _CheckableListDelegate(tokens, self)
        self.setItemDelegate(self._delegate)
        self.setMouseTracking(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    def apply_tokens(self, tokens: DesignTokens) -> None:
        self._tokens = tokens
        self._delegate.set_tokens(tokens)
        self.viewport().update()

    @staticmethod
    def _toggle_item(item: QListWidgetItem) -> None:
        new_state = (
            Qt.CheckState.Unchecked
            if item.checkState() == Qt.CheckState.Checked
            else Qt.CheckState.Checked
        )
        item.setCheckState(new_state)

    def _is_checkbox_hit(self, pos: QPoint, item: QListWidgetItem) -> bool:
        rect = self.visualItemRect(item)
        return pos.x() <= self._delegate.checkbox_hit_right(QRectF(rect))

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API override)
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            item = self.itemAt(pos)
            if (
                item is not None
                and bool(item.flags() & Qt.ItemFlag.ItemIsUserCheckable)
                and (self._toggle_on_row_click or self._is_checkbox_hit(pos, item))
            ):
                self._toggle_item(item)
                self.setCurrentItem(item)
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API override)
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            item = self.itemAt(pos)
            if (
                item is not None
                and bool(item.flags() & Qt.ItemFlag.ItemIsUserCheckable)
                and (self._toggle_on_row_click or self._is_checkbox_hit(pos, item))
            ):
                self._toggle_item(item)
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API override)
        if event.key() == Qt.Key.Key_Space:
            selected = self.selectedItems()
            targets = selected if selected else ([self.currentItem()] if self.currentItem() else [])
            checkable = [it for it in targets if it.flags() & Qt.ItemFlag.ItemIsUserCheckable]
            if checkable:
                all_checked = all(it.checkState() == Qt.CheckState.Checked for it in checkable)
                new_state = Qt.CheckState.Unchecked if all_checked else Qt.CheckState.Checked
                for it in checkable:
                    it.setCheckState(new_state)
                event.accept()
                return
        super().keyPressEvent(event)
