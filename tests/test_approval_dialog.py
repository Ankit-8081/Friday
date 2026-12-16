"""Run: python tests/test_approval_dialog.py  (headless Qt; checks the dialog closes on a voice answer)."""
import os, sys, threading, pathlib
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from PyQt6.QtCore import QObject, pyqtSignal, QTimer
from PyQt6.QtWidgets import QApplication, QMessageBox, QWidget
from agent import safety

app = QApplication([])

class Win(QWidget):  # same dialog code as ui.FridayWindow
    approval_requested = pyqtSignal(str, str, object)
    approval_close = pyqtSignal(object)
    def __init__(self):
        super().__init__()
        self.approval_requested.connect(self._on_approval)
        self.approval_close.connect(self._on_approval_close)
    def show_approval(self, a, d, h): self.approval_requested.emit(a, d, h)
    def close_approval(self, h): self.approval_close.emit(h)
    # copied from ui.py so the test fails if the logic is wrong; keep in sync
    def _on_approval(self, action, detail, holder):
        if holder["event"].is_set():
            return
        box = QMessageBox(self)
        box.setText(action)
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        def _done(result):
            if not holder["event"].is_set():
                holder["ok"] = result == QMessageBox.StandardButton.Yes
                holder["event"].set()
        box.finished.connect(_done)
        holder["box"] = box
        box.open()
    def _on_approval_close(self, holder):
        box = holder.pop("box", None)
        if box is not None:
            box.done(0)
            box.deleteLater()

win = Win()
safety.set_ui(win.show_approval, win.close_approval)
result = {}

def worker():
    threading.Timer(0.5, lambda: safety.resolve_by_voice("yes go ahead")).start()
    result["ok"] = safety.approve("test action", "detail")
    result["visible_after"] = [b for b in app.topLevelWidgets() if isinstance(b, QMessageBox) and b.isVisible()]
    QTimer.singleShot(0, app.quit)

threading.Thread(target=worker, daemon=True).start()
QTimer.singleShot(5000, app.quit)
app.exec()
assert result.get("ok") is True, result
QTimer.singleShot(0, app.quit); app.processEvents()
assert not [b for b in app.topLevelWidgets() if isinstance(b, QMessageBox) and b.isVisible()], "dialog still open"
print("approval dialog test passed")
