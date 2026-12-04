"""Payments platform — production-grade MVP (modular monolith).

Top-level package. Business modules (payments, ledger, reconciliation,
webhooks, auth) are added in later phases under this package. Phase 0 wires
only the cross-cutting infrastructure: config, logging, DB/Redis, health.
"""

__version__ = "0.1.0"
