"""Central light/dark QSS and colour tokens."""

from __future__ import annotations

LIGHT = {
    "window": "#F3F6FB",
    "surface": "#FFFFFF",
    "sidebar": "#0F2744",
    "sidebar_text": "#E8EEF7",
    "sidebar_muted": "#93A4BB",
    "sidebar_active": "#1D4ED8",
    "accent": "#2563EB",
    "accent_hover": "#1D4ED8",
    "text": "#0F172A",
    "muted": "#64748B",
    "border": "#E2E8F0",
    "success": "#059669",
    "warning": "#D97706",
    "danger": "#DC2626",
    "card_shadow": "#0F172A14",
}

DARK = {
    "window": "#0B1220",
    "surface": "#151C2C",
    "sidebar": "#070D18",
    "sidebar_text": "#E5E7EB",
    "sidebar_muted": "#94A3B8",
    "sidebar_active": "#2563EB",
    "accent": "#3B82F6",
    "accent_hover": "#60A5FA",
    "text": "#E5E7EB",
    "muted": "#94A3B8",
    "border": "#243044",
    "success": "#34D399",
    "warning": "#FBBF24",
    "danger": "#F87171",
    "card_shadow": "#00000055",
}


def build_stylesheet(dark: bool = False) -> str:
    c = DARK if dark else LIGHT
    return f"""
    QMainWindow, QWidget#Root {{
        background: {c['window']};
        color: {c['text']};
        font-family: "Segoe UI", "Inter", sans-serif;
        font-size: 13px;
    }}
    QWidget#Sidebar {{
        background: {c['sidebar']};
        color: {c['sidebar_text']};
    }}
    QLabel#BrandTitle {{
        color: #FFFFFF;
        font-size: 18px;
        font-weight: 700;
    }}
    QLabel#BrandSub {{
        color: {c['sidebar_muted']};
        font-size: 11px;
    }}
    QPushButton#NavButton {{
        background: transparent;
        color: {c['sidebar_text']};
        border: none;
        border-radius: 10px;
        padding: 10px 14px;
        text-align: left;
        font-size: 13px;
        font-weight: 600;
    }}
    QPushButton#NavButton:hover {{
        background: rgba(255,255,255,0.08);
    }}
    QPushButton#NavButton[active="true"] {{
        background: {c['sidebar_active']};
        color: #FFFFFF;
    }}
    QFrame#Card, QFrame#TableCard {{
        background: {c['surface']};
        border: 1px solid {c['border']};
        border-radius: 14px;
    }}
    QLabel#PageTitle {{
        font-size: 26px;
        font-weight: 700;
        color: {c['text']};
    }}
    QLabel#PageSubtitle {{
        color: {c['muted']};
        font-size: 13px;
    }}
    QLabel#CardKicker {{
        color: {c['muted']};
        font-size: 11px;
        font-weight: 600;
        letter-spacing: 0.4px;
    }}
    QLabel#CardValue {{
        font-size: 24px;
        font-weight: 700;
        color: {c['text']};
    }}
    QPushButton {{
        background: {c['accent']};
        color: #FFFFFF;
        border: none;
        border-radius: 10px;
        padding: 8px 16px;
        font-weight: 600;
        min-height: 34px;
    }}
    QPushButton:hover {{
        background: {c['accent_hover']};
    }}
    QPushButton:disabled {{
        background: {c['border']};
        color: {c['muted']};
    }}
    QPushButton#Ghost, QPushButton#Secondary {{
        background: {c['surface']};
        color: {c['text']};
        border: 1px solid {c['border']};
    }}
    QPushButton#Ghost:hover, QPushButton#Secondary:hover {{
        border-color: {c['accent']};
        color: {c['accent']};
        background: {c['surface']};
    }}
    QPushButton#Danger {{
        background: {c['danger']};
    }}
    QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit {{
        background: {c['surface']};
        color: {c['text']};
        border: 1px solid {c['border']};
        border-radius: 8px;
        padding: 6px 10px;
        min-height: 32px;
    }}
    QComboBox QAbstractItemView {{
        background: {c['surface']};
        color: {c['text']};
        selection-background-color: {c['accent']};
    }}
    QTableView {{
        background: {c['surface']};
        alternate-background-color: {c['window']};
        color: {c['text']};
        gridline-color: {c['border']};
        border: 1px solid {c['border']};
        border-radius: 10px;
        selection-background-color: {c['accent']};
        selection-color: #FFFFFF;
    }}
    QHeaderView::section {{
        background: {c['window']};
        color: {c['text']};
        border: none;
        border-bottom: 1px solid {c['border']};
        padding: 8px;
        font-weight: 700;
    }}
    QScrollArea {{
        border: none;
        background: transparent;
    }}
    QProgressBar {{
        border: none;
        background: {c['border']};
        border-radius: 6px;
        text-align: center;
        color: {c['text']};
        height: 10px;
    }}
    QProgressBar::chunk {{
        background: {c['accent']};
        border-radius: 6px;
    }}
    QStatusBar {{
        background: {c['surface']};
        color: {c['muted']};
        border-top: 1px solid {c['border']};
    }}
    QCheckBox, QRadioButton {{
        color: {c['text']};
        spacing: 8px;
    }}
    QSplitter::handle {{
        background: {c['border']};
    }}
    """
