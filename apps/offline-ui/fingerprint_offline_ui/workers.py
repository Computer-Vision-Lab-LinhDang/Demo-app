from PyQt5.QtCore import QObject, QRunnable, pyqtSignal, pyqtSlot


class WorkerSignals(QObject):
    started = pyqtSignal(str)
    finished = pyqtSignal(str, object)
    failed = pyqtSignal(str, str)


class CommandWorker(QRunnable):
    def __init__(self, name, fn, *args, **kwargs):
        super().__init__()
        self.name = name
        self.fn = fn
        self.args = args
        self.kwargs = kwargs
        self.signals = WorkerSignals()

    @pyqtSlot()
    def run(self):
        self.signals.started.emit(self.name)
        try:
            result = self.fn(*self.args, **self.kwargs)
            self.signals.finished.emit(self.name, result)
        except Exception as exc:
            self.signals.failed.emit(self.name, "{}: {}".format(type(exc).__name__, exc))
