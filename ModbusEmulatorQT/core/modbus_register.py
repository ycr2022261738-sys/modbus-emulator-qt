import json
import struct


class SparseRegisters:
    """按需分配的寄存器存储，内部用 dict 只存储非零值，对外保持 list-like 接口"""

    def __init__(self, capacity=65535):
        self._data = {}
        self._capacity = capacity

    def __len__(self):
        return self._capacity

    def __getitem__(self, addr):
        if addr < 0 or addr >= self._capacity:
            raise IndexError(f"地址 {addr} 超出范围（0~{self._capacity-1}）")
        return self._data.get(addr, 0)

    def __setitem__(self, addr, value):
        if addr < 0 or addr >= self._capacity:
            raise IndexError(f"地址 {addr} 超出范围（0~{self._capacity-1}）")
        if value:
            self._data[addr] = value
        else:
            self._data.pop(addr, None)

    def slice(self, addr, qty):
        """范围读取，返回 list[int]"""
        if addr < 0 or addr + qty > self._capacity:
            raise IndexError(f"地址 {addr}~{addr+qty-1} 超出范围（0~{self._capacity-1}）")
        return [self._data.get(a, 0) for a in range(addr, addr + qty)]


class ModbusSlaveRegisterPool:
    """寄存器池，管理线圈、离散输入、保持寄存器、输入寄存器"""

    def __init__(
        self,
        coil_count=65535,
        discrete_count=65535,
        holding_count=65535,
        input_count=65535,
    ):
        self.coils = SparseRegisters(coil_count)
        self.discrete_inputs = SparseRegisters(discrete_count)
        self.holding_registers = SparseRegisters(holding_count)
        self.input_registers = SparseRegisters(input_count)

        # 记录具体的数据类型
        # '16bit_uint', '16bit_int', '32bit_uint_head', '32bit_int_head',
        # '32bit_float_head', '32bit_tail'
        self.value_types = {}

        # 记录 32 位寄存器采用的字节序 (默认 "ABCD")
        # key: head 地址, value: "ABCD" | "CDAB" | "BADC" | "DCBA"
        self.byte_orders = {}

    # ---------- 地址/数量校验 ----------
    def validate_read(self, addr, qty, reg_type):
        """校验读操作的地址和数量，返回 None 表示合法，否则返回 Modbus 异常码"""
        pool = getattr(self, reg_type)
        if qty < 1 or qty > 0x7D:
            return 0x03  # Illegal Data Value
        if addr < 0 or addr + qty > len(pool):
            return 0x02  # Illegal Data Address
        return None

    def validate_write_single(self, addr, reg_type):
        """校验单写操作的地址，返回 None 表示合法，否则返回 Modbus 异常码"""
        pool = getattr(self, reg_type)
        if addr < 0 or addr >= len(pool):
            return 0x02  # Illegal Data Address
        return None

    def validate_write_multiple(self, addr, qty, reg_type):
        """校验多写操作的地址和数量，返回 None 表示合法，否则返回 Modbus 异常码"""
        pool = getattr(self, reg_type)
        if qty < 1 or qty > 0x7B:
            return 0x03  # Illegal Data Value
        if addr < 0 or addr + qty > len(pool):
            return 0x02  # Illegal Data Address
        return None

    # ---------- 读写方法 ----------
    def read_coils(self, addr, qty):
        return self.coils.slice(addr, qty)

    def write_single_coil(self, addr, value):
        self.coils[addr] = 1 if value else 0

    def write_multiple_coils(self, addr, values):
        for i, v in enumerate(values):
            self.coils[addr + i] = 1 if v else 0

    def read_discrete_inputs(self, addr, qty):
        return self.discrete_inputs.slice(addr, qty)

    def read_holding_registers(self, addr, qty):
        return self.holding_registers.slice(addr, qty)

    def read_input_registers(self, addr, qty):
        return self.input_registers.slice(addr, qty)

    # ---------- 内部辅助 ----------
    def _clear_32bit_binding(self, addr):
        """解除因写入导致的 32 位前后绑定关系"""
        v_type = self.value_types.get(addr, "")
        if v_type.endswith("_head"):
            self.value_types.pop(addr + 1, None)
            self.byte_orders.pop(addr, None)
        elif v_type == "32bit_tail":
            self.value_types.pop(addr - 1, None)
            self.byte_orders.pop(addr - 1, None)
        self.value_types.pop(addr, None)

    # ---------- 16 位写入 ----------
    def write_single_register(
        self, addr, value, v_type="16bit_uint", reg_type="holding_registers"
    ):
        """写入 16 位单寄存器（支持无符号/有符号/不同寄存器区）"""
        target_list = getattr(self, reg_type)
        if v_type == "16bit_int":
            val16 = struct.unpack(">H", struct.pack(">h", value))[0]
        else:
            val16 = value & 0xFFFF

        self._clear_32bit_binding(addr)
        target_list[addr] = val16
        self.value_types[addr] = v_type

    def write_multiple_registers(self, addr, values):
        """主站批量写入时，按最基础的无符号 16 位处理并解除所有旧绑定"""
        for i, v in enumerate(values):
            curr_addr = addr + i
            self._clear_32bit_binding(curr_addr)
            self.holding_registers[curr_addr] = v & 0xFFFF

    # ---------- 获取 32 位寄存器当前的字节序 ----------
    def get_byte_order(self, addr, default="ABCD"):
        """获取指定地址（head 地址）的字节序，若未指定则返回默认值"""
        return self.byte_orders.get(addr, default)

    def set_byte_order(self, addr, byte_order):
        """设置指定 head 地址的字节序并重新计算存储值"""
        if byte_order not in ("ABCD", "CDAB", "BADC", "DCBA"):
            return
        self.byte_orders[addr] = byte_order

    # ---------- 32 位写入 ----------
    def write_single_register32(
        self,
        addr,
        value,
        v_type="32bit_uint_head",
        reg_type="holding_registers",
        byte_order="ABCD",
    ):
        """写入 32 位双寄存器（支持 4 种字节序切换）"""
        target_list = getattr(self, reg_type)
        if "float" in v_type:
            packed = struct.pack(">f", float(value))
        elif "int" in v_type:
            packed = struct.pack(">i", int(value))
        else:
            packed = struct.pack(">I", int(value))

        b = list(packed)  # 提取出标准的 4 个字节 [A, B, C, D]

        if byte_order == "ABCD":
            ordered = [b[0], b[1], b[2], b[3]]
        elif byte_order == "CDAB":
            ordered = [b[2], b[3], b[0], b[1]]
        elif byte_order == "BADC":
            ordered = [b[1], b[0], b[3], b[2]]
        elif byte_order == "DCBA":
            ordered = [b[3], b[2], b[1], b[0]]

        high = (ordered[0] << 8) | ordered[1]
        low = (ordered[2] << 8) | ordered[3]

        self._clear_32bit_binding(addr)
        self._clear_32bit_binding(addr + 1)

        target_list[addr] = high
        target_list[addr + 1] = low

        self.value_types[addr] = v_type
        self.value_types[addr + 1] = "32bit_tail"
        self.byte_orders[addr] = byte_order

    # ---------- 32 位读取 ----------
    def read_single_register32(
        self,
        addr,
        v_type="32bit_uint_head",
        reg_type="holding_registers",
        byte_order=None,
    ):
        """读取 32 位双寄存器（支持 4 种字节序反解）
        若 byte_order 为 None，则自动从 self.byte_orders 中获取
        """
        target_list = getattr(self, reg_type)
        reg1 = target_list[addr]
        reg2 = target_list[addr + 1]

        b = [(reg1 >> 8) & 0xFF, reg1 & 0xFF, (reg2 >> 8) & 0xFF, reg2 & 0xFF]

        # 优先使用传入的字节序，否则从存储中获取
        if byte_order is None:
            byte_order = self.byte_orders.get(addr, "ABCD")

        if byte_order == "ABCD":
            raw_bytes = bytes([b[0], b[1], b[2], b[3]])
        elif byte_order == "CDAB":
            raw_bytes = bytes([b[2], b[3], b[0], b[1]])
        elif byte_order == "BADC":
            raw_bytes = bytes([b[1], b[0], b[3], b[2]])
        elif byte_order == "DCBA":
            raw_bytes = bytes([b[3], b[2], b[1], b[0]])
        else:
            raw_bytes = bytes([b[0], b[1], b[2], b[3]])  # 默认 ABC
        if "float" in v_type:
            return round(struct.unpack(">f", raw_bytes)[0], 5)
        elif "int" in v_type:
            return struct.unpack(">i", raw_bytes)[0]
        else:
            return struct.unpack(">I", raw_bytes)[0]


class RegisterLoader:
    """从 JSON 文件加载寄存器初值"""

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

    @staticmethod
    def _load_registers_with_type(pool, reg_data, reg_type):
        """加载寄存器数据，自动检测 16 位/32 位类型"""
        target_list = getattr(pool, reg_type)
        for addr, val in reg_data.items():
            addr_int = int(addr)
            if addr_int < 0 or addr_int >= len(target_list):
                raise ValueError(f"地址 {addr_int} 无效（范围 0~{len(target_list)-1}）")
            v_type = RegisterLoader._detect_value_type(val)
            if v_type == "16bit_uint":
                pool.write_single_register(addr_int, int(val), v_type, reg_type)
            else:
                pool.write_single_register32(addr_int, val, v_type, reg_type)

    def load_json(self, filepath, pool: ModbusSlaveRegisterPool):
        with open(filepath, "r", encoding="utf-8-sig") as f:
            data = json.load(f)

        if "coils" in data:
            for addr, val in data["coils"].items():
                addr_int = int(addr)
                if addr_int < 0 or addr_int >= len(pool.coils):
                    raise ValueError(
                        f"线圈地址 {addr_int} 无效（范围 0~{len(pool.coils)-1}）"
                    )
                pool.coils[addr_int] = int(val)
        if "discrete_inputs" in data:
            for addr, val in data["discrete_inputs"].items():
                addr_int = int(addr)
                if addr_int < 0 or addr_int >= len(pool.discrete_inputs):
                    raise ValueError(
                        f"离散输入地址 {addr_int} 无效（范围 0~{len(pool.discrete_inputs)-1}）"
                    )
                pool.discrete_inputs[addr_int] = int(val)
        if "holding_registers" in data:
            self._load_registers_with_type(
                pool, data["holding_registers"], "holding_registers"
            )
        if "input_registers" in data:
            self._load_registers_with_type(
                pool, data["input_registers"], "input_registers"
            )

        # 如果 JSON 中指定了字节序，则加载
        if "byte_orders" in data:
            for addr_str, order in data["byte_orders"].items():
                addr_int = int(addr_str)
                if order in ("ABCD", "CDAB", "BADC", "DCBA"):
                    pool.byte_orders[addr_int] = order

        return True

    def load_auto(self, filepath, pool: ModbusSlaveRegisterPool):
        if filepath.endswith(".json"):
            return self.load_json(filepath, pool)
        else:
            raise ValueError("只支持 .json 文件")

    @staticmethod
    def save_json(filepath, pool: ModbusSlaveRegisterPool, cached_json=None):
        """保存寄存器到 JSON：保持原始结构不变，只更新已有地址的值
        cached_json: 原始 JSON 数据，以此为模板，仅更新其中已有地址对应的值
        """
        if not cached_json:
            return

        data = {}
        for reg_type in (
            "coils",
            "discrete_inputs",
            "holding_registers",
            "input_registers",
        ):
            if reg_type not in cached_json:
                data[reg_type] = {}
                continue

            original = cached_json[reg_type]
            updated = {}
            target = getattr(pool, reg_type)

            for addr_str, old_val in original.items():
                addr = int(addr_str)
                if addr < 0 or addr >= len(target):
                    updated[addr_str] = old_val
                    continue

                if reg_type in ("holding_registers", "input_registers"):
                    v_type = pool.value_types.get(addr, "")
                    if v_type == "32bit_tail":
                        continue  # 跳过 tail，加载时由 head 自动还原
                    elif v_type.endswith("_head"):
                        updated[addr_str] = pool.read_single_register32(
                            addr, v_type, reg_type
                        )
                    else:
                        updated[addr_str] = target[addr]
                else:
                    updated[addr_str] = target[addr]

            data[reg_type] = updated

        if "byte_orders" in cached_json:
            data["byte_orders"] = cached_json["byte_orders"]

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=4)
