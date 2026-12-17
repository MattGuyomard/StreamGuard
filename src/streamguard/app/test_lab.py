"""Test Lab page: import an image, pick sensitive texts, protect, compare, export."""

from __future__ import annotations

import html
import time
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                               QSplitter, QStackedWidget, QTextBrowser, QVBoxLayout, QWidget)

from streamguard.anonymize.aliases import ReplacementMode
from streamguard.app import theme
from streamguard.app.canvas import ImageView, RegionCanvas, WipeCompare
from streamguard.app.qt_utils import Task, bgr_to_pixmap
from streamguard.classification.rules import Category, RuleBasedClassifier
from streamguard.core.errors import ImageLoadError, OcrUnavailableError
from streamguard.core.types import TextRegion
from streamguard.io.images import SUPPORTED_EXTENSIONS, load_image, save_image
from streamguard.pipeline.static_pipeline import (AnalysisResult, ProtectionResult, RegionRequest,
                                                  StaticImagePipeline)
from streamguard.privacy.failsafe import OutputState, RegionStatus

MODE_LABELS = [
    (ReplacementMode.NUMBERED, "Joueur 01, Joueur 02…"),
    (ReplacementMode.PLACEHOLDER, "<Joueur>"),
    (ReplacementMode.ANONYMOUS, "Anonyme"),
    (ReplacementMode.GENERATED, "Alias généré localement"),
    (ReplacementMode.CUSTOM, "Texte personnalisé"),
    (ReplacementMode.MASK, "Masquage opaque"),
]

CATEGORY_LABELS = {
    Category.PLAYER_NAME: "pseudo ?",
    Category.COORDINATES: "coordonnées ?",
    Category.SERVER_INFO: "serveur ?",
    Category.SESSION_CODE: "code ?",
    Category.MESSAGE: "message",
    Category.NON_SENSITIVE: "",
    Category.UNKNOWN: "",
}

STATUS_LABELS = {
    RegionStatus.REPLACED: "remplacé",
    RegionStatus.MASKED: "masqué",
    RegionStatus.OPAQUE_FALLBACK: "secours opaque",
    RegionStatus.FAILED: "échec",
}


def _panel() -> QFrame:
    f = QFrame()
    f.setObjectName("panel")
    return f


def _swatch(rgb) -> str:
    if rgb is None:
        return "—"
    r, g, b = rgb
    return (f'<span style="background-color: rgb({r},{g},{b}); color: rgb({r},{g},{b});">██</span>'
            f' <span style="color:{theme.MUTED}">#{r:02X}{g:02X}{b:02X}</span>')


class TestLabPage(QWidget):
    def __init__(self, pipeline_factory, status_cb):
        super().__init__()
        self._factory = pipeline_factory
        self._pipeline: StaticImagePipeline | None = None
        self._status = status_cb
        self._pool = QThreadPool.globalInstance()
        self._image: np.ndarray | None = None
        self._image_name = ""
        self._analysis: AnalysisResult | None = None
        self._result: ProtectionResult | None = None
        self._regions: dict[str, TextRegion] = {}
        self._selected: list[str] = []
        self._busy = False
        self._build()
        self._refresh_actions()

    # ------------------------------------------------------------------ layout
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 16)
        root.setSpacing(14)

        head = QHBoxLayout()
        title_box = QVBoxLayout()
        t = QLabel("Test Lab")
        t.setObjectName("pageTitle")
        sub = QLabel("Image statique · OCR local · aucun envoi réseau. L'original reste dans cette fenêtre.")
        sub.setObjectName("muted")
        title_box.addWidget(t)
        title_box.addWidget(sub)
        head.addLayout(title_box)
        head.addStretch(1)
        self.chip = QLabel("Aucune image")
        self.chip.setObjectName("chip")
        self.chip.setStyleSheet(theme.CHIP_STYLES["idle"])
        head.addWidget(self.chip, 0, Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(head)

        bar = QHBoxLayout()
        self.btn_open = QPushButton("Importer une image…")
        self.btn_open.clicked.connect(self.open_image)
        self.btn_analyze = QPushButton("Détecter les textes")
        self.btn_analyze.clicked.connect(self.analyze)
        self.btn_manual = QPushButton("Tracer une zone")
        self.btn_manual.setCheckable(True)
        self.btn_manual.setToolTip("Glisser sur l'image pour ajouter une zone que l'OCR n'a pas trouvée")
        self.btn_manual.toggled.connect(self._toggle_manual)
        self.btn_protect = QPushButton("Protéger la sélection")
        self.btn_protect.setObjectName("primary")
        self.btn_protect.clicked.connect(self.protect)
        self.btn_export = QPushButton("Exporter l'image protégée…")
        self.btn_export.clicked.connect(self.export)
        for b in (self.btn_open, self.btn_analyze, self.btn_manual):
            bar.addWidget(b)
        bar.addStretch(1)
        bar.addWidget(self.btn_protect)
        bar.addWidget(self.btn_export)
        root.addLayout(bar)

        split = QSplitter(Qt.Orientation.Horizontal)
        # Left: view switcher + views
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        seg = QHBoxLayout()
        seg.setSpacing(0)
        self.view_group = QButtonGroup(self)
        self.views = QStackedWidget()
        self.canvas = RegionCanvas()
        self.canvas.regionToggled.connect(self._on_canvas_toggle)
        self.canvas.manualRegionDrawn.connect(self._on_manual_region)
        self.result_view = ImageView()
        self.compare = WipeCompare()
        for i, (label, w) in enumerate((("Original privé + détections", self.canvas),
                                        ("Résultat protégé", self.result_view),
                                        ("Avant / après", self.compare))):
            b = QPushButton(label)
            b.setObjectName("segment")
            b.setCheckable(True)
            self.view_group.addButton(b, i)
            seg.addWidget(b)
            self.views.addWidget(w)
        self.view_group.button(0).setChecked(True)
        self.view_group.idClicked.connect(self.views.setCurrentIndex)
        seg.addStretch(1)
        hint = QLabel("Ctrl + molette : zoom")
        hint.setObjectName("hint")
        seg.addWidget(hint)
        lv.addLayout(seg)
        lv.addWidget(self.views, 1)
        split.addWidget(left)

        # Right: selection + style + diagnostics
        right = _panel()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(14, 12, 14, 12)
        s1 = QLabel("Textes détectés")
        s1.setObjectName("sectionTitle")
        rv.addWidget(s1)
        note = QLabel("Cochez les textes à protéger. Les suggestions (pointillés ambre) viennent de règles "
                      "simples et peuvent se tromper.")
        note.setObjectName("hint")
        note.setWordWrap(True)
        rv.addWidget(note)
        self.known = QLineEdit()
        self.known.setPlaceholderText("Pseudos connus, séparés par des virgules (gardés en mémoire)")
        self.known.editingFinished.connect(self._reclassify)
        rv.addWidget(self.known)
        self.list = QListWidget()
        self.list.itemChanged.connect(self._on_item_changed)
        rv.addWidget(self.list, 3)
        row = QHBoxLayout()
        self.btn_suggest = QPushButton("Cocher les suggestions")
        self.btn_suggest.clicked.connect(self._select_suggestions)
        self.btn_clear = QPushButton("Tout décocher")
        self.btn_clear.clicked.connect(self._clear_selection)
        row.addWidget(self.btn_suggest)
        row.addWidget(self.btn_clear)
        rv.addLayout(row)

        s2 = QLabel("Remplacement")
        s2.setObjectName("sectionTitle")
        rv.addWidget(s2)
        self.mode = QComboBox()
        for m, label in MODE_LABELS:
            self.mode.addItem(label, m)
        self.mode.currentIndexChanged.connect(self._mode_changed)
        rv.addWidget(self.mode)
        self.custom = QLineEdit()
        self.custom.setPlaceholderText("Texte de remplacement")
        self.custom.setVisible(False)
        rv.addWidget(self.custom)

        s3 = QLabel("Diagnostic")
        s3.setObjectName("sectionTitle")
        rv.addWidget(s3)
        self.diag = QTextBrowser()
        self.diag.setOpenLinks(False)
        rv.addWidget(self.diag, 4)
        split.addWidget(right)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 1)
        split.setSizes([900, 380])
        root.addWidget(split, 1)
        self._render_diag()

    # ------------------------------------------------------------------ state helpers
    def _pipeline_or_create(self) -> StaticImagePipeline:
        if self._pipeline is None:
            self._pipeline = self._factory()
        return self._pipeline

    def _set_chip(self, text: str, kind: str) -> None:
        self.chip.setText(text)
        self.chip.setStyleSheet(theme.CHIP_STYLES[kind])
        self.chip.setMinimumWidth(self.chip.sizeHint().width())
        self.chip.updateGeometry()

    def _refresh_actions(self) -> None:
        has_img = self._image is not None
        self.btn_open.setEnabled(not self._busy)
        self.btn_analyze.setEnabled(has_img and not self._busy)
        self.btn_manual.setEnabled(has_img and not self._busy)
        self.btn_protect.setEnabled(has_img and not self._busy and bool(self._selected))
        self.btn_export.setEnabled(self._result is not None and not self._busy)
        self.btn_suggest.setEnabled(bool(self._regions) and not self._busy)
        self.btn_clear.setEnabled(bool(self._selected) and not self._busy)

    def _set_busy(self, busy: bool, text: str = "") -> None:
        self._busy = busy
        if busy:
            self._set_chip(text, "busy")
            self.setCursor(Qt.CursorShape.BusyCursor)
        else:
            self.unsetCursor()
        self._refresh_actions()

    def _mode_changed(self) -> None:
        self.custom.setVisible(self._mode() is ReplacementMode.CUSTOM)

    def _mode(self) -> ReplacementMode:
        # Qt hands str-based enums back as plain strings: convert explicitly.
        return ReplacementMode(self.mode.currentData())

    def _toggle_manual(self, on: bool) -> None:
        self.canvas.manual_mode = on
        self.canvas.setCursor(Qt.CursorShape.CrossCursor if on else Qt.CursorShape.ArrowCursor)
        if on:
            self.view_group.button(0).click()

    # ------------------------------------------------------------------ actions
    def open_image(self) -> None:
        exts = " ".join(f"*{e}" for e in SUPPORTED_EXTENSIONS)
        path, _ = QFileDialog.getOpenFileName(self, "Importer une capture", "", f"Images ({exts})")
        if path:
            self.load_path(path)

    def load_path(self, path: str) -> None:
        try:
            img = load_image(path)
        except ImageLoadError as exc:
            QMessageBox.warning(self, "Import impossible", str(exc))
            return
        self._image = img
        self._image_name = Path(path).stem
        self._analysis = None
        self._result = None
        self._regions.clear()
        self._selected.clear()
        self.list.clear()
        pm = bgr_to_pixmap(img)
        self.canvas.set_image(pm)
        self.result_view.set_image(None)
        self.compare.set_images(None, None)
        self.view_group.button(0).click()
        h, w = img.shape[:2]
        self._set_chip(f"{w}×{h} · non analysée", "idle")
        self._status(f"Image chargée ({w}×{h}).")
        self._render_diag()
        self._refresh_actions()
        self.analyze()

    def analyze(self) -> None:
        if self._image is None or self._busy:
            return
        self._set_busy(True, "Détection OCR…")
        self._status("Chargement du modèle OCR local et détection…")
        task = Task(lambda img: self._pipeline_or_create().analyze(img), self._image)
        task.signals.finished.connect(self._on_analyzed)
        task.signals.failed.connect(self._on_analyze_failed)
        self._pool.start(task)

    def _on_analyzed(self, analysis: AnalysisResult) -> None:
        self._set_busy(False)
        self._analysis = analysis
        manual = {k: v for k, v in self._regions.items() if v.text is None}
        self._regions = {r.id: r for r in analysis.ocr.words}
        self._regions.update(manual)
        self._selected = [s for s in self._selected if s in manual]
        self._populate()
        n = len(analysis.ocr.words)
        self._set_chip(f"{n} texte(s) détecté(s)", "idle" if n else "warning")
        self._status(f"OCR : {n} mot(s), {analysis.timings_ms['ocr']:.0f} ms.")
        self._render_diag()

    def _on_analyze_failed(self, cls: str, msg: str) -> None:
        self._set_busy(False)
        self._set_chip("OCR indisponible", "blocked")
        self._status("OCR indisponible : vous pouvez tracer des zones manuellement.")
        QMessageBox.warning(self, "OCR indisponible",
                            f"Le moteur OCR local n'a pas pu s'exécuter ({cls}).\n\n"
                            "Vous pouvez quand même tracer des zones à protéger avec « Tracer une zone ».")

    def _on_manual_region(self, rect) -> None:
        r = TextRegion.manual(rect)
        self._regions[r.id] = r
        self._selected.append(r.id)
        self._populate()
        self.btn_manual.setChecked(False)

    def _suggestions(self) -> set[str]:
        if self._analysis is None:
            return set()
        return {rid for rid, c in self._analysis.classifications.items()
                if c.category not in (Category.NON_SENSITIVE, Category.UNKNOWN, Category.MESSAGE)
                and rid in self._regions}

    def _reclassify(self) -> None:
        if self._analysis is None:
            return
        names = [n.strip() for n in self.known.text().split(",") if n.strip()]
        clf = RuleBasedClassifier(names)
        self._analysis.classifications = {r.id: clf.classify(r) for r in self._analysis.ocr.words}
        self._populate()

    def _populate(self) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        sugg = self._suggestions()
        cls = self._analysis.classifications if self._analysis else {}
        for rid, r in self._regions.items():
            label = r.text if r.text is not None else "Zone manuelle"
            c = cls.get(rid)
            tag = CATEGORY_LABELS.get(c.category, "") if c else ""
            extra = f"   ·  {tag}" if tag else ""
            conf = f"   {r.confidence:.0%}" if r.text is not None else ""
            it = QListWidgetItem(f"{label}{extra}{conf}")
            it.setData(Qt.ItemDataRole.UserRole, rid)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if rid in self._selected else Qt.CheckState.Unchecked)
            if c and c.reasons:
                it.setToolTip(f"{c.category.value} · score {c.score:.2f} · {c.reasons[0]}")
            self.list.addItem(it)
        self.list.blockSignals(False)
        self.canvas.set_regions(list(self._regions.values()), sugg)
        for rid in self._selected:
            self.canvas.set_selected(rid, True)
        self._refresh_actions()

    def _set_selection(self, rid: str, on: bool) -> None:
        if on and rid not in self._selected:
            self._selected.append(rid)
        elif not on and rid in self._selected:
            self._selected.remove(rid)
        self._refresh_actions()

    def _on_item_changed(self, item: QListWidgetItem) -> None:
        rid = item.data(Qt.ItemDataRole.UserRole)
        on = item.checkState() == Qt.CheckState.Checked
        self._set_selection(rid, on)
        self.canvas.set_selected(rid, on)

    def _on_canvas_toggle(self, rid: str, on: bool) -> None:
        self._set_selection(rid, on)
        self.list.blockSignals(True)
        for i in range(self.list.count()):
            it = self.list.item(i)
            if it.data(Qt.ItemDataRole.UserRole) == rid:
                it.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self.list.blockSignals(False)

    def _select_suggestions(self) -> None:
        for rid in self._suggestions():
            if rid not in self._selected:
                self._selected.append(rid)
        self._populate()

    def _clear_selection(self) -> None:
        self._selected.clear()
        self._populate()

    def protect(self) -> None:
        if self._image is None or not self._selected or self._busy:
            return
        mode = self._mode()
        custom = self.custom.text().strip() or None
        if mode is ReplacementMode.CUSTOM and not custom:
            QMessageBox.information(self, "Texte manquant", "Saisissez le texte de remplacement.")
            return
        reqs = [RegionRequest(self._regions[rid], mode, custom) for rid in self._selected if rid in self._regions]
        known = list(self._analysis.ocr.words) if self._analysis else []
        self._set_busy(True, "Protection…")
        self._t_protect = time.perf_counter()
        task = Task(lambda img, rq, kn: self._pipeline_or_create().protect(img, rq, kn), self._image, reqs, known)
        task.signals.finished.connect(self._on_protected)
        task.signals.failed.connect(self._on_protect_failed)
        self._pool.start(task)

    def _on_protect_failed(self, cls: str, msg: str) -> None:
        # protect() blocks internally; reaching this means the worker itself failed.
        self._set_busy(False)
        self._result = None
        self.result_view.set_image(None)
        self.compare.set_images(None, None)
        self._set_chip("Échec · aucune sortie", "blocked")
        self._status(f"Protection impossible ({cls}). Aucune image protégée n'est disponible.")

    def _on_protected(self, result: ProtectionResult) -> None:
        wall_ms = (time.perf_counter() - self._t_protect) * 1000
        self._set_busy(False)
        self._result = result
        pm_after = bgr_to_pixmap(result.image)
        self.result_view.set_image(pm_after)
        self.compare.set_images(bgr_to_pixmap(self._image), pm_after)
        self.view_group.button(2).click()
        kinds = {OutputState.PROTECTED: ("Protégé · vérifié par relecture OCR", "protected"),
                 OutputState.DEGRADED: ("Protégé · secours opaque utilisé", "degraded"),
                 OutputState.BLOCKED: ("Bloqué · écran neutre", "blocked"),
                 OutputState.UNPROTECTED_BY_USER: ("Aucune zone sélectionnée", "warning")}
        text, kind = kinds[result.state]
        if result.state is OutputState.PROTECTED and any(r.verification != "passed" for r in result.reports):
            text = "Protégé · vérification partielle"
        self._set_chip(text, kind)
        self._status(f"Protection : {len(result.reports)} zone(s), {result.timings_ms['total']:.0f} ms moteur, "
                     f"{wall_ms:.0f} ms au total.")
        self._render_diag()
        self._refresh_actions()

    def export(self) -> None:
        if self._result is None:
            return
        if self._result.state is OutputState.BLOCKED:
            ok = QMessageBox.question(self, "Sortie bloquée",
                                      "Le moteur a échoué : seule l'image neutre peut être exportée. Continuer ?")
            if ok != QMessageBox.StandardButton.Yes:
                return
        default = f"{self._image_name or 'capture'}_protected.png"
        path, _ = QFileDialog.getSaveFileName(self, "Exporter l'image protégée", default,
                                              "PNG (*.png);;JPEG (*.jpg)")
        if not path:
            return
        try:
            save_image(path, self._result.image)  # only the protected result is ever exported
        except ImageLoadError as exc:
            QMessageBox.warning(self, "Export impossible", str(exc))
            return
        self._status(f"Image protégée exportée : {Path(path).name}")

    # ------------------------------------------------------------------ diagnostics
    def _render_diag(self) -> None:
        m = theme.MUTED
        parts = [f'<div style="color:{m}">Les mesures ci-dessous sont celles de cette exécution, sur cette machine.</div>']
        if self._analysis:
            a = self._analysis
            parts.append(f"<p><b>OCR</b> {html.escape(a.ocr.backend)} · {len(a.ocr.words)} mots · "
                         f"{a.timings_ms['ocr']:.0f} ms · classification {a.timings_ms['classification']:.1f} ms</p>")
        if self._result:
            r = self._result
            parts.append(f"<p><b>Sortie</b> {r.state.value} · moteur {r.timings_ms['total']:.0f} ms</p>")
            for e in r.errors:
                parts.append(f'<p style="color:{theme.RED}">{html.escape(e)}</p>')
            for i, rep in enumerate(r.reports, 1):
                st = rep.style or {}
                rend = rep.render or {}
                tm = " · ".join(f"{k} {v:.0f}" for k, v in rep.timings_ms.items())
                status_col = {RegionStatus.REPLACED: theme.ACCENT, RegionStatus.MASKED: m}.get(rep.status, theme.AMBER)
                font = st.get("font")
                fscore = st.get("font_score")
                parts.append(
                    f'<hr><p><b>Zone {i}</b> <span style="color:{status_col}">{STATUS_LABELS[rep.status]}</span>'
                    f' · {html.escape(rep.method or "—")} · relecture : {html.escape(rep.verification)}</p>'
                    + (f'<p style="color:{theme.AMBER}">{html.escape(rep.reason)}</p>' if rep.reason else "")
                    + f"<p>Remplissage {_swatch(st.get('fill_rgb'))}<br>"
                    f"Fond {_swatch(st.get('background_rgb'))} ({st.get('background_kind', '—')})<br>"
                    f"Contour {_swatch(st.get('outline_rgb'))} {st.get('outline_width_px', 0)} px<br>"
                    f"Ombre {_swatch(st.get('shadow_rgb'))} {st.get('shadow_offset_px', '')}<br>"
                    f"Hauteur d'encre {st.get('ink_height_px', '—')} px · graisse {'grasse' if st.get('bold') else 'normale'}"
                    f" · angle {st.get('angle_deg', 0)}°<br>"
                    f"Police proche : {html.escape(str(font))}"
                    + (f" (similarité {fscore:.2f})" if fscore is not None else "")
                    + (f" · {rend.get('font_size')} px" if rend else "")
                    + (" · <span style='color:%s'>réduit pour tenir</span>" % theme.AMBER
                       if rend and not rend.get("fitted", True) else "")
                    + f"<br>Confiance du style {st.get('confidence', 0):.2f}</p>"
                    f'<p style="color:{m}">ms : {tm}</p>'
                )
        if not self._analysis and not self._result:
            parts.append(f'<p style="color:{m}">Importez une capture d\'écran pour commencer.</p>')
        self.diag.setHtml("".join(parts))
