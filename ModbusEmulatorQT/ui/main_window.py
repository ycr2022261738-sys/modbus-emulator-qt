import os
import sys
import json
import socket as _socket

import serial

from PyQt5.QtWidgets import (
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QSplitter,
    QGroupBox,
    QTextEdit,
    QMessageBox,
    QFileDialog,
)
from PyQt5.QtCore import Qt, QTimer, pyqtSlot

from utils.log import GUISignals
from ui.config_panel import ConfigPanel
from ui.register_table import RegisterTable

from core.serial_simulator import MultiPortMultiSlaveSimulator
from core.modbus_tcp import ModbusTCPSimulator
from core.modbus_register import RegisterLoader


class ModbusEmulatorApp(QMainWindow):
    """Modbus 从站模拟器主窗口"""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Modbus 从站模拟器工具 (基于 PyQt5) V2.1.1")
        self.resize(900, 600)

        self.sim = None
        self.is_running = False
        self.last_json_path = ""  # 最后使用的 JSON 路径
        self._pending_json = ""  # 启动前选中的 JSON，启动时自动加载
        self._pending_json_addrs = []  # 启动前选中的 JSON 中的地址列表
        self._loaded_json_data = None  # 缓存已加载 JSON 的完整数据（所有类型）

        # 信号
        self.signals = GUISignals()
        self.signals.log_msg.connect(self._append_log)
        self.signals.register_updated.connect(self._update_table)

        # 定时器
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._update_table)

        self._init_ui()
        self._connect_signals()

    def _init_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        font = self.font()
        font.setFamily("Microsoft YaHei")
        self.setFont(font)
        self.setStyleSheet("""
            QGroupBox::title {
                padding-top: 2px;
                padding-bottom: 4px;
            }
            """)

        main_layout = QVBoxLayout(central_widget)

        # 顶部控制面板
        self.config_panel = ConfigPanel()
        main_layout.addWidget(self.config_panel)

        # 中部拆分区域
        splitter = QSplitter(Qt.Horizontal)
        main_layout.addWidget(splitter, 1)

        # 左侧：寄存器表格
        self.register_table = RegisterTable()
        splitter.addWidget(self.register_table)

        # 右侧：日志输出
        right_group = QGroupBox("通信报文日志")
        right_layout = QVBoxLayout(right_group)
        self.txt_log = QTextEdit()
        self.txt_log.setReadOnly(True)
        self.txt_log.setStyleSheet("background-color: #f4f4f4; font-family: Consolas;")
        right_layout.addWidget(self.txt_log)
        splitter.addWidget(right_group)

        splitter.setSizes([350, 550])

        # 初始化表格
        self.register_table.load_addresses(list(range(10)))

    def _connect_signals(self):
        # 控制面板
        self.config_panel.cb_mode.currentIndexChanged.connect(self._on_mode_changed)
        self.config_panel.btn_start.clicked.connect(self._toggle_simulation)
        self.config_panel.btn_clear_log.clicked.connect(self._clear_log)
        self.config_panel.btn_load_json.clicked.connect(self._load_json)
        self.config_panel.cb_reg_type.currentIndexChanged.connect(
            self._on_reg_type_changed
        )

        # 表格双击
        self.register_table.set_double_click_handler(self._on_table_double_click)

        # 表格右键字节序变更
        self.register_table.set_byte_order_change_handler(self._on_byte_order_changed)

    # ---------- Slot ----------
    @pyqtSlot(str)
    def _append_log(self, msg: str):
        self.txt_log.append(msg)

    def _on_mode_changed(self):
        self.config_panel.on_mode_changed()

    def _on_reg_type_changed(self):
        """功能码切换时刷新表格：运行中从寄存器池读取，否则从缓存 JSON 读取"""
        if self.is_running and self.sim:
            self._update_table()
            return

        if self._loaded_json_data is None:
            return

        reg_type = self.config_panel.cb_reg_type.currentData()
        if reg_type in self._loaded_json_data and self._loaded_json_data[reg_type]:
            raw = self._loaded_json_data[reg_type]
            numeric_data = {}
            for k, v in raw.items():
                try:
                    numeric_data[int(k)] = v
                except ValueError:
                    continue
            self.register_table.load_from_json_data(numeric_data, reg_type)
            self.signals.log_msg.emit(
                f"📊 切换功能码，显示 {len(numeric_data)} 个 {reg_type} 寄存器"
            )
        else:
            self.register_table.load_from_json_data({}, reg_type)
            self.signals.log_msg.emit(f"⚠️ 已加载的 JSON 中无 '{reg_type}' 类型数据")

    def _clear_log(self):
        self.txt_log.clear()
        self.signals.log_msg.emit("🧹 [系统提示] 日志已被手动清空...")

    def _update_table(self):
        if not self.is_running or not self.sim:
            return

        port_key = self._get_port_key()
        slave_id = self._get_slave_id()
        pool = self.sim.slave_pools.get((port_key, slave_id))
        reg_type = self.config_panel.cb_reg_type.currentData()
        self.register_table.update_from_pool(pool, reg_type, slave_id)

    def _on_table_double_click(self, item):
        if not self.is_running:
            QMessageBox.information(self, "提示", "请先启动模拟器！")
            return

        port_key = self._get_port_key()
        slave_id = self._get_slave_id()
        pool = self.sim.slave_pools.get((port_key, slave_id))
        reg_type = self.config_panel.cb_reg_type.currentData()

        changed = self.register_table.on_double_click(
            pool, reg_type, slave_id, self.signals.log_msg.emit, item
        )
        if changed:
            self._update_table()

    def _on_byte_order_changed(self):
        """字节序变更后立即刷新表格显示"""
        if not self.is_running or not self.sim:
            return
        port_key = self._get_port_key()
        slave_id = self._get_slave_id()
        pool = self.sim.slave_pools.get((port_key, slave_id))
        reg_type = self.config_panel.cb_reg_type.currentData()
        self.register_table.update_from_pool(pool, reg_type, slave_id)
        self.signals.log_msg.emit(f"🔄 已切换寄存器 {port_key}/{slave_id} 的字节序")

    # ---------- JSON 加载 ----------
    def _load_json(self):
        """弹出文件对话框选择 JSON 文件，加载到所有从站寄存器，并立即映射到表格"""
        # 默认打开程序所在文件夹（兼容 PyInstaller 打包）
        if getattr(sys, 'frozen', False):
            default_dir = os.path.dirname(sys.executable)
        else:
            default_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        filepath, _ = QFileDialog.getOpenFileName(
            self,
            "选择 Modbus 寄存器 JSON 文件",
            self.last_json_path or default_dir,
            "JSON 文件 (*.json)",
        )
        if not filepath:
            return  # 用户取消
        self.last_json_path = filepath
        # 首先读取 JSON 内容
        try:
            with open(filepath, "r", encoding="utf-8-sig") as f:
                json_data = json.load(f)
        except Exception as e:
            QMessageBox.warning(self, "加载失败", f"读取 JSON 文件时出错:\n{str(e)}")
            return

        # 缓存完整 JSON 数据，供功能码切换时使用
        self._loaded_json_data = json_data

        # 找到第一个有数据的类型，切换到对应的功能码并显示
        reg_type = self.config_panel.cb_reg_type.currentData()
        for key in ("coils", "discrete_inputs", "holding_registers", "input_registers"):
            if key in json_data and json_data[key]:
                idx = self.config_panel.cb_reg_type.findData(key)
                if idx >= 0:
                    self.config_panel.cb_reg_type.setCurrentIndex(idx)
                    reg_type = key
                    break

        # 映射到表格显示（即使模拟器未运行也能立即显示）
        if reg_type in json_data and json_data[reg_type]:
            raw = json_data[reg_type]
            numeric_data = {}
            for k, v in raw.items():
                try:
                    numeric_data[int(k)] = v
                except ValueError:
                    continue
            self.register_table.load_from_json_data(numeric_data, reg_type)
            self.signals.log_msg.emit(
                f"📊 已从 JSON 加载 {len(numeric_data)} 个 {reg_type} 寄存器到表格，可切换功能码查看其他类型"
            )
        else:
            self.signals.log_msg.emit(
                f"⚠️ JSON 文件中无 '{reg_type}' 类型数据，表格未更新"
            )
        # 如果模拟器正在运行，也加载到池中并刷新表格
        if self.is_running and self.sim:
            try:
                self.sim.load_registers(filepath)
                self.signals.log_msg.emit(f"✅ 已加载寄存器到模拟器: {filepath}")
                self._update_table()
            except Exception as e:
                QMessageBox.warning(self, "加载失败", f"写入模拟器时出错:\n{str(e)}")
        else:
            # 未运行，暂存路径用于启动时自动加载
            self._pending_json = filepath
            self.signals.log_msg.emit(
                f"📄 已选择寄存器文件，启动模拟器后自动加载: {filepath}"
            )

    def _toggle_simulation(self):
        if not self.is_running:
            self._start_simulation()
        else:
            self._stop_simulation()

    def _start_simulation(self):
        is_tcp = self.config_panel.cb_mode.currentText() == "Modbus TCP"

        if is_tcp:
            ip = self.config_panel.le_ip.text().strip()
            port_str = self.config_panel.le_tcp_port.text().strip()
            if not ip or not port_str.isdigit():
                QMessageBox.warning(self, "提示", "请输入有效的 IP 地址和端口号")
                return
            tcp_port_val = int(port_str)

            # 提前验证 IP 地址格式
            try:
                _socket.inet_aton(ip)
            except _socket.error:
                QMessageBox.warning(
                    self,
                    "IP 地址错误",
                    f"输入的 IP 地址 '{ip}' 格式无效，请检查。\n"
                    f"如不确定，可使用 127.0.0.1 (本机回环地址)。",
                )
                return
        else:
            port = self.config_panel.cb_port.currentText()
            if not port:
                QMessageBox.warning(self, "提示", "请先选择串口")
                return

        try:
            slave_selection = self.config_panel.cb_slave.currentText()
            slave_ids = (
                list(range(1, 17))
                if slave_selection == "All"
                else [int(slave_selection)]
            )

            if is_tcp:
                self.sim = ModbusTCPSimulator(
                    ip=ip,
                    port=tcp_port_val,
                    slave_ids=slave_ids,
                    gui_signals=self.signals,
                )
            else:
                cfg = {port: slave_ids}
                baudrate = int(self.config_panel.cb_baud.currentText())
                parity_map = {
                    "无 (None)": serial.PARITY_NONE,
                    "偶 (Even)": serial.PARITY_EVEN,
                    "奇 (Odd)": serial.PARITY_ODD,
                }
                parity = parity_map.get(
                    self.config_panel.cb_parity.currentText(), serial.PARITY_NONE
                )
                bytesize = int(self.config_panel.cb_data.currentText())
                stopbits = float(self.config_panel.cb_stop.currentText())

                self.sim = MultiPortMultiSlaveSimulator(
                    cfg,
                    baudrate=baudrate,
                    bytesize=bytesize,
                    parity=parity,
                    stopbits=stopbits,
                    gui_signals=self.signals,
                )

            # 如果有暂存的 JSON 文件，启动时自动加载
            if self._pending_json:
                try:
                    self.sim.load_registers(self._pending_json)
                    self.signals.log_msg.emit(
                        f"✅ 启动时自动加载寄存器文件: {self._pending_json}"
                    )
                except Exception as e:
                    self.signals.log_msg.emit(f"⚠️ 自动加载文件失败: {e}")

            self.sim.start()
            self.is_running = True
            self.config_panel.set_running(True)
            self.config_panel.lock_controls(True)
            self.timer.start(1000)

        except Exception as e:
            if is_tcp:
                QMessageBox.critical(
                    self,
                    "TCP 服务启动失败",
                    f"无法启动 TCP 服务，请检查 IP 地址和端口是否正确。\n\n"
                    f"可能原因：\n"
                    f"  - IP 地址 {ip} 在本机不存在或无法绑定\n"
                    f"  - 端口 {tcp_port_val} 已被其他程序占用\n"
                    f"  - 无网络权限\n\n"
                    f"详情: {str(e)}",
                )
            else:
                QMessageBox.critical(
                    self,
                    "串口启动失败",
                    f"无法打开串口，可能被其他程序占用或不存在。\n\n详情: {str(e)}",
                )

    def _stop_simulation(self):
        # 停止前保存当前寄存器状态到导入的 JSON 文件
        if self.sim and self.last_json_path:
            self._save_registers_to_json()
        if self.sim:
            self.sim.stop()
        self.is_running = False
        self.config_panel.set_running(False)
        self.config_panel.lock_controls(False)
        self.timer.stop()
        self.register_table.clear_values()

    def _save_registers_to_json(self):
        """将所有类型寄存器的当前状态保存到导入的 JSON 文件"""
        port_key = self._get_port_key()
        slave_id = self._get_slave_id()
        pool = self.sim.slave_pools.get((port_key, slave_id))
        if not pool:
            return
        try:
            RegisterLoader.save_json(self.last_json_path, pool, self._loaded_json_data)
            self.signals.log_msg.emit(f"💾 寄存器状态已保存: {self.last_json_path}")
        except Exception as e:
            self.signals.log_msg.emit(f"⚠️ 保存寄存器失败: {e}")

    # ---------- 工具方法 ----------
    def _get_port_key(self):
        if self.config_panel.cb_mode.currentText() == "Modbus TCP":
            ip = self.config_panel.le_ip.text().strip()
            port = self.config_panel.le_tcp_port.text().strip()
            return f"{ip}:{port}"
        return self.config_panel.cb_port.currentText()

    def _get_slave_id(self):
        sel = self.config_panel.cb_slave.currentText()
        return 1 if sel == "All" else int(sel)

    def closeEvent(self, event):
        if self.is_running and self.sim:
            if self.last_json_path:
                self._save_registers_to_json()
            self.sim.stop()
        event.accept()
