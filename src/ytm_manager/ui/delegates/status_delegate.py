"""Quiet-by-default Material Design 3 delegates for sync status and playlist membership."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem

from ytm_manager.domain.models import TrackSyncState
from ytm_manager.i18n import tr
from ytm_manager.ui.design.icons import icon
from ytm_manager.ui.design.tokens import DesignTokens
from ytm_manager.ui.models.track_model import MEMBERSHIP_ROLE, SYNC_STATE_ROLE, status_label


class SyncStatusDelegate(QStyledItemDelegate):
    """Quiet-by-default status cell: subtle muted check for synced rows, tonal badge for deltas."""

    def __init__(self, tokens: DesignTokens, parent: Any = None) -> None:
        super().__init__(parent)
        self._tokens = tokens

    def set_tokens(self, tokens: DesignTokens) -> None:
        self._tokens = tokens

    def sizeHint(
        self,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> QSize:
        return QSize(self._tokens.px(148), self._tokens.row_height)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        c = self._tokens.colors
        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(option.rect, QColor(c.row_selected_bg))
        elif option.state & QStyle.StateFlag.State_MouseOver:
            painter.fillRect(option.rect, QColor(c.row_hover_bg))
        else:
            painter.fillRect(option.rect, QColor(c.surface))

        # Subtle bottom hairline matching QTableView row divider
        painter.setPen(QColor(c.surface_container_high))
        painter.drawLine(
            option.rect.left(),
            option.rect.bottom(),
            option.rect.right(),
            option.rect.bottom(),
        )

        raw_state = index.data(SYNC_STATE_ROLE)
        if isinstance(raw_state, TrackSyncState):
            state = raw_state
        elif isinstance(raw_state, str):
            try:
                state = TrackSyncState(raw_state)
            except ValueError:
                state = TrackSyncState.SYNCED
        else:
            state = TrackSyncState.SYNCED

        pad_x = self._tokens.space_2

        # Baseline SYNCED state: quiet muted checkmark + subtle text (zero green pill noise)
        if state == TrackSyncState.SYNCED:
            ic_size = self._tokens.px(14)
            ic_x = int(option.rect.left() + pad_x)
            ic_y = int(option.rect.top() + (option.rect.height() - ic_size) / 2.0)
            icon("check", c.on_surface_variant, ic_size).paint(
                painter, ic_x, ic_y, ic_size, ic_size
            )

            font = QFont()
            font.setPointSizeF(self._tokens.typography.label_medium)
            painter.setFont(font)
            painter.setPen(QColor(c.on_surface_variant))
            text_x = ic_x + ic_size + self._tokens.px(5)
            text_rect = QRectF(
                text_x,
                option.rect.top(),
                max(20, option.rect.right() - text_x - pad_x),
                option.rect.height(),
            )
            painter.drawText(
                text_rect,
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                tr("table.status.synced"),
            )
            painter.restore()
            return

        # Exception / active states get crisp 6px tonal badges so changes pop immediately
        bg_hex, fg_hex = self._palette_for_state(state)
        label = status_label(state)

        font = QFont()
        font.setPointSizeF(self._tokens.typography.label_medium)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)

        fm = QFontMetrics(font)
        text_width = fm.horizontalAdvance(label)
        dot_diameter = self._tokens.px(6)
        dot_gap = self._tokens.px(6)
        inner_pad = self._tokens.px(8)
        chip_height = self._tokens.px(24)

        chip_width = min(
            option.rect.width() - pad_x * 2,
            inner_pad * 2 + dot_diameter + dot_gap + text_width,
        )
        x = option.rect.left() + pad_x
        y = option.rect.top() + (option.rect.height() - chip_height) / 2.0

        chip_rect = QRectF(x, y, chip_width, chip_height)
        path = QPainterPath()
        path.addRoundedRect(chip_rect, self._tokens.radius_sm, self._tokens.radius_sm)
        painter.fillPath(path, QColor(bg_hex))

        dot_x = x + inner_pad
        dot_y = y + (chip_height - dot_diameter) / 2.0
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(fg_hex))
        painter.drawEllipse(QRectF(dot_x, dot_y, dot_diameter, dot_diameter))

        text_x = dot_x + dot_diameter + dot_gap
        text_rect = QRectF(text_x, y, chip_rect.right() - text_x - inner_pad + 2, chip_height)
        painter.setPen(QColor(fg_hex))
        elided = fm.elidedText(label, Qt.TextElideMode.ElideRight, int(text_rect.width()))
        painter.drawText(
            text_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            elided,
        )

        painter.restore()

    def _palette_for_state(self, state: TrackSyncState) -> tuple[str, str]:
        c = self._tokens.colors
        if state in (TrackSyncState.PENDING_ADD, TrackSyncState.PENDING_REMOVE):
            return c.pending_bg, c.pending_fg
        if state == TrackSyncState.SYNCING:
            return c.syncing_bg, c.syncing_fg
        return c.failed_bg, c.failed_fg


class PlaylistMembershipDelegate(QStyledItemDelegate):
    """Paints a 6px tonal 'Not in playlist' badge or crisp playlist names for Liked tracks."""

    def __init__(self, tokens: DesignTokens, parent: Any = None) -> None:
        super().__init__(parent)
        self._tokens = tokens

    def set_tokens(self, tokens: DesignTokens) -> None:
        self._tokens = tokens

    def sizeHint(
        self,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> QSize:
        return QSize(self._tokens.px(156), self._tokens.row_height)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        c = self._tokens.colors
        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(option.rect, QColor(c.row_selected_bg))
        elif option.state & QStyle.StateFlag.State_MouseOver:
            painter.fillRect(option.rect, QColor(c.row_hover_bg))
        else:
            painter.fillRect(option.rect, QColor(c.surface))

        painter.setPen(QColor(c.surface_container_high))
        painter.drawLine(
            option.rect.left(),
            option.rect.bottom(),
            option.rect.right(),
            option.rect.bottom(),
        )

        memberships = index.data(MEMBERSHIP_ROLE) or []
        pad_x = self._tokens.space_2

        if not memberships:
            label = tr("table.no_playlist")
            font = QFont()
            font.setPointSizeF(self._tokens.typography.label_medium)
            font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(font)

            fm = QFontMetrics(font)
            chip_h = self._tokens.px(24)
            inner_pad = self._tokens.px(8)
            chip_w = min(
                option.rect.width() - pad_x * 2,
                fm.horizontalAdvance(label) + inner_pad * 2,
            )
            x = option.rect.left() + pad_x
            y = option.rect.top() + (option.rect.height() - chip_h) / 2.0
            chip_rect = QRectF(x, y, chip_w, chip_h)

            path = QPainterPath()
            path.addRoundedRect(chip_rect, self._tokens.radius_sm, self._tokens.radius_sm)
            painter.fillPath(path, QColor(c.pending_bg))

            painter.setPen(QColor(c.pending_fg))
            painter.drawText(chip_rect, Qt.AlignmentFlag.AlignCenter, label)
        else:
            display = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
            font = QFont()
            font.setPointSizeF(self._tokens.typography.body_medium)
            painter.setFont(font)
            fm = QFontMetrics(font)
            text_rect = QRectF(
                option.rect.left() + pad_x,
                option.rect.top(),
                max(20, option.rect.width() - pad_x * 2),
                option.rect.height(),
            )
            elided = fm.elidedText(display, Qt.TextElideMode.ElideRight, int(text_rect.width()))
            painter.setPen(QColor(c.on_surface_variant))
            painter.drawText(
                text_rect,
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                elided,
            )

        painter.restore()
