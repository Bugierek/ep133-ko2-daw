import sys

from .methods import METHODS
from .protocol import serve

if __name__ == "__main__":
    serve(METHODS, sys.stdin, sys.stdout)
