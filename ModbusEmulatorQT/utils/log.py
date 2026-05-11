import threading
import os
import datetime

from PyQt5.QtCore import QObject, pyqtSignal


# ---------------------------------------------------------
# 信号类 (解决 Qt 跨线程更新 UI 的问题)
# ---------------------------------------------------------
class GUISignals(QObject):
    log_msg = pyqtSignal(str)
    register_updated = pyqtSignal()  # 新增：通知 UI 立即刷新表格


# ---------------------------------------------------------
# 日志系统
# ---------------------------------------------------------
class LogSystem:
    def __init__(self, log_dir="logs", gui_signals: GUISignals = None):
        self.log_dir = log_dir
        self.gui_signals = gui_signals
        timestamp_hour = datetime.datetime.now().strftime("%Y-%m-%d_%H")
        timelog_dir = os.path.join(log_dir, timestamp_hour)
        os.makedirs(timelog_dir, exist_ok=True)

        self.master_log_file = os.path.join(
            timelog_dir, f"HostData_{timestamp_hour}.log"
        )
        self.slave_log_file = os.path.join(
            timelog_dir, f"SlaveData_{timestamp_hour}.log"
        )

        open(self.master_log_file, "a", encoding="utf-8").close()
        open(self.slave_log_file, "a", encoding="utf-8").close()
        self._lock = threading.Lock()

    def _write(self, filepath, text):
        with self._lock:
            with open(filepath, "a", encoding="utf-8") as f:
                f.write(text + "\n")

    def print_terminal(self, msg: str):
        print(msg)
        if self.gui_signals:
            self.gui_signals.log_msg.emit(msg)

    def log_master_frame(self, raw_bytes: bytes, parsed=None, port=None, slave_id=None):
        ts = datetime.datetime.now().strftime("[%H:%M:%S]")
        hex_str = raw_bytes.hex(" ").upper()
        port_info = f"[{port}]" if port else ""
        slave_id_info = f"[ID:{slave_id}]" if slave_id else ""

        text = f"⬇️ {ts} {port_info}{slave_id_info} RX: {hex_str}"
        if parsed:
            text += f"  | 解析: {parsed}"

        self.print_terminal(text)
        self._write(self.master_log_file, text)

    def log_slave_frame(self, raw_bytes: bytes, port=None, slave_id=None):
        ts = datetime.datetime.now().strftime("[%H:%M:%S]")
        hex_str = raw_bytes.hex(" ").upper()
        port_info = f"[{port}]" if port else ""
        slave_id_info = f"[ID:{slave_id}]" if slave_id else ""

        text = f"⬆️ {ts} {port_info}{slave_id_info} TX: {hex_str}"
        self.print_terminal(text)
        self._write(self.slave_log_file, text)

    def log_event(self, msg: str):
        ts = datetime.datetime.now().strftime("[%H:%M:%S]")
        text = f"✅ {ts} [事件] {msg}"
        self.print_terminal(text)
        self._write(self.master_log_file, text)
        self._write(self.slave_log_file, text)
