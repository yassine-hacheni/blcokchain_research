import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from src.core.device import Device  # noqa: E402
from src.core.gateway import Gateway  # noqa: E402
from src.core.ledger import SimulatedLedger  # noqa: E402
from src.core.offchain import OffchainStore  # noqa: E402


@pytest.fixture()
def harness():
    """One registered device + gateway (no SimPy env: seal via flush)."""
    ledger = SimulatedLedger()
    store = OffchainStore()
    dev = Device.from_seed("device-000", seed=42)
    ledger.register(dev.device_id, dev.public_key_bytes)
    gw = Gateway(ledger, store, env=None, batch_size=100, interval_s=None, seed=42)
    return dev, gw, ledger, store
