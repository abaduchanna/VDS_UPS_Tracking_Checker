"""
Theme Manager (Qt) - Standardized for GFH/VidaPay Ecosystem
Developed by www.3SVerse.com | Copyright (c) {year} | All rights reserved.

PySide6 port of theme_manager.py. Same color tokens, same on-disk config
location/format (so a user's saved light/dark choice survives migrating an
app from the Tkinter build to the Qt build), same app_name-scoped config
dir. Styling is applied via one QSS stylesheet instead of walking the
widget tree - Qt's cascade handles child widgets automatically, so there
is no "_walk" step and no risk of a widget being missed/stuck on the old
theme.
"""
import json
import os
from datetime import datetime


_THEME_MANAGER_QT_VERSION = "1.0.0"


def _check_icon():
    """White tick for the checked QCheckBox indicator (QSS needs a file).
    Written once per run into the temp dir; forward slashes for QSS."""
    import os
    import tempfile
    path = os.path.join(tempfile.gettempdir(), "vds_qss_check.svg")
    if not os.path.exists(path):
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write('<svg xmlns="http://www.w3.org/2000/svg" width="16" '
                        'height="16" viewBox="0 0 16 16"><path d="M3.5 8.5l3 3 '
                        '6-7" fill="none" stroke="#ffffff" stroke-width="2" '
                        'stroke-linecap="round" stroke-linejoin="round"/></svg>')
        except OSError:
            return ""
    return path.replace("\\", "/")


class ThemeManagerQt:
    """Manages light/dark themes for a PySide6 app via QSS."""

    BRAND_NAVY = "#0B0E13"
    BRAND_RED = "#2C5FE3"
    BRAND_WHITE = "#ffffff"

    THEMES = {
        "light": {
            "bg": "#E6E7E8",
            "panel": "#ffffff",
            "panel_alt": "#D6D9DC",
            "text": "#2A3641",
            "text_dim": "#6E8595",
            "input": "#ffffff",
            "border": "#C5C8CC",
            "navy": "#2A3641",
            "red": "#6E8595",
            "log_bg": "#ffffff",
            "log_fg": "#1E252C",
        },
        "dark": {
            "bg": "#0B0E13",
            "panel": "#171A1F",
            "panel_alt": "#2A2C31",
            "text": "#F5F7FA",
            "text_dim": "#8A93A0",
            "input": "#1E2228",
            "border": "#262B33",
            "navy": "#0B0E13",
            "red": "#2C5FE3",
            "log_bg": "#10141B",
            "log_fg": "#C9D1DC",
        },
    }

    def __init__(self, default="dark", app_name="GFH"):
        self.app_name = app_name
        # Same config path as the Tkinter ThemeManager - a saved choice
        # carries over whichever build (Tk or Qt) the user has installed.
        self.CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".config", "gfh-telecom", app_name)
        self.CONFIG_FILE = os.path.join(self.CONFIG_DIR, "theme.json")
        self.current_theme = self._load_theme() or default
        os.makedirs(self.CONFIG_DIR, exist_ok=True)

    def _load_theme(self):
        if os.path.exists(self.CONFIG_FILE):
            try:
                with open(self.CONFIG_FILE, "r") as f:
                    return json.load(f).get("theme", "dark")
            except Exception:
                pass
        return None

    def save_theme(self, theme_name):
        self.current_theme = theme_name
        try:
            with open(self.CONFIG_FILE, "w") as f:
                json.dump({"theme": theme_name}, f)
        except Exception:
            pass

    def get_colors(self):
        return self.THEMES.get(self.current_theme, self.THEMES["dark"]).copy()

    def toggle(self):
        self.current_theme = "light" if self.current_theme == "dark" else "dark"
        self.save_theme(self.current_theme)
        return self.current_theme

    def build_qss(self):
        """One stylesheet for the whole app. Objects tagged objectName
        'gfhHeader'/'gfhFooter' (see header_manager_qt.py) are explicitly
        excluded so they always stay navy regardless of theme - same rule
        as the Tkinter _PROTECTED_TAGS set."""
        c = self.get_colors()
        return f"""
            QWidget {{
                background: {c['bg']};
                color: {c['text']};
                font-family: "Segoe UI";
                font-size: 13px;
            }}
            QWidget#gfhHeader, QWidget#gfhHeader QWidget,
            QWidget#gfhFooter, QWidget#gfhFooter QWidget {{
                background: {self.BRAND_NAVY};
                color: {self.BRAND_WHITE};
            }}
            QMainWindow, QDialog {{
                background: {c['bg']};
            }}
            QFrame#gfhPanel {{
                background: {c['panel']};
                border: 1px solid {c['border']};
                border-radius: 6px;
            }}
            QLabel {{
                background: transparent;
            }}
            QPushButton {{
                background: {c['panel_alt']};
                color: {c['text']};
                border: 1px solid {c['border']};
                border-radius: 4px;
                padding: 6px 14px;
            }}
            QPushButton:hover {{
                background: {self.BRAND_RED};
                color: {self.BRAND_WHITE};
                border-color: {self.BRAND_RED};
            }}
            QPushButton:disabled {{
                color: {c['text_dim']};
                background: {c['panel_alt']};
            }}
            QPushButton#primary {{
                background: {self.BRAND_RED};
                color: {self.BRAND_WHITE};
                border: 1px solid {self.BRAND_RED};
                font-weight: 600;
                padding: 7px 18px;
            }}
            QPushButton#primary:hover {{
                background: #2350C4;
                border-color: #2350C4;
            }}
            QPushButton#primary:disabled {{
                background: {c['panel_alt']};
                color: {c['text_dim']};
                border-color: {c['border']};
            }}
            QPushButton:focus, QLineEdit:focus, QTextEdit:focus,
            QPlainTextEdit:focus, QSpinBox:focus, QComboBox:focus {{
                border: 1px solid {self.BRAND_RED};
            }}
            QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QComboBox {{
                background: {c['input']};
                color: {c['text']};
                border: 1px solid {c['border']};
                border-radius: 4px;
                padding: 4px 6px;
                selection-background-color: {c['red']};
                selection-color: {self.BRAND_WHITE};
            }}
            QComboBox QAbstractItemView {{
                background: {c['panel']};
                color: {c['text']};
                selection-background-color: {c['red']};
                selection-color: {self.BRAND_WHITE};
            }}
            QCheckBox, QRadioButton {{
                background: transparent;
                spacing: 8px;
            }}
            QCheckBox::indicator {{
                width: 16px;
                height: 16px;
                border: 1px solid {c['text_dim']};
                border-radius: 3px;
                background: {c['input']};
            }}
            QCheckBox::indicator:hover {{
                border-color: {self.BRAND_RED};
            }}
            QCheckBox::indicator:checked {{
                background: {self.BRAND_RED};
                border-color: {self.BRAND_RED};
                image: url("{_check_icon()}");
            }}
            QCheckBox:focus {{
                color: {c['text']};
                outline: none;
            }}
            QTabWidget::pane {{
                border: 1px solid {c['border']};
                background: {c['bg']};
            }}
            QTabBar::tab {{
                background: {c['panel_alt']};
                color: {c['text']};
                padding: 8px 16px;
                border: 1px solid {c['border']};
                border-bottom: none;
            }}
            QTabBar::tab:selected {{
                background: {c['panel']};
                color: {c['text']};
            }}
            QTableWidget, QTreeWidget, QListWidget {{
                background: {c['panel']};
                color: {c['text']};
                gridline-color: {c['border']};
                border: 1px solid {c['border']};
            }}
            QHeaderView::section {{
                background: {self.BRAND_NAVY};
                color: {self.BRAND_WHITE};
                padding: 4px 8px;
                border: none;
                font-weight: bold;
            }}
            QScrollBar:vertical {{
                background: {c['bg']};
                width: 12px;
            }}
            QScrollBar::handle:vertical {{
                background: {c['panel_alt']};
                border-radius: 5px;
                min-height: 24px;
            }}
            QScrollBar::handle:vertical:hover {{
                background: {c['red']};
            }}
            QProgressBar {{
                background: {c['panel_alt']};
                border: none;
                border-radius: 4px;
                text-align: center;
            }}
            QProgressBar::chunk {{
                background: {c['red']};
                border-radius: 4px;
            }}
            QGroupBox {{
                border: 1px solid {c['border']};
                border-radius: 6px;
                margin-top: 10px;
                font-weight: bold;
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 4px;
            }}
        """

    def apply_theme_to_app(self, app):
        """Apply the current theme's stylesheet app-wide (QApplication)."""
        app.setStyleSheet(self.build_qss())
        # QApplication.setStyleSheet() does not reliably re-polish ALREADY
        # RENDERED QAbstractScrollArea-based widgets (QTableWidget,
        # QTreeWidget, QPlainTextEdit) or QGroupBox on every platform -
        # force an explicit unpolish+polish on every widget so the new
        # stylesheet repaints everywhere, not just on plain QWidget/QPushButton.
        try:
            for w in app.allWidgets():
                w.style().unpolish(w)
                w.style().polish(w)
                w.update()
        except Exception:
            pass
        try:
            from native_titlebar_qt import sync_titlebar_qt
            for w in app.topLevelWidgets():
                sync_titlebar_qt(w, dark=(self.current_theme == "dark"))
        except Exception:
            pass

    @staticmethod
    def get_copyright_year():
        return datetime.now().year

    @staticmethod
    def get_copyright_text():
        return f"Developed by www.3SVerse.com | Copyright (c) {datetime.now().year} | All rights reserved."


def apply_theme_to_app(app, theme_manager=None):
    """Convenience function (mirrors theme_manager.apply_theme_to_window)."""
    if theme_manager is None:
        theme_manager = ThemeManagerQt()
    theme_manager.apply_theme_to_app(app)
    return theme_manager


def get_copyright_year():
    return ThemeManagerQt.get_copyright_year()
