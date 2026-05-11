import serial
import time
import threading

from core.modbus_register import ModbusSlaveRegisterPool, RegisterLoader
from core.modbus_protocol import CrcCheck, ModbusSlaveFrameParser, ModbusSlaveResponder
from utils.log import LogSystem


class MultiPortMultiSlaveSimulator:
    """多串口 + 多从站 RTU 模拟器核心"""

    def __init__(
        self,
        port_slave_map: dict,
        baudrate=9600,
        bytesize=8,
        parity="N",
        stopbits=1,
        gui_signals=None,
    ):
        self.port_slave_map = port_slave_map
        self.baudrate = baudrate
        self.bytesize = bytesize
        self.parity = parity
        self.stopbits = stopbits
        self._gui_signals = gui_signals  # 保存供后续使用

        self.crc = CrcCheck()
        self.parser = ModbusSlaveFrameParser(self.crc)
        self.logger = LogSystem(gui_signals=gui_signals)
        self.register_loader = RegisterLoader()

        self.ports = {}
        self.rx_buffers = {}
        self.running_flags = {}
        self.slave_pools = {}
        self.slave_responders = {}
        self.threads = []

        self._initialize()

    def load_registers(self, filepath):
        for (pt, sid), pool in self.slave_pools.items():
            self.register_loader.load_auto(filepath, pool)
            self.logger.log_event(f"已为 {pt} 的从站 {sid} 加载寄存器: {filepath}")

    def _initialize(self):
        for port_name, slave_ids in self.port_slave_map.items():
            try:
                self.ports[port_name] = serial.Serial(
                    port=port_name,
                    baudrate=self.baudrate,
                    bytesize=self.bytesize,
                    parity=self.parity,
                    stopbits=self.stopbits,
                    timeout=0,
                )
            except Exception as e:
                raise Exception(f"无法打开串口 {port_name}: {e}")

            self.rx_buffers[port_name] = bytearray()
            self.running_flags[port_name] = False

            for sid in slave_ids:
                pool = ModbusSlaveRegisterPool()
                self.slave_pools[(port_name, sid)] = pool
                # 写入操作后通过信号通知 UI 立即刷新
                on_write = None
                if self._gui_signals:
                    on_write = self._gui_signals.register_updated.emit
                self.slave_responders[(port_name, sid)] = ModbusSlaveResponder(
                    pool, self.crc, on_write=on_write
                )

        self.logger.log_event("模拟器节点初始化完成")

    def char_time(self):
        return 10.0 / self.baudrate

    def read_frame(self, port_name):
        port = self.ports[port_name]
        rx_buffer = self.rx_buffers[port_name]
        last_byte_time = time.time()
        char_t = self.char_time()
        frame_interval = char_t * 3.5

        while self.running_flags.get(port_name, False):
            now = time.time()
            try:
                data = port.read(256)
                if data:
                    rx_buffer.extend(data)
                    last_byte_time = now
                    # 最大帧长度保护，防止缓冲区无限增长
                    if len(rx_buffer) > 256:
                        self.logger.log_event(
                            f"[{port_name}] 帧超长({len(rx_buffer)}字节)，清空缓冲区"
                        )
                        rx_buffer.clear()
                else:
                    if rx_buffer and (now - last_byte_time > frame_interval):
                        frame = bytes(rx_buffer)
                        rx_buffer.clear()
                        if len(frame) >= 4:
                            return frame
            except Exception as e:
                self.logger.log_event(f"[{port_name}] 接收数据异常: {e}")
            time.sleep(char_t / 2)

    def port_thread(self, port_name):
        self.logger.log_event(
            f"监听开启 -> 端口: {port_name} | 从站: {self.port_slave_map[port_name]}"
        )
        self.running_flags[port_name] = True

        while self.running_flags.get(port_name, False):
            frame = self.read_frame(port_name)
            if not frame:
                continue

            parsed = self.parser.parse(frame)
            self.logger.log_master_frame(
                frame, parsed, port=port_name, slave_id=parsed.get("slave")
            )

            if not parsed or parsed.get("error"):
                continue

            sid = parsed.get("slave")
            if sid not in self.port_slave_map[port_name]:
                continue

            responder = self.slave_responders.get((port_name, sid))
            if responder:
                resp = responder.build(parsed)
                if resp:
                    try:
                        self.ports[port_name].write(resp)
                        self.logger.log_slave_frame(
                            resp, port=port_name, slave_id=parsed.get("slave")
                        )
                    except Exception as e:
                        self.logger.log_event(f"[{port_name}] 从站 {sid} 回写失败: {e}")

        self.logger.log_event(f"端口 {port_name} 监听已停止")

    def start(self):
        for port_name in self.port_slave_map.keys():
            t = threading.Thread(
                target=self.port_thread, args=(port_name,), daemon=True
            )
            self.threads.append(t)
            t.start()

    def stop(self):
        for port in list(self.running_flags.keys()):
            self.running_flags[port] = False
        time.sleep(0.5)
        for port in self.ports.values():
            if port.is_open:
                port.close()
        self.logger.log_event("模拟器已安全停止并释放串口")
