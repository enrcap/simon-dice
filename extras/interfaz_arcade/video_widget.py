import cv2
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from .arcade import GREEN, PLAYER_COLORS, RED, YELLOW, font, round_pen
from src.models import Gesture


EDGES = [("left_shoulder", "right_shoulder"), ("left_hip", "right_hip")]
for side in ("left", "right"):
    EDGES += [(f"{side}_{a}", f"{side}_{b}") for a, b in [
        ("shoulder", "elbow"), ("elbow", "wrist"), ("shoulder", "hip"),
        ("hip", "knee"), ("knee", "ankle")]]


class VideoWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(450, 280)
        self.setAccessibleName("Vista de la cámara y seguimiento de los jugadores")
        self.image = None
        self.fps = 0.0
        self.poses = {}
        self.mirror = True
        self.zones = True
        self.players = 2
        self.caption = "CONECTA LA CÁMARA PARA EMPEZAR"
        self.highlights = {}
        self.eliminated = set()
        self.card_region = None
        self.card_contour = None

    def clear_frame(self):
        self.image = None
        self.fps = 0.0
        self.poses = {}
        self.card_region = None
        self.card_contour = None
        self.caption = "CONECTA LA CÁMARA PARA EMPEZAR"
        self.update()

    def set_frame(self, frame, poses, *, fps=0.0):
        if self.mirror:
            frame = cv2.flip(frame, 1)
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        self.image = QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.strides[0], QImage.Format.Format_RGB888).copy()
        self.poses = poses
        self.fps = fps
        self.update()

    def _empty_view(self, painter, area):
        x, y = area.center().x(), area.center().y() - 23
        painter.setPen(QPen(QColor("#627793"), 1.8))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(x - 23, y - 23, 46, 32), 7, 7)
        painter.drawEllipse(QPointF(x, y - 7), 8, 8)
        painter.drawLine(QPointF(x - 10, y - 27), QPointF(x + 10, y - 27))
        painter.setPen(QColor("#DEE8F7"))
        painter.setFont(font("Space Grotesk", 22, QFont.Weight.Bold))
        painter.drawText(QRectF(area.x(), y + 26, area.width(), 29), Qt.AlignmentFlag.AlignCenter, "A la espera de la cámara")
        painter.setPen(QColor("#96A8C2"))
        painter.setFont(font("Inter", 12))
        painter.drawText(QRectF(area.x(), y + 59, area.width(), 20), Qt.AlignmentFlag.AlignCenter,
                         "Conecta la webcam para ver las zonas de juego")

    def _draw_zones(self, painter, rect):
        for i in range(self.players):
            zone = QRectF(rect.x() + rect.width() * i / self.players, rect.y(), rect.width() / self.players, rect.height())
            bounds = zone.adjusted(8, 8, -8, -8)
            color = QColor(PLAYER_COLORS[i + 1])
            tint = QColor(color)
            tint.setAlpha(13)
            edge = QColor(color)
            edge.setAlpha(172)
            painter.setBrush(tint)
            painter.setPen(QPen(edge, 1, Qt.PenStyle.DashLine))
            painter.drawRoundedRect(bounds, 9, 9)
            pill = QRectF(bounds.x() + 10, bounds.y() + 10, 103, 23)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(12, 19, 30, 224))
            painter.drawRoundedRect(pill, 11, 11)
            painter.setBrush(color)
            painter.drawEllipse(QPointF(pill.x() + 11, pill.center().y()), 3, 3)
            painter.setPen(QColor("#F0F5FF"))
            painter.setFont(font("Inter", 10, QFont.Weight.Bold, .35))
            painter.drawText(pill.adjusted(20, 0, -4, 0), Qt.AlignmentFlag.AlignVCenter, f"JUGADOR {i + 1:02d}")

    def _draw_card_region(self, painter, rect):
        sx = rect.width() / self.image.width()
        sy = rect.height() / self.image.height()

        def at(x, y):
            return QPointF(rect.x() + sx * x, rect.y() + sy * y)

        x1, y1, x2, y2 = self.card_region
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(round_pen(QColor(YELLOW), 2.5))
        painter.drawRoundedRect(QRectF(at(x1, y1), at(x2, y2)), 8, 8)
        if self.card_contour is not None:
            painter.setPen(round_pen(QColor(GREEN), 3))
            painter.drawPolygon(QPolygonF([at(x, y) for x, y in self.card_contour.reshape(-1, 2)]))

    def _draw_pose(self, painter, rect, player, pose):
        color = QColor(RED if player in self.eliminated else PLAYER_COLORS[player])

        def at(point):
            return QPointF(rect.x() + (1 - point.x if self.mirror else point.x) * rect.width(),
                           rect.y() + point.y * rect.height())

        for a, b in EDGES:
            if a not in pose.points or b not in pose.points or min(pose.points[a].confidence, pose.points[b].confidence) < .6:
                continue
            endpoints = at(pose.points[a]), at(pose.points[b])
            painter.setPen(round_pen(QColor(8, 14, 22, 180), 5))
            painter.drawLine(*endpoints)
            painter.setPen(round_pen(color, 2.7))
            painter.drawLine(*endpoints)
        gesture = self.highlights.get(player)
        highlighted = set()
        if gesture in (Gesture.LEFT, Gesture.BOTH):
            highlighted.update(("left_wrist", "left_shoulder"))
        if gesture in (Gesture.RIGHT, Gesture.BOTH):
            highlighted.update(("right_wrist", "right_shoulder"))
        if gesture == Gesture.SQUAT:
            highlighted.update(("left_hip", "right_hip", "left_knee", "right_knee", "left_ankle", "right_ankle"))
        for name, point in pose.points.items():
            if point.confidence < .6:
                continue
            painter.setPen(QPen(QColor("#0B111D"), 1.5))
            painter.setBrush(QColor(YELLOW) if name in highlighted else color)
            radius = 7 if name in highlighted else 3.4
            painter.drawEllipse(at(point), radius, radius)
        if gesture in (Gesture.LEFT, Gesture.RIGHT, Gesture.BOTH):
            for side in ("left", "right"):
                shoulder = pose.points.get(f"{side}_shoulder")
                if shoulder and shoulder.confidence >= .6:
                    point = at(shoulder)
                    painter.setPen(QPen(QColor(YELLOW), 1, Qt.PenStyle.DashLine))
                    painter.drawLine(QPointF(point.x() - 50, point.y()), QPointF(point.x() + 50, point.y()))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        surface = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        clip = QPainterPath()
        clip.addRoundedRect(surface, 13, 13)
        painter.setClipPath(clip)
        painter.fillRect(surface, QColor("#0A101B"))
        area = surface.adjusted(0, 0, 0, -33)
        if self.image is None:
            self._empty_view(painter, area)
        else:
            size = self.image.size().scaled(area.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio)
            rect = QRectF(area.center().x() - size.width() / 2, area.center().y() - size.height() / 2,
                          size.width(), size.height())
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawImage(rect, self.image)
            if self.card_region is not None:
                self._draw_card_region(painter, rect)
            elif self.zones:
                self._draw_zones(painter, rect)
            for player, pose in self.poses.items():
                self._draw_pose(painter, rect, player, pose)
            fps_area = QRectF(rect.right() - 122, rect.top() + 12, 110, 28)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(12, 19, 30, 224))
            painter.drawRoundedRect(fps_area, 7, 7)
            painter.setPen(QColor("#F0F5FF"))
            painter.setFont(font("Inter", 12, QFont.Weight.DemiBold))
            value = f"{self.fps:.1f}".replace(".", ",") if self.fps > 0 else "—"
            painter.drawText(fps_area, Qt.AlignmentFlag.AlignCenter, f"FPS {value}")
        bar = QRectF(surface.x(), area.bottom(), surface.width(), 33)
        painter.fillRect(bar, QColor("#101827"))
        painter.setPen(QColor("#26344A"))
        painter.drawLine(bar.topLeft(), bar.topRight())
        painter.setPen(QColor("#C4D1E6"))
        painter.setFont(font("Inter", 10, QFont.Weight.DemiBold, .25))
        mode = "ESPEJO" if self.mirror else "VISTA DIRECTA"
        caption_area = bar.adjusted(12, 0, -102, 0)
        caption = painter.fontMetrics().elidedText(self.caption, Qt.TextElideMode.ElideRight, int(caption_area.width()))
        painter.drawText(caption_area, Qt.AlignmentFlag.AlignVCenter, caption)
        painter.setPen(QColor("#92A5BF"))
        painter.drawText(bar.adjusted(0, 0, -12, 0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, mode)
        painter.setClipping(False)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#30405A"), 1))
        painter.drawRoundedRect(surface, 13, 13)
        painter.end()
