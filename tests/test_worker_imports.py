"""Each worker must load every model its tables point to, on its own.

A worker is a separate process that imports only what it uses. If a model with a
foreign key is loaded but its target table's model is not, SQLAlchemy fails at the
first write. Other tests can't catch this: they share one Python process where
every model is already imported. So each check here starts a fresh interpreter.
"""

import subprocess
import sys
from pathlib import Path

import pytest

_PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Accessing fk.column resolves the target table, as the first write would.
_RESOLVE_FOREIGN_KEYS = """
import importlib, sys
importlib.import_module(sys.argv[1])
from app.db.base import Base
for table in Base.metadata.tables.values():
    for foreign_key in table.foreign_keys:
        foreign_key.column
"""


@pytest.mark.parametrize(
    "module",
    [
        "app.workers.relay",
        "app.workers.ledger_consumer",
        "app.workers.fee_sync",
        "notification_service.worker",
        "app.reconciliation.job",
    ],
)
def test_worker_process_can_resolve_its_foreign_keys(module: str) -> None:
    result = subprocess.run(  # noqa: S603 - fixed arguments defined in this file
        [sys.executable, "-c", _RESOLVE_FOREIGN_KEYS, module],
        cwd=_PROJECT_ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
