"""ClassEndTool — 极简屏幕顶端平滑进度条提醒。
全黑底、系统主题色进度。鼠标穿透；从 100% 平滑递减至 0%，倒计时结束后隐藏。
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QPainter
from PySide6.QtWidgets import QApplication, QWidget

# ══════════════════════════════════════════════════════════════════════════════
# 1. 配置区
# ══════════════════════════════════════════════════════════════════════════════

CLASS_END_TIMES = [
    "07:25",
    "08:40", "09:30", "10:20", "11:15", "12:05",
    "14:45", "15:30", "16:20", "17:15",
    "19:20", "19:45", "20:30", "21:20", "22:25",
]

BAR_HEIGHT = 3           # 进度条粗细
ANIM_MS = 300            # 淡入淡出时间
FPS = 60                 # 刷新率，60帧绝对平滑


# ══════════════════════════════════════════════════════════════════════════════
# 2. 获取系统主题色（纯 Windows 注册表读取）
# ══════════════════════════════════════════════════════════════════════════════

def get_system_accent_color() -> QColor:
    """读取 Windows 系统主题色（强调色）。"""
    if sys.platform == "win32":
        try:
            import winreg
            # 打开注册表路径：HKEY_CURRENT_USER\Software\Microsoft\Windows\DWM
            registry = winreg.ConnectRegistry(None, winreg.HKEY_CURRENT_USER)
            key = winreg.OpenKey(registry, r"Software\Microsoft\Windows\DWM")
            value, _ = winreg.QueryValueEx(key, "ColorizationColor")
            winreg.CloseKey(key)
            
            # 系统返回的值格式为 0xAABBGGRR
            r = (value >> 0) & 0xFF
            g = (value >> 8) & 0xFF
            b = (value >> 16) & 0xFF
            return QColor(r, g, b)
        except Exception:
            pass
    
    # 如果不是 Windows 或读取失败，返回默认的 Windows 蓝
    return QColor(0, 120, 215)


# ══════════════════════════════════════════════════════════════════════════════
# 3. 纯手写平滑进度条（黑底，系统色进度）
# ══════════════════════════════════════════════════════════════════════════════

class SmoothProgressBar(QWidget):
    """通过 QPainter 直接绘制，不受任何 UI 库控件限制，绝对平滑。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._progress = 1.0  # 进度值 0.0 ~ 1.0
        
        # 背景保持纯黑（如果需要透明可自行加 Alpha 参数）
        self._bg_color = QColor(0, 0, 0) 
        
        # ★ 使用系统主题色替换原来的白色 ★
        self._fg_color = get_system_accent_color() 

    def setProgress(self, progress: float):
        # 限制在 0.0 到 1.0 之间
        self._progress = max(0.0, min(1.0, progress))
        self.update() # 触发重绘

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)

        # 1. 绘制黑色背景铺满
        painter.setBrush(self._bg_color)
        painter.drawRect(self.rect())

        # 2. 绘制系统色进度条
        if self._progress > 0:
            painter.setBrush(self._fg_color)
            # 计算当前进度的实际像素宽度
            width = int(self.width() * self._progress)
            painter.drawRect(0, 0, width, self.height())


# ══════════════════════════════════════════════════════════════════════════════
# 4. 顶层悬浮窗口
# ══════════════════════════════════════════════════════════════════════════════

class TopProgressWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._init_window()
        self._init_content()

    def _init_window(self) -> None:
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        
        # 鼠标穿透
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

        screen = QGuiApplication.primaryScreen()
        if screen:
            geo = screen.geometry()
            self.setGeometry(geo.x(), geo.y(), geo.width(), BAR_HEIGHT)
        else:
            self.setFixedSize(1920, BAR_HEIGHT)

    def _init_content(self) -> None:
        self.progress_bar = SmoothProgressBar(self)
        self.progress_bar.setGeometry(0, 0, self.width(), self.height())

    def show_with_anim(self) -> None:
        if self.isVisible():
            self.raise_()
            return
        self.setWindowOpacity(0.0)
        self.show()
        self._anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._anim.setDuration(ANIM_MS)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.start()

    def hide_with_anim(self) -> None:
        if not self.isVisible():
            return
        self._anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._anim.setDuration(ANIM_MS)
        self._anim.setStartValue(self.windowOpacity())
        self._anim.setEndValue(0.0)
        self._anim.setEasingCurve(QEasingCurve.Type.InCubic)
        self._anim.finished.connect(self.hide)
        self._anim.start()


# ══════════════════════════════════════════════════════════════════════════════
# 5. 后台时间调度器
# ══════════════════════════════════════════════════════════════════════════════

class TimeScheduler(QWidget):
    def __init__(self, advance_seconds: int, offset_seconds: int = 0) -> None:
        super().__init__()
        self.advance_seconds = advance_seconds
        
        today = datetime.now().date()
        self.end_datetimes = [
            datetime.combine(today, datetime.strptime(t, "%H:%M").time()) + timedelta(seconds=offset_seconds)
            for t in CLASS_END_TIMES
        ]

        self.window = TopProgressWindow()
        self._is_showing = False
        self._active_end_time = None

        self.render_timer = QTimer(self)
        self.render_timer.setInterval(int(1000 / FPS)) 
        self.render_timer.timeout.connect(self._on_render)
        self.render_timer.start()

    def _on_render(self) -> None:
        now = datetime.now()

        if not self._is_showing:
            for end_time in self.end_datetimes:
                delta = (end_time - now).total_seconds()
                if 0 < delta <= self.advance_seconds:
                    self._active_end_time = end_time
                    self._is_showing = True
                    self.window.show_with_anim()
                    break
        
        if self._is_showing and self._active_end_time:
            remaining = (self._active_end_time - now).total_seconds()
            
            if remaining > 0:
                progress = remaining / self.advance_seconds
                self.window.progress_bar.setProgress(progress)
            else:
                self.window.hide_with_anim()
                self._is_showing = False
                self._active_end_time = None


# ══════════════════════════════════════════════════════════════════════════════
# 6. 程序入口
# ══════════════════════════════════════════════════════════════════════════════

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="极简屏幕顶端平滑进度条")
    parser.add_argument(
        "--time", type=int, default=60, metavar="SECONDS", 
        help="提前多少秒显示进度条 (默认: 60)"
    )
    parser.add_argument(
        "--offset", type=int, default=0, metavar="SECONDS", 
        help="时间偏移(秒)。正数代表推迟(如30)，负数代表提前(如-30)。"
    )
    return parser.parse_args()

def main() -> None:
    args = parse_args()
    if args.time <= 0:
        sys.exit(1)

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    scheduler = TimeScheduler(args.time, args.offset)
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
