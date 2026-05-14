import struct

from PyQt5.QtWidgets import (
    QGroupBox,
    QVBoxLayout,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
    QMessageBox,
    QInputDialog,
    QMenu,
    QAction,
)
from PyQt5.QtCore import Qt


class RegisterTable(QGroupBox):
    """寄存器显示表格（左侧面板）"""

    # 字节序选项
    BYTE_ORDER_OPTIONS = ["ABCD", "CDAB", "BADC", "DCBA"]
    BYTE_ORDER_LABELS = {
        "ABCD": "ABCD (AB CD, 默认大端)",
        "CDAB": "CDAB (CD AB)",
        "BADC": "BADC (BA DC)",
        "DCBA": "DCBA (DC BA)",
    }

    def __init__(self, parent=None):
        super().__init__("保持寄存器 (Holding Registers) - 双击修改", parent)
        self.display_addresses = []
        self.dynamic_added_addrs = set()
        self._pool = None  # 保存当前池引用，供右键菜单使用
        self._reg_type = "holding_registers"  # 当前显示的寄存器类型
        self._slave_id = 1  # 当前显示的从站 ID
        self._on_byte_order_changed = None  # 回调：字节序变更后刷新表格
        self._json_value_types = {}  # JSON 加载时检测的值类型
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["寄存器地址 (DEC)", "当前值 (DEC)"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_context_menu)
        layout.addWidget(self.table)

    # ---------- 右键菜单 ----------
    def _on_context_menu(self, pos):
        """右键弹出字节序选择菜单（仅对 32 位 head 寄存器有效）"""
        item = self.table.itemAt(pos)
        if item is None:
            return

        row = item.row()
        addr = int(self.table.item(row, 0).text())

        # 检查该地址是否是 32 位 head 寄存器
        if not self._pool:
            return
        v_type = self._pool.value_types.get(addr, "")
        if not v_type.endswith("_head"):
            return

        menu = QMenu(self)
        menu.setTitle(f"寄存器 {addr} ({v_type}) 字节序")

        current_order = self._pool.get_byte_order(addr)

        for order in self.BYTE_ORDER_OPTIONS:
            action = QAction(self.BYTE_ORDER_LABELS.get(order, order), self)
            action.setCheckable(True)
            action.setChecked(order == current_order)
            # 绑定地址和字节序
            action._addr = addr
            action._order = order
            action.triggered.connect(self._on_byte_order_selected)
            menu.addAction(action)

        menu.exec_(self.table.viewport().mapToGlobal(pos))

    def _on_byte_order_selected(self):
        """用户选择了新的字节序"""
        action = self.sender()
        if not action:
            return
        addr = action._addr
        new_order = action._order

        if not self._pool:
            return

        # 记录新字节序
        self._pool.set_byte_order(addr, new_order)

        # 触发刷新回调
        if self._on_byte_order_changed:
            self._on_byte_order_changed()

    def set_byte_order_change_handler(self, handler):
        """设置字节序变更后的刷新回调"""
        self._on_byte_order_changed = handler

    # ---------- 公开方法 ----------
    def set_double_click_handler(self, handler):
        """设置双击事件处理器"""
        self.table.itemDoubleClicked.connect(handler)

    def load_addresses(self, addresses: list):
        """根据地址列表重置表格"""
        self.display_addresses = list(addresses)
        self.dynamic_added_addrs.clear()
        self.table.setRowCount(len(addresses))
        for row, addr in enumerate(addresses):
            item_addr = QTableWidgetItem(str(addr))
            item_addr.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 0, item_addr)

            item_val = QTableWidgetItem("0")
            item_val.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 1, item_val)

    def update_from_pool(self, pool, reg_type: str, slave_id: int):
        """用寄存器池数据刷新表格"""
        if not pool:
            return

        self._pool = pool
        self._reg_type = reg_type
        self._slave_id = slave_id

        reg_name = {
            "coils": "线圈",
            "discrete_inputs": "离散输入",
            "holding_registers": "保持寄存器",
            "input_registers": "输入寄存器",
        }.get(reg_type, reg_type)

        self.setTitle(f"{reg_name} (当前实时展示: {slave_id} 号从站) - 双击修改")
        target_list = getattr(pool, reg_type)

        for row in range(self.table.rowCount()):
            addr_str = self.table.item(row, 0).text()
            addr = int(addr_str)

            try:
                if reg_type in ("coils", "discrete_inputs"):
                    val = target_list[addr]
                    self.table.item(row, 1).setText(str(val))
                else:
                    v_type = pool.value_types.get(addr, "16bit_uint")
                    if v_type.endswith("_head"):
                        # 使用寄存器池中存储的字节序
                        byte_order = pool.get_byte_order(addr)
                        val = pool.read_single_register32(addr, v_type, reg_type, byte_order)
                        self.table.item(row, 1).setText(str(val))
                    elif v_type == "32bit_tail":
                        self.table.item(row, 1).setText("-")
                    else:
                        val16 = target_list[addr]
                        if v_type == "16bit_int":
                            val = struct.unpack(">h", struct.pack(">H", val16))[0]
                        else:
                            val = val16
                        self.table.item(row, 1).setText(str(val))
            except IndexError:
                self.table.item(row, 1).setText("ERR")

    @staticmethod
    def _detect_value_type(val):
        """根据数值自动检测寄存器类型"""
        if isinstance(val, float):
            return "32bit_float_head"
        val = int(val)
        if val < -32768:
            return "32bit_int_head"
        if val > 65535:
            return "32bit_uint_head"
        return "16bit_uint"

    def load_from_json_data(self, data: dict, reg_type: str):
        """从 JSON 数据加载寄存器到表格（即使模拟器未运行也可显示）"""
        reg_name = {
            "coils": "线圈",
            "discrete_inputs": "离散输入",
            "holding_registers": "保持寄存器",
            "input_registers": "输入寄存器",
        }.get(reg_type, reg_type)

        if not data:
            self.setTitle(f"{reg_name} - 无数据")
            self.display_addresses = []
            self.dynamic_added_addrs.clear()
            self._json_value_types = {}
            self.table.setRowCount(0)
            return

        self._json_value_types = {}

        # 对于寄存器类型（非开关量），检测值类型并展开 32 位占位
        if reg_type in ("holding_registers", "input_registers"):
            rows = []  # [(addr, display_value)]
            sorted_addrs = sorted(data.keys())
            for addr in sorted_addrs:
                val = data[addr]
                v_type = self._detect_value_type(val)
                self._json_value_types[addr] = v_type
                if v_type == "16bit_uint":
                    rows.append((addr, str(int(val))))
                else:
                    # 32 位：显示 head 行，自动插入 tail 占位行
                    if "float" in v_type:
                        display_val = str(float(val))
                    else:
                        display_val = str(int(val))
                    rows.append((addr, display_val))
                    # 检查 addr+1 是否已存在于数据中，不存在则插入占位
                    if (addr + 1) not in data:
                        self._json_value_types[addr + 1] = "32bit_tail"
                        rows.append((addr + 1, "-"))

            sorted_rows = sorted(rows, key=lambda r: r[0])
            self.display_addresses = [r[0] for r in sorted_rows]
            self.dynamic_added_addrs.clear()
            self.setTitle(f"{reg_name} - 双击修改")
            self.table.setRowCount(len(sorted_rows))
            for row, (addr, display_val) in enumerate(sorted_rows):
                item_addr = QTableWidgetItem(str(addr))
                item_addr.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, 0, item_addr)
                item_val = QTableWidgetItem(display_val)
                item_val.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, 1, item_val)
        else:
            # 线圈 / 离散输入：直接显示
            sorted_addrs = sorted(data.keys())
            self.display_addresses = sorted_addrs
            self.dynamic_added_addrs.clear()
            self.setTitle(f"{reg_name} - 双击修改")
            self.table.setRowCount(len(sorted_addrs))
            for row, addr in enumerate(sorted_addrs):
                item_addr = QTableWidgetItem(str(addr))
                item_addr.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, 0, item_addr)
                item_val = QTableWidgetItem(str(data[addr]))
                item_val.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, 1, item_val)

    def clear_values(self):
        """清空表格值为 '-' (模拟器停止时)"""
        self.setTitle("保持寄存器 (模拟器已停止) - 无法修改")
        self._pool = None
        for row in range(self.table.rowCount()):
            self.table.item(row, 1).setText("-")

    # ---------- 双击编辑逻辑（由主窗口调用） ----------
    def on_double_click(self, pool, reg_type: str, slave_id: int, log_emit, item):
        """处理双击编辑，返回是否成功（用于刷新）"""
        row = item.row()
        addr = int(self.table.item(row, 0).text())

        if not pool:
            QMessageBox.warning(
                self,
                "操作无效",
                f"当前从站 {slave_id} 未在运行列表中，无法修改数据！",
            )
            return False

        target_list = getattr(pool, reg_type)

        # 智能提取旧值
        v_type = pool.value_types.get(addr, "16bit_uint")
        if v_type.endswith("_head"):
            byte_order = pool.get_byte_order(addr)
            old_str = str(pool.read_single_register32(addr, v_type, reg_type, byte_order))
        else:
            old_str = self.table.item(row, 1).text()
            if old_str == "-":
                old_str = "0"

        hint_text = (
            "请输入新值 (0 或 1):"
            if reg_type in ("coils", "discrete_inputs")
            else "请输入新值 (支持负数/小数/大整数):"
        )

        text_val, ok = QInputDialog.getText(
            self,
            "修改寄存器",
            f"正在修改 {slave_id} 号从站 寄存器 {addr}\n当前值: {old_str}\n{hint_text}",
            text=old_str,
        )

        if not ok or not text_val:
            return False

        try:
            # 开关量 (线圈/离散输入)
            if reg_type in ("coils", "discrete_inputs"):
                new_val = int(text_val)
                if new_val not in (0, 1):
                    raise ValueError("线圈和离散输入的值只能是 0 或 1！")
                if reg_type == "coils":
                    pool.write_single_coil(addr, new_val)
                else:
                    pool.discrete_inputs[addr] = new_val
                log_emit(f"🔧 手动修改 ({reg_type}): 从站 {slave_id} 寄存器 {addr} -> {new_val}")

            # 寄存器
            else:
                if "." in text_val:
                    new_val = float(text_val)
                    v_type = "32bit_float_head"
                    is_32bit = True
                else:
                    new_val = int(text_val)
                    if new_val < 0:
                        if new_val < -32768:
                            if new_val < -2147483648:
                                raise ValueError("超出32位有符号整数极限")
                            v_type = "32bit_int_head"
                            is_32bit = True
                        else:
                            v_type = "16bit_int"
                            is_32bit = False
                    else:
                        if new_val > 65535:
                            if new_val > 4294967295:
                                raise ValueError("超出32位无符号整数极限")
                            v_type = "32bit_uint_head"
                            is_32bit = True
                        else:
                            v_type = "16bit_uint"
                            is_32bit = False

                was_head = pool.value_types.get(addr, "").endswith("_head")

                if is_32bit:
                    # 获取当前字节序（如果有的话）
                    byte_order = pool.get_byte_order(addr, "ABCD")
                    pool.write_single_register32(addr, new_val, v_type, reg_type, byte_order)
                    # 动态增加行
                    found = any(
                        int(self.table.item(r, 0).text()) == addr + 1
                        for r in range(self.table.rowCount())
                    )
                    if not found:
                        insert_idx = self.table.rowCount()
                        for r in range(self.table.rowCount()):
                            if int(self.table.item(r, 0).text()) > addr + 1:
                                insert_idx = r
                                break
                        self.table.insertRow(insert_idx)
                        item_addr = QTableWidgetItem(str(addr + 1))
                        item_addr.setTextAlignment(Qt.AlignCenter)
                        self.table.setItem(insert_idx, 0, item_addr)
                        item_val = QTableWidgetItem("-")
                        item_val.setTextAlignment(Qt.AlignCenter)
                        self.table.setItem(insert_idx, 1, item_val)
                        self.dynamic_added_addrs.add(addr + 1)
                    log_emit(
                        f"🔧 手动修改 (占用2位, 字节序{byte_order}): 从站 {slave_id} 寄存器 {addr} -> {new_val} ({v_type})"
                    )
                else:
                    pool.write_single_register(addr, new_val, v_type, reg_type)
                    if was_head:
                        pool.write_single_register(addr + 1, 0, "16bit_uint", reg_type)
                        if (addr + 1) in self.dynamic_added_addrs:
                            for r in range(self.table.rowCount()):
                                if int(self.table.item(r, 0).text()) == addr + 1:
                                    self.table.removeRow(r)
                                    self.dynamic_added_addrs.remove(addr + 1)
                                    break
                    log_emit(
                        f"🔧 手动修改 (单寄存器): 从站 {slave_id} 寄存器 {addr} -> {new_val} ({v_type})"
                    )

            return True

        except (ValueError, IndexError) as e:
            QMessageBox.warning(self, "输入错误", f"输入格式不正确或越界！\n{e}")
            return False
