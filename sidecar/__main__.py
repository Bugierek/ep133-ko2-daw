import sys
import threading

from . import notifier as notifier_module
from .methods import METHODS
from .protocol import Notifier, serve

if __name__ == "__main__":
    lock = threading.Lock()
    notifier = Notifier(sys.stdout, lock)
    notifier_module.start(notifier)
    serve(METHODS, sys.stdin, sys.stdout, lock=lock)
