"""Token-driven QSS stylesheet generator adhering strictly to DESIGN.md."""

from __future__ import annotations

from ytm_manager.ui.design.icons import checkmark_svg_url, chevron_down_svg_url
from ytm_manager.ui.design.tokens import DesignTokens


def build_stylesheet(t: DesignTokens) -> str:
    """Generate the complete application QSS purely from DesignTokens."""
    c = t.colors
    ty = t.typography
    check_svg = checkmark_svg_url(c.on_primary)
    chevron_svg = chevron_down_svg_url(c.on_surface_variant)

    return f"""
/* ==================== Global Base ==================== */
QWidget {{
    font-family: {ty.family};
    font-size: {ty.body_medium}pt;
    color: {c.on_surface};
    background-color: transparent;
}}

QMainWindow, QDialog {{
    background-color: {c.surface};
}}

QToolTip {{
    background-color: {c.on_surface};
    color: {c.surface};
    border: none;
    border-radius: {t.radius_sm}px;
    padding: {t.space_1}px {t.space_2}px;
    font-size: {ty.label_medium}pt;
}}

/* ==================== Structural Surfaces ==================== */
QFrame#sidebar {{
    background-color: {c.surface_container_low};
    border-right: 1px solid {c.outline_variant};
}}

QFrame#workspaceHeader {{
    background-color: {c.surface};
    border-bottom: 1px solid {c.outline_variant};
}}

QFrame#playerDock {{
    background-color: {c.surface_container_low};
    border-top: 1px solid {c.outline_variant};
}}

QFrame#playerDockHeader {{
    background-color: {c.surface_container_low};
    border-bottom: 1px solid {c.outline_variant};
}}

QFrame#toolbarStrip {{
    background-color: {c.surface};
}}

QFrame#selectionBar {{
    background-color: {c.surface_container_highest};
    border: 1px solid {c.outline_variant};
    border-radius: {t.radius_lg}px;
}}

QFrame#syncDrawer {{
    background-color: {c.surface_container_low};
    border-left: 1px solid {c.outline_variant};
}}

QFrame#surfaceCard {{
    background-color: {c.surface};
    border: 1px solid {c.outline_variant};
    border-radius: {t.radius_lg}px;
}}

QFrame#opCard {{
    background-color: {c.surface};
    border: 1px solid {c.outline_variant};
    border-radius: {t.radius_md}px;
}}

QFrame#demoBanner {{
    background-color: {c.pending_bg};
    border-bottom: 1px solid {c.outline_variant};
}}

QFrame#hairlineDivider {{
    background-color: {c.outline_variant};
    border: none;
}}

/* ==================== Typography Roles ==================== */
QLabel#headlineTitle {{
    font-size: {ty.headline_small}pt;
    font-weight: 600;
    color: {c.on_surface};
}}

QLabel#sectionTitle {{
    font-size: {ty.title_medium}pt;
    font-weight: 600;
    color: {c.on_surface};
}}

QLabel#mutedText {{
    font-size: {ty.body_medium}pt;
    color: {c.on_surface_variant};
}}

QLabel#captionText {{
    font-size: {ty.label_small}pt;
    color: {c.on_surface_variant};
}}

QLabel#selectionLabel {{
    font-size: {ty.body_medium}pt;
    font-weight: 600;
    color: {c.on_surface};
}}

QLabel#demoBannerLabel {{
    font-size: {ty.label_medium}pt;
    font-weight: 600;
    color: {c.pending_fg};
}}

/* Status Pills (Compact 6px badges reserved for state metrics) */
QLabel#pillSynced {{
    background-color: {c.synced_bg};
    color: {c.synced_fg};
    border-radius: {t.radius_sm}px;
    padding: {t.px(2)}px {t.px(6)}px;
    font-size: {ty.label_small}pt;
    font-weight: 600;
}}

QLabel#pillPending {{
    background-color: {c.pending_bg};
    color: {c.pending_fg};
    border-radius: {t.radius_sm}px;
    padding: {t.px(2)}px {t.px(6)}px;
    font-size: {ty.label_small}pt;
    font-weight: 600;
}}

QLabel#pillSyncing {{
    background-color: {c.syncing_bg};
    color: {c.syncing_fg};
    border-radius: {t.radius_sm}px;
    padding: {t.px(2)}px {t.px(6)}px;
    font-size: {ty.label_small}pt;
    font-weight: 600;
}}

QLabel#pillFailed {{
    background-color: {c.failed_bg};
    color: {c.failed_fg};
    border-radius: {t.radius_sm}px;
    padding: {t.px(2)}px {t.px(6)}px;
    font-size: {ty.label_small}pt;
    font-weight: 600;
}}

/* ==================== Buttons (Desktop Shape Hierarchy: 8px actions) ==================== */
QPushButton {{
    min-height: {t.button_height}px;
    padding: 0px {t.space_3}px;
    border-radius: {t.radius_md}px;
    font-weight: 500;
    font-size: {ty.body_medium}pt;
    border: 1px solid {c.outline_variant};
    background-color: {c.surface};
    color: {c.on_surface};
}}

QPushButton:hover {{
    background-color: {c.surface_container};
}}

QPushButton:pressed {{
    background-color: {c.surface_container_high};
}}

QPushButton:disabled {{
    color: {c.on_surface_variant};
    background-color: {c.surface_container_low};
    border-color: {c.outline_variant};
}}

QPushButton#primaryButton {{
    background-color: {c.primary};
    color: {c.on_primary};
    border: 1px solid transparent;
    border-radius: {t.radius_md}px;
    font-weight: 600;
}}

QPushButton#primaryButton:hover {{
    background-color: {c.primary_hover};
}}

QPushButton#primaryButton:disabled {{
    background-color: {c.surface_container_high};
    color: {c.on_surface_variant};
    border: 1px solid {c.outline_variant};
}}

QPushButton#tonalButton {{
    background-color: {c.primary_container};
    color: {c.on_primary_container};
    border: 1px solid transparent;
    border-radius: {t.radius_md}px;
    font-weight: 600;
}}

QFrame#sidebar QPushButton#tonalButton {{
    padding: 0px {t.px(10)}px;
}}

QPushButton#tonalButton:hover {{
    background-color: {c.surface_container_highest};
}}

QPushButton#dangerTonalButton {{
    background-color: {c.failed_bg};
    color: {c.failed_fg};
    border: 1px solid transparent;
    border-radius: {t.radius_md}px;
    font-weight: 600;
}}

QPushButton#dangerTonalButton:hover {{
    background-color: {c.danger_hover};
}}

QPushButton#textButton {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: {t.radius_md}px;
    color: {c.primary};
    padding: 0px {t.space_3}px;
    font-weight: 600;
}}

QPushButton#textButton:hover {{
    background-color: {c.primary_container};
}}

QPushButton#iconButton {{
    min-height: {t.button_height}px;
    min-width: {t.button_height}px;
    padding: 0px {t.space_2}px;
    border-radius: {t.radius_md}px;
    border: 1px solid transparent;
    background-color: transparent;
    color: {c.on_surface_variant};
}}

QPushButton#iconButton:hover {{
    background-color: {c.surface_container_high};
    color: {c.on_surface};
}}

QPushButton#iconButton:checked {{
    background-color: {c.primary_container};
    color: {c.on_primary_container};
}}

QPushButton#outlinedIconButton {{
    min-height: {t.button_height}px;
    min-width: {t.button_height}px;
    padding: 0px;
    border-radius: {t.radius_md}px;
    border: 1px solid {c.outline_variant};
    background-color: {c.surface};
    color: {c.on_surface};
}}

QPushButton#outlinedIconButton:hover {{
    background-color: {c.surface_container_high};
}}

QPushButton#chipButton {{
    min-height: {t.px(30)}px;
    padding: 0px {t.px(10)}px;
    border-radius: {t.radius_sm}px;
    border: 1px solid transparent;
    background-color: transparent;
    color: {c.on_surface_variant};
    font-size: {ty.label_medium}pt;
    font-weight: 600;
}}

QPushButton#chipButton:hover {{
    background-color: {c.surface_container};
    color: {c.on_surface};
}}

QPushButton#chipButton:checked {{
    background-color: {c.primary_container};
    color: {c.on_primary_container};
    border: 1px solid transparent;
}}

QPushButton#smallActionButton {{
    min-height: {t.px(30)}px;
    padding: 0px {t.space_3}px;
    border-radius: {t.radius_md}px;
    font-size: {ty.label_medium}pt;
    font-weight: 500;
}}

QFrame#syncDrawer QPushButton#smallActionButton {{
    padding: 0px {t.px(8)}px;
}}

QFrame#filterGroup {{
    background-color: {c.surface_container_low};
    border: 1px solid {c.outline_variant};
    border-radius: {t.radius_md}px;
}}

/* ==================== Inputs & Dropdowns ==================== */
QLineEdit, QPlainTextEdit, QComboBox {{
    background-color: {c.surface_container};
    color: {c.on_surface};
    border: 1px solid transparent;
    border-radius: {t.radius_md}px;
    padding: {t.px(6)}px {t.space_3}px;
    selection-background-color: {c.primary_container};
    selection-color: {c.on_primary_container};
}}

QLineEdit {{
    min-height: {t.px(24)}px;
}}

QLineEdit#searchField {{
    border-radius: {t.radius_md}px;
    padding: {t.px(6)}px {t.space_3}px;
}}

QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{
    background-color: {c.surface};
    border: 1.5px solid {c.primary};
}}

QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: center right;
    border: none;
    width: {t.px(24)}px;
}}

QComboBox::down-arrow {{
    image: url("{chevron_svg}");
    width: {t.px(14)}px;
    height: {t.px(14)}px;
}}

QComboBox QAbstractItemView {{
    background-color: {c.surface};
    border: 1px solid {c.outline_variant};
    border-radius: {t.radius_md}px;
    padding: {t.space_1}px;
    selection-background-color: {c.primary_container};
    selection-color: {c.on_primary_container};
}}

/* ==================== Playlist Sidebar List ==================== */
QListWidget#playlistList {{
    background-color: transparent;
    border: none;
    outline: none;
}}

QListWidget#checkableList {{
    background-color: transparent;
    border: none;
    outline: none;
}}

QListWidget#playlistList::item {{
    border-radius: {t.radius_md}px;
    padding: {t.space_2}px {t.space_3}px;
    margin: {t.px(2)}px 0px;
    color: {c.on_surface};
}}

QListWidget#playlistList::item:hover {{
    background-color: {c.surface_container_high};
}}

QListWidget#playlistList::item:selected {{
    background-color: {c.primary_container};
    color: {c.on_primary_container};
    font-weight: 600;
}}

/* ==================== Track Table ==================== */
QTableView#trackTable {{
    background-color: {c.surface};
    border: none;
    outline: none;
    gridline-color: transparent;
    selection-background-color: {c.row_selected_bg};
    selection-color: {c.on_surface};
}}

QTableView#trackTable::item {{
    padding: 0px {t.space_2}px;
    border-bottom: 1px solid {c.surface_container_high};
}}

QTableView#trackTable::item:selected {{
    background-color: {c.row_selected_bg};
    color: {c.on_surface};
}}

QTableView#trackTable::item:hover {{
    background-color: {c.row_hover_bg};
}}

QHeaderView::section {{
    background-color: {c.surface_container_low};
    color: {c.on_surface_variant};
    font-size: {ty.label_medium}pt;
    font-weight: 600;
    border: none;
    border-bottom: 1px solid {c.outline_variant};
    padding: {t.space_2}px {t.space_2}px;
    text-align: left;
}}

/* ==================== Tabs & Menus ==================== */
QTabWidget::pane {{
    border: none;
    background-color: transparent;
}}

QTabBar::tab {{
    background-color: transparent;
    color: {c.on_surface_variant};
    padding: {t.space_2}px {t.space_3}px;
    margin-right: {t.space_1}px;
    border: none;
    border-bottom: 2px solid transparent;
    font-weight: 600;
    font-size: {ty.label_medium}pt;
}}

QTabBar::tab:selected {{
    color: {c.primary};
    border-bottom: 2px solid {c.primary};
}}

QMenu {{
    background-color: {c.surface};
    border: 1px solid {c.outline_variant};
    border-radius: {t.radius_md}px;
    padding: {t.space_1}px;
}}

QMenu::item {{
    padding: {t.space_2}px {t.space_4}px;
    border-radius: {t.radius_sm}px;
}}

QMenu::item:selected {{
    background-color: {c.primary_container};
    color: {c.on_primary_container};
}}

QCheckBox {{
    spacing: {t.space_2}px;
    font-size: {ty.body_medium}pt;
    color: {c.on_surface};
}}

QCheckBox::indicator, QAbstractItemView::indicator {{
    width: {t.px(18)}px;
    height: {t.px(18)}px;
    border-radius: {t.px(4)}px;
    border: 1.5px solid {c.outline};
    background-color: {c.surface};
}}

QCheckBox::indicator:hover, QAbstractItemView::indicator:hover {{
    border-color: {c.primary};
}}

QCheckBox::indicator:checked, QAbstractItemView::indicator:checked {{
    background-color: {c.primary};
    border-color: {c.primary};
    image: url("{check_svg}");
}}

QCheckBox::indicator:disabled, QAbstractItemView::indicator:disabled {{
    background-color: {c.surface_container_high};
    border-color: {c.outline_variant};
}}

QRadioButton {{
    spacing: {t.space_2}px;
    font-size: {ty.body_medium}pt;
    color: {c.on_surface};
}}

QRadioButton::indicator {{
    width: {t.px(18)}px;
    height: {t.px(18)}px;
    border-radius: {t.px(9)}px;
    border: 1.5px solid {c.outline};
    background-color: {c.surface};
}}

QRadioButton::indicator:hover {{
    border-color: {c.primary};
}}

QRadioButton::indicator:checked {{
    border: 5px solid {c.primary};
    background-color: {c.surface};
}}

/* ==================== Progress & Status Bar ==================== */
QProgressBar {{
    background-color: {c.surface_container_high};
    border: none;
    border-radius: {t.px(3)}px;
    max-height: {t.px(5)}px;
    min-height: {t.px(5)}px;
}}

QProgressBar::chunk {{
    background-color: {c.primary};
    border-radius: {t.px(3)}px;
}}

QFrame#toastOverlay {{
    background-color: {c.on_surface};
    border: 1px solid {c.outline_variant};
    border-radius: {t.radius_md}px;
}}

QLabel#toastLabel {{
    color: {c.surface};
    font-size: {ty.label_medium}pt;
    font-weight: 500;
    background-color: transparent;
}}

QSplitter::handle {{
    background-color: transparent;
    width: {t.px(5)}px;
}}

QSplitter::handle:hover {{
    background-color: {c.outline_variant};
}}

/* ==================== Minimalist Scrollbars ==================== */
QScrollBar:vertical {{
    background: transparent;
    width: {t.px(10)}px;
    margin: {t.px(2)}px;
}}

QScrollBar::handle:vertical {{
    background: {c.outline_variant};
    border-radius: {t.px(4)}px;
    min-height: {t.px(32)}px;
}}

QScrollBar::handle:vertical:hover {{
    background: {c.on_surface_variant};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
    height: 0px;
}}

QScrollBar:horizontal {{
    background: transparent;
    height: {t.px(10)}px;
    margin: {t.px(2)}px;
}}

QScrollBar::handle:horizontal {{
    background: {c.outline_variant};
    border-radius: {t.px(4)}px;
    min-width: {t.px(32)}px;
}}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: transparent;
    width: 0px;
}}
"""
