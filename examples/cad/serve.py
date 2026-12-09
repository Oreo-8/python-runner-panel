"""Start one converter worker so simultaneous conversions stay bounded."""
import sys
from gunicorn.app.wsgiapp import run

sys.argv = ["gunicorn", "--bind", "0.0.0.0:5058", "--workers", "1",
            "--threads", "2", "--timeout", "150", "--access-logfile", "-", "server:app"]
run()
