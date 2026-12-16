"""pbik: pbip-kit's own PBIR / TMDL command line tool (Python standard library; jsonschema optional)."""
__version__ = "0.53.0"

from . import deskgate as _deskgate  # noqa: E402

_deskgate.install()      # v1.13.23: no write to a report, and nothing done to a Desktop window, goes round the gate
