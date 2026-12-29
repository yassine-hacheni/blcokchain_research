"""Shared scenario helpers: independent RNG streams, devices, payloads,
traffic patterns and the gateway-submission wrapper (sync or queued)."""
from __future__ import annotations

import math
import random
import struct

import numpy as np

from src.core.device import Device, derive_seed_int
from src.core.gateway import Gateway
from src.core.ledger import LedgerConditions, SimulatedLedger


def payload_rng(seed: int, device_id: str) -> random.Random:
    return random.Random(derive_seed_int(seed, f"payload:{device_id}"))


def traffic_rng(seed: int, device_id: str) -> random.Random:
    return random.Random(derive_seed_int(seed, f"traffic:{device_id}"))


def sensor_payload(rng: random.Random, device_id: str, counter: int) -> bytes:
    """Sensor-like payload (value in a plausible range)."""
    value = rng.uniform(-10.0, 40.0)
    return b"sensor:" + struct.pack(">d", value) + f":{device_id}:{counter}".encode()


def make_devices(num_devices: int, seed: int, ledger) -> list[Device]:
    devices = []
    for i in range(num_devices):
        dev = Device.from_seed(f"device-{i:03d}", seed)
        ledger.register(dev.device_id, dev.public_key_bytes)
        devices.append(dev)
    return devices


def lognormal_rng(seed: int, label: str) -> np.random.Generator:
    return np.random.default_rng(derive_seed_int(seed, label))


def make_ledger(cfg: dict, seed: int) -> SimulatedLedger:
    """Build a simulated ledger from ``cfg['ledger']`` or legacy ``anchor_latency``."""
    ledger_cfg = cfg.get("ledger")
    if ledger_cfg:
        conditions = LedgerConditions.from_config(ledger_cfg)
    else:
        anchor_cfg = cfg.get("anchor_latency", {})
        conditions = None
    ledger = SimulatedLedger(conditions=conditions, seed=seed)
    if conditions is None:
        # Legacy anchor_latency parameters are passed as gateway defaults; store
        # them on the ledger so schedule_commit can use them when called from gateway.
        ledger._legacy_anchor = anchor_cfg  # type: ignore[attr-defined]
    return ledger


def gateway_queue_kwargs(cfg: dict) -> dict:
    gw = cfg.get("gateway", {}) or {}
    return {
        "service_rate_rec_s": (
            float(gw["service_rate_rec_s"])
            if gw.get("service_rate_rec_s") is not None
            else None
        ),
        "queue_capacity": (
            int(gw["queue_capacity"]) if gw.get("queue_capacity") is not None else None
        ),
        "backpressure": bool(gw.get("backpressure", True)),
        "max_retries": int(gw.get("max_retries", 2)),
        "retry_delay_s": float(gw.get("retry_delay_s", 0.05)),
    }


def submit_record(env, gateway: Gateway, record, on_result=None, on_drop=None):
    """SimPy generator: submit directly (unlimited legacy) or via bounded queue.

    ``on_result(record, result, t_enqueue, t_service_start, t_finish)`` is called
    either immediately (sync path) or when the queue worker finishes.
    ``on_drop(record, t_drop)`` is called when the record is finally dropped
    (queue overflow without backpressure or after retries are exhausted).
    """
    if not gateway.queueing_enabled:
        res = gateway.submit(record, env.now)
        if on_result is not None:
            now = float(env.now)
            on_result(record, res, now, now, now)
        return
    attempts = 0
    while True:
        ok = gateway.enqueue(record, env.now, on_result=on_result, retries=attempts)
        if ok:
            return
        attempts += 1
        if not gateway.backpressure or attempts > gateway.max_retries:
            gateway.stats["dropped_no_retry"] = gateway.stats.get("dropped_no_retry", 0) + 1
            if on_drop is not None:
                on_drop(record, float(env.now))
            return
        gateway.queue_retries += 1
        yield env.timeout(gateway.retry_delay_s)


def traffic_multiplier(cfg: dict, sim_time: float) -> float:
    """Traffic shape: constant or periodic bursts multiplying the arrival rate."""
    pattern = str(cfg.get("traffic_pattern", "constant"))
    if pattern != "bursty":
        return 1.0
    tp = cfg.get("traffic", {}) or {}
    period = float(tp.get("period_s", 60.0))
    dur = float(tp.get("burst_duration_s", 10.0))
    mult = float(tp.get("burst_multiplier", 4.0))
    phase = float(tp.get("phase_s", 0.0))
    if period <= 0:
        return 1.0
    return mult if ((sim_time + phase) % period) < dur else 1.0


def in_coordinated_window(sim_time: float, period_s: float = 60.0, window_s: float = 10.0) -> bool:
    """Shared attack windows so compromised devices act in a coordinated way."""
    if period_s <= 0:
        return True
    return (float(sim_time) % period_s) < window_s


def make_gateway(
    cfg: dict,
    ledger: SimulatedLedger,
    store,
    env,
    seed: int,
    *,
    batch_size: int,
    interval_s: float | None,
    overrides: dict | None = None,
) -> Gateway:
    """Instantiate a Gateway with common config sections (queue, reputation)."""
    anchor_cfg = cfg.get("anchor_latency", {}) or {}
    rep_cfg = cfg.get("reputation", {}) or {}
    kwargs = dict(
        batch_size=batch_size,
        interval_s=interval_s,
        timestamp_window_s=float(cfg.get("timestamp_window_s", 30)),
        anchor_median_s=float(anchor_cfg.get("median_s", 0.8)),
        anchor_sigma=float(anchor_cfg.get("sigma", 0.5)),
        seed=seed,
    )
    kwargs.update(gateway_queue_kwargs(cfg))
    if overrides:
        kwargs.update(overrides)
    return Gateway(ledger, store, env=env, **kwargs)
