import os
import sys

# Preserve output across browser, panel, and service restarts.
with open("/journal/console.log", "ab", buffering=0) as stream:
    os.dup2(stream.fileno(), 1)
    os.dup2(stream.fileno(), 2)
os.execv(sys.executable, [sys.executable, "-u", *sys.argv[1:]])
