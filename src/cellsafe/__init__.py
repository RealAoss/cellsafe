"""cellsafe: write and check CSV files that spreadsheet programs open safely.

Public API::

    cellsafe.writer(file, target="excel", policy="default")   # like csv.writer
    cellsafe.DictWriter(file, fieldnames, ...)                # like csv.DictWriter
    cellsafe.dumps(rows, ...) / cellsafe.dumpb(rows, ...)     # str / encoded bytes
    cellsafe.reader(file, policy=...)                         # reads back, undoes protection
    cellsafe.sanitize(value, policy) / cellsafe.unprotect(text, policy)
    cellsafe.risks(value)                                     # list[Risk]
    cellsafe.audit(path_or_text)                              # Report

The rules encode documented spreadsheet behaviour.  They were not verified
against a running Excel, LibreOffice or Google Sheets; see the README.
"""

__version__ = "0.1.2"

from ._audit import audit
from ._detect import Risk
from ._io import EncodingError
from ._kinds import KINDS, Kind
from ._policy import POLICIES, Policy, resolve_policy
from ._protect import risks, sanitize, unprotect
from ._report import Finding, Report
from ._writer import TARGETS, DictWriter, Target, Writer, dumpb, dumps, reader, writer

__all__ = [
    "KINDS",
    "POLICIES",
    "TARGETS",
    "DictWriter",
    "EncodingError",
    "Finding",
    "Kind",
    "Policy",
    "Report",
    "Risk",
    "Target",
    "Writer",
    "__version__",
    "audit",
    "dumpb",
    "dumps",
    "reader",
    "resolve_policy",
    "risks",
    "sanitize",
    "unprotect",
    "writer",
]
