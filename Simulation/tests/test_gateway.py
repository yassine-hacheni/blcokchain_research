from dataclasses import replace

from src.core.device import verify_record


def test_signature_tampered_payload_rejected(harness):
    dev, gw, ledger, store = harness
    rec = dev.make_record(10.0, payload=b"sensor:20.0")
    assert verify_record(ledger.public_key(dev.device_id), rec)
    forged = replace(rec, payload=b"sensor:999.0")  # payload changed, sig kept
    assert not verify_record(ledger.public_key(dev.device_id), forged)
    result = gw.submit(forged, 10.0)
    assert not result.accepted and result.reason == "rejected_signature"


def test_replay_counter_rejected(harness):
    dev, gw, ledger, store = harness
    rec = dev.make_record(1.0)
    assert gw.submit(rec, 1.0).accepted
    replay = gw.submit(rec, 1.1)  # same counter
    assert not replay.accepted and replay.reason == "rejected_replay"


def test_stale_timestamp_rejected(harness):
    dev, gw, ledger, store = harness
    rec = dev.make_record(0.0)  # timestamp 0, submitted at t=100 (window 30s)
    result = gw.submit(rec, 100.0)
    assert not result.accepted and result.reason == "rejected_stale"
    # The authenticated (but stale) counter is consumed: next record is clean.
    nxt = gw.submit(dev.make_record(100.0), 100.0)
    assert nxt.accepted and not nxt.violation


def test_counter_gap_accepted_but_violation(harness):
    dev, gw, ledger, store = harness
    gw.submit(dev.make_record(1.0), 1.0)
    gap = dev.make_record(2.0, counter_delta=3)
    result = gw.submit(gap, 2.0)
    assert result.accepted and result.violation


def test_revoked_credential_rejected(harness):
    dev, gw, ledger, store = harness
    gw.revoke_device(dev.device_id, 5.0, reason="manual")
    result = gw.submit(dev.make_record(6.0), 6.0)
    assert not result.accepted and result.reason == "rejected_revoked"


def test_reputation_quarantine_after_violations():
    from src.core.device import Device
    from src.core.gateway import Gateway
    from src.core.ledger import SimulatedLedger
    from src.core.offchain import OffchainStore

    ledger = SimulatedLedger()
    store = OffchainStore()
    dev = Device.from_seed("device-000", seed=7)
    ledger.register(dev.device_id, dev.public_key_bytes)
    gw = Gateway(ledger, store, env=None, batch_size=100, interval_s=None,
                 reputation_enabled=True, alpha=0.5, tau=0.6, seed=7)
    # Repeated policy violations: S = .5, .25 ... -> quarantine below tau=0.6
    for t in range(1, 4):
        gw.submit(dev.make_record(float(t), payload=b"POLICY:bad"), float(t))
    assert dev.device_id in gw.quarantined
    assert dev.device_id in gw.revoked_at


def test_anchor_and_auditor_detects_store_tamper(harness):
    from src.core.auditor import Auditor

    dev, gw, ledger, store = harness
    recs = [dev.make_record(float(i)) for i in range(1, 6)]
    for i, r in enumerate(recs, start=1):
        assert gw.submit(r, float(i)).accepted
    anchor = gw.flush(10.0)
    assert anchor is not None and ledger.anchors_committed_at(100.0)
    auditor = Auditor(ledger, store)
    assert not auditor.audit(100.0).detected
    store.tamper(recs[2].leaf, b"TAMPERED")
    outcome = Auditor(ledger, store).audit(100.0)
    assert outcome.detected and outcome.batch_seq == anchor.seq
