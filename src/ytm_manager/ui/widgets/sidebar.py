"""Left navigation sidebar listing playlists, sync badges, account, and display scale."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from ytm_manager.config.settings import ThemeMode
from ytm_manager.domain.models import Playlist
from ytm_manager.ui.design.icons import icon
from ytm_manager.ui.design.tokens import DesignTokens

PLAYLIST_OBJ_ROLE = Qt.ItemDataRole.UserRole + 10


class _PlaylistItemDelegate(QStyledItemDelegate):
    """Paints Material 3 two-line playlist rows with icon, track count, and tonal sync badge."""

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
        return QSize(option.rect.width(), self._tokens.px(58))

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        pl: Playlist | None = index.data(PLAYLIST_OBJ_ROLE)
        if pl is None:
            super().paint(painter, option, index)
            return

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        t = self._tokens
        c = t.colors
        is_selected = bool(option.state & QStyle.StateFlag.State_Selected)
        is_hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)

        card_rect = QRectF(option.rect).adjusted(0, t.px(2), 0, -t.px(2))
        path = QPainterPath()
        path.addRoundedRect(card_rect, t.radius_md, t.radius_md)

        if is_selected:
            painter.fillPath(path, QColor(c.primary_container))
        elif is_hovered:
            painter.fillPath(path, QColor(c.surface_container_high))

        # Left icon
        ic_size = t.icon_md
        icon_name = "liked" if pl.playlist_id == "LM" else "playlist"
        if pl.failed_count > 0:
            ic_color = c.failed_fg
        elif pl.pending_count > 0:
            ic_color = c.pending_fg
        elif is_selected:
            ic_color = c.on_primary_container
        else:
            ic_color = c.on_surface_variant

        ic_x = int(card_rect.left() + t.space_3)
        ic_y = int(card_rect.top() + (card_rect.height() - ic_size) / 2.0)
        icon(icon_name, ic_color, ic_size).paint(painter, ic_x, ic_y, ic_size, ic_size)

        # Optional right tonal badge for pending/failed changes
        badge_w = 0.0
        badge_text = ""
        badge_bg = c.pending_bg
        badge_fg = c.pending_fg
        if pl.failed_count > 0:
            badge_text = f"{pl.failed_count} пом."
            badge_bg, badge_fg = c.failed_bg, c.failed_fg
        elif pl.pending_count > 0:
            badge_text = f"{pl.pending_count} очік."
            badge_bg, badge_fg = c.pending_bg, c.pending_fg

        if badge_text:
            badge_font = QFont()
            badge_font.setPointSizeF(t.typography.label_small)
            badge_font.setWeight(QFont.Weight.DemiBold)
            bfm = QFontMetrics(badge_font)
            bh = t.px(20)
            bw = bfm.horizontalAdvance(badge_text) + t.px(14)
            bx = card_rect.right() - t.space_3 - bw
            by = card_rect.top() + (card_rect.height() - bh) / 2.0
            b_rect = QRectF(bx, by, bw, bh)
            b_path = QPainterPath()
            b_path.addRoundedRect(b_rect, bh / 2.0, bh / 2.0)
            painter.fillPath(b_path, QColor(badge_bg))
            painter.setFont(badge_font)
            painter.setPen(QColor(badge_fg))
            painter.drawText(b_rect, Qt.AlignmentFlag.AlignCenter, badge_text)
            badge_w = bw + t.space_2

        # Text block (Line 1: Title, Line 2: Track count)
        text_left = ic_x + ic_size + t.space_3
        text_right = card_rect.right() - t.space_3 - badge_w
        text_w = max(20, int(text_right - text_left))

        title_font = QFont()
        title_font.setPointSizeF(t.typography.body_medium)
        title_font.setWeight(QFont.Weight.DemiBold if is_selected else QFont.Weight.Medium)
        tfm = QFontMetrics(title_font)

        sub_font = QFont()
        sub_font.setPointSizeF(t.typography.label_small)
        sfm = QFontMetrics(sub_font)

        total_text_h = tfm.height() + t.px(2) + sfm.height()
        top_y = card_rect.top() + (card_rect.height() - total_text_h) / 2.0

        painter.setFont(title_font)
        painter.setPen(QColor(c.on_primary_container if is_selected else c.on_surface))
        elided_title = tfm.elidedText(pl.title, Qt.TextElideMode.ElideRight, text_w)
        painter.drawText(
            QRectF(text_left, top_y, text_w, tfm.height()),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            elided_title,
        )

        sub_text = f"{pl.track_count} треків"
        if not pl.is_editable:
            sub_text += " · лише читання"
        painter.setFont(sub_font)
        painter.setPen(QColor(c.on_primary_container if is_selected else c.on_surface_variant))
        elided_sub = sfm.elidedText(sub_text, Qt.TextElideMode.ElideRight, text_w)
        painter.drawText(
            QRectF(text_left, top_y + tfm.height() + t.px(2), text_w, sfm.height()),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            elided_sub,
        )

        painter.restore()


class PlaylistSidebar(QFrame):
    """Material 3 navigation rail/sidebar for playlists and global workspace controls."""

    playlist_selected = Signal(str)
    pull_all_requested = Signal()
    create_playlist_requested = Signal()
    account_requested = Signal()
    theme_toggle_requested = Signal()
    scale_changed = Signal(float)

    SCALE_OPTIONS: tuple[tuple[str, float], ...] = (
        ("100%", 1.0),
        ("115%", 1.15),
        ("125%", 1.25),
        ("150%", 1.5),
    )

    def __init__(self, tokens: DesignTokens, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sidebar")
        self._tokens = tokens
        self._playlists: list[Playlist] = []
        self._selected_id: str | None = None

        self._root_layout = QVBoxLayout(self)
        self._delegate = _PlaylistItemDelegate(tokens, self)
        self._build_ui()
        self.apply_tokens(tokens)

    def _build_ui(self) -> None:
        layout = self._root_layout

        # Top Brand + Account row
        brand_row = QHBoxLayout()
        brand_row.setSpacing(self._tokens.space_2)

        self._brand_label = QLabel("YTM Studio")
        self._brand_label.setObjectName("sectionTitle")
        brand_row.addWidget(self._brand_label)
        brand_row.addStretch(1)

        self._account_btn = QPushButton()
        self._account_btn.setObjectName("iconButton")
        self._account_btn.setToolTip("Налаштування акаунта / підключення")
        self._account_btn.clicked.connect(self.account_requested.emit)
        brand_row.addWidget(self._account_btn)
        layout.addLayout(brand_row)

        self._provider_label = QLabel("Не підключено")
        self._provider_label.setObjectName("captionText")
        layout.addWidget(self._provider_label)

        # Primary library actions
        actions_row = QHBoxLayout()
        actions_row.setSpacing(self._tokens.space_2)

        self._pull_all_btn = QPushButton("Оновити все")
        self._pull_all_btn.setObjectName("tonalButton")
        self._pull_all_btn.setToolTip("Викачати всі плейлисти та треки з YouTube Music")
        self._pull_all_btn.clicked.connect(self.pull_all_requested.emit)
        actions_row.addWidget(self._pull_all_btn, 1)

        self._new_pl_btn = QPushButton()
        self._new_pl_btn.setObjectName("outlinedIconButton")
        self._new_pl_btn.setToolTip("Створити новий плейлист")
        self._new_pl_btn.clicked.connect(self.create_playlist_requested.emit)
        actions_row.addWidget(self._new_pl_btn)
        layout.addLayout(actions_row)

        # Playlist search
        self._search_edit = QLineEdit()
        self._search_edit.setObjectName("searchField")
        self._search_edit.setPlaceholderText("Фільтр плейлистів…")
        self._search_edit.setClearButtonEnabled(True)
        self._search_edit.textChanged.connect(self._render_list)
        layout.addWidget(self._search_edit)

        # Section caption
        self._list_caption = QLabel("ПЛЕЙЛИСТИ")
        self._list_caption.setObjectName("captionText")
        layout.addWidget(self._list_caption)

        # Playlist list
        self._list = QListWidget()
        self._list.setObjectName("playlistList")
        self._list.setItemDelegate(self._delegate)
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list.setMouseTracking(True)
        self._list.currentItemChanged.connect(self._on_current_item_changed)
        layout.addWidget(self._list, 1)

        # Bottom Display & Theme Controls (HiDPI ergonomics)
        self._footer_div = QFrame()
        self._footer_div.setObjectName("hairlineDivider")
        self._footer_div.setFixedHeight(1)
        layout.addWidget(self._footer_div)

        footer = QHBoxLayout()
        footer.setSpacing(self._tokens.space_2)

        scale_label = QLabel("Масштаб:")
        scale_label.setObjectName("captionText")
        footer.addWidget(scale_label)

        self._scale_combo = QComboBox()
        for text, factor in self.SCALE_OPTIONS:
            self._scale_combo.addItem(text, factor)
        self._scale_combo.currentIndexChanged.connect(self._on_scale_selected)
        footer.addWidget(self._scale_combo, 1)

        self._theme_btn = QPushButton()
        self._theme_btn.setObjectName("iconButton")
        self._theme_btn.setToolTip("Перемкнути світлу / темну тему")
        self._theme_btn.clicked.connect(self.theme_toggle_requested.emit)
        footer.addWidget(self._theme_btn)

        layout.addLayout(footer)

    def apply_tokens(self, tokens: DesignTokens) -> None:
        self._tokens = tokens
        self._delegate.set_tokens(tokens)
        c = tokens.colors
        m = tokens.space_4
        self._root_layout.setContentsMargins(m, m, m, m)
        self._root_layout.setSpacing(tokens.space_3)
        self.setMinimumWidth(tokens.px(248))
        self.setMaximumWidth(tokens.px(380))

        ic_size = tokens.icon_md
        self._account_btn.setIcon(icon("account", c.on_surface_variant, ic_size))
        self._account_btn.setIconSize(QSize(ic_size, ic_size))

        self._pull_all_btn.setIcon(icon("refresh", c.on_primary_container, tokens.icon_sm))
        self._pull_all_btn.setIconSize(QSize(tokens.icon_sm, tokens.icon_sm))

        self._new_pl_btn.setIcon(icon("plus", c.on_surface, ic_size))
        self._new_pl_btn.setIconSize(QSize(ic_size, ic_size))

        theme_icon = "theme_light" if tokens.theme == ThemeMode.DARK else "theme_dark"
        self._theme_btn.setIcon(icon(theme_icon, c.on_surface_variant, ic_size))
        self._theme_btn.setIconSize(QSize(ic_size, ic_size))

        self._scale_combo.blockSignals(True)
        for i, (_, val) in enumerate(self.SCALE_OPTIONS):
            if abs(val - tokens.scale) < 0.01:
                self._scale_combo.setCurrentIndex(i)
                break
        self._scale_combo.blockSignals(False)

        self._render_list()

    def set_provider_name(self, name: str) -> None:
        self._provider_label.setText(name)

    def set_busy(self, busy: bool) -> None:
        self._pull_all_btn.setEnabled(not busy)
        self._new_pl_btn.setEnabled(not busy)

    def set_playlists(self, playlists: list[Playlist], selected_id: str | None = None) -> None:
        self._playlists = list(playlists)
        if selected_id is not None:
            self._selected_id = selected_id
        self._list_caption.setText(f"ПЛЕЙЛИСТИ ({len(self._playlists)})")
        self._render_list()

    def select_playlist(self, playlist_id: str) -> None:
        self._selected_id = playlist_id
        for idx in range(self._list.count()):
            item = self._list.item(idx)
            if item.data(Qt.ItemDataRole.UserRole) == playlist_id:
                self._list.setCurrentRow(idx)
                break

    def _render_list(self) -> None:
        query = self._search_edit.text().strip().lower()

        self._list.blockSignals(True)
        self._list.clear()

        target_row = -1
        for pl in self._playlists:
            if query and query not in pl.title.lower():
                continue

            item = QListWidgetItem(pl.title)
            item.setData(Qt.ItemDataRole.UserRole, pl.playlist_id)
            item.setData(PLAYLIST_OBJ_ROLE, pl)
            item.setSizeHint(QSize(0, self._tokens.px(58)))

            tooltip = f"{pl.title} ({pl.track_count} треків)"
            if pl.pending_count:
                tooltip += f"\nНесинхронізованих змін: {pl.pending_count}"
            if pl.failed_count:
                tooltip += f"\nПомилок синхронізації: {pl.failed_count}"
            item.setToolTip(tooltip)

            self._list.addItem(item)
            if pl.playlist_id == self._selected_id:
                target_row = self._list.count() - 1

        if target_row >= 0:
            self._list.setCurrentRow(target_row)
        self._list.blockSignals(False)

    def _on_current_item_changed(
        self,
        current: QListWidgetItem | None,
        _previous: QListWidgetItem | None,
    ) -> None:
        if current is None:
            return
        pid = str(current.data(Qt.ItemDataRole.UserRole))
        if pid != self._selected_id:
            self._selected_id = pid
            self.playlist_selected.emit(pid)

    def _on_scale_selected(self, idx: int) -> None:
        factor = self._scale_combo.itemData(idx)
        if isinstance(factor, float):
            self.scale_changed.emit(factor)
