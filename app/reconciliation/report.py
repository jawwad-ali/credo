"""One day's result as a JSON document, for people who do not read the database."""

import json
from collections import Counter
from collections.abc import Sequence
from datetime import date, datetime

from app.reconciliation.models import ReconciliationBreak


def report_key(run_date: date) -> str:
    """One object per checked day. S3 versioning keeps what earlier runs wrote."""
    return f"reports/{run_date.isoformat()}.json"


def build_report(
    run_date: date, breaks: Sequence[ReconciliationBreak], checked_at: datetime
) -> str:
    return json.dumps(
        {
            "run_date": run_date.isoformat(),
            "checked_at": checked_at.isoformat(),
            "break_count": len(breaks),
            "breaks_by_kind": dict(Counter(found.kind.value for found in breaks)),
            "breaks": [
                {
                    "kind": found.kind.value,
                    "payment_id": str(found.payment_id) if found.payment_id else None,
                    "details": found.details,
                }
                for found in breaks
            ],
        },
        indent=2,
    )
