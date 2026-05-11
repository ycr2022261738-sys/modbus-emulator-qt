from PyQt5.QtWidgets import (
    QGroupBox,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QComboBox,
    QPushButton,
    QLineEdit,
)
from PyQt5.QtCore import Qt

from utils.helpers import get_available_ports


class ConfigPanel(QGroupBox):
    """顶部配置面板：模式、串口/TCP参数、从站ID、寄存器类型、启动按钮"""

    def __init__(self, parent=None):
        super().__init__("串口配置与控制", parent)
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 15, 10, 10)
        layout.setSpacing(5)

        # ---- 第一行 ----
        row1 = QHBoxLayout()

        row1.addWidget(QLabel("模式:"))
        self.cb_mode = QComboBox()
        self.cb_mode.addItems(["Modbus RTU", "Modbus TCP"])
        row1.addWidget(self.cb_mode)
        row1.addSpacing(10)

        self.lbl_port_ip = QLabel("串口:")
        row1.addWidget(self.lbl_port_ip)

        self.cb_port = QComboBox()
        self.cb_port.setMinimumWidth(10)
        row1.addWidget(self.cb_port)

        self.le_ip = QLineEdit("192.168.1.200")
        self.le_ip.setMinimumWidth(100)
        self.le_ip.setVisible(False)
        row1.addWidget(self.le_ip)

        self.btn_refresh = QPushButton("刷新串口")
        self.btn_refresh.clicked.connect(self._refresh_ports)
        row1.addWidget(self.btn_refresh)
        row1.addSpacing(10)

        row1.addWidget(QLabel("从站ID:"))
        self.cb_slave = QComboBox()
        self.cb_slave.addItems(["All"] + [str(i) for i in range(1, 17)])
        row1.addWidget(self.cb_slave)
        row1.addSpacing(10)

        row1.addWidget(QLabel("功能码:"))
        self.cb_reg_type = QComboBox()
        self.cb_reg_type.addItem("线圈 (01)", "coils")
        self.cb_reg_type.addItem("离散输入 (02)", "discrete_inputs")
        self.cb_reg_type.addItem("保持寄存器 (03)", "holding_registers")
        self.cb_reg_type.addItem("输入寄存器 (04)", "input_registers")
        self.cb_reg_type.setCurrentText("保持寄存器 (03)")
        row1.addWidget(self.cb_reg_type)
        row1.addSpacing(10)

        self.btn_start = QPushButton("启动模拟器")
        self.btn_start.setStyleSheet(
            "background-color: #4CAF50; color: white; font-weight: bold;"
        )
        self.btn_start.setMinimumHeight(30)
        self.btn_start.setMaximumWidth(150)
        row1.addWidget(self.btn_start)

        row1.addStretch()
        layout.addLayout(row1)

        # ---- 第二行 ----
        row2 = QHBoxLayout()

        self.lbl_baud_port = QLabel("波特率:")
        row2.addWidget(self.lbl_baud_port)

        self.cb_baud = QComboBox()
        self.cb_baud.addItems(
            [
                "1200",
                "2400",
                "4800",
                "9600",
                "14400",
                "19200",
                "38400",
                "57600",
                "115200",
            ]
        )
        self.cb_baud.setCurrentText("9600")
        row2.addWidget(self.cb_baud)

        self.le_tcp_port = QLineEdit("5004")
        self.le_tcp_port.setMaximumWidth(60)
        self.le_tcp_port.setVisible(False)
        row2.addWidget(self.le_tcp_port)
        row2.addSpacing(10)

        self.lbl_parity = QLabel("校验位:")
        row2.addWidget(self.lbl_parity)
        self.cb_parity = QComboBox()
        self.cb_parity.addItems(["无 (None)", "偶 (Even)", "奇 (Odd)"])
        row2.addWidget(self.cb_parity)
        row2.addSpacing(10)

        self.lbl_data = QLabel("数据位:")
        row2.addWidget(self.lbl_data)
        self.cb_data = QComboBox()
        self.cb_data.addItems(["8", "7"])
        row2.addWidget(self.cb_data)
        row2.addSpacing(10)

        self.lbl_stop = QLabel("停止位:")
        row2.addWidget(self.lbl_stop)
        self.cb_stop = QComboBox()
        self.cb_stop.addItems(["1", "1.5", "2"])
        row2.addWidget(self.cb_stop)
        row2.addSpacing(10)

        self.btn_clear_log = QPushButton("清除日志")
        self.btn_clear_log.setStyleSheet(
            "background-color: #607D8B; color: white; font-weight: bold;"
        )
        self.btn_clear_log.setMinimumHeight(30)
        self.btn_clear_log.setMaximumWidth(150)
        row2.addWidget(self.btn_clear_log)

        self.btn_load_json = QPushButton("加载 JSON")
        self.btn_load_json.setStyleSheet(
            "background-color: #FF9800; color: white; font-weight: bold;"
        )
        self.btn_load_json.setMinimumHeight(30)
        self.btn_load_json.setMaximumWidth(150)
        row2.addWidget(self.btn_load_json)

        row2.addStretch()
        layout.addLayout(row2)

        layout.addStretch()

        # 初始刷新串口
        self._refresh_ports()

    # ---------- 公开方法 ----------
    def _refresh_ports(self):
        self.cb_port.clear()
        self.cb_port.addItems(get_available_ports())

    def on_mode_changed(self):
        """RTU / TCP 控件互斥显示"""
        is_tcp = self.cb_mode.currentText() == "Modbus TCP"
        self.lbl_port_ip.setText("IPV4地址:" if is_tcp else "串口:")
        self.cb_port.setVisible(not is_tcp)
        self.le_ip.setVisible(is_tcp)
        self.btn_refresh.setVisible(not is_tcp)

        self.lbl_baud_port.setText("TCP端口:" if is_tcp else "波特率:")
        self.cb_baud.setVisible(not is_tcp)
        self.le_tcp_port.setVisible(is_tcp)

        self.lbl_parity.setVisible(not is_tcp)
        self.cb_parity.setVisible(not is_tcp)
        self.lbl_data.setVisible(not is_tcp)
        self.cb_data.setVisible(not is_tcp)
        self.lbl_stop.setVisible(not is_tcp)
        self.cb_stop.setVisible(not is_tcp)

    def lock_controls(self, locked: bool):
        self.cb_mode.setEnabled(not locked)
        self.cb_port.setEnabled(not locked)
        self.le_ip.setEnabled(not locked)
        self.cb_reg_type.setEnabled(not locked)
        self.cb_baud.setEnabled(not locked)
        self.le_tcp_port.setEnabled(not locked)
        self.cb_parity.setEnabled(not locked)
        self.cb_data.setEnabled(not locked)
        self.cb_stop.setEnabled(not locked)

    def set_running(self, running: bool):
        if running:
            self.btn_start.setText("停止模拟器")
            self.btn_start.setStyleSheet(
                "background-color: #f44336; color: white; font-weight: bold;"
            )
        else:
            self.btn_start.setText("启动模拟器")
            self.btn_start.setStyleSheet(
                "background-color: #4CAF50; color: white; font-weight: bold;"
            )
