import serial.tools.list_ports


def get_available_ports():
    """返回系统中所有可用串口列表"""
    port_list = list(serial.tools.list_ports.comports())
    return [port.device for port in port_list]
