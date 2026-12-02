"""The arcade theme and the four-pad, camera-driven Simon indicator."""
from functools import lru_cache
import math

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QFont, QFontDatabase, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF, QRadialGradient
from PySide6.QtWidgets import QSizePolicy, QWidget

from src.models import Gesture


GREEN = "#22C55E"
RED = "#EF4444"
BLUE = "#3B82F6"
YELLOW = "#FACC15"
PLAYER_COLORS = {1: GREEN, 2: BLUE}
PADS = (
    (Gesture.RIGHT, RED, 0, "DERECHA"),
    (Gesture.LEFT, GREEN, 90, "IZQUIERDA"),
    (Gesture.SQUAT, YELLOW, 180, "AGÁCHATE"),
    (Gesture.BOTH, BLUE, 270, "DOS MANOS"),
)


@lru_cache(maxsize=4)
def register_fonts(assets):
    for name in ("Inter.ttf", "SpaceGrotesk.ttf"):
        path = assets / "ui" / "fonts" / name
        if path.is_file():
            QFontDatabase.addApplicationFont(str(path))


def font(family, pixels, weight=QFont.Weight.Normal, spacing=0):
    result = QFont(family)
    result.setPixelSize(pixels)
    result.setWeight(weight)
    if spacing:
        result.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return result


def _circle(center, radius):
    return QRectF(center.x() - radius, center.y() - radius, 2 * radius, 2 * radius)


def _pad(center, outer, inner, angle, gap):
    outside, inside = _circle(center, outer), _circle(center, inner)
    start, sweep = angle + gap / 2, 90 - gap
    path = QPainterPath()
    path.arcMoveTo(outside, start)
    path.arcTo(outside, start, sweep)
    path.arcTo(inside, start + sweep, -sweep)
    path.closeSubpath()
    return path


def _color_at(color, level):
    return QColor(round(color.red() * level), round(color.green() * level), round(color.blue() * level))


def round_pen(color, width):
    return QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)


class ArcadeMark(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(49, 49)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        center = QPointF(24.5, 24.5)
        painter.setPen(QPen(QColor("#344156"), 1))
        painter.setBrush(QColor("#182231"))
        painter.drawEllipse(_circle(center, 23))
        painter.setPen(Qt.PenStyle.NoPen)
        for _, color, angle, _ in PADS:
            painter.fillPath(_pad(center, 18, 8, angle, 10), QColor(color))
        painter.end()


class ArcadeBoard(QWidget):
    def __init__(self):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumHeight(224)
        self.setAccessibleName(f"Tablero circular de {len(Gesture)} gestos")
        self.value, self.caption, self.progress, self.accent = "SIMÓN", f"{len(Gesture):02d} GESTOS", 0, BLUE
        self.gesture = None
        self._levels = self._target = self._origin = (.63,) * 4
        self._fade = QVariantAnimation(self)
        self._fade.setDuration(190)
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade.valueChanged.connect(self._blend)

    def sizeHint(self):
        return QSize(360, 338)

    def present(self, value, caption, *, gesture=None, strength=1.0, progress=0, accent=BLUE, celebrate=False):
        levels = tuple(.94 if celebrate else strength if pad == gesture else .48 if gesture else .63
                       for pad, *_ in PADS)
        if levels != self._target:
            self._fade.stop()
            self._origin, self._target = self._levels, levels
            self._fade.start()
        state = value, caption, round(progress, 3), accent, gesture
        if state != (self.value, self.caption, self.progress, self.accent, self.gesture):
            self.value, self.caption, self.progress, self.accent, self.gesture = state
            self.setAccessibleDescription(f"{caption} {value}")
            self.update()

    def _blend(self, amount):
        self._levels = tuple(start + (end - start) * amount for start, end in zip(self._origin, self._target))
        self.update()

    @staticmethod
    def _arrow(painter, x, y, direction):
        painter.drawLine(QPointF(x, y + 8 * direction), QPointF(x, y - 9 * direction))
        painter.drawPolyline(QPolygonF([QPointF(x - 5.5, y - 3.5 * direction), QPointF(x, y - 9 * direction),
                                        QPointF(x + 5.5, y - 3.5 * direction)]))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        size = min(self.width(), self.height(), 420)
        painter.translate((self.width() - size) / 2, (self.height() - size) / 2)
        painter.scale(size / 400, size / 400)
        center = QPointF(200, 193)
        painter.setPen(Qt.PenStyle.NoPen)
        shadow = QRadialGradient(QPointF(200, 209), 188)
        shadow.setColorAt(.73, QColor(0, 0, 0, 110))
        shadow.setColorAt(1, QColor(0, 0, 0, 0))
        painter.setBrush(shadow)
        painter.drawEllipse(_circle(QPointF(200, 209), 188))

        shell = QLinearGradient(76, 35, 302, 365)
        shell.setColorAt(0, QColor("#445169"))
        shell.setColorAt(.34, QColor("#242E40"))
        shell.setColorAt(1, QColor("#0B0F19"))
        painter.setBrush(shell)
        painter.setPen(QPen(QColor("#4A5568"), 1.2))
        painter.drawEllipse(_circle(center, 174))
        painter.setBrush(QColor("#0D131E"))
        painter.setPen(QPen(QColor("#171F2C"), 2))
        painter.drawEllipse(_circle(center, 165))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(round_pen(QColor(220, 232, 249, 63), 1.3))
        painter.drawArc(_circle(center, 171), 64 * 16, 87 * 16)

        for (_, hex_color, angle, label), intensity in zip(PADS, self._levels):
            color = QColor(hex_color)
            radians = math.radians(angle + 45)
            x = center.x() + 119 * math.cos(radians)
            y = center.y() - 119 * math.sin(radians)
            face = _pad(center, 158, 79, angle, 5.5)
            led = QRadialGradient(QPointF(x - 9, y - 14), 124)
            led.setColorAt(0, _color_at(color, min(1.0, intensity * 1.12)))
            led.setColorAt(.55, _color_at(color, intensity * .82))
            led.setColorAt(1, _color_at(color, intensity * .45))
            painter.setBrush(led)
            painter.setPen(round_pen(_color_at(color, intensity * .97), 1.5))
            painter.drawPath(face)
            reflection = QLinearGradient(0, y - 75, 0, y + 16)
            reflection.setColorAt(0, QColor(255, 255, 255, 38))
            reflection.setColorAt(1, QColor(255, 255, 255, 0))
            painter.fillPath(face, reflection)

            pen = round_pen(QColor("#F9FAFB"), 2.7)
            painter.setPen(pen)
            if label == "DOS MANOS":
                self._arrow(painter, x - 7, y - 6, 1)
                self._arrow(painter, x + 7, y - 6, 1)
            else:
                self._arrow(painter, x, y - 6, -1 if label == "AGÁCHATE" else 1)
            painter.setFont(font("Inter", 12, QFont.Weight.Bold, .4))
            painter.drawText(QRectF(x - 48, y + 9, 96, 14), Qt.AlignmentFlag.AlignCenter, label)

        hub = QLinearGradient(155, 124, 246, 263)
        hub.setColorAt(0, QColor("#222D40"))
        hub.setColorAt(.28, QColor("#121A28"))
        hub.setColorAt(1, QColor("#080D15"))
        painter.setBrush(hub)
        painter.setPen(QPen(QColor("#46546B"), 1.6))
        painter.drawEllipse(_circle(center, 72))
        painter.setPen(QPen(QColor("#344155"), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(_circle(center, 64))
        if self.progress:
            painter.setPen(round_pen(QColor(self.accent), 3))
            painter.drawArc(_circle(center, 64), 90 * 16, -round(self.progress * 360 * 16))
        painter.setPen(Qt.PenStyle.NoPen)
        for i, tint in enumerate((GREEN, RED, YELLOW, BLUE)):
            painter.setBrush(QColor(tint))
            painter.drawEllipse(QPointF(188 + 8 * i, 159), 2.4, 2.4)
        painter.setPen(QColor("#F4F7FC"))
        painter.setFont(font("Space Grotesk", 34 if len(self.value) <= 4 else 27, QFont.Weight.Bold, -.8))
        painter.drawText(QRectF(135, 168, 130, 45), Qt.AlignmentFlag.AlignCenter, self.value)
        painter.setPen(QColor("#A9B6CA"))
        painter.setFont(font("Inter", 10, QFont.Weight.Bold, 1.0))
        painter.drawText(QRectF(139, 216, 122, 15), Qt.AlignmentFlag.AlignCenter, self.caption)
        painter.end()


STYLE = """
QMainWindow, QDialog, QWidget#appRoot { background: #0B0F19; }
QWidget { color: #EAF0FA; font-family: Inter; font-size: 13px; }
QLabel#title { font-family: 'Space Grotesk'; font-size: 40px; font-weight: 700; color: #F7FAFF; }
QLabel#eyebrow { color: #A8B6CD; font-size: 11px; font-weight: 700; }
QLabel#sectionTitle { color: #F0F5FF; font-family: 'Space Grotesk'; font-size: 16px; font-weight: 700; }
QLabel#muted { color: #A2B1CA; font-size: 12px; }
QLabel#command { color: #F3F7FF; font-family: 'Space Grotesk'; font-size: 28px; font-weight: 700; }
QLabel#badge, QLabel#tag { background: #151E2D; border: 1px solid #314057; border-radius: 12px; padding: 6px 10px; color: #C6D5EA; font-size: 10px; font-weight: 700; }
QLabel#badge[accent="live"] { color: #86E8A8; border-color: #286947; background: #10271F; }
QLabel#badge[accent="pause"] { color: #FACC15; border-color: #695929; background: #2A2518; }
QFrame#stage, QFrame#console { background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #162030,stop:1 #111827); border: 1px solid #29384F; border-radius: 20px; }
QFrame#commandPanel { background: #101827; border: 1px solid #2D3D54; border-radius: 13px; }
QFrame#commandPanel[active="true"] { border-color: #3B82F6; background: #132136; }
QFrame#playerCard, QFrame#setupBar { background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #162132,stop:1 #111827); border: 1px solid #2A3A50; border-radius: 13px; }
QFrame#playerCard[detected="true"] { border-color: #426B9E; background: #17263A; }
QFrame#playerCard[out="true"] { border-color: #843C46; background: #211923; }
QFrame#divider { background: #25334A; border: 0; }
QPushButton { min-height: 21px; padding: 7px 12px; border-radius: 8px; border: 1px solid #35465E; background: #202D41; color: #E8F0FC; font-weight: 650; }
QPushButton:hover { background: #2C3E58; border-color: #506884; }
QPushButton:pressed { background: #111A29; }
QPushButton:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus { border-color: #6BA1FF; }
QPushButton:disabled { background: #151E2C; color: #74839A; border-color: #26364B; }
QPushButton#primary { min-height: 26px; border-color: #81E9AA; color: #082013; background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #53DC84,stop:1 #22C55E); font-weight: 750; }
QPushButton#primary:hover { background: #68E694; }
QPushButton#primary:pressed { background: #1BAC51; }
QPushButton#primary:disabled { color: #A2B6AA; background: #234335; border-color: #315444; }
QComboBox, QSpinBox, QDoubleSpinBox { min-height: 22px; background: #0E1624; color: #ECF3FE; border: 1px solid #35465E; border-radius: 7px; padding: 5px 8px; }
QComboBox { padding-right: 22px; }
QComboBox::drop-down { width: 22px; border: 0; }
QComboBox::down-arrow { image: url('@@ICONS@@/down.svg'); width: 10px; height: 7px; }
QComboBox QAbstractItemView { background: #172337; border: 1px solid #415671; selection-background-color: #294F83; color: #F1F6FF; padding: 3px; }
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button { background: #202F46; border: 0; width: 17px; }
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow { image: url('@@ICONS@@/up.svg'); width: 8px; height: 6px; }
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow { image: url('@@ICONS@@/down.svg'); width: 8px; height: 6px; }
QCheckBox { spacing: 9px; }
QCheckBox::indicator { width: 15px; height: 15px; background: #0E1624; border: 1px solid #556882; border-radius: 4px; }
QCheckBox::indicator:checked { background: #22C55E; border-color: #22C55E; image: url('@@ICONS@@/check.svg'); }
QProgressBar { background: #24324A; border: 0; border-radius: 3px; min-height: 5px; max-height: 5px; }
QProgressBar::chunk { background: #3B82F6; border-radius: 3px; }
"""


def stylesheet(assets):
    return STYLE.replace("@@ICONS@@", (assets / "ui" / "icons").as_posix())
