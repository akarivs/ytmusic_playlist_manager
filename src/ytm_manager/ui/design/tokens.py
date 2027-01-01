"""Material Design 3 design tokens (colors, spacing, typography, radii, HiDPI scale).

All visual styling in the application derives from this module to guarantee strict
visual consistency across themes and display resolutions (see DESIGN.md).
"""

from __future__ import annotations

from dataclasses import dataclass

from ytm_manager.config.settings import ThemeMode


@dataclass(frozen=True)
class ColorScheme:
    """Material Design 3 tonal color roles."""

    surface: str
    surface_container_low: str
    surface_container: str
    surface_container_high: str
    surface_container_highest: str
    on_surface: str
    on_surface_variant: str
    outline: str
    outline_variant: str

    primary: str
    primary_hover: str
    on_primary: str
    primary_container: str
    on_primary_container: str

    # Semantic sync status roles
    synced_bg: str
    synced_fg: str
    pending_bg: str
    pending_fg: str
    syncing_bg: str
    syncing_fg: str
    failed_bg: str
    failed_fg: str
    danger_hover: str

    # Table row selection
    row_selected_bg: str
    row_hover_bg: str


LIGHT_COLORS = ColorScheme(
    surface="#FFFFFF",
    surface_container_low="#F8F9FA",
    surface_container="#F1F3F4",
    surface_container_high="#E8EAED",
    surface_container_highest="#DFE3E8",
    on_surface="#202124",
    on_surface_variant="#5F6368",
    outline="#747775",
    outline_variant="#DADCE0",
    primary="#1A73E8",
    primary_hover="#1557B0",
    on_primary="#FFFFFF",
    primary_container="#E8F0FE",
    on_primary_container="#174EA6",
    synced_bg="#E6F4EA",
    synced_fg="#137333",
    pending_bg="#FEF7E0",
    pending_fg="#B06000",
    syncing_bg="#E8F0FE",
    syncing_fg="#1967D2",
    failed_bg="#FCE8E6",
    failed_fg="#C5221F",
    danger_hover="#F9D2CE",
    row_selected_bg="#E8F0FE",
    row_hover_bg="#F4F6F8",
)

DARK_COLORS = ColorScheme(
    surface="#131314",
    surface_container_low="#1B1C1F",
    surface_container="#232529",
    surface_container_high="#2D3035",
    surface_container_highest="#373B42",
    on_surface="#E8EAED",
    on_surface_variant="#9AA0A6",
    outline="#8E918F",
    outline_variant="#3C4043",
    primary="#8AB4F8",
    primary_hover="#AECBFA",
    on_primary="#062E6F",
    primary_container="#1E3A5F",
    on_primary_container="#D2E3FC",
    synced_bg="#133120",
    synced_fg="#81C995",
    pending_bg="#3A2B0E",
    pending_fg="#FDD663",
    syncing_bg="#173052",
    syncing_fg="#8AB4F8",
    failed_bg="#3F1A18",
    failed_fg="#F28B82",
    danger_hover="#522320",
    row_selected_bg="#1F344D",
    row_hover_bg="#212327",
)


@dataclass(frozen=True)
class TypographyScale:
    """Logical point sizes that scale naturally with monitor DPI and UI scale."""

    family: str
    headline_small: float
    title_medium: float
    body_large: float
    body_medium: float
    label_medium: float
    label_small: float


@dataclass(frozen=True)
class DesignTokens:
    """Complete token bundle for a given theme mode and UI scale factor."""

    theme: ThemeMode
    scale: float
    colors: ColorScheme
    typography: TypographyScale

    def px(self, base: int) -> int:
        """Scale a base logical pixel dimension consistently on the 4px rhythm."""
        return max(1, round(base * self.scale))

    @property
    def space_1(self) -> int:
        return self.px(4)

    @property
    def space_2(self) -> int:
        return self.px(8)

    @property
    def space_3(self) -> int:
        return self.px(12)

    @property
    def space_4(self) -> int:
        return self.px(16)

    @property
    def space_5(self) -> int:
        return self.px(20)

    @property
    def space_6(self) -> int:
        return self.px(24)

    @property
    def radius_sm(self) -> int:
        return self.px(6)

    @property
    def radius_md(self) -> int:
        return self.px(8)

    @property
    def radius_lg(self) -> int:
        return self.px(12)

    @property
    def radius_pill(self) -> int:
        return self.px(18)

    @property
    def row_height(self) -> int:
        return self.px(46)

    @property
    def button_height(self) -> int:
        return self.px(36)

    @property
    def input_height(self) -> int:
        return self.px(38)

    @property
    def icon_sm(self) -> int:
        return self.px(16)

    @property
    def icon_md(self) -> int:
        return self.px(19)


FONT_FAMILY = '"Google Sans", "Inter", "Noto Sans", "Segoe UI", "Ubuntu", sans-serif'


def get_tokens(theme: ThemeMode = ThemeMode.LIGHT, scale: float = 1.0) -> DesignTokens:
    """Build a DesignTokens instance for the requested theme and scale."""
    clamped_scale = max(1.0, min(1.5, float(scale)))
    colors = DARK_COLORS if theme == ThemeMode.DARK else LIGHT_COLORS
    typo = TypographyScale(
        family=FONT_FAMILY,
        headline_small=round(17.0 * clamped_scale, 1),
        title_medium=round(12.5 * clamped_scale, 1),
        body_large=round(10.5 * clamped_scale, 1),
        body_medium=round(10.0 * clamped_scale, 1),
        label_medium=round(9.0 * clamped_scale, 1),
        label_small=round(8.5 * clamped_scale, 1),
    )
    return DesignTokens(
        theme=theme,
        scale=clamped_scale,
        colors=colors,
        typography=typo,
    )
