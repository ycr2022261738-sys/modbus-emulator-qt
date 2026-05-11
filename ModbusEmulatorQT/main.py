import sys
import os

from PyQt5.QtCore import Qt

# 修复虚拟环境中 Qt 平台插件找不到的问题
import PyQt5

_pyqt5_dir = os.path.dirname(PyQt5.__file__)
_plugins_dir = os.path.join(_pyqt5_dir, "Qt5", "plugins")
_platforms_dir = os.path.join(_plugins_dir, "platforms")
if os.path.exists(_platforms_dir):
    os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = _platforms_dir

from PyQt5.QtWidgets import QApplication
from ui.main_window import ModbusEmulatorApp


def main():
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

    app = QApplication(sys.argv)

    window = ModbusEmulatorApp()
    window.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
