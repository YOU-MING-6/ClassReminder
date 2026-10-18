"""ClassEndTool — 极简屏幕顶端进度条提醒。

启动后静默运行，检测到距离下课时间点小于 --time 秒时，在屏幕最顶端显示一根进度条。
倒计时结束后，进度条自动隐藏。
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QWidget
from qfluentwidgets import (
    ProgressBar,
    Theme,
    setTheme,
    setThemeColor,
)
from qframelesswindow.utils import getSystemAccentColor

# ══════════════════════════════════════════════════════════════════════════════
# 1. 配置区 —— 在此修改全天的下课时间点
# ══════════════════════════════════════════════════════════════════════════════

# 请确保时间格式为 "HH:MM" (24小时制)
CLASS_END_TIMES = [
    "15:30",
    "15:34",
    "15:38",
]

BAR_HEIGHT = 4           # 进度条线的粗细（像素）
ANIM_MS = 300            # 显示/隐藏动画的持续时间 (毫秒)

# ══════════════════════════════════════════════════════════════════════════════
# 2. UI 界面 —— 纯进度条细线
# ══════════════════════════════════════════════════════════════════════════════

class TopProgressBar(QWidget):
    """紧贴屏幕顶端的极简进度条。"""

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

        # 获取主屏幕尺寸，铺满整个屏幕宽度，紧贴顶部
        screen = QGuiApplication.primaryScreen()
        if screen:
            geo = screen.geometry()
            self.setGeometry(geo.x(), geo.y(), geo.width(), BAR_HEIGHT)
        else:
            self.setFixedSize(1920, BAR_HEIGHT)

    def _init_content(self) -> None:
        # 直接使用 QFluentWidgets 的进度条，使其铺满整个窗口
        self.progress_bar = ProgressBar(self)
        self.progress_bar.setGeometry(0, 0, self.width(), self.height())
        self.progress_bar.setValue(0)

    def update_content(self, remaining: int, total: int) -> None:
        """更新进度 (0-100)"""
        progress = int((1 - (remaining / total)) * 100) if total > 0 else 100
        self.progress_bar.setValue(max(0, min(100, progress)))

    # ---------- 动画 ----------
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
# 3. 控制器 —— 后台时间调度与逻辑
# ══════════════════════════════════════════════════════════════════════════════

class TimeScheduler(QWidget):
    """负责每秒检测时间，控制进度条显示与隐藏。"""

    def __init__(self, advance_seconds: int) -> None:
        super().__init__()
        self.advance_seconds = advance_seconds
        
        # 解析内置时间点
        today = datetime.now().date()
        self.end_datetimes = [
            datetime.combine(today, datetime.strptime(t, "%H:%M").time())
            for t in CLASS_END_TIMES
        ]

        self.progress_window = TopProgressBar()
        self._is_showing = False

        # 启动每秒触发的定时器
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._on_tick)
        self.timer.start(1000)
        
        self._on_tick()

    def _on_tick(self) -> None:
        now = datetime.now()
        
        active_end_time = None
        for end_time in self.end_datetimes:
            delta = (end_time - now).total_seconds()
            if 0 < delta <= self.advance_seconds:
                active_end_time = end_time
                break
                
        if active_end_time:
            remaining = int((active_end_time - now).total_seconds())
            self.progress_window.update_content(remaining, self.advance_seconds)
            if not self._is_showing:
                self.progress_window.show_with_anim()
                self._is_showing = True
        else:
            if self._is_showing:
                self.progress_window.hide_with_anim()
                self._is_showing = False


# ══════════════════════════════════════════════════════════════════════════════
# 4. 程序入口
# ══════════════════════════════════════════════════════════════════════════════

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="极简屏幕顶端进度条提醒")
    parser.add_argument(
        "--time",
        type=int,
        default=60,
        metavar="SECONDS",
        help="提前多少秒显示进度条 (默认: 60)",
    )
    return parser.parse_args()

def main() -> None:
    args = parse_args()
    if args.time <= 0:
        print("错误：--time 必须为大于 0 的整数", file=sys.stderr)
        sys.exit(1)

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False) # 后台静默运行

    setTheme(Theme.AUTO)
    if sys.platform in ("win32", "darwin"):
        setThemeColor(getSystemAccentColor(), save=False)

    scheduler = TimeScheduler(args.time)
    
    sys.exit(app.exec())

if __name__ == "__main__":
    main()