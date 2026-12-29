"""Ledger adapters: simulated ledger model vs real Fabric prototype.

The SimPy scenarios use ``SimulatedLedger`` directly.  These adapters provide
a uniform interface for integration code that wants to submit/query Merkle
anchors either against the simulated model or against the separate real
Hyperledger Fabric prototype service (``fabric/service/app.py``).
"""
from src.adapters.base import AnchorResult, LedgerAdapter
from src.adapters.fabric_http import FabricAdapter
from src.adapters.simulated import SimulatedAdapter

__all__ = ["AnchorResult", "LedgerAdapter", "FabricAdapter", "SimulatedAdapter"]
