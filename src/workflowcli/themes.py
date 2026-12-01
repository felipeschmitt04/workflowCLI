"""Application palettes with consistent surfaces and control states."""

from textual.theme import Theme

THEME_OPTIONS = (
    ("Workflow", "workflow"),
    ("Nord", "nord"),
    ("Dracula", "dracula"),
    ("Tokyo Night", "tokyo-night"),
    ("Gruvbox", "gruvbox"),
    ("Catppuccin Mocha", "catppuccin-mocha"),
)
THEME_IDS = frozenset(identifier for _, identifier in THEME_OPTIONS)


def _palette(name: str, *, background: str, surface: str, panel: str,
             foreground: str, muted: str, border: str, primary: str,
             secondary: str, accent: str, success: str, warning: str, error: str,
             high_contrast: bool = False) -> Theme:
    return Theme(
        name=name, background=background, surface=surface, panel=panel,
        foreground=foreground, primary=primary, secondary=secondary, accent=accent,
        success=success, warning=warning, error=error, dark=True,
        luminosity_spread=0.10, text_alpha=1,
        variables={
            "text-muted": muted,
            "text-disabled": f"{muted} 55%",
            "border": primary,
            "border-blurred": border,
            "block-cursor-background": panel,
            "block-cursor-foreground": foreground,
            "block-cursor-text-style": "bold",
            "block-cursor-blurred-background": panel,
            "block-cursor-blurred-foreground": foreground,
            "block-cursor-blurred-text-style": "none",
            "block-hover-background": f"{primary} 12%",
            "input-cursor-background": primary,
            "input-cursor-foreground": background,
            "input-selection-background": f"{primary} 25%",
            "input-selection-foreground": foreground,
            "button-color-foreground": background,
            "button-focus-text-style": "bold",
            "footer-background": surface,
            "footer-foreground": muted,
            "footer-key-background": surface,
            "footer-key-foreground": primary,
            "footer-description-background": surface,
            "footer-description-foreground": muted,
            "scrollbar": border,
            "scrollbar-hover": muted,
            "scrollbar-active": primary,
            "scrollbar-background": background,
            "scrollbar-corner-color": background,
            "scrollbar-background-hover": background,
            "scrollbar-background-active": background,
            **({
                "text": foreground,
                "text-disabled": muted,
                "input-selection-background": panel,
                "task-priority-color": muted,
            } if high_contrast else {}),
        },
    )


THEMES = (
    _palette("workflow", background="#111315", surface="#191D1B", panel="#252C28",
             foreground="#E2E3DD", muted="#9DA89E", border="#3B4740",
             primary="#A7C080", secondary="#D3B987", accent="#87B7B2",
             success="#A7C080", warning="#DBBC7F", error="#E69875"),
    _palette("nord", background="#0C1620", surface="#192C3C", panel="#293F52",
             foreground="#F2FAFF", muted="#BDCDDB", border="#7896AD",
             primary="#88D9ED", secondary="#C1D5F7", accent="#AED8FF",
             success="#A8DBA8", warning="#F3D29A", error="#FFACB5", high_contrast=True),
    _palette("dracula", background="#15121D", surface="#291F38", panel="#40304F",
             foreground="#FAF7FF", muted="#CBBFDC", border="#A08AB5",
             primary="#D4AAFF", secondary="#FFB0DA", accent="#91E2ED",
             success="#A2E5B4", warning="#F4DA94", error="#FFADB8", high_contrast=True),
    _palette("tokyo-night", background="#0B1020", surface="#1A2540", panel="#2A3B5C",
             foreground="#F3F6FF", muted="#BDCBE4", border="#7891B4",
             primary="#A5C6FF", secondary="#C6B4FF", accent="#88DBEC",
             success="#BAE3A0", warning="#F5D58F", error="#FFA6B7", high_contrast=True),
    _palette("gruvbox", background="#211E1B", surface="#2B2722", panel="#373129",
             foreground="#E8DFCF", muted="#B9AD98", border="#51483B",
             primary="#D3B17A", secondary="#AEB88B", accent="#94B3A5",
             success="#B7BE8A", warning="#DFB477", error="#D89683"),
    _palette("catppuccin-mocha", background="#17141B", surface="#2C2331", panel="#42334A",
             foreground="#FFF4E8", muted="#D0C1CF", border="#A28BAB",
             primary="#E6B1D7", secondary="#D8C4F6", accent="#9FDDD4",
             success="#BCE1A8", warning="#F2D398", error="#FFB1AC", high_contrast=True),
)
