"""ClassEndTool — 基于 PySide6 + QFluentWidgets 的下课倒计时横幅。

启动后静默运行，检测到距离下课时间点小于 --time 秒时，在屏幕顶部显示进度条。
倒计时结束（下课）后，进度条自动隐藏。
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    ProgressBar,
    SubtitleLabel,
    Theme,
    isDarkTheme,
    setTheme,
    setThemeColor,
)
from qframelesswindow.utils import getSystemAccentColor

# ══════════════════════════════════════════════════════════════════════════════
# 1. 配置区 —— 在此修改全天的下课时间点
# ══════════════════════════════════════════════════════════════════════════════

# 请确保时间格式为 "HH:MM" (24小时制)
CLASS_END_TIMES = [
    "08:45",
    "09:35",
    "10:35",
    "11:25",
    "14:30",
    "15:20",
    "16:10",
    "17:00",
]

WINDOW_WIDTH = 400       # 进度条横幅的宽度
MARGIN_TOP = 20          # 距离屏幕顶部的像素距离
ANIM_MS = 300            # 显示/隐藏动画的持续时间 (毫秒)

# ══════════════════════════════════════════════════════════════════════════════
# 2. UI 界面 —— 顶部进度条横幅
# ══════════════════════════════════════════════════════════════════════════════

class TopProgressWindow(QWidget):
    """屏幕顶部居中的倒计时进度条横幅。"""

    def __init__(self) -> None:
        super().__init__()
        self._init_window()
        self._init_content()
        self._apply_style()

    def _init_window(self) -> None:
        # 无边框、工具窗口、始终置顶、不抢占焦点
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setFixedWidth(WINDOW_WIDTH)

        # 主容器（用于绘制圆角和阴影）
        self.container = QFrame(self)
        self.container.setObjectName("container")
        self.container.setAttribute(Qt.WA_StyledBackground, True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 16)  # 为阴影留出空间
        outer.addWidget(self.container)

        shadow = QGraphicsDropShadowEffect(self.container)
        shadow.setBlurRadius(20)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(0, 0, 0, 60))
        self.container.setGraphicsEffect(shadow)

    def _init_content(self) -> None:
        layout = QVBoxLayout(self.container)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)

        # 文字行
        top_row = QHBoxLayout()
        self.title_label = SubtitleLabel("即将下课", self.container)
        self.time_label = BodyLabel("", self.container)
        self.time_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        
        top_row.addWidget(self.title_label)
        top_row.addStretch(1)
        top_row.addWidget(self.time_label)

        # 进度条
        self.progress_bar = ProgressBar(self.container)
        self.progress_bar.setFixedHeight(6)

        layout.addLayout(top_row)
        layout.addWidget(self.progress_bar)

    def _apply_style(self) -> None:
        if isDarkTheme():
            bg, border = "#2B2B2B", "#3A3A3A"
        else:
            bg, border = "#FFFFFF", "#E5E5E5"

        self.container.setStyleSheet(f"""
            #container {{
                background-color: {bg};
                border: 1px solid {border};
                border-radius: 8px;
            }}
        """)

    def update_content(self, remaining: int, total: int) -> None:
        """更新文字和进度条。"""
        # 更新文字
        m, s = divmod(max(0, remaining), 60)
        self.time_label.setText(f"距离下课还有 {m:02d}:{s:02d}")
        
        # 更新进度 (0-100)
        progress = int((1 - (remaining / total)) * 100) if total > 0 else 100
        self.progress_bar.setValue(max(0, min(100, progress)))

    def position_top_center(self) -> None:
        """将窗口移动到主屏幕的顶部居中位置。"""
        screen = QGuiApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            # y 轴减去 16 是因为布局里有 16 的阴影 margin
            self.move(
                geo.x() + (geo.width() - self.width()) // 2,
                geo.y() + MARGIN_TOP - 16
            )

    # ---------- 动画 ----------
    def show_with_anim(self) -> None:
        self.position_top_center()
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
    """负责每秒检测时间，控制窗口显示与隐藏。"""

    def __init__(self, advance_seconds: int) -> None:
        super().__init__()
        self.advance_seconds = advance_seconds
        
        # 解析内置时间点，转为今天的 datetime 对象
        today = datetime.now().date()
        self.end_datetimes = [
            datetime.combine(today, datetime.strptime(t, "%H:%M").time())
            for t in CLASS_END_TIMES
        ]

        self.window = TopProgressWindow()
        self._is_showing = False

        # 启动每秒触发的定时器
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._on_tick)
        self.timer.start(1000)
        
        # 启动立即检查一次
        self._on_tick()

    def _on_tick(self) -> None:
        now = datetime.now()
        
        # 寻找当前是否处于某个下课时间的提前量窗口内
        active_end_time = None
        for end_time in self.end_datetimes:
            # 计算距离下课还有多少秒
            delta = (end_time - now).total_seconds()
            
            # 如果距离下课在 (0, advance_seconds] 秒之间，说明进入了提醒窗口
            if 0 < delta <= self.advance_seconds:
                active_end_time = end_time
                break
            # 如果刚好下课(<=0)，不显示，等待自然隐藏
                
        if active_end_time:
            # 处于提醒区间
            remaining = int((active_end_time - now).total_seconds())
            self.window.update_content(remaining, self.advance_seconds)
            if not self._is_showing:
                self.window.show_with_anim()
                self._is_showing = True
        else:
            # 不在提醒区间
            if self._is_showing:
                self.window.hide_with_anim()
                self._is_showing = False


# ══════════════════════════════════════════════════════════════════════════════
# 4. 程序入口
# ══════════════════════════════════════════════════════════════════════════════

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="课堂下课提醒进度条")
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
    # 关键：即使窗口全部关闭，后台进程也不退出
    app.setQuitOnLastWindowClosed(False)

    # 主题适配
    setTheme(Theme.AUTO)
    if sys.platform in ("win32", "darwin"):
        setThemeColor(getSystemAccentColor(), save=False)

    # 启动调度器 (对象需要在作用域保持存活，防止被 GC 回收)
    scheduler = TimeScheduler(args.time)
    
    sys.exit(app.exec())

if __name__ == "__main__":
    main()