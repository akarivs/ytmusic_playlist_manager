"""Right collapsible Sync Activity Drawer showing pending queue and server confirmations."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ytm_manager.domain.models import (
    OperationStatus,
    OperationType,
    SyncOperation,
    SyncSummary,
)
from ytm_manager.ui.design.icons import icon
from ytm_manager.ui.design.tokens import DesignTokens

OP_TYPE_LABELS: dict[OperationType, str] = {
    OperationType.REMOVE_TRACK: "Видалення",
    OperationType.ADD_TRACK: "Копіювання / Додавання",
    OperationType.MOVE_TRACK: "Переміщення",
    OperationType.CREATE_PLAYLIST: "Новий плейлист",
    OperationType.SORT_PLAYLIST: "Сортування плейлиста",
}


def _fmt_local_time(dt: datetime | None) -> str:
    if dt is None:
        return ""
    return dt.astimezone().strftime("%H:%M:%S")


class SyncActivityPanel(QFrame):
    """Displays real-time local outbox changes and confirmed server acceptances."""

    sync_now_requested = Signal()
    retry_all_requested = Signal()
    retry_op_requested = Signal(str)
    discard_op_requested = Signal(str)
    discard_all_requested = Signal()
    clear_history_requested = Signal()
    auto_sync_toggled = Signal(bool)

    def __init__(
        self,
        tokens: DesignTokens,
        auto_sync: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("syncDrawer")
        self._tokens = tokens
        self._operations: list[SyncOperation] = []
        self._summary = SyncSummary()
        self._busy = False

        self._root = QVBoxLayout(self)
        self._build_ui(auto_sync)
        self.apply_tokens(tokens)

    def _build_ui(self, auto_sync: bool) -> None:
        layout = self._root

        header_row = QHBoxLayout()
        title = QLabel("Статус синхронізації")
        title.setObjectName("sectionTitle")
        header_row.addWidget(title)
        header_row.addStretch(1)
        layout.addLayout(header_row)

        # Summary pills row
        pills_row = QHBoxLayout()
        pills_row.setSpacing(self._tokens.space_2)
        self._pill_pending = QLabel("Очікує: 0")
        self._pill_pending.setObjectName("pillPending")
        self._pill_accepted = QLabel("Прийнято: 0")
        self._pill_accepted.setObjectName("pillSynced")
        self._pill_failed = QLabel("Помилок: 0")
        self._pill_failed.setObjectName("pillFailed")
        pills_row.addWidget(self._pill_pending)
        pills_row.addWidget(self._pill_accepted)
        pills_row.addWidget(self._pill_failed)
        pills_row.addStretch(1)
        layout.addLayout(pills_row)

        # Primary push CTA + auto-sync toggle
        self._sync_btn = QPushButton("Синхронізувати зміни")
        self._sync_btn.setObjectName("primaryButton")
        self._sync_btn.clicked.connect(self.sync_now_requested.emit)
        layout.addWidget(self._sync_btn)

        self._auto_sync_cb = QCheckBox("Автосинхронізація на сервер")
        self._auto_sync_cb.setChecked(auto_sync)
        self._auto_sync_cb.toggled.connect(self.auto_sync_toggled.emit)
        layout.addWidget(self._auto_sync_cb)

        # Tabs: Pending/Failed Queue vs Server-Confirmed History
        self._tabs = QTabWidget()

        self._queue_scroll, self._queue_container = self._create_scroll_list()
        self._history_scroll, self._history_container = self._create_scroll_list()

        self._tabs.addTab(self._queue_scroll, "Черга (0)")
        self._tabs.addTab(self._history_scroll, "Підтверджено (0)")
        layout.addWidget(self._tabs, 1)

        # Footer bulk controls
        footer = QHBoxLayout()
        footer.setSpacing(self._tokens.space_2)

        self._retry_all_btn = QPushButton("Повторити помилки")
        self._retry_all_btn.setObjectName("smallActionButton")
        self._retry_all_btn.clicked.connect(self.retry_all_requested.emit)
        footer.addWidget(self._retry_all_btn)

        self._discard_all_btn = QPushButton("Скасувати чергу")
        self._discard_all_btn.setObjectName("smallActionButton")
        self._discard_all_btn.clicked.connect(self.discard_all_requested.emit)
        footer.addWidget(self._discard_all_btn)

        self._clear_hist_btn = QPushButton("Очистити журнал")
        self._clear_hist_btn.setObjectName("textButton")
        self._clear_hist_btn.clicked.connect(self.clear_history_requested.emit)
        footer.addWidget(self._clear_hist_btn)

        layout.addLayout(footer)
        self._tabs.currentChanged.connect(self._update_footer_visibility)
        self._update_footer_visibility(0)

    def _create_scroll_list(self) -> tuple[QScrollArea, QVBoxLayout]:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        inner = QWidget()
        vbox = QVBoxLayout(inner)
        vbox.setContentsMargins(0, self._tokens.space_2, self._tokens.space_3, self._tokens.space_2)
        vbox.setSpacing(self._tokens.space_2)
        vbox.addStretch(1)
        scroll.setWidget(inner)
        return scroll, vbox

    def apply_tokens(self, tokens: DesignTokens) -> None:
        self._tokens = tokens
        m = tokens.space_4
        self._root.setContentsMargins(m, m, m, m)
        self._root.setSpacing(tokens.space_3)
        self.setMinimumWidth(tokens.px(320))
        self.setMaximumWidth(tokens.px(480))

        self._refresh_buttons()
        self._rebuild_cards()

    def set_busy(self, busy: bool) -> None:
        self._busy = busy
        self._refresh_buttons()

    def update_data(self, operations: list[SyncOperation], summary: SyncSummary) -> None:
        self._operations = list(operations)
        self._summary = summary

        pending_total = summary.pending + summary.syncing
        self._pill_pending.setText(f"Очікує: {pending_total}")
        self._pill_accepted.setText(f"Прийнято: {summary.accepted}")
        self._pill_failed.setText(f"Помилок: {summary.failed}")
        self._pill_failed.setVisible(summary.failed > 0)

        queue_statuses = (
            OperationStatus.PENDING,
            OperationStatus.SYNCING,
            OperationStatus.FAILED,
        )
        queue_ops = [op for op in self._operations if op.status in queue_statuses]
        accepted_ops = [op for op in self._operations if op.status == OperationStatus.ACCEPTED]

        self._tabs.setTabText(0, f"Черга ({len(queue_ops)})")
        self._tabs.setTabText(1, f"Підтверджено ({len(accepted_ops)})")

        self._refresh_buttons()
        self._rebuild_cards()

    def _refresh_buttons(self) -> None:
        c = self._tokens.colors
        ic_size = self._tokens.icon_sm
        pending_count = self._summary.pending
        enabled = not self._busy and pending_count > 0
        if pending_count > 0:
            self._sync_btn.setText(f"Синхронізувати зміни ({pending_count})")
            ic_color = c.on_primary if enabled else c.on_surface_variant
            self._sync_btn.setIcon(icon("cloud_upload", ic_color, ic_size))
        else:
            self._sync_btn.setText("Усе синхронізовано")
            self._sync_btn.setIcon(icon("check", c.on_surface_variant, ic_size))
        self._sync_btn.setIconSize(QSize(ic_size, ic_size))
        self._sync_btn.setEnabled(enabled)
        self._retry_all_btn.setEnabled(not self._busy and self._summary.failed > 0)
        self._discard_all_btn.setEnabled(
            not self._busy and (self._summary.pending + self._summary.failed) > 0
        )
        self._clear_hist_btn.setEnabled(not self._busy and self._summary.accepted > 0)

    def _update_footer_visibility(self, tab_index: int) -> None:
        is_queue = tab_index == 0
        self._retry_all_btn.setVisible(is_queue)
        self._discard_all_btn.setVisible(is_queue)
        self._clear_hist_btn.setVisible(not is_queue)

    def _rebuild_cards(self) -> None:
        queue_statuses = (
            OperationStatus.PENDING,
            OperationStatus.SYNCING,
            OperationStatus.FAILED,
        )
        queue_ops = [op for op in self._operations if op.status in queue_statuses]
        accepted_ops = [op for op in self._operations if op.status == OperationStatus.ACCEPTED]

        self._populate_container(
            self._queue_container,
            queue_ops,
            empty_text=(
                "Немає локальних змін у черзі.\n"
                "Видаляйте або переміщайте треки — вони з'являться тут до відправки на сервер."
            ),
        )
        self._populate_container(
            self._history_container,
            accepted_ops,
            empty_text=(
                "Поки немає підтверджених змін за цю сесію.\n"
                "Після синхронізації тут відображатиметься точний час прийняття сервером."
            ),
        )

    def _populate_container(
        self,
        vbox: QVBoxLayout,
        ops: list[SyncOperation],
        empty_text: str,
    ) -> None:
        while vbox.count() > 0:
            item = vbox.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

        if not ops:
            empty = QLabel(empty_text)
            empty.setObjectName("mutedText")
            empty.setWordWrap(True)
            empty.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
            empty.setContentsMargins(
                self._tokens.space_2,
                self._tokens.space_4,
                self._tokens.space_2,
                self._tokens.space_4,
            )
            vbox.addWidget(empty)
            vbox.addStretch(1)
            return

        for op in ops[:120]:
            vbox.addWidget(self._build_op_card(op))
        vbox.addStretch(1)

    def _build_op_card(self, op: SyncOperation) -> QFrame:
        t = self._tokens
        card = QFrame()
        card.setObjectName("opCard")
        c_layout = QVBoxLayout(card)
        c_layout.setContentsMargins(t.space_3, t.space_3, t.space_3, t.space_3)
        c_layout.setSpacing(t.space_1)

        # Row 1: Operation type + Status pill
        top_row = QHBoxLayout()
        top_row.setSpacing(t.space_2)

        type_lbl = QLabel(OP_TYPE_LABELS.get(op.op_type, op.op_type.value))
        type_lbl.setObjectName("captionText")
        top_row.addWidget(type_lbl)
        top_row.addStretch(1)

        pill = QLabel()
        if op.status == OperationStatus.ACCEPTED:
            pill.setText(f"Прийнято · {_fmt_local_time(op.accepted_at)}")
            pill.setObjectName("pillSynced")
        elif op.status == OperationStatus.SYNCING:
            pill.setText("Відправка…")
            pill.setObjectName("pillSyncing")
        elif op.status == OperationStatus.FAILED:
            pill.setText(f"Помилка (×{op.attempts})")
            pill.setObjectName("pillFailed")
        else:
            pill.setText("Очікує")
            pill.setObjectName("pillPending")
        top_row.addWidget(pill)
        c_layout.addLayout(top_row)

        # Row 2: Track title
        track_lbl = QLabel(op.track_title)
        track_lbl.setWordWrap(True)
        font = track_lbl.font()
        font.setWeight(font.Weight.Medium)
        track_lbl.setFont(font)
        c_layout.addWidget(track_lbl)

        # Row 3: Context (playlist route or server confirmation)
        if op.status == OperationStatus.ACCEPTED and op.server_message:
            detail_text = op.server_message
        elif op.op_type == OperationType.MOVE_TRACK:
            detail_text = f"«{op.source_playlist_title}» → «{op.target_playlist_title}»"
        elif op.op_type == OperationType.ADD_TRACK:
            detail_text = f"У плейлист «{op.target_playlist_title}»"
        else:
            detail_text = f"Із плейлиста «{op.source_playlist_title}»"

        if op.track_artists:
            detail_text = f"{op.track_artists} · {detail_text}"

        detail_lbl = QLabel(detail_text)
        detail_lbl.setObjectName("mutedText")
        detail_lbl.setWordWrap(True)
        c_layout.addWidget(detail_lbl)

        # Error block if failed
        if op.status == OperationStatus.FAILED and op.error_message:
            err_lbl = QLabel(op.error_message)
            err_style = (
                f"color: {t.colors.failed_fg}; font-size: {t.typography.label_small}pt;"
            )
            err_lbl.setStyleSheet(err_style)
            err_lbl.setWordWrap(True)
            c_layout.addWidget(err_lbl)

        # Row 4: Per-card actions for pending/failed
        if op.status in (OperationStatus.PENDING, OperationStatus.FAILED):
            btn_row = QHBoxLayout()
            btn_row.setSpacing(t.space_2)
            btn_row.addStretch(1)

            if op.status == OperationStatus.FAILED:
                retry_btn = QPushButton("Повторити")
                retry_btn.setObjectName("smallActionButton")
                retry_btn.setEnabled(not self._busy)
                retry_btn.clicked.connect(
                    lambda _=False, oid=op.op_id: self.retry_op_requested.emit(oid)
                )
                btn_row.addWidget(retry_btn)

            discard_btn = QPushButton("Скасувати")
            discard_btn.setObjectName("textButton")
            discard_btn.setEnabled(not self._busy)
            discard_btn.clicked.connect(
                lambda _=False, oid=op.op_id: self.discard_op_requested.emit(oid)
            )
            btn_row.addWidget(discard_btn)
            c_layout.addLayout(btn_row)

        return card
