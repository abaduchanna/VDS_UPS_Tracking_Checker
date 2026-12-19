"""
UPS Tracking Detailed (PySide6/Qt build)
==========================================
Same tool as the Tkinter build - paste tracking numbers, checks each one
via headless Microsoft Edge and classifies a DETAILED status (Label
Created / On the Way / Out for Delivery / Delivered / Delivery Attempted /
Exception / Returned, etc.), with lookalike-tracking-number dedup and a
one-reload retry when the status can't be classified yet. Only the UI
toolkit differs; see VDS_UPS_Tracking_Detailed.py's module docstring for
the full feature description.
"""
from typing import Optional, Callable, List, Dict

import sys
import threading
import os
import time
import re
import csv
import tempfile
import subprocess
import shutil
from datetime import datetime

if not sys.version_info >= (3, 10):
    print("Python 3.10+ required.")
    sys.exit(1)

try:
    from selenium import webdriver
    from selenium.webdriver.edge.options import Options
    from selenium.webdriver.edge.service import Service
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.common.exceptions import TimeoutException
except ImportError as e:
    from PySide6.QtWidgets import QApplication, QMessageBox
    _app = QApplication.instance() or QApplication(sys.argv)
    QMessageBox.critical(None, "Missing Dependency",
        f"Required package is missing: {e}\n\nPlease run: pip install selenium")
    sys.exit(1)

from theme_manager_qt import ThemeManagerQt

MONTH_MAP = {
    "January": 1, "February": 2, "March": 3, "April": 4,
    "May": 5, "June": 6, "July": 7, "August": 8,
    "September": 9, "October": 10, "November": 11, "December": 12,
    "Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4,
    "Jun": 6, "Jul": 7, "Aug": 8,
    "Sep": 9, "Sept": 9, "Oct": 10, "Nov": 11, "Dec": 12,
}

STATUS_WORDS = (
    "Delivered", "Out for Delivery", "On the Way", "In Transit", "Arriving",
    "Label Created", "Delivery Attempted", "Exception", "Processing",
    "Returned", "Shipment Ready", "Available for Pickup",
    "The delivery date will be provided",
)

# ── Detailed status engine ───────────────────────────────────────────────────
# Priority-ordered buckets: the FIRST match wins. A "Delivered" page also
# mentions "Out for Delivery" in its activity history (so Delivered is
# checked first), and an "On the Way" page can still show "Label Created"
# in its history (so On the Way is checked before Label Created).
DETAILED_STATUS_PATTERNS = (
    ("Delivered", (
        r"\bdelivered\b", r"\bleft at\b", r"\bsigned by\b",
    )),
    ("Out for Delivery", (
        r"out for delivery",
    )),
    ("Delivery Attempted", (
        r"delivery attempt", r"we were unable to deliver", r"re-?attempt",
    )),
    ("On the Way", (
        r"\bon the way\b", r"\bin transit\b", r"\barriving\b",
        r"expected delivery", r"scheduled delivery", r"rescheduled",
    )),
    ("Shipment Ready", (
        r"available for pickup", r"shipment ready", r"ready for pickup",
    )),
    ("Label Created", (
        r"label created", r"shipping label", r"ready for ups",
        r"order processed", r"received the shipment information",
        r"received the shipping information",
        r"preparing (your |the )?shipment",
    )),
    ("Returned to Sender", (
        r"return(ed)? to sender", r"returning to sender", r"return to shipper",
    )),
    ("Exception", (
        r"\bexception\b", r"delivery (is )?delayed", r"action required",
        r"held (at|in) customs",
    )),
    ("Processing", (
        r"we'?re processing", r"\bprocessing\b",
    )),
)


# --- AUTO-TOOLTIP (hover) injection: Qt buttons get a tooltip matching their label ---
def _install_auto_tooltips_qt():
    try:
        from PySide6 import QtWidgets
    except Exception:
        return

    def _patch(cls):
        if getattr(cls, '_auto_tip_patched', False):
            return
        _orig_init = cls.__init__

        def _patched_init(self, *a, **kw):
            _orig_init(self, *a, **kw)
            try:
                t = self.text()
                if t and str(t).strip():
                    self.setToolTip(str(t).strip())
            except Exception:
                pass

        cls.__init__ = _patched_init
        _orig_set_text = cls.setText

        def _patched_set_text(self, text):
            _orig_set_text(self, text)
            try:
                if text and str(text).strip():
                    self.setToolTip(str(text).strip())
            except Exception:
                pass

        cls.setText = _patched_set_text
        cls._auto_tip_patched = True

    for _cls in (QtWidgets.QPushButton, QtWidgets.QToolButton):
        try:
            _patch(_cls)
        except Exception:
            pass


_install_auto_tooltips_qt()
# --- END AUTO-TOOLTIP injection ---

def run_cmd(args, timeout=5) -> str:
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return (result.stdout or "") + (result.stderr or "")
    except Exception:
        return ""


def extract_major(version_text: str) -> Optional[int]:
    match = re.search(r"(\d+)\.\d+\.\d+\.\d+", version_text or "")
    return int(match.group(1)) if match else None


def get_edge_major_version() -> Optional[int]:
    if sys.platform == "win32":
        edge_paths = [
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Microsoft\Edge\Application\msedge.exe"),
        ]
        for path in edge_paths:
            if os.path.exists(path):
                version_text = run_cmd([path, "--version"])
                major = extract_major(version_text)
                if major:
                    return major
        try:
            import winreg
            reg_paths = [
                r"Software\Microsoft\Edge\BLBeacon",
                r"Software\WOW6432Node\Microsoft\Edge\BLBeacon",
            ]
            for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                for reg_path in reg_paths:
                    try:
                        key = winreg.OpenKey(root, reg_path)
                        version, _ = winreg.QueryValueEx(key, "version")
                        major = extract_major(version)
                        if major:
                            return major
                    except Exception:
                        pass
        except Exception:
            pass
    return None


class UPSTrackingBot:
    """UPS tracking bot with callback support for GUI integration"""

    # Lookalike characters: letter O vs digit zero, I/l vs one, S vs five,
    # B vs eight. Two copies of the SAME number that differ only in these
    # characters (typing/OCR slips) look identical in the log panel but
    # would be tracked twice. They are deduplicated to one check.
    AMBIGUOUS_MAP = str.maketrans({"O": "0", "I": "1", "L": "1",
                                   "S": "5", "B": "8"})

    # Filled by extract_tracking_numbers: [(skipped_variant, kept_as), ...]
    last_dedup_report: List[tuple] = []

    def __init__(self, headless: bool = True, progress_callback: Optional[Callable] = None):
        self.headless = headless
        self.driver = None
        self.wait = None
        self.results: List[Dict[str, str]] = []
        self.saved_count = 0
        self.profile_dir = tempfile.mkdtemp(prefix="ups_edge_profile_")
        self.progress_callback = progress_callback
        self.is_cancelled = False

    def make_options(self):
        options = Options()
        options.add_argument("--headless=new")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--disable-gpu")
        options.add_argument("--window-size=1920,1080")
        options.add_argument(f"--user-data-dir={self.profile_dir}")
        options.add_argument("--profile-directory=Default")
        options.add_argument("--no-first-run")
        options.add_argument("--no-default-browser-check")
        options.add_argument("--disable-blink-features=AutomationControlled")
        options.add_experimental_option("excludeSwitches", ["enable-automation", "enable-logging"])
        options.add_experimental_option("useAutomationExtension", False)
        options.add_argument(
            "--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36 Edg/120.0.0.0"
        )
        return options

    def start_driver(self):
        if self.driver:
            try:
                self.driver.quit()
            except Exception:
                pass
        get_edge_major_version()
        self.log("Launching Microsoft Edge...")

        self.driver = None
        last_error = None

        try:
            self.log("Trying Selenium Manager (auto-download)...")
            self.driver = webdriver.Edge(service=Service(), options=self.make_options())
        except Exception as e1:
            last_error = e1
            self.log(f"Selenium Manager failed: {e1}")

        if self.driver is None:
            try:
                self.log("Trying webdriver-manager...")
                from webdriver_manager.microsoft import EdgeChromiumDriverManager
                svc = Service(EdgeChromiumDriverManager().install())
                self.driver = webdriver.Edge(service=svc, options=self.make_options())
            except Exception as e2:
                last_error = e2
                self.log(f"webdriver-manager failed: {e2}")

        if self.driver is None:
            raise RuntimeError(
                f"Microsoft Edge could not launch.\n"
                f"Last error: {last_error}\n\n"
                f"Fix: pip install --upgrade selenium webdriver-manager")

        self.wait = WebDriverWait(self.driver, 40)
        self.driver.set_page_load_timeout(60)
        self.log("Browser ready.\n")

    def log(self, message: str):
        if self.progress_callback:
            self.progress_callback("log", message)
        else:
            print(message)

    def update_progress(self, current: int, total: int, tracking: str, result: str):
        if self.progress_callback:
            self.progress_callback("progress", {
                "current": current, "total": total,
                "tracking": tracking, "result": result})

    @staticmethod
    def canonical_tracking(tracking_number: str) -> str:
        """Canonical form used ONLY for lookalike-duplicate detection.
        The original string is always what gets tracked."""
        return re.sub(r"[^A-Z0-9]", "", (tracking_number or "").upper()).translate(
            UPSTrackingBot.AMBIGUOUS_MAP)

    @staticmethod
    def extract_tracking_numbers(text: str) -> List[str]:
        text = text.replace(",", "\n")
        candidates = []
        for line in text.splitlines():
            for part in line.split():
                candidates.append(part.strip())
        patterns = [r"\b1Z[A-Z0-9]{16}\b", r"\b\d{9,26}\b", r"\b[A-Z]{2}\d{9}[A-Z]{2}\b"]
        tracking = []
        for cand in candidates:
            clean = re.sub(r"[^A-Za-z0-9]", "", cand).upper()
            for pattern in patterns:
                if re.fullmatch(pattern, clean, re.IGNORECASE):
                    tracking.append(clean)
                    break
        seen = set()
        unique = []
        for tn in tracking:
            if tn not in seen:
                seen.add(tn)
                unique.append(tn)

        # Lookalike-aware dedupe: one check per canonical group. The first
        # seen variant is kept; later lookalikes are reported as skipped.
        UPSTrackingBot.last_dedup_report = []
        groups: Dict[str, List[int]] = {}
        for i, tn in enumerate(unique):
            groups.setdefault(UPSTrackingBot.canonical_tracking(tn), []).append(i)
        if len(groups) == len(unique):
            return unique
        final: List[str] = []
        for idxs in groups.values():
            final.append(unique[idxs[0]])
            for i in idxs[1:]:
                UPSTrackingBot.last_dedup_report.append((unique[i], unique[idxs[0]]))
        return final

    def _wait_ups_window(self, seconds: float) -> str:
        """Poll the live page for up to `seconds`; return the last body text.
        Wakes the moment get_current_status() can classify the page."""
        deadline = time.time() + seconds
        last_text = ""
        while time.time() < deadline:
            if self.is_cancelled:
                return ""
            try:
                body_text = self.driver.find_element(By.TAG_NAME, "body").text
                last_text = body_text
                if body_text and self.get_current_status(body_text):
                    return body_text
            except Exception:
                pass
            time.sleep(1)
        return last_text

    def wait_for_ups_result(self, tracking_number: str) -> str:
        """Wait until the page shows a RECOGNIZABLE status.
        25s initial window, then ONE reload + 15s more before giving up
        (never guesses - caller records 'Status unclear - retry')."""
        self.wait.until(EC.presence_of_element_located((By.TAG_NAME, "body")))
        text = self._wait_ups_window(25)
        if self.is_cancelled or (text and self.get_current_status(text)):
            return text
        try:
            self.log("Status unclear — reloading the page once...")
            self.driver.refresh()
        except Exception:
            pass
        return self._wait_ups_window(15)

    @staticmethod
    def match_status(text: str) -> Optional[str]:
        """Map UPS page text to a detailed status bucket (priority-ordered,
        see DETAILED_STATUS_PATTERNS)."""
        t = re.sub(r"\s+", " ", (text or "")).lower()
        if not t:
            return None
        for name, patterns in DETAILED_STATUS_PATTERNS:
            for pattern in patterns:
                if re.search(pattern, t, re.IGNORECASE):
                    return name
        return None

    def get_current_status(self, body_text: str) -> Optional[str]:
        """Current detailed status: the status heading element is
        authoritative; fall back to a top-down body text scan."""
        try:
            elem = self.driver.find_element(By.ID, "stApp_nameKey")
            heading = re.sub(r"\s+", " ", elem.text).strip()
            if heading:
                m = self.match_status(heading)
                if m:
                    return m
        except Exception:
            pass
        for line in (body_text or "").splitlines():
            line = line.strip()
            if not line:
                continue
            m = self.match_status(line)
            if m:
                return m
        return self.match_status(body_text)

    @staticmethod
    def _today() -> str:
        now = datetime.now()
        return f"{now.month}/{now.day}/{now.year}"

    def get_delivery_date(self, verbose: bool = True) -> Optional[str]:
        try:
            elem = self.wait.until(EC.presence_of_element_located((By.ID, "st_App_PkgStsMonthNum")))
            text = re.sub(r"\s+", " ", elem.text).strip()
            match = re.search(
                r"(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),?\s+([A-Za-z]+)\s+(\d{1,2})",
                text, re.IGNORECASE)
            if match:
                month_num = MONTH_MAP.get(match.group(2).replace(".", ""))
                if month_num:
                    return f"{month_num}/{int(match.group(3))}/{datetime.now().year}"
            match = re.search(r"\b([A-Za-z]+)\s+(\d{1,2})\b", text, re.IGNORECASE)
            if match:
                month_num = MONTH_MAP.get(match.group(1).replace(".", ""))
                if month_num:
                    return f"{month_num}/{int(match.group(2))}/{datetime.now().year}"
            if verbose:
                self.log(f"Date selector found but could not parse: {text}")
            return None
        except Exception as e:
            if verbose:
                self.log(f"Date extraction error: {e}")
            return None

    def get_status_date(self, status: str, body_text: str) -> str:
        """Best-known date for this status: delivered/scheduled date from
        the page element, else parsed from the body, else the check date."""
        date_str = self.get_delivery_date(verbose=False)
        if date_str:
            return date_str
        if status == "Delivered":
            m = re.search(r"delivered[^A-Za-z0-9]{0,20}([A-Za-z]{3,9})\.?\s+(\d{1,2})",
                          body_text or "", re.IGNORECASE)
            if m:
                month = MONTH_MAP.get(m.group(1).capitalize())
                if month:
                    return f"{month}/{int(m.group(2))}/{datetime.now().year}"
        return self._today()

    def check_tracking(self, tracking_number: str) -> Dict[str, str]:
        try:
            url = (f"https://www.ups.com/track?track=yes&trackNums={tracking_number}"
                   "&loc=en_US&requester=ST/trackdetails")
            self.driver.get(url)
            body_text = self.wait_for_ups_result(tracking_number)
            if self.is_cancelled:
                return {"Tracking": tracking_number, "Date": "", "Status": "Cancelled"}
            # Exact status from the page only - no guessing. No status ->
            # mark it for a retry instead.
            status = self.get_current_status(body_text or "")
            if not status:
                return {"Tracking": tracking_number, "Date": self._today(),
                        "Status": "Status unclear — retry"}
            date_str = self.get_status_date(status, body_text)
            return {"Tracking": tracking_number, "Date": date_str, "Status": status}
        except TimeoutException:
            self.log(f"Timeout checking {tracking_number}")
            return {"Tracking": tracking_number, "Date": self._today(),
                    "Status": "Status unclear — retry"}
        except Exception as e:
            self.log(f"ERROR checking {tracking_number}: {e}")
            return {"Tracking": tracking_number, "Date": "", "Status": f"ERROR: {e}"}

    def save_results(self, output_file: str, force: bool = False):
        SAVE_EVERY = 10
        total_results = len(self.results)
        if not force and total_results - self.saved_count < SAVE_EVERY:
            return
        if total_results <= self.saved_count:
            return
        new_rows = self.results[self.saved_count:total_results]
        with open(output_file, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            for row in new_rows:
                writer.writerow([row.get("Date", ""), row.get("Status", ""),
                                 row.get("Tracking", "")])
        self.saved_count = total_results
        self.log(f"Saved {len(new_rows)} results. Total saved: {self.saved_count}")

    def process_all(self, tracking_numbers: List[str], output_file: str):
        total = len(tracking_numbers)
        self.log(f"Total unique tracking numbers: {total}")
        for skipped, kept in list(getattr(UPSTrackingBot, "last_dedup_report", []) or []):
            self.log(f"Near-duplicate skipped: {skipped} (looks the same as {kept})")
        if not tracking_numbers:
            self.log("No valid tracking numbers found.")
            return
        with open(output_file, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(["Date", "Status", "Tracking"])
        self.log(f"Output file: {output_file}")
        self.log("\nChecking one by one. Saving after every 10 results.\n")
        for i, tn in enumerate(tracking_numbers, 1):
            if self.is_cancelled:
                self.log("\nOperation cancelled by user.")
                break
            self.log(f"[{i}/{total}] {tn}...")
            row = self.check_tracking(tn)
            self.results.append(row)
            self.update_progress(i, total, tn, row.get("Status", ""))
            self.save_results(output_file, force=False)
            if i < total and not self.is_cancelled:
                time.sleep(2)
        self.save_results(output_file, force=True)
        counts: Dict[str, int] = {}
        for r in self.results:
            s = (r.get("Status") or "Unknown").split(":")[0].strip()
            counts[s] = counts.get(s, 0) + 1
        delivered_count = counts.get("Delivered", 0)
        summary = ", ".join(f"{v} {k}" for k, v in
                            sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))
        self.log(f"\nFinal CSV saved to: {output_file}")
        self.log(f"Summary: {summary} ({delivered_count} out of "
                 f"{len(self.results)} delivered).")
        return delivered_count, len(self.results)

    def cancel(self):
        self.is_cancelled = True

    def close(self):
        if self.driver:
            try:
                self.driver.quit()
            except Exception:
                pass
            self.driver = None
        try:
            shutil.rmtree(self.profile_dir, ignore_errors=True)
        except Exception:
            pass


# ==========================================================
# QT UI LAYER
# ==========================================================
from PySide6.QtCore import Qt, QObject, Signal, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QPushButton, QPlainTextEdit, QProgressBar, QMessageBox
)

from header_manager_qt import FixedHeaderManagerQt

EMBEDDED_ICON_B64 = (
    open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "embedded_icon_b64.txt"), "r").read().strip()
    if not getattr(sys, "frozen", False)
    else open(os.path.join(getattr(sys, "_MEIPASS", "."), "assets", "embedded_icon_b64.txt"), "r").read().strip()
)
ICON_ICO_NAME = "VDS_UPS_Tracking_Detailed.ico"  # this app's own icon
LOGO_PNG_NAME = "VDS_Logo.png"
APP_TITLE = "VDS Desk Solutions - UPS Tracking Detailed"

LOG_COLORS = {
    "success": "#68D391",
    "error": "#FC8181",
    "info": "#90CDF4",
    "warning": "#F6E05E",
    "": "#C9D1DC",
}

# Same log levels, darker shades - readable on the light theme's white log.
LOG_COLORS_LIGHT = {
    "info": "#2B6CB0",
    "success": "#2F855A",
    "error": "#C53030",
    "warning": "#B7791F",
    "": "#1E252C",
}


def _extract_embedded_icon(b64, filename):
    try:
        if not b64:
            return None
        import base64 as _b64
        target = os.path.join(tempfile.gettempdir(), filename)
        with open(target, "wb") as fh:
            fh.write(_b64.b64decode(b64))
        return target if os.path.isfile(target) else None
    except Exception:
        return None


def _set_window_icon_qt(window):
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        ico_path = os.path.join(meipass, ICON_ICO_NAME)
        if os.path.exists(ico_path):
            window.setWindowIcon(QIcon(ico_path))
            return
    base_dir = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) \
        else os.path.dirname(os.path.abspath(__file__))
    ico_path = os.path.join(base_dir, ICON_ICO_NAME)
    if os.path.exists(ico_path):
        window.setWindowIcon(QIcon(ico_path))
        return
    try:
        ico_path = _extract_embedded_icon(EMBEDDED_ICON_B64, "vds_app_icon.ico")
        if ico_path:
            window.setWindowIcon(QIcon(ico_path))
    except Exception:
        pass


class UIBridge(QObject):
    log = Signal(str, str)
    progress = Signal(int, int, str, str)
    completed = Signal()
    error = Signal(str)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        _set_window_icon_qt(self)
        self.active_bot = None
        self.worker_thread = None
        self.is_processing = False
        self.output_file = None

        self.theme_manager = ThemeManagerQt(default="dark", app_name="VDS-UPS-Tracking-Detailed")

        central = QWidget()
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.header_mgr = FixedHeaderManagerQt(outer, title="UPS Tracking Detailed")
        logo_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), LOGO_PNG_NAME)
        if os.path.exists(logo_path):
            self.header_mgr.set_logo(logo_path=logo_path, text="VDS")
        self.header_mgr.add_theme_toggle(self.theme_manager, callback=self._apply_theme)

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(24, 18, 24, 18)
        outer.addWidget(body, 1)

        panels = QGridLayout()
        panels.setColumnStretch(0, 4)
        panels.setColumnStretch(1, 6)
        body_layout.addLayout(panels, 1)

        left = QVBoxLayout()
        left.addWidget(self._label("Tracking Numbers", bold=True))
        self.input_text = QPlainTextEdit()
        self.input_text.setPlaceholderText("One UPS tracking number per line (1Z...)")
        self.input_text.setStyleSheet("font-family: Consolas;")
        left.addWidget(self.input_text, 1)
        btn_row = QHBoxLayout()
        self.paste_btn = QPushButton("Paste from Clipboard")
        self.paste_btn.clicked.connect(self.paste_from_clipboard)
        btn_row.addWidget(self.paste_btn)
        self.clear_btn = QPushButton("Clear")
        self.clear_btn.clicked.connect(self.clear_input)
        btn_row.addWidget(self.clear_btn)
        btn_row.addStretch(1)
        left.addLayout(btn_row)
        left_widget = QWidget()
        left_widget.setLayout(left)
        panels.addWidget(left_widget, 0, 0)

        right = QVBoxLayout()
        right.addWidget(self._label("Progress & Results", bold=True))
        self.output_log = QPlainTextEdit()
        self.output_log.setPlaceholderText("Paste tracking numbers on the left, then press Start Tracking. Results show here.")
        self.output_log.setReadOnly(True)
        self.output_log.setStyleSheet("font-family: Consolas;")  # theme colors set in _apply_theme()
        right.addWidget(self.output_log, 1)
        right_widget = QWidget()
        right_widget.setLayout(right)
        panels.addWidget(right_widget, 0, 1)

        self.progress_bar = QProgressBar()
        body_layout.addWidget(self.progress_bar)

        act = QHBoxLayout()
        self.start_btn = QPushButton("Start Tracking")
        self.start_btn.setObjectName("primary")
        self.start_btn.clicked.connect(self.start_tracking)
        act.addWidget(self.start_btn)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self.cancel_tracking)
        self.cancel_btn.setEnabled(False)
        act.addWidget(self.cancel_btn)
        self.open_csv_btn = QPushButton("Open CSV Folder")
        self.open_csv_btn.clicked.connect(self.open_csv_folder)
        self.open_csv_btn.setEnabled(False)
        act.addWidget(self.open_csv_btn)
        self.progress_label = QLabel("Ready")
        act.addWidget(self.progress_label)
        act.addStretch(1)
        self.status_label = QLabel("")
        act.addWidget(self.status_label)
        body_layout.addLayout(act)

        self.header_mgr.add_copyright(self.theme_manager, outer)

        self._bridge = UIBridge()
        self._bridge.log.connect(self.log_message)
        self._bridge.progress.connect(self._on_progress)
        self._bridge.completed.connect(self.on_tracking_completed)
        self._bridge.error.connect(self.on_tracking_error)

        self._apply_theme()
        self.resize(1400, 900)
        QTimer.singleShot(0, self.showMaximized)

    @staticmethod
    def _label(text, bold=False):
        lbl = QLabel(text)
        if bold:
            lbl.setStyleSheet("font-weight: bold;")
        return lbl

    def _apply_theme(self):
        self.theme_manager.apply_theme_to_app(QApplication.instance())
        self.header_mgr.update_for_theme()
        # Log console follows the theme, like the Tk build (its theme walk
        # recolors Text widgets); a fixed dark box ignored light mode.
        colors = self.theme_manager.get_colors()
        for _name in ("output_log",):
            _log_widget = getattr(self, _name, None)
            if _log_widget is not None:
                _log_widget.setStyleSheet(
                    f"background: {colors['log_bg']}; color: {colors['log_fg']}; "
                    "font-family: Consolas;")

    def log_message(self, message: str, level: str = "info"):
        palette = (LOG_COLORS_LIGHT if getattr(self.theme_manager, "current_theme", "dark") == "light"
                   else LOG_COLORS)
        color = palette.get(level, palette["info"])
        ts = datetime.now().strftime("%H:%M:%S")
        self.output_log.appendHtml(f'<span style="color:{color}">[{ts}] {message}</span>')

    def _on_progress(self, current, total, tracking, result):
        if total > 0:
            self.progress_bar.setMaximum(total)
            self.progress_bar.setValue(current)
            self.progress_label.setText(f"{current}/{total} - {tracking}")
        else:
            self.progress_label.setText(f"{tracking} - {result}")
        self.status_label.setText(f"Checking: {tracking}")
        if "Delivered" in result:
            self.log_message(f"  {tracking}: {result}", "success")
        elif "ERROR" in result or "Exception" in result:
            self.log_message(f"  {tracking}: {result}", "error")
        elif "Not Found" in result or "unclear" in result:
            self.log_message(f"  {tracking}: {result}", "warning")
        else:
            self.log_message(f"  {tracking}: {result}", "info")

    def queue_callback(self, callback_type: str, data):
        if callback_type == "log":
            self._bridge.log.emit(data, "info")
        elif callback_type == "progress":
            self._bridge.progress.emit(data.get("current", 0), data.get("total", 0),
                                        data.get("tracking", ""), data.get("result", ""))

    def paste_from_clipboard(self):
        try:
            text = QApplication.clipboard().text()
            self.input_text.insertPlainText(text)
            self.log_message("Text pasted from clipboard", "info")
        except Exception as e:
            self.log_message(f"Failed to paste: {e}", "error")

    def clear_input(self):
        self.input_text.setPlainText("")
        self.log_message("Input cleared", "info")

    def start_tracking(self):
        try:
            if self.is_processing:
                QMessageBox.warning(self, "Processing", "Already processing!")
                return
            input_content = self.input_text.toPlainText().strip()
            if not input_content:
                QMessageBox.warning(self, "No Input", "Please paste tracking numbers first!")
                return
            tracking_numbers = UPSTrackingBot.extract_tracking_numbers(input_content)
            if not tracking_numbers:
                QMessageBox.warning(self, "No Valid Numbers", "No valid UPS tracking numbers found!")
                return
            self.output_log.setPlainText("")
            self.progress_bar.setValue(0)
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            self.output_file = os.path.join(os.path.expanduser("~/Downloads"),
                                             f"ups_tracking_detailed_results_{timestamp}.csv")
            self.is_processing = True
            self.start_btn.setEnabled(False)
            self.cancel_btn.setEnabled(True)
            self.paste_btn.setEnabled(False)
            self.clear_btn.setEnabled(False)
            self.open_csv_btn.setEnabled(False)
            self.log_message(f"Starting tracking for {len(tracking_numbers)} packages...", "info")
            self.log_message(f"Results: {self.output_file}", "info")
            self.status_label.setText(f"Processing {len(tracking_numbers)} numbers...")
            self.worker_thread = threading.Thread(target=self.run_tracking_worker,
                                                   args=(tracking_numbers,), daemon=True)
            self.worker_thread.start()
        except Exception as e:
            import traceback as _tb
            tb = _tb.format_exc()
            self.log_message(f"ERROR in start_tracking:\n{tb}", "error")
            QMessageBox.critical(self, "Error", f"An error occurred:\n\n{e}\n\n{tb}")

    def run_tracking_worker(self, tracking_numbers: List[str]):
        import traceback as _tb

        def _log(msg):
            print(f"[WORKER] {msg}", file=sys.stderr, flush=True)
            self._bridge.log.emit(msg, "info")

        bot = None
        try:
            _log("Creating UPSTrackingBot...")
            bot = UPSTrackingBot(headless=False, progress_callback=self.queue_callback)
            self.active_bot = bot

            _log("Launching Microsoft Edge (headless)...")
            bot.start_driver()
            _log("Browser ready. Starting tracking...")

            bot.process_all(tracking_numbers, self.output_file)
            _log("All tracking numbers processed.")
            self._bridge.completed.emit()
        except Exception as e:
            tb = _tb.format_exc()
            _log(f"ERROR: {e}")
            print(tb, file=sys.stderr, flush=True)
            self._bridge.error.emit(f"ERROR: {e}\n{tb}")
        finally:
            if bot:
                try:
                    bot.close()
                    _log("Browser closed.")
                except Exception as ce:
                    _log(f"Cleanup error: {ce}")
                    print(f"Cleanup error: {ce}", file=sys.stderr, flush=True)

    def cancel_tracking(self):
        if self.is_processing:
            self.log_message("Cancelling... Please wait", "warning")
            self.status_label.setText("Cancelling...")
            self.cancel_btn.setEnabled(False)
            if self.active_bot:
                self.active_bot.cancel()

    def on_tracking_completed(self):
        self.is_processing = False
        self.active_bot = None
        self.start_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.paste_btn.setEnabled(True)
        self.clear_btn.setEnabled(True)
        if self.output_file and os.path.exists(self.output_file):
            self.open_csv_btn.setEnabled(True)
        self.status_label.setText("Tracking completed")
        self.progress_label.setText("Complete!")
        self.log_message(f"Tracking complete! Results: {self.output_file}", "success")

    def on_tracking_error(self, error_msg: str):
        self.is_processing = False
        self.active_bot = None
        self.start_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.paste_btn.setEnabled(True)
        self.clear_btn.setEnabled(True)
        self.status_label.setText("Error occurred")
        self.log_message(error_msg, "error")
        if "\n" not in error_msg:
            QMessageBox.critical(self, "Tracking Error", f"An error occurred:\n\n{error_msg}")

    def open_csv_folder(self):
        if self.output_file and os.path.exists(self.output_file):
            folder = os.path.dirname(self.output_file)
            if sys.platform == "win32":
                os.startfile(folder)
            elif sys.platform == "darwin":
                subprocess.run(["open", folder])
            else:
                subprocess.run(["xdg-open", folder])
        else:
            QMessageBox.warning(self, "No File", "No results file found yet!")

    def closeEvent(self, event):
        if self.is_processing:
            self.log_message("Closing while tracking is in progress...", "warning")
        event.accept()


# ==========================================================
# ENTRY POINT
# ==========================================================
def _enable_dpi_awareness() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("VDSDesk.UPSTrackingDetailed")
        except Exception:
            pass
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def _close_pyi_splash():
    try:
        import pyi_splash  # type: ignore
        pyi_splash.close()
    except Exception:
        pass


def main():
    _enable_dpi_awareness()
    app = QApplication(sys.argv)
    from boot_splash_qt import show_boot_splash
    _boot = show_boot_splash("#2C5FE3")
    _boot.set_progress(15, "Loading modules...")
    _boot.set_progress(40, "Loading interface...")
    win = MainWindow()
    _boot.set_progress(88, "Preparing window...")
    win.show()
    _boot.finish(win)
    _close_pyi_splash()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
