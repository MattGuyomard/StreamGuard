"""Image views: region selection canvas and before/after wipe comparison."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (QGraphicsPixmapItem, QGraphicsPolygonItem, QGraphicsRectItem,
                               QGraphicsScene, QGraphicsView, QWidget)

from streamguard.app import theme
from streamguard.core.geometry import Rect
from streamguard.core.types import TextRegion


class _RegionItem(QGraphicsPolygonItem):
    def __init__(self, region: TextRegion, suggested: bool):
        super().__init__(QPolygonF([QPointF(x, y) for x, y in region.polygon]))
        self.region = region
        self.suggested = suggested
        self.selected_ = False
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.apply_style()

    def apply_style(self, hover: bool = False) -> None:
        if self.selected_:
            pen = QPen(QColor(theme.ACCENT), 2)
            brush = QBrush(QColor(31, 200, 232, 70))
        elif self.suggested:
            pen = QPen(QColor(theme.AMBER), 1.5, Qt.PenStyle.DashLine)
            brush = QBrush(QColor(240, 180, 67, 30 if not hover else 60))
        else:
            pen = QPen(QColor(200, 208, 220, 170 if hover else 110), 1)
            brush = QBrush(QColor(255, 255, 255, 30 if hover else 0))
        pen.setCosmetic(True)
        self.setPen(pen)
        self.setBrush(brush)

    def hoverEnterEvent(self, e):  # noqa: N802
        self.apply_style(True)

    def hoverLeaveEvent(self, e):  # noqa: N802
        self.apply_style(False)


class RegionCanvas(QGraphicsView):
    """Shows the private original with OCR boxes. Click toggles a region, drag (in manual
    mode) draws a new zone."""

    regionToggled = Signal(str, bool)
    manualRegionDrawn = Signal(object)  # Rect

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self._pix: QGraphicsPixmapItem | None = None
        self._items: dict[str, _RegionItem] = {}
        self.manual_mode = False
        self._drag_start: QPointF | None = None
        self._rubber: QGraphicsRectItem | None = None

    def set_image(self, pixmap: QPixmap | None) -> None:
        self.scene().clear()
        self._items.clear()
        self._zone_items = []
        self._pix = None
        if pixmap is not None:
            self._pix = self.scene().addPixmap(pixmap)
            self.scene().setSceneRect(QRectF(pixmap.rect()))
            self.fit()

    def fit(self) -> None:
        if self._pix is not None:
            self.fitInView(self._pix, Qt.AspectRatioMode.KeepAspectRatio)

    def set_regions(self, regions: list[TextRegion], suggested: set[str]) -> None:
        for it in self._items.values():
            self.scene().removeItem(it)
        self._items.clear()
        for r in regions:
            it = _RegionItem(r, r.id in suggested)
            self.scene().addItem(it)
            self._items[r.id] = it

    def set_zones(self, rects: list[Rect]) -> None:
        """Dashed overlays for user zones (e.g. name zones); replaced on each call."""
        for it in getattr(self, "_zone_items", []):
            if it.scene() is self.scene():
                self.scene().removeItem(it)
        self._zone_items = []
        pen = QPen(QColor(theme.AMBER), 0, Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        pen.setWidth(2)
        for r in rects:
            self._zone_items.append(self.scene().addRect(QRectF(r.x, r.y, r.w, r.h), pen, QColor(240, 180, 67, 40)))

    def set_selected(self, region_id: str, selected: bool) -> None:
        it = self._items.get(region_id)
        if it:
            it.selected_ = selected
            it.apply_style()

    def wheelEvent(self, e):  # noqa: N802
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            f = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
            self.scale(f, f)
        else:
            super().wheelEvent(e)

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        self.fit()

    def mousePressEvent(self, e):  # noqa: N802
        if self._pix is None or e.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(e)
        pos = self.mapToScene(e.position().toPoint())
        if self.manual_mode:
            self._drag_start = pos
            self._rubber = self.scene().addRect(QRectF(pos, pos), QPen(QColor(theme.ACCENT), 0, Qt.PenStyle.DashLine))
            return
        item = self.itemAt(e.position().toPoint())
        if isinstance(item, _RegionItem):
            item.selected_ = not item.selected_
            item.apply_style()
            self.regionToggled.emit(item.region.id, item.selected_)

    def mouseMoveEvent(self, e):  # noqa: N802
        if self._drag_start is not None and self._rubber is not None:
            pos = self.mapToScene(e.position().toPoint())
            self._rubber.setRect(QRectF(self._drag_start, pos).normalized())
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):  # noqa: N802
        if self._drag_start is not None and self._rubber is not None:
            r = self._rubber.rect()
            self.scene().removeItem(self._rubber)
            self._rubber, self._drag_start = None, None
            if r.width() >= 4 and r.height() >= 4:
                self.manualRegionDrawn.emit(Rect(int(r.x()), int(r.y()), int(r.width()), int(r.height())))
            return
        super().mouseReleaseEvent(e)


class WipeCompare(QWidget):
    """Before/after wipe: drag the divider to reveal the original on the left."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._before: QPixmap | None = None
        self._after: QPixmap | None = None
        self._split = 0.0  # start on the protected result; drag right to reveal the original
        self.setMinimumHeight(200)
        self.setMouseTracking(True)

    def set_images(self, before: QPixmap | None, after: QPixmap | None) -> None:
        self._before, self._after = before, after
        self.update()

    def _target(self) -> QRectF:
        if self._after is None:
            return QRectF()
        pw, ph = self._after.width(), self._after.height()
        s = min(self.width() / pw, self.height() / ph)
        w, h = pw * s, ph * s
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def paintEvent(self, e):  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#0A0C10"))
        if self._after is None or self._before is None:
            p.setPen(QColor(theme.MUTED))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Lancez une protection pour comparer")
            return
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        t = self._target()
        p.drawPixmap(t, self._after, QRectF(self._after.rect()))
        sx = t.x() + t.width() * self._split
        p.save()
        p.setClipRect(QRectF(t.x(), t.y(), sx - t.x(), t.height()))
        p.drawPixmap(t, self._before, QRectF(self._before.rect()))
        p.restore()
        p.setPen(QPen(QColor(theme.ACCENT), 2))
        p.drawLine(QPointF(sx, t.y()), QPointF(sx, t.bottom()))
        p.setBrush(QColor(theme.ACCENT))
        p.drawEllipse(QPointF(sx, t.center().y()), 7, 7)
        if self._split <= 0.01:
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(t.x(), t.bottom() + 4, t.width(), 20), Qt.AlignmentFlag.AlignCenter,
                       "Glissez depuis la gauche pour révéler l'original")
        p.setPen(QColor(theme.TEXT))
        p.drawText(QRectF(t.x() + 8, t.y() + 6, 220, 20), "Original (privé)")
        p.drawText(QRectF(t.right() - 128, t.y() + 6, 120, 20), Qt.AlignmentFlag.AlignRight, "Protégé")

    def _set_from(self, x: float) -> None:
        t = self._target()
        if t.width() > 0:
            self._split = min(1.0, max(0.0, (x - t.x()) / t.width()))
            self.update()

    def mousePressEvent(self, e):  # noqa: N802
        self._set_from(e.position().x())

    def mouseMoveEvent(self, e):  # noqa: N802
        if e.buttons() & Qt.MouseButton.LeftButton:
            self._set_from(e.position().x())


class ImageView(QGraphicsView):
    """Plain zoomable image view (protected result)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.RenderHint.SmoothPixmapTransform)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self._pix: QGraphicsPixmapItem | None = None

    def set_image(self, pixmap: QPixmap | None) -> None:
        self.scene().clear()
        self._pix = self.scene().addPixmap(pixmap) if pixmap is not None else None
        if pixmap is not None:
            self.scene().setSceneRect(QRectF(pixmap.rect()))
            self.fitInView(self._pix, Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        if self._pix is not None:
            self.fitInView(self._pix, Qt.AspectRatioMode.KeepAspectRatio)

    def wheelEvent(self, e):  # noqa: N802
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            f = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
            self.scale(f, f)
        else:
            super().wheelEvent(e)
