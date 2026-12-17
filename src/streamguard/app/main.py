"""Desktop entry point: ``python -m streamguard.app.main [image]``."""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QButtonGroup, QHBoxLayout, QLabel, QMainWindow,
                               QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from streamguard import __version__
from streamguard.app import theme
from streamguard.app.test_lab import TestLabPage
from streamguard.config import load_config
from streamguard.diagnostics import setup_logging

PROJECT_ROOT = Path(__file__).resolve().parents[3]
CONFIG_PATH = Path(os.environ.get("STREAMGUARD_CONFIG", PROJECT_ROOT / "config" / "streamguard.json"))

# Pages planned in the roadmap but not implemented: shown disabled, never as working buttons.
FUTURE_PAGES = [
    ("Dashboard", "Phase 3"),
    ("Live Protection", "Phase 3 · capture Windows"),
    ("Game Profiles", "Phase 5"),
    ("Style Engine", "Phase 5"),
    ("Performance", "Phase 2-6"),
    ("Settings", "Phase 7 · fichier config/streamguard.json en attendant"),
    ("Debug", "Phase 2 · le diagnostic du Test Lab couvre l'image"),
]


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"StreamGuard {__version__} — Test Lab")
        self.resize(1440, 900)
        self.config = load_config(CONFIG_PATH)

        root = QWidget()
        root.setObjectName("root")
        lay = QHBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        side = QWidget()
        side.setObjectName("sidebar")
        side.setFixedWidth(220)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(0, 0, 0, 12)
        sv.setSpacing(2)
        brand = QLabel("StreamGuard")
        brand.setObjectName("brand")
        sub = QLabel(f"Mode streamer universel · v{__version__}\nPrototype — phase 1")
        sub.setObjectName("brandSub")
        sv.addWidget(brand)
        sv.addWidget(sub)
        group = QButtonGroup(self)
        lab = QPushButton("Test Lab")
        lab.setObjectName("nav")
        lab.setCheckable(True)
        lab.setChecked(True)
        group.addButton(lab)
        sv.addWidget(lab)
        for name, phase in FUTURE_PAGES:
            b = QPushButton(f"{name}")
            b.setObjectName("nav")
            b.setEnabled(False)
            b.setToolTip(f"Pas encore disponible ({phase})")
            sv.addWidget(b)
        sv.addStretch(1)
        foot = QLabel("100 % local · aucune télémétrie")
        foot.setObjectName("brandSub")
        sv.addWidget(foot)
        lay.addWidget(side)

        self.pages = QStackedWidget()
        self.test_lab = TestLabPage(self._make_pipeline, self.statusBar().showMessage)
        self.pages.addWidget(self.test_lab)
        lay.addWidget(self.pages, 1)
        self.setCentralWidget(root)
        self.statusBar().showMessage("Prêt. Importez une capture pour commencer.")

    def _make_pipeline(self):
        from streamguard.pipeline.static_pipeline import StaticImagePipeline

        return StaticImagePipeline(self.config)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    os.chdir(PROJECT_ROOT)  # relative font/config paths
    setup_logging(PROJECT_ROOT / "logs")
    logging.getLogger(__name__).info("StreamGuard %s starting", __version__)
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(argv)
    app.setApplicationName("StreamGuard")
    app.setStyleSheet(theme.QSS)
    win = MainWindow()
    win.show()
    if len(argv) > 1 and Path(argv[1]).is_file():
        win.test_lab.load_path(argv[1])
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
