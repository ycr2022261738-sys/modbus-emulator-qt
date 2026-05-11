Modbus 从站模拟器 (基于 PyQt5)

通用的 Modbus RTU / TCP 从站模拟器，支持可视化界面操作。

---

## 文件结构

```
ModbusEmulatorQT/
├── main.py                        # 程序入口
├── README.md                      # 本文件
├── sample_registers.json          # 示例寄存器 JSON 文件
│
├── core/                          # 核心模块（协议与模拟器）
│   ├── __init__.py
│   ├── modbus_register.py         # 寄存器池 + 寄存器加载器
│   ├── modbus_protocol.py         # CRC、RTU 帧解析、响应构建
│   ├── modbus_tcp.py              # TCP 专用解析/响应/模拟器
│   └── serial_simulator.py        # 多串口多从站 RTU 模拟器
│
├── ui/                            # 用户界面模块
│   ├── __init__.py
│   ├── config_panel.py            # 顶部配置面板
│   ├── register_table.py          # 寄存器显示表格及编辑逻辑
│   └── main_window.py             # 主窗口
│
└── utils/                         # 工具模块
    ├── __init__.py
    ├── log.py                     # 日志系统 + GUISignals
    └── helpers.py                 # get_available_ports 等通用函数
```

---

## 模块职责

| 文件 | 说明 |
|------|------|
| `main.py` | 程序入口：DPI 设置、Qt 插件路径修复、启动主窗口 |
| `core/modbus_register.py` | `ModbusSlaveRegisterPool` 线圈/寄存器数组管理、16/32 位读写<br>`RegisterLoader` 从 JSON 加载初始值 |
| `core/modbus_protocol.py` | `CrcCheck` CRC-16 计算<br>`ModbusSlaveFrameParser` RTU 帧解析<br>`ModbusSlaveResponder` 响应 PDU 构建 |
| `core/modbus_tcp.py` | `ModbusTCPSlaveFrameParser` TCP MBAP+PDU 解析<br>`ModbusTCPSlaveResponder` 继承 RTU 响应器、包装 MBAP<br>`ModbusTCPSimulator` TCP 服务器模拟器 |
| `core/serial_simulator.py` | `MultiPortMultiSlaveSimulator` 多串口监听/帧读取/分发/应答 |
| `ui/config_panel.py` | 顶部两行控件：模式、串口/IP、从站 ID、寄存器类型、波特率/端口、校验位、启动/停止按钮、加载 JSON 按钮 |
| `ui/register_table.py` | 左侧寄存器表格、双击编辑、动态 32 位行管理 |
| `ui/main_window.py` | 主窗口组合面板+表格+日志，控制启动/停止/JSON 加载 |
| `utils/log.py` | `LogSystem` 文件+终端日志<br>`GUISignals` 跨线程通知 UI |
| `utils/helpers.py` | `get_available_ports()` 串口枚举 |

---

## 依赖

```bash
pip install pyserial PyQt5
```

---

## 运行

```bash
python main.py
```

---

## 寄存器 JSON 格式

示例 (`sample_registers.json`)：

```json
{
    "holding_registers": {
        "0": 100,
        "1": 200,
        "2": 65535,
        "3": 32767
    },
    "coils": {
        "0": 1,
        "5": 1
    },
    "discrete_inputs": {
        "0": 0
    },
    "input_registers": {
        "10": 300
    }
}
```

> 支持 `coils`、`discrete_inputs`、`holding_registers`、`input_registers` 四种寄存器类型。

### 加载方式

1. **启动前加载**：点击「加载 JSON」选择文件，启动模拟器后自动载入。
2. **运行时加载**：模拟器运行中点击「加载 JSON」，直接写入内存。

---

## 使用说明

1. 选择模式：**Modbus RTU** 或 **Modbus TCP**
2. 配置通信参数（串口/波特率 或 IP/端口）
3. 选择从站 ID（`All` = 1-16 号从站同时运行）
4. 选择显示的寄存器类型
5. （可选）点击「加载 JSON」加载寄存器初始值
6. 点击「启动模拟器」
7. 双击表格单元格可手动修改寄存器值（支持负数、小数、32 位大整数）

---

## Qt 平台插件问题

如果在虚拟环境中遇到 `Could not find the Qt platform plugin "windows"` 错误，`main.py` 已内置自动修复逻辑，会设置 `QT_QPA_PLATFORM_PLUGIN_PATH` 环境变量。
