class CrcCheck:
    """Modbus CRC-16 计算"""

    def ModbusCRC(self, data: bytes):
        crc = 0xFFFF
        for pos in data:
            crc ^= pos
            for _ in range(8):
                if crc & 1:
                    crc >>= 1
                    crc ^= 0xA001
                else:
                    crc >>= 1
        return crc & 0xFFFF


class ModbusSlaveFrameParser:
    """RTU 帧解析器"""

    def __init__(self, crc_tool: CrcCheck):
        self.crc_tool = crc_tool

    def parse(self, frame: bytes):
        if len(frame) < 4:
            return {"error": "Frame too short"}

        data = frame[:-2]
        crc_recv = frame[-2] | (frame[-1] << 8)
        crc_calc = self.crc_tool.ModbusCRC(data)
        crc_ok = crc_recv == crc_calc

        slave = frame[0]
        func = frame[1]
        result = {"slave": slave, "func": func, "crc_valid": crc_ok}

        if func in (1, 2, 3, 4):
            if len(frame) < 8:
                return {"error": "Frame too short for read"}
            result.update(
                {"addr": (frame[2] << 8) | frame[3], "qty": (frame[4] << 8) | frame[5]}
            )
            return result
        elif func in (5, 6):
            result.update(
                {
                    "addr": (frame[2] << 8) | frame[3],
                    "value": (frame[4] << 8) | frame[5],
                }
            )
            return result
        elif func in (15, 16):
            if len(frame) < 9:
                return {"error": "Frame too short for multi-write"}
            reg_bytes = frame[7 : 7 + frame[6]]
            reg_values = [
                (reg_bytes[i] << 8) | reg_bytes[i + 1]
                for i in range(0, len(reg_bytes), 2)
            ]
            result.update(
                {
                    "addr": (frame[2] << 8) | frame[3],
                    "qty": (frame[4] << 8) | frame[5],
                    "values": reg_values,
                    "raw_bytes": reg_bytes,
                }
            )
            return result
        else:
            return {"error": f"Unsupported function code: {func}"}


class ModbusSlaveResponder:
    """根据解析后的请求构建 RTU 响应"""

    def __init__(self, register_pool, crc_tool: CrcCheck, on_write=None):
        self.pool = register_pool
        self.crc_tool = crc_tool
        self.on_write = on_write  # 写入操作后的回调，用于主动触发 UI 刷新

    def build(self, req):
        if not req.get("crc_valid", False):
            return None
        func = req["func"]

        if func == 1:
            return self._resp_read_coils(req)
        elif func == 2:
            return self._resp_read_discrete(req)
        elif func == 3:
            return self._resp_read_holding(req)
        elif func == 4:
            return self._resp_read_input(req)
        elif func == 5:
            return self._resp_write_single_coil(req)
        elif func == 6:
            return self._resp_write_single_register(req)
        elif func == 15:
            return self._resp_write_multi_coils(req)
        elif func == 16:
            return self._resp_write_multi_registers(req)
        return None

    def _resp_read_coils(self, req):
        err = self.pool.validate_read(req["addr"], req["qty"], "coils")
        if err is not None:
            return self._build_exception(req["slave"], 1, err)
        bits = self.pool.read_coils(req["addr"], req["qty"])
        return self._pack_bits_response(req["slave"], 1, bits)

    def _resp_read_discrete(self, req):
        err = self.pool.validate_read(req["addr"], req["qty"], "discrete_inputs")
        if err is not None:
            return self._build_exception(req["slave"], 2, err)
        bits = self.pool.read_discrete_inputs(req["addr"], req["qty"])
        return self._pack_bits_response(req["slave"], 2, bits)

    def _pack_bits_response(self, slave, func, bits):
        byte_count = (len(bits) + 7) // 8
        data_bytes = bytearray(byte_count)
        for i, bit in enumerate(bits):
            if bit:
                data_bytes[i // 8] |= 1 << (i % 8)
        frame = bytearray([slave, func, byte_count]) + data_bytes
        return self._append_crc(frame)

    def _resp_read_holding(self, req):
        err = self.pool.validate_read(req["addr"], req["qty"], "holding_registers")
        if err is not None:
            return self._build_exception(req["slave"], 3, err)
        regs = self.pool.read_holding_registers(req["addr"], req["qty"])
        return self._pack_regs_response(req["slave"], 3, regs)

    def _resp_read_input(self, req):
        err = self.pool.validate_read(req["addr"], req["qty"], "input_registers")
        if err is not None:
            return self._build_exception(req["slave"], 4, err)
        regs = self.pool.read_input_registers(req["addr"], req["qty"])
        return self._pack_regs_response(req["slave"], 4, regs)

    def _pack_regs_response(self, slave, func, regs):
        frame = bytearray([slave, func, len(regs) * 2])
        for r in regs:
            frame += (r & 0xFFFF).to_bytes(2, "big")
        return self._append_crc(frame)

    def _resp_write_single_coil(self, req):
        err = self.pool.validate_write_single(req["addr"], "coils")
        if err is not None:
            return self._build_exception(req["slave"], 5, err)
        self.pool.write_single_coil(req["addr"], req["value"])
        if self.on_write:
            self.on_write()
        frame = bytearray(
            [
                req["slave"],
                5,
                req["addr"] >> 8,
                req["addr"] & 0xFF,
                req["value"] >> 8,
                req["value"] & 0xFF,
            ]
        )
        return self._append_crc(frame)

    def _resp_write_single_register(self, req):
        err = self.pool.validate_write_single(req["addr"], "holding_registers")
        if err is not None:
            return self._build_exception(req["slave"], 6, err)
        self.pool.write_single_register(req["addr"], req["value"])
        if self.on_write:
            self.on_write()
        frame = bytearray(
            [
                req["slave"],
                6,
                req["addr"] >> 8,
                req["addr"] & 0xFF,
                req["value"] >> 8,
                req["value"] & 0xFF,
            ]
        )
        return self._append_crc(frame)

    def _resp_write_multi_coils(self, req):
        err = self.pool.validate_write_multiple(req["addr"], req["qty"], "coils")
        if err is not None:
            return self._build_exception(req["slave"], 15, err)
        bits = [(req["raw_bytes"][i // 8] >> (i % 8)) & 1 for i in range(req["qty"])]
        self.pool.write_multiple_coils(req["addr"], bits)
        if self.on_write:
            self.on_write()
        frame = bytearray(
            [
                req["slave"],
                15,
                req["addr"] >> 8,
                req["addr"] & 0xFF,
                req["qty"] >> 8,
                req["qty"] & 0xFF,
            ]
        )
        return self._append_crc(frame)

    def _resp_write_multi_registers(self, req):
        err = self.pool.validate_write_multiple(req["addr"], req["qty"], "holding_registers")
        if err is not None:
            return self._build_exception(req["slave"], 16, err)
        self.pool.write_multiple_registers(req["addr"], req["values"])
        if self.on_write:
            self.on_write()
        qty = len(req["values"])
        frame = bytearray(
            [
                req["slave"],
                16,
                req["addr"] >> 8,
                req["addr"] & 0xFF,
                qty >> 8,
                qty & 0xFF,
            ]
        )
        return self._append_crc(frame)

    def _append_crc(self, frame: bytearray):
        frame += self.crc_tool.ModbusCRC(bytes(frame)).to_bytes(2, "little")
        return bytes(frame)

    def _build_exception(self, slave, func, exception_code):
        """构建 RTU 异常帧: [slave, func|0x80, exception_code, CRC]"""
        frame = bytearray([slave, func | 0x80, exception_code])
        return self._append_crc(frame)
