"""ClassEndTool — 极简屏幕顶端平滑进度条提醒。
渐变半透明遮罩，纯白进度。鼠标穿透；进度条从 100% 平滑递减至 0%。
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QLinearGradient, QPainter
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

BAR_HEIGHT = 3           # 白色进度条粗细
MASK_HEIGHT = 10         # 渐变遮罩的总高度（包含进度条）
ANIM_MS = 300            # 淡入淡出时间
FPS = 60                 # 刷新率，60帧绝对平滑


# ══════════════════════════════════════════════════════════════════════════════
# 2. 纯手写平滑进度条（渐变遮罩）
# ══════════════════════════════════════════════════════════════════════════════

class SmoothProgressBar(QWidget):
    """通过 QPainter 直接绘制，背景为向下渐隐的黑色遮罩。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._progress = 1.0  # 进度值 0.0 ~ 1.0
        self._fg_color = QColor(255, 255, 255) # 进度白

    def setProgress(self, progress: float):
        # 限制在 0.0 到 1.0 之间
        self._progress = max(0.0, min(1.0, progress))
        self.update() # 触发重绘

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)

        # 1. 绘制向下渐隐的黑色遮罩
        # 从 y=0 到 y=self.height() 进行垂直渐变
        gradient = QLinearGradient(0, 0, 0, self.height())
        # 顶部：黑色，透明度 180 (约 70% 不透明，可根据喜好调整)
        gradient.setColorAt(0.0, QColor(0, 0, 0, 180)) 
        # 底部：黑色，完全透明
        gradient.setColorAt(1.0, QColor(0, 0, 0, 0))
        
        painter.setBrush(gradient)
        painter.drawRect(self.rect())

        # 2. 绘制白色进度条（高度保持为 BAR_HEIGHT）
        if self._progress > 0:
            painter.setBrush(self._fg_color)
            width = int(self.width() * self._progress)
            painter.drawRect(0, 0, width, BAR_HEIGHT)


# ══════════════════════════════════════════════════════════════════════════════
# 3. 顶层悬浮窗口
# ══════════════════════════════════════════════════════════════════════════════

class TopProgressWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._init_window()
        self._init_content()

    def _init_window(self) -> None:
        # 无边框、工具窗口、始终置顶、不抢占焦点
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        
        # 鼠标穿透，不拦截任何鼠标操作
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

        # 铺满屏幕宽度，紧贴顶部
        screen = QGuiApplication.primaryScreen()
        if screen:
            geo = screen.geometry()
            # 窗口总高度直接使用遮罩高度
            self.setGeometry(geo.x(), geo.y(), geo.width(), MASK_HEIGHT)
        else:
            self.setFixedSize(1920, MASK_HEIGHT)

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
# 4. 后台时间调度器（核心平滑逻辑）
# ══════════════════════════════════════════════════════════════════════════════

class TimeScheduler(QWidget):
    def __init__(self, advance_seconds: int, offset_seconds: int = 0) -> None:
        super().__init__()
        self.advance_seconds = advance_seconds
        
        # 解析今天的下课时间，并加上 offset 偏移量
        today = datetime.now().date()
        self.end_datetimes = [
            datetime.combine(today, datetime.strptime(t, "%H:%M").time()) + timedelta(seconds=offset_seconds)
            for t in CLASS_END_TIMES
        ]

        self.window = TopProgressWindow()
        self._is_showing = False
        self._active_end_time = None

        # 高频刷新定时器（约 16ms 一次，实现 60帧 丝滑动画）
        self.render_timer = QTimer(self)
        self.render_timer.setInterval(int(1000 / FPS)) 
        self.render_timer.timeout.connect(self._on_render)
        self.render_timer.start()

    def _on_render(self) -> None:
        now = datetime.now()

        # 如果当前没有处于提醒区间，寻找是否进入了新的区间
        if not self._is_showing:
            for end_time in self.end_datetimes:
                delta = (end_time - now).total_seconds()
                if 0 < delta <= self.advance_seconds:
                    self._active_end_time = end_time
                    self._is_showing = True
                    self.window.show_with_anim()
                    break
        
        # 如果正处于提醒区间
        if self._is_showing and self._active_end_time:
            remaining = (self._active_end_time - now).total_seconds()
            
            if remaining > 0:
                # 计算进度：从 1.0 (100%) 平滑递减到 0.0 (0%)
                progress = remaining / self.advance_seconds
                self.window.progress_bar.setProgress(progress)
            else:
                # 倒计时结束，隐藏窗口并重置状态
                self.window.hide_with_anim()
                self._is_showing = False
                self._active_end_time = None


# ══════════════════════════════════════════════════════════════════════════════
# 5. 程序入口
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
