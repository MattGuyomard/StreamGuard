"""Video Lab page: protect a gameplay video offline, browse it frame by frame, audit leaks."""

from __future__ import annotations

import threading
from pathlib import Path

import cv2
from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
                               QLabel, QLineEdit, QMessageBox, QProgressBar, QPushButton, QSlider,
                               QSpinBox, QSplitter, QTextBrowser, QVBoxLayout, QWidget)

from streamguard.anonymize.aliases import ReplacementMode
from streamguard.app import theme
from streamguard.app.canvas import ImageView, RegionCanvas
from streamguard.app.qt_utils import Task, bgr_to_pixmap
from streamguard.app.test_lab import MODE_LABELS
from streamguard.video.audit import AuditResult, audit_frames, iter_video
from streamguard.video.frames import VIDEO_EXTENSIONS, VideoError, VideoFileSink, VideoFileSource
from streamguard.core.geometry import Rect
from streamguard.video.protector import FrameState, VideoPolicy, VideoProtector, VideoReport, zone_rect

STATE_COLORS = {FrameState.PROTECTED: theme.ACCENT, FrameState.DEGRADED: theme.AMBER, FrameState.BLOCKED: theme.RED}


class _Reader:
    """Random access to one video file (kept open while browsing)."""

    def __init__(self, path: str):
        self.cap = cv2.VideoCapture(path, cv2.CAP_FFMPEG)
        self.pos = -1

    def get(self, index: int):
        if index != self.pos + 1:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, index)
        ok, img = self.cap.read()
        self.pos = index if ok else -1
        return img if ok else None

    def close(self):
        self.cap.release()


class VideoLabPage(QWidget):
    def __init__(self, pipeline_factory, status_cb):
        super().__init__()
        self._factory = pipeline_factory
        self._pipeline = None
        self._status = status_cb
        self._pool = QThreadPool.globalInstance()
        self._src_path: str | None = None
        self._out_path: str | None = None
        self._report: VideoReport | None = None
        self._audit: AuditResult | None = None
        self._cancel = threading.Event()
        self._busy = False
        self._readers: tuple[_Reader, _Reader] | None = None
        self._size: tuple[int, int] | None = None  # source (w, h)
        self._zones: list[tuple[float, float, float, float]] = []  # relative name zones
        self._build()
        self._refresh()

    # ------------------------------------------------------------------ layout
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 16)
        root.setSpacing(14)
        head = QHBoxLayout()
        box = QVBoxLayout()
        t = QLabel("Video Lab")
        t.setObjectName("pageTitle")
        sub = QLabel("Traitement hors ligne d'une vidéo · OCR toutes les N images + suivi · sortie protégée MP4 sans audio.")
        sub.setObjectName("muted")
        box.addWidget(t)
        box.addWidget(sub)
        head.addLayout(box)
        head.addStretch(1)
        self.chip = QLabel("Aucune vidéo")
        self.chip.setObjectName("chip")
        self.chip.setStyleSheet(theme.CHIP_STYLES["idle"])
        head.addWidget(self.chip, 0, Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(head)

        bar = QHBoxLayout()
        self.btn_open = QPushButton("Importer une vidéo…")
        self.btn_open.clicked.connect(self.open_video)
        self.btn_run = QPushButton("Protéger et enregistrer…")
        self.btn_run.setObjectName("primary")
        self.btn_run.clicked.connect(lambda: self.run())
        self.btn_cancel = QPushButton("Annuler")
        self.btn_cancel.clicked.connect(self._cancel.set)
        self.btn_audit = QPushButton("Rechercher des fuites")
        self.btn_audit.setToolTip("Relit chaque image protégée avec l'OCR et cherche les pseudos déclarés")
        self.btn_audit.clicked.connect(self.audit)
        bar.addWidget(self.btn_open)
        bar.addStretch(1)
        bar.addWidget(self.btn_cancel)
        bar.addWidget(self.btn_audit)
        bar.addWidget(self.btn_run)
        root.addLayout(bar)
        self.progress = QProgressBar()
        self.progress.setTextVisible(True)
        self.progress.setMaximumHeight(14)
        root.addWidget(self.progress)

        split = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        views = QHBoxLayout()
        col1, col2 = QVBoxLayout(), QVBoxLayout()
        l1 = QLabel("Original (privé)")
        l1.setObjectName("hint")
        l2 = QLabel("Sortie protégée")
        l2.setObjectName("hint")
        self.view_src, self.view_out = RegionCanvas(), ImageView()
        self.view_src.manualRegionDrawn.connect(self._on_zone_drawn)
        col1.addWidget(l1)
        col1.addWidget(self.view_src, 1)
        col2.addWidget(l2)
        col2.addWidget(self.view_out, 1)
        views.addLayout(col1, 1)
        views.addLayout(col2, 1)
        lv.addLayout(views, 1)
        nav = QHBoxLayout()
        self.btn_prev = QPushButton("◀")
        self.btn_prev.clicked.connect(lambda: self.slider.setValue(self.slider.value() - 1))
        self.btn_next = QPushButton("▶")
        self.btn_next.clicked.connect(lambda: self.slider.setValue(self.slider.value() + 1))
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.valueChanged.connect(self._show_frame)
        self.frame_label = QLabel("—")
        self.frame_label.setMinimumWidth(360)
        nav.addWidget(self.btn_prev)
        nav.addWidget(self.slider, 1)
        nav.addWidget(self.btn_next)
        nav.addWidget(self.frame_label)
        lv.addLayout(nav)
        split.addWidget(left)

        right = QFrame()
        right.setObjectName("panel")
        rv = QVBoxLayout(right)
        rv.setContentsMargins(14, 12, 14, 12)
        s = QLabel("Règles de protection")
        s.setObjectName("sectionTitle")
        rv.addWidget(s)
        form = QFormLayout()
        self.names = QLineEdit()
        self.names.setPlaceholderText("Pseudos à masquer, séparés par des virgules")
        form.addRow("Pseudos", self.names)
        self.min_score = QDoubleSpinBox()
        self.min_score.setRange(0.5, 1.0)
        self.min_score.setSingleStep(0.05)
        self.min_score.setValue(0.9)
        self.min_score.setToolTip("0,9 : seulement les pseudos déclarés et règles fortes.\n"
                                  "0,5 : ajoute les suggestions automatiques (plus de faux positifs).")
        form.addRow("Seuil", self.min_score)
        self.interval = QSpinBox()
        self.interval.setRange(1, 30)
        self.interval.setValue(4)
        self.interval.setToolTip("OCR toutes les N images. Plus petit = plus sûr et plus lent.\n"
                                 "Un texte visible moins de N images entre deux OCR peut être manqué.")
        form.addRow("OCR toutes les", self.interval)
        self.mode = QComboBox()
        for m, label in MODE_LABELS:
            self.mode.addItem(label, m)
        form.addRow("Remplacement", self.mode)
        self.custom = QLineEdit()
        self.custom.setPlaceholderText("Texte personnalisé")
        form.addRow("", self.custom)
        rv.addLayout(form)
        zl = QHBoxLayout()
        self.btn_zone = QPushButton("Tracer une zone de pseudos")
        self.btn_zone.setCheckable(True)
        self.btn_zone.setToolTip("Glissez sur l'original autour d'une colonne de pseudos (classement, liste de joueurs).\n"
                                 "Tout mot lu dans la zone qui contient une lettre est traité comme un pseudo : tracez la colonne des pseudos seule.")
        self.btn_zone.toggled.connect(self._toggle_zone_mode)
        self.btn_clear_zones = QPushButton("Effacer")
        self.btn_clear_zones.clicked.connect(self._clear_zones)
        zl.addWidget(self.btn_zone, 1)
        zl.addWidget(self.btn_clear_zones)
        rv.addLayout(zl)
        self.zones_only = QCheckBox("OCR seulement dans les zones (plus rapide)")
        self.zones_only.setToolTip("Le texte hors des zones n'est alors pas détecté du tout.")
        rv.addWidget(self.zones_only)
        self.prescan = QCheckBox("Pré-analyse : apprendre les pseudos sur toute la vidéo")
        self.prescan.setChecked(True)
        self.prescan.setToolTip("Lit la vidéo une première fois pour repérer les pseudos (classements, zones, @noms),\n"
                                "puis les masque dès leur première apparition. Plus lent (deux passes).")
        rv.addWidget(self.prescan)
        self.zone_label = QLabel("Aucune zone de pseudos")
        self.zone_label.setObjectName("hint")
        rv.addWidget(self.zone_label)
        note = QLabel("Les pseudos restent en mémoire et ne sont pas enregistrés. L'audio n'est pas recopié.")
        note.setObjectName("hint")
        note.setWordWrap(True)
        rv.addWidget(note)
        s2 = QLabel("Rapport")
        s2.setObjectName("sectionTitle")
        rv.addWidget(s2)
        self.diag = QTextBrowser()
        rv.addWidget(self.diag, 1)
        split.addWidget(right)
        split.setSizes([980, 380])
        root.addWidget(split, 1)
        self._render_report()

    # ------------------------------------------------------------------ helpers
    def _set_chip(self, text: str, kind: str) -> None:
        self.chip.setText(text)
        self.chip.setStyleSheet(theme.CHIP_STYLES[kind])
        self.chip.setMinimumWidth(self.chip.sizeHint().width())

    def _refresh(self) -> None:
        has = self._src_path is not None
        self.btn_zone.setEnabled(has and not self._busy)
        self.btn_clear_zones.setEnabled(bool(self._zones) and not self._busy)
        self.zones_only.setEnabled(bool(self._zones) and not self._busy)
        self.zone_label.setText(f"{len(self._zones)} zone(s) de pseudos" if self._zones else "Aucune zone de pseudos")
        done = self._report is not None and self._out_path is not None
        self.btn_open.setEnabled(not self._busy)
        self.btn_run.setEnabled(has and not self._busy)
        self.btn_cancel.setEnabled(self._busy)
        self.btn_audit.setEnabled(done and not self._busy)
        for w in (self.slider, self.btn_prev, self.btn_next):
            w.setEnabled(done and not self._busy)

    def _names(self) -> list[str]:
        return [n.strip() for n in self.names.text().split(",") if n.strip()]

    def _pipe(self):
        if self._pipeline is None:
            self._pipeline = self._factory()
        return self._pipeline

    def _close_readers(self) -> None:
        if self._readers:
            for r in self._readers:
                r.close()
        self._readers = None

    # ------------------------------------------------------------------ name zones
    def _toggle_zone_mode(self, on: bool) -> None:
        self.view_src.manual_mode = on
        if on:
            self._status("Glissez sur l'image originale autour des pseudos.")

    def _on_zone_drawn(self, rect: Rect) -> None:
        if not self._size:
            return
        w, h = self._size
        r = rect.clip(w, h)
        if r.is_empty:
            return
        self._zones.append((r.x / w, r.y / h, r.w / w, r.h / h))
        self.btn_zone.setChecked(False)
        self._draw_zones()
        self._refresh()

    def _clear_zones(self) -> None:
        self._zones = []
        self.zones_only.setChecked(False)
        self._draw_zones()
        self._refresh()

    def set_name_zones(self, zones: list[tuple[float, float, float, float]]) -> None:
        self._zones = list(zones)
        self._draw_zones()
        self._refresh()

    def _draw_zones(self) -> None:
        if self._size:
            self.view_src.set_zones([zone_rect(z, *self._size) for z in self._zones])

    # ------------------------------------------------------------------ actions
    def open_video(self) -> None:
        exts = " ".join(f"*{e}" for e in VIDEO_EXTENSIONS)
        path, _ = QFileDialog.getOpenFileName(self, "Importer une vidéo de gameplay", "", f"Vidéos ({exts})")
        if path:
            self.load_path(path)

    def load_path(self, path: str) -> None:
        try:
            src = VideoFileSource(path)
        except VideoError as exc:
            QMessageBox.warning(self, "Vidéo illisible", str(exc))
            return
        info = src.info
        first = next(iter(src.frames()), None)
        src.close()
        self._close_readers()
        self._src_path, self._out_path, self._report, self._audit = path, None, None, None
        self._size = (info.width, info.height)
        self._zones = []
        self.view_src.set_image(bgr_to_pixmap(first.image) if first else None)
        self.view_out.set_image(None)
        self._set_chip(f"{info.width}×{info.height} · {info.fps:.0f} i/s · {info.frame_count} images", "idle")
        self._status("Vidéo chargée. Déclarez les pseudos puis lancez la protection.")
        self._render_report()
        self._refresh()

    def run(self, out: str | None = None) -> None:
        """Protect the loaded video. `out` skips the save dialog (tests, command line)."""
        if not self._src_path or self._busy:
            return
        names = self._names()
        if not names and not self._zones and self.min_score.value() >= 0.9:
            ok = QMessageBox.question(self, "Aucun pseudo déclaré",
                                      "Sans pseudo déclaré, sans zone de pseudos et avec un seuil de 0,9, presque rien ne sera masqué. "
                                      "Continuer quand même ?")
            if ok != QMessageBox.StandardButton.Yes:
                return
        mode = ReplacementMode(self.mode.currentData())
        default = str(Path(self._src_path).with_name(Path(self._src_path).stem + "_protected.mp4"))
        if out is None:
            out, _ = QFileDialog.getSaveFileName(self, "Enregistrer la vidéo protégée", default, "MP4 (*.mp4)")
        if not out:
            return
        if Path(out).resolve() == Path(self._src_path).resolve():
            QMessageBox.warning(self, "Chemin refusé", "La sortie ne peut pas écraser la vidéo originale.")
            return
        policy = VideoPolicy(known_names=names, min_score=self.min_score.value(), mode=mode,
                             custom_text=self.custom.text().strip() or None, name_zones=list(self._zones),
                             zones_only=self.zones_only.isChecked() and bool(self._zones))
        interval = self.interval.value()
        prescan = self.prescan.isChecked()
        self._close_readers()
        self._cancel.clear()
        self._busy = True
        self._set_chip("Traitement…", "busy")
        self._refresh()

        def job(src_path, out_path, progress):
            src = VideoFileSource(src_path)
            sink = VideoFileSink(out_path, src.info.fps, (src.info.width, src.info.height))
            prot = VideoProtector(self._pipe(), policy, keyframe_interval=interval)
            if prescan:
                prot.prescan(VideoFileSource(src_path), progress=progress, cancel=self._cancel.is_set)
            return prot.process(src, sink, progress=progress, cancel=self._cancel.is_set)

        self._pending_out = out
        task = Task(job, self._src_path, out, with_progress=True)
        task.signals.progress.connect(self._on_progress)
        task.signals.finished.connect(self._on_done)
        task.signals.failed.connect(self._on_failed)
        self._pool.start(task)

    def _on_progress(self, done: int, total: int) -> None:
        self.progress.setMaximum(max(total, done, 1))
        self.progress.setValue(done)

    def _on_failed(self, cls: str, msg: str) -> None:
        self._busy = False
        self._set_chip("Échec du traitement", "blocked")
        self._status(f"Traitement impossible ({cls}). Le fichier de sortie peut être incomplet : ne pas le diffuser.")
        self._refresh()

    def _on_done(self, report: VideoReport) -> None:
        out = self._pending_out
        self._busy = False
        self._report, self._out_path = report, out
        blocked = report.states[FrameState.BLOCKED]
        degraded = report.states[FrameState.DEGRADED]
        if report.cancelled:
            self._set_chip("Annulé · sortie incomplète", "warning")
        elif blocked:
            self._set_chip(f"{blocked} image(s) bloquée(s)", "blocked")
        elif degraded:
            self._set_chip(f"Protégé · {degraded} image(s) en secours", "degraded")
        else:
            self._set_chip("Protégé · non audité", "protected")
        self._readers = (_Reader(self._src_path), _Reader(out))
        self.slider.blockSignals(True)
        self.slider.setRange(0, max(0, report.frames_out - 1))
        self.slider.setValue(0)
        self.slider.blockSignals(False)
        self._show_frame(0)
        self._status(f"{report.frames_out} image(s) écrites en {report.wall_s:.1f} s ({report.processed_fps:.1f} i/s).")
        self._render_report()
        self._refresh()

    def audit(self) -> None:
        if not self._out_path or self._busy:
            return
        names = self._names()
        if not names:
            QMessageBox.information(self, "Pseudos requis", "L'audit cherche les pseudos déclarés : renseignez-les.")
            return
        self._busy = True
        self._cancel.clear()
        self._set_chip("Audit OCR…", "busy")
        self._refresh()
        total = self._report.frames_out if self._report else 0

        def job(path, progress):
            return audit_frames(iter_video(path), names, self._pipe().ocr, progress=progress,
                                cancel=self._cancel.is_set, total=total)

        task = Task(job, self._out_path, with_progress=True)
        task.signals.progress.connect(self._on_progress)
        task.signals.finished.connect(self._on_audited)
        task.signals.failed.connect(self._on_failed)
        self._pool.start(task)

    def _on_audited(self, res: AuditResult) -> None:
        self._busy = False
        self._audit = res
        n = len(res.leaked_frames)
        self._set_chip(f"Audit : {n} image(s) avec fuite" if n else f"Audit : 0 fuite lue sur {res.frames_checked} images",
                       "blocked" if n else "protected")
        if n:
            self.slider.setValue(res.leaked_frames[0])
        self._render_report()
        self._refresh()

    def _show_frame(self, i: int) -> None:
        if not self._readers:
            return
        a, b = self._readers[0].get(i), self._readers[1].get(i)
        self.view_src.set_image(bgr_to_pixmap(a) if a is not None else None)
        self._draw_zones()
        self.view_out.set_image(bgr_to_pixmap(b) if b is not None else None)
        offset = i - (self._report.frames_out - len(self._report.frames)) if self._report else -1
        st = self._report.frames[offset] if self._report and 0 <= offset < len(self._report.frames) else None
        if st:
            col = STATE_COLORS[st.state]
            kf = " · OCR" if st.keyframe else ""
            cut = " · coupe" if st.cut else ""
            self.frame_label.setText(
                f"<span style='color:{col}'>●</span> image {st.frame_id} · {st.pts_ms / 1000:.2f} s{kf}{cut} · "
                f"{st.regions} zone(s), {st.held} en secours · {st.timings_ms.get('protect', 0):.0f} ms")

    def _render_report(self) -> None:
        m = theme.MUTED
        r = self._report
        if r is None:
            self.diag.setHtml(f"<p style='color:{m}'>Importez une vidéo, déclarez les pseudos, puis lancez la protection. "
                              "Le traitement est hors ligne : il n'est pas encore en temps réel.</p>")
            return
        tm = r.timings_ms
        counts = {s: sum(f.state is s for f in r.frames) for s in FrameState}
        parts = [
            f"<p><b>Images</b> {r.frames_in} lues · {r.frames_out} écrites · {r.keyframes} passes OCR · "
            f"coupes {', '.join(map(str, r.cuts)) or 'aucune'}</p>",
            f"<p><b>États</b> <span style='color:{theme.ACCENT}'>protégées {counts[FrameState.PROTECTED]}</span> · "
            f"<span style='color:{theme.AMBER}'>secours {counts[FrameState.DEGRADED]}</span> · "
            f"<span style='color:{theme.RED}'>bloquées {counts[FrameState.BLOCKED]}</span></p>",
            f"<p><b>Débit</b> {r.processed_fps:.2f} i/s · {r.wall_s:.1f} s · tampon max {r.max_buffered} images"
            + (f" · mémoire pic {r.peak_memory_mb:.0f} Mo" if r.peak_memory_mb else "") + "</p>",
            "<p><b>Temps par étape (ms, p50 / p95)</b><br>"
            + "<br>".join(f"{k} : {v['p50']:.1f} / {v['p95']:.1f}" for k, v in tm.items()) + "</p>",
        ]
        if r.cancelled:
            parts.append(f"<p style='color:{theme.AMBER}'>Traitement annulé : la vidéo de sortie est incomplète.</p>")
        for e in r.errors:
            parts.append(f"<p style='color:{theme.RED}'>{e}</p>")
        if self._audit:
            a = self._audit
            lf = a.leaked_frames
            parts.append(f"<p><b>Audit OCR</b> {a.frames_checked} images relues · "
                         + (f"<span style='color:{theme.RED}'>fuite lue sur les images {', '.join(map(str, lf[:30]))}</span>"
                            if lf else "aucun pseudo déclaré relu") + "</p>"
                         + f"<p style='color:{m}'>L'audit ne voit que ce que l'OCR sait lire.</p>")
        self.diag.setHtml("".join(parts))
