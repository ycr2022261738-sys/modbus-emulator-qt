import socket
import threading

from core.modbus_register import ModbusSlaveRegisterPool, RegisterLoader
from core.modbus_protocol import ModbusSlaveResponder
from utils.log import LogSystem


class ModbusTCPSlaveFrameParser:
    """TCP MBAP + PDU 帧解析器"""

    def parse(self, mbap: bytes, pdu: bytes):
        trans_id = (mbap[0] << 8) | mbap[1]
        slave = mbap[6]
        func = pdu[0]
        result = {
            "slave": slave,
            "func": func,
            "crc_valid": True,  # TCP 无 CRC
            "trans_id": trans_id,
        }

        if func in (1, 2, 3, 4):
            if len(pdu) < 5:
                return {"error": "PDU too short"}
            result.update(
                {"addr": (pdu[1] << 8) | pdu[2], "qty": (pdu[3] << 8) | pdu[4]}
            )
        elif func in (5, 6):
            if len(pdu) < 5:
                return {"error": "PDU too short"}
            result.update(
                {"addr": (pdu[1] << 8) | pdu[2], "value": (pdu[3] << 8) | pdu[4]}
            )
        elif func in (15, 16):
            if len(pdu) < 6:
                return {"error": "PDU too short"}
            byte_cnt = pdu[5]
            if len(pdu) < 6 + byte_cnt:
                return {"error": "PDU incomplete"}
            reg_bytes = pdu[6 : 6 + byte_cnt]
            if func == 15:
                result.update(
                    {
                        "addr": (pdu[1] << 8) | pdu[2],
                        "qty": (pdu[3] << 8) | pdu[4],
                        "raw_bytes": reg_bytes,
                    }
                )
            else:
                reg_values = [
                    (reg_bytes[i] << 8) | reg_bytes[i + 1]
                    for i in range(0, len(reg_bytes), 2)
                ]
                result.update(
                    {
                        "addr": (pdu[1] << 8) | pdu[2],
                        "qty": (pdu[3] << 8) | pdu[4],
                        "values": reg_values,
                    }
                )
        else:
            return {"error": f"Unsupported function code: {func}"}
        return result


class ModbusTCPSlaveResponder(ModbusSlaveResponder):
    """TCP 响应器（不附加 CRC，需额外包装 MBAP）"""

    def __init__(self, register_pool, on_write=None):
        # TCP 无需 CRC 校验工具，传入 None
        super().__init__(register_pool, None, on_write=on_write)

    def _append_crc(self, frame: bytearray):
        return bytes(frame)  # TCP 不附加 CRC

    def build(self, req):
        """构建 TCP PDU（不含从站地址，不含 CRC）"""
        raw = super().build(req)
        if raw is None:
            return None
        # 父类返回的帧格式为 [slave, func, data...]（无 CRC），TCP 需去掉从站地址
        if len(raw) > 1:
            return raw[1:]
        return raw

    def wrap_mbap(self, trans_id, unit_id, pdu_bytes):
        """封装 7 字节的 MBAP 报文头（含 Unit ID 字节）"""
        length = len(pdu_bytes) + 1  # +1 表示 Unit ID 字节
        mbap = bytearray(
            [
                (trans_id >> 8) & 0xFF,
                trans_id & 0xFF,
                0,
                0,
                (length >> 8) & 0xFF,
                length & 0xFF,
                unit_id,
            ]
        )
        return bytes(mbap) + pdu_bytes


class ModbusTCPSimulator:
    """Modbus TCP 从站模拟器"""

    def __init__(self, ip, port, slave_ids, gui_signals=None):
        self.ip = ip
        self.port = port
        self.slave_ids = slave_ids
        self.logger = LogSystem(gui_signals=gui_signals)
        self.register_loader = RegisterLoader()
        self.server_socket = None
        self.running = False
        self.clients = []
        self.threads = []

        self.port_name = f"{ip}:{port}"  # 兼容 UI 的字典键名
        self.slave_pools = {}
        self.slave_responders = {}

        for sid in slave_ids:
            pool = ModbusSlaveRegisterPool()
            self.slave_pools[(self.port_name, sid)] = pool
            # 写入操作后通过信号通知 UI 立即刷新
            on_write = None
            if gui_signals:
                on_write = gui_signals.register_updated.emit
            self.slave_responders[(self.port_name, sid)] = ModbusTCPSlaveResponder(
                pool, on_write=on_write
            )
        self.logger.log_event("Modbus TCP 节点初始化完成")

    def load_registers(self, filepath):
        for sid in self.slave_ids:
            self.register_loader.load_auto(
                filepath, self.slave_pools[(self.port_name, sid)]
            )

    def _recvall(self, sock, n):
        data = bytearray()
        while len(data) < n:
            packet = sock.recv(n - len(data))
            if not packet:
                return None
            data.extend(packet)
        return data

    def start(self):
        self.running = True
        self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            self.server_socket.bind((self.ip, self.port))
        except OSError as e:
            self.logger.log_event(f"[{self.port_name}] 绑定地址失败: {e}")
            raise OSError(
                f"TCP 地址 {self.ip}:{self.port} 无效或已被占用。\n" f"系统错误: {e}"
            ) from e
        self.server_socket.listen(5)
        self.logger.log_event(f"TCP 监听已开启 -> {self.ip}:{self.port}")

        t = threading.Thread(target=self.accept_clients, daemon=True)
        self.threads.append(t)
        t.start()

    def accept_clients(self):
        while self.running:
            try:
                client_sock, addr = self.server_socket.accept()
                self.logger.log_event(f"TCP 客户端已连接: {addr}")
                self.clients.append(client_sock)
                t = threading.Thread(
                    target=self.handle_client, args=(client_sock, addr), daemon=True
                )
                t.start()
            except Exception as e:
                self.logger.log_event(f"[{self.port_name}] accept_clients 异常: {e}")
                break

    def _build_exception_response(self, trans_id, unit_id, func, except_code):
        """构造 Modbus TCP 异常响应的完整帧（MBAP + 异常PDU）"""
        except_pdu = bytearray([func | 0x80, except_code])
        length = len(except_pdu) + 1  # +1 表示 Unit ID 字节
        mbap = bytearray(
            [
                (trans_id >> 8) & 0xFF,
                trans_id & 0xFF,
                0,
                0,
                (length >> 8) & 0xFF,
                length & 0xFF,
                unit_id,
            ]
        )
        return bytes(mbap) + bytes(except_pdu)

    def handle_client(self, client_sock, addr):
        parser = ModbusTCPSlaveFrameParser()
        while self.running:
            try:
                mbap = self._recvall(client_sock, 7)
                if not mbap:
                    break
                length = (mbap[4] << 8) | mbap[5]
                pdu = self._recvall(client_sock, length - 1)
                if not pdu:
                    break

                trans_id = (mbap[0] << 8) | mbap[1]
                unit_id = mbap[6]
                func_code = pdu[0] if len(pdu) > 0 else 0
                full_frame = mbap + pdu
                parsed = parser.parse(mbap, pdu)

                self.logger.log_master_frame(
                    full_frame, parsed, port=self.port_name, slave_id=unit_id
                )

                # 解析错误 → 返回异常响应：非法功能码 (01)
                if parsed.get("error"):
                    err_resp = self._build_exception_response(
                        trans_id, unit_id, func_code, 0x01
                    )
                    client_sock.sendall(err_resp)
                    continue

                # 从站ID不匹配 → 返回异常响应：从站设备故障 (0B)
                if unit_id not in self.slave_ids:
                    err_resp = self._build_exception_response(
                        trans_id, unit_id, func_code, 0x0B
                    )
                    client_sock.sendall(err_resp)
                    continue

                responder = self.slave_responders.get((self.port_name, unit_id))
                if responder:
                    resp_pdu = responder.build(parsed)
                    if resp_pdu:
                        resp_full = responder.wrap_mbap(trans_id, unit_id, resp_pdu)
                        client_sock.sendall(resp_full)
                        self.logger.log_slave_frame(
                            resp_full, port=self.port_name, slave_id=unit_id
                        )
                    else:
                        # build() 返回 None → 返回异常响应：从站设备故障 (04)
                        err_resp = self._build_exception_response(
                            trans_id, unit_id, func_code, 0x04
                        )
                        client_sock.sendall(err_resp)
            except Exception:
                break

        self.logger.log_event(f"TCP 客户端断开: {addr}")
        client_sock.close()
        if client_sock in self.clients:
            self.clients.remove(client_sock)

    def stop(self):
        self.running = False
        if self.server_socket:
            self.server_socket.close()
        for c in self.clients:
            c.close()
        self.logger.log_event("Modbus TCP 模拟器已安全停止")
