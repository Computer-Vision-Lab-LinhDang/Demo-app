import sys

from PyQt5.QtWidgets import QApplication

from .main_window import MainWindow
from .services.edge_cli_client import EdgeCliClient


def main(argv=None):
    argv = argv or sys.argv
    app = QApplication(argv)
    client = EdgeCliClient()
    window = MainWindow(client=client)
    window.show()
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
