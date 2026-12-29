"""Custom Windows 11 Fluent Design animated widgets for XrayShield VPN."""

from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QConicalGradient,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from core.models import ServerProfile


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _lerp_color(c1: QColor, c2: QColor, t: float) -> QColor:
    return QColor(
        int(_lerp(c1.red(), c2.red(), t)),
        int(_lerp(c1.green(), c2.green(), t)),
        int(_lerp(c1.blue(), c2.blue(), t)),
        int(_lerp(c1.alpha(), c2.alpha(), t)),
    )


class BrandLogoWidget(QWidget):
    """Crisp custom-painted Fluent vector shield emblem for the header bar."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(34, 34)
        self.setStyleSheet("background: transparent;")

    def paintEvent(self, event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Rounded dark glass icon backing
        bg = QLinearGradient(0, 0, 34, 34)
        bg.setColorAt(0.0, QColor("#18324A"))
        bg.setColorAt(1.0, QColor("#102233"))
        p.setBrush(bg)
        p.setPen(QPen(QColor(96, 205, 255, 100), 1.1))
        p.drawRoundedRect(QRectF(1.0, 1.0, 32.0, 32.0), 9.0, 9.0)

        # Crisp vector shield silhouette
        shield = QPainterPath()
        shield.moveTo(17.0, 6.2)
        shield.lineTo(25.2, 9.4)
        shield.lineTo(25.2, 16.5)
        shield.cubicTo(25.2, 22.0, 21.4, 25.6, 17.0, 27.6)
        shield.cubicTo(12.6, 25.6, 8.8, 22.0, 8.8, 16.5)
        shield.lineTo(8.8, 9.4)
        shield.closeSubpath()

        s_grad = QLinearGradient(17.0, 6.0, 17.0, 27.5)
        s_grad.setColorAt(0.0, QColor("#60CDFF"))
        s_grad.setColorAt(1.0, QColor("#0078D4"))
        p.setBrush(s_grad)
        p.setPen(QPen(QColor(255, 255, 255, 110), 0.9))
        p.drawPath(shield)

        # Inner subtle chevron / lock spark
        bolt = QPainterPath()
        bolt.moveTo(18.4, 11.4)
        bolt.lineTo(14.4, 17.3)
        bolt.lineTo(17.2, 17.3)
        bolt.lineTo(15.6, 22.4)
        bolt.lineTo(19.8, 16.2)
        bolt.lineTo(17.0, 16.2)
        bolt.closeSubpath()
        p.setBrush(QColor("#FFFFFF"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPath(bolt)


class HeroCardFrame(QFrame):
    """Elevated Fluent Hero card with subtle ambient radial glow behind the power button."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self._mode = "disconnected"  # "disconnected" | "connecting" | "connected"

    def set_ambient_mode(self, mode: str) -> None:
        if self._mode != mode:
            self._mode = mode
            self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        clip = QPainterPath()
        clip.addRoundedRect(QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0), 13.0, 13.0)
        p.setClipPath(clip)

        center = QPointF(108.0, self.height() / 2.0)
        radius = 190.0
        grad = QRadialGradient(center, radius)
        if self._mode == "connected":
            grad.setColorAt(0.0, QColor(108, 203, 95, 34))
            grad.setColorAt(0.55, QColor(108, 203, 95, 10))
            grad.setColorAt(1.0, QColor(108, 203, 95, 0))
        elif self._mode == "connecting":
            grad.setColorAt(0.0, QColor(96, 205, 255, 36))
            grad.setColorAt(0.55, QColor(0, 120, 212, 12))
            grad.setColorAt(1.0, QColor(0, 120, 212, 0))
        else:
            grad.setColorAt(0.0, QColor(96, 205, 255, 18))
            grad.setColorAt(1.0, QColor(96, 205, 255, 0))

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(grad)
        p.drawEllipse(center, radius, radius)


class FluentToggleSwitch(QWidget):
    """Smoothly animated Windows 11 Fluent pill toggle switch with label."""

    toggled = pyqtSignal(bool)

    def __init__(self, text: str, checked: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._checked = checked
        self._pos = 1.0 if checked else 0.0
        self._hovered = False

        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet("background: transparent;")
        self.setMinimumHeight(26)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(10)

        self._pill_placeholder = QWidget()
        self._pill_placeholder.setFixedSize(40, 22)
        self._pill_placeholder.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        self._label = QLabel(text)
        self._label.setStyleSheet("color: #E2E2EA; font-weight: 500; font-size: 12.5px; background: transparent;")
        self._label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        layout.addWidget(self._pill_placeholder)
        layout.addWidget(self._label, 1)

        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._animate)

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, checked: bool) -> None:
        checked = bool(checked)
        if self._checked == checked:
            return
        self._checked = checked
        if not self._timer.isActive():
            self._timer.start()
        if not self.signalsBlocked():
            self.toggled.emit(self._checked)

    def _animate(self) -> None:
        target = 1.0 if self._checked else 0.0
        diff = target - self._pos
        if abs(diff) < 0.015:
            self._pos = target
            self._timer.stop()
        else:
            self._pos += diff * 0.28
        self.update()

    def enterEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
            self.setChecked(not self._checked)
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        pill_rect = self._pill_placeholder.geometry()
        r = QRectF(pill_rect.x() + 1.0, pill_rect.y() + 1.0, 38.0, 20.0)

        off_bg = QColor(255, 255, 255, 22 if self._hovered else 14)
        on_bg = QColor("#1685DC") if self._hovered else QColor("#0078D4")
        bg = _lerp_color(off_bg, on_bg, self._pos)

        off_border = QColor(255, 255, 255, 90 if self._hovered else 65)
        on_border = QColor("#60CDFF")
        border = _lerp_color(off_border, on_border, self._pos)

        p.setBrush(bg)
        p.setPen(QPen(border, 1.2))
        p.drawRoundedRect(r, 10.0, 10.0)

        # Sliding circular thumb
        thumb_r = 6.5 + (0.6 if self._hovered else 0.0)
        min_cx = r.left() + 10.0
        max_cx = r.right() - 10.0
        cx = _lerp(min_cx, max_cx, self._pos)
        cy = r.center().y()

        thumb_col = _lerp_color(QColor("#C8C8D2"), QColor("#FFFFFF"), self._pos)
        p.setBrush(thumb_col)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(cx, cy), thumb_r, thumb_r)


class AnimatedConnectButton(QPushButton):
    """Fluent circular connect button with spinning blue arc and emerald glow."""

    STATE_DISCONNECTED = "disconnected"
    STATE_CONNECTING = "connecting"
    STATE_CONNECTED = "connected"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = self.STATE_DISCONNECTED
        self._phase = 0.0
        self._spin_angle = 0.0  # Degrees for smooth 60 FPS rotating blue ring
        self._green_blend = 0.0  # Smooth 0.0 -> 1.0 transition into emerald connected state
        self._press_scale = 1.0  # Smooth tactile press feedback (1.0 -> 0.965, Emil Kowalski rule)
        self._confirm_wave = 1.0  # One-shot emerald confirmation pulse on connect (0.0 -> 1.0)
        self._hovered = False
        self._pressed = False

        self.setFixedSize(172, 172)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlat(True)

        self._timer = QTimer(self)
        self._timer.setInterval(45)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    @property
    def state(self) -> str:
        return self._state

    def set_state(self, state: str) -> None:
        prev = self._state
        self._state = state
        if state == self.STATE_CONNECTED and prev != self.STATE_CONNECTED:
            self._confirm_wave = 0.0  # Trigger one-shot confirmation wave
        if state == self.STATE_CONNECTING:
            self._timer.setInterval(16)  # Crisp 60 FPS spinning blue ring
        elif state == self.STATE_CONNECTED:
            self._timer.setInterval(20)  # Smooth green transition + confirmation wave
        else:
            self._timer.setInterval(25)
        self.update()

    def _tick(self) -> None:
        needs_repaint = False

        # Smooth tactile press/release scale (asymmetric: responsive press, snappy release)
        target_scale = 0.962 if self._pressed else 1.0
        if abs(self._press_scale - target_scale) > 0.002:
            rate = 0.28 if self._pressed else 0.34
            self._press_scale += (target_scale - self._press_scale) * rate
            needs_repaint = True
        else:
            self._press_scale = target_scale

        # Smooth one-shot emerald confirmation pulse (ease-out over ~400ms)
        if self._confirm_wave < 1.0:
            self._confirm_wave = min(1.0, self._confirm_wave + 0.048)
            needs_repaint = True

        # Smoothly blend color toward emerald green when connected, back to 0 when not
        target_blend = 1.0 if self._state == self.STATE_CONNECTED else 0.0
        if abs(self._green_blend - target_blend) > 0.01:
            self._green_blend += (target_blend - self._green_blend) * 0.16
            needs_repaint = True
        else:
            self._green_blend = target_blend

        if self._state == self.STATE_CONNECTING:
            self._spin_angle = (self._spin_angle - 6.5) % 360.0
            self._phase = (self._phase + 0.08) % (2.0 * math.pi)
            needs_repaint = True
        elif self._state == self.STATE_CONNECTED:
            self._phase = (self._phase + 0.04) % (2.0 * math.pi)
            needs_repaint = True
        elif self._hovered:
            self._phase = (self._phase + 0.04) % (2.0 * math.pi)
            needs_repaint = True

        if needs_repaint:
            self.update()

    def enterEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = False
        self._pressed = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        self._pressed = True
        self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        self._pressed = False
        self.update()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = self.width(), self.height()
        center = QPointF(w / 2.0, h / 2.0)
        core_radius = 57.0 * self._press_scale

        # Smoothly interpolated palette (Fluent Blue <-> Emerald Green)
        blue_accent = QColor("#60CDFF") if (self._hovered or self._state == self.STATE_CONNECTING) else QColor("#0078D4")
        green_accent = QColor("#6CCB5F")
        accent = _lerp_color(blue_accent, green_accent, self._green_blend)

        idle_top = QColor("#33333A") if self._hovered else QColor("#2B2B31")
        idle_bot = QColor("#212126")
        conn_top = QColor("#1D7044")
        conn_bot = QColor("#11452A")
        fill_top = _lerp_color(idle_top, conn_top, self._green_blend)
        fill_bot = _lerp_color(idle_bot, conn_bot, self._green_blend)

        if self._state == self.STATE_CONNECTED:
            label_text = "BAĞLANTIYI KES"
        elif self._state == self.STATE_CONNECTING:
            label_text = "BAĞLANIYOR..."
        else:
            label_text = "BAĞLAN"

        # 1) Outer Ambient Glow / Spinning Comet Ring
        if self._state == self.STATE_CONNECTING:
            # Subtle ambient blue glow
            glow_r = core_radius + 18.0
            grad = QRadialGradient(center, glow_r)
            grad.setColorAt(0.55, QColor(96, 205, 255, 65))
            grad.setColorAt(1.0, QColor(96, 205, 255, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(grad)
            painter.drawEllipse(center, glow_r, glow_r)

            # Rotating glowing blue comet ring around the button!
            ring_r = core_radius + 8.0
            ring_rect = QRectF(center.x() - ring_r, center.y() - ring_r, ring_r * 2, ring_r * 2)
            # Faint static track
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(96, 205, 255, 38), 3.4))
            painter.drawEllipse(ring_rect)

            # Conical gradient rotating arc
            conical = QConicalGradient(center, self._spin_angle)
            conical.setColorAt(0.0, QColor(96, 205, 255, 255))
            conical.setColorAt(0.28, QColor(0, 120, 212, 220))
            conical.setColorAt(0.65, QColor(96, 205, 255, 0))
            conical.setColorAt(1.0, QColor(96, 205, 255, 0))
            spin_pen = QPen(conical, 4.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(spin_pen)
            painter.drawArc(ring_rect, int(self._spin_angle * 16), 210 * 16)

        elif self._green_blend > 0.05:
            # Soft breathing emerald halo
            breathe = 4.5 * math.sin(self._phase)
            halo_r = core_radius + 17.0 + breathe
            grad = QRadialGradient(center, halo_r)
            grad.setColorAt(0.52, QColor(108, 203, 95, int(95 * self._green_blend)))
            grad.setColorAt(1.0, QColor(108, 203, 95, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(grad)
            painter.drawEllipse(center, halo_r, halo_r)

            # Crisp secondary emerald ring
            outer_r = core_radius + 7.5 + (breathe * 0.35)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(108, 203, 95, int(110 * self._green_blend)), 1.8))
            painter.drawEllipse(center, outer_r, outer_r)

            # One-shot ease-out emerald confirmation wave on connect
            if self._confirm_wave < 1.0:
                eased = 1.0 - (1.0 - self._confirm_wave) ** 3  # Strong cubic ease-out
                wave_r = core_radius + 4.0 + eased * 26.0
                wave_alpha = int(200 * (1.0 - eased))
                painter.setPen(QPen(QColor(108, 203, 95, max(0, wave_alpha)), 2.8))
                painter.drawEllipse(center, wave_r, wave_r)
        else:
            halo_r = core_radius + (14.0 if self._hovered else 8.0)
            grad = QRadialGradient(center, halo_r)
            grad.setColorAt(0.55, QColor(96, 205, 255, 78 if self._hovered else 36))
            grad.setColorAt(1.0, QColor(96, 205, 255, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(grad)
            painter.drawEllipse(center, halo_r, halo_r)

        # 2) Core Fluent Glass Circle
        bg_grad = QLinearGradient(
            center.x(), center.y() - core_radius, center.x(), center.y() + core_radius
        )
        bg_grad.setColorAt(0.0, fill_top)
        bg_grad.setColorAt(1.0, fill_bot)
        painter.setBrush(bg_grad)
        painter.setPen(QPen(accent, 2.4))
        painter.drawEllipse(center, core_radius, core_radius)

        # Inner specular rim
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(255, 255, 255, 28), 1.0))
        painter.drawEllipse(center, core_radius - 2.6, core_radius - 2.6)

        # 3) Power Icon
        icon_pen = QPen(QColor("#FFFFFF"), 3.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(icon_pen)
        arc_r = 15.0
        arc_center = QPointF(center.x(), center.y() - 10.0)
        arc_rect = QRectF(
            arc_center.x() - arc_r,
            arc_center.y() - arc_r,
            arc_r * 2,
            arc_r * 2,
        )
        painter.drawArc(arc_rect, 130 * 16, 280 * 16)
        painter.drawLine(
            QPointF(arc_center.x(), arc_center.y() - arc_r - 3.0),
            QPointF(arc_center.x(), arc_center.y() - 2.0),
        )

        # 4) Label
        font = QFont("Segoe UI", 8, QFont.Weight.Bold)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.5)
        painter.setFont(font)
        painter.setPen(QColor("#F8FAFC"))
        text_rect = QRectF(center.x() - 52, center.y() + 14, 104, 22)
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, label_text)


class ServerListItemWidget(QWidget):
    """Fluent NavigationView-style server card with green active-tunnel highlight."""

    def __init__(
        self,
        profile: ServerProfile,
        is_selected: bool = False,
        is_connected: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setMinimumHeight(58)
        self._is_selected = is_selected
        self._is_connected = is_connected

        outer = QHBoxLayout(self)
        outer.setContentsMargins(6, 7, 10, 7)
        outer.setSpacing(10)

        # Fluent vertical indicator pill (Emerald when connected, Sky Blue when selected)
        self._indicator = QFrame()
        self._indicator.setFixedSize(4, 34)
        outer.addWidget(self._indicator)

        content = QVBoxLayout()
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(5)

        top_row = QHBoxLayout()
        top_row.setSpacing(6)

        proto_badge = QLabel(profile.protocol.upper())
        proto_low = profile.protocol.lower()
        if proto_low == "vless":
            proto_color = "#60CDFF"
        elif proto_low == "trojan":
            proto_color = "#F59E0B"
        else:
            proto_color = "#C084FC"
        proto_badge.setStyleSheet(
            f"background-color: #1F1F24; color: {proto_color}; border: 1px solid {proto_color};"
            "border-radius: 4px; padding: 1px 5px; font-size: 10px; font-weight: 700;"
        )

        self._name_label = QLabel(profile.name)
        self._name_label.setStyleSheet("color: #FFFFFF; font-weight: 600; font-size: 13px; background: transparent;")

        self._active_pill = QLabel("● AKTİF")
        self._active_pill.setStyleSheet(
            "background-color: #163C2B; color: #6CCB5F; border: 1px solid #6CCB5F;"
            "border-radius: 4px; padding: 1px 5px; font-size: 9.5px; font-weight: 800;"
        )
        self._active_pill.setVisible(is_connected)

        self._latency_label = QLabel()
        self.set_latency(profile.latency_ms)

        top_row.addWidget(proto_badge)
        top_row.addWidget(self._name_label, 1)
        top_row.addWidget(self._active_pill)
        top_row.addWidget(self._latency_label)

        sni_text = profile.sni or "-"
        meta_label = QLabel(
            f"{profile.address}:{profile.port}  •  {profile.network.upper()}/{profile.security.upper()}  •  SNI: {sni_text}"
        )
        meta_label.setStyleSheet("color: #9E9EA8; font-size: 11.5px; background: transparent;")

        content.addLayout(top_row)
        content.addWidget(meta_label)
        outer.addLayout(content, 1)

        self._apply_visual_state()

    def set_selected(self, selected: bool) -> None:
        self._is_selected = selected
        self._apply_visual_state()

    def set_connected(self, connected: bool) -> None:
        """Highlight this card in emerald green when its tunnel is currently live."""
        self._is_connected = connected
        self._active_pill.setVisible(connected)
        self._apply_visual_state()

    def _apply_visual_state(self) -> None:
        if self._is_connected:
            self._indicator.setStyleSheet("background-color: #6CCB5F; border-radius: 2px;")
            self.setStyleSheet(
                "ServerListItemWidget { background-color: rgba(22, 60, 43, 125); "
                "border: 1px solid #45A852; border-radius: 6px; }"
            )
            self._name_label.setStyleSheet(
                "color: #A7F3B5; font-weight: 700; font-size: 13px; background: transparent;"
            )
        elif self._is_selected:
            self._indicator.setStyleSheet("background-color: #60CDFF; border-radius: 2px;")
            self.setStyleSheet("ServerListItemWidget { background: transparent; border: none; }")
            self._name_label.setStyleSheet(
                "color: #FFFFFF; font-weight: 600; font-size: 13px; background: transparent;"
            )
        else:
            self._indicator.setStyleSheet("background-color: transparent; border-radius: 2px;")
            self.setStyleSheet("ServerListItemWidget { background: transparent; border: none; }")
            self._name_label.setStyleSheet(
                "color: #E4E4EC; font-weight: 600; font-size: 13px; background: transparent;"
            )

    def set_latency(
        self,
        latency_ms: int | None,
        *,
        sample_count: int = 0,
        last_ms: int | None = None,
        min_ms: int | None = None,
    ) -> None:
        """Update the latency badge in-place showing current + session average."""
        if latency_ms is None:
            self._latency_label.setText("-- ms")
            self._latency_label.setToolTip("Henüz gecikme ölçülmedi")
            self._latency_label.setStyleSheet(
                "background-color: #1F1F24; color: #7C7C88; border-radius: 4px;"
                "padding: 1px 6px; font-size: 11px; font-weight: 600;"
            )
        elif latency_ms < 0:
            self._latency_label.setText("Hata")
            self._latency_label.setToolTip("Sunucu son ölçümde yanıt vermedi")
            self._latency_label.setStyleSheet(
                "background-color: #3A2226; color: #FF99A4; border-radius: 4px;"
                "padding: 1px 6px; font-size: 11px; font-weight: 700;"
            )
        else:
            if latency_ms < 120:
                lat_fg, lat_bg = "#6CCB5F", "#163C2B"
            elif latency_ms < 300:
                lat_fg, lat_bg = "#FCE100", "#3D3210"
            else:
                lat_fg, lat_bg = "#FF99A4", "#3A2226"
            if sample_count > 1 and last_ms is not None:
                self._latency_label.setText(f"{last_ms} ms (ort {latency_ms})")
            else:
                self._latency_label.setText(f"{latency_ms} ms")
            if sample_count > 0 and last_ms is not None and min_ms is not None:
                self._latency_label.setToolTip(
                    f"Anlık: {last_ms} ms • Ortalama: {latency_ms} ms ({sample_count} ölçüm) • En düşük: {min_ms} ms"
                )
            else:
                self._latency_label.setToolTip(f"Gecikme: {latency_ms} ms")
            self._latency_label.setStyleSheet(
                f"background-color: {lat_bg}; color: {lat_fg}; border-radius: 4px;"
                "padding: 1px 6px; font-size: 11px; font-weight: 700;"
            )
