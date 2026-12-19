"""Demo bileşenleri: ağ geçidinin kontrolleri ve kısa bir uçtan uca loopback koşusu."""

import time
from pathlib import Path

import pytest
import yaml

from src import demo, protocol, protocol_v2 as v2, signatures
from src.demo_gateway import Gateway

CFG = demo.load_config()
MODEL = demo.Model(CFG)
HMAC = b"h" * 32


@pytest.fixture(scope="module")
def keys():
    return {alg: signatures.keygen(alg) for alg in ("ML-DSA-44", "Falcon-padded-512")}


def gateway(keys, floor, tmp_path):
    return Gateway(CFG, MODEL, {a: k[0] for a, k in keys.items()}, HMAC, floor,
                   demo.JsonLog(tmp_path / "g.jsonl"), time.monotonic_ns())


def datagrams(keys, alg, msg_id, batch=2, attempt=1, tamper=False):
    readings = bytes(range(batch * 32))
    sig = signatures.sign(alg, protocol.signed_data(alg, msg_id, batch, 32, readings), keys[alg][1])
    if tamper:
        sig = bytes([sig[0] ^ 1]) + sig[1:]
    chunks = protocol.fragment(readings + sig, CFG["fragment_bytes"])
    return [v2.pack_data(protocol.Header(protocol.ALG_IDS[alg], msg_id, attempt, i, len(chunks), batch), c)
            for i, c in enumerate(chunks)]


def deliver(g, packets):
    out = [g.handle(p) for p in packets]
    return out[-1]


def reasons(tmp_path):
    return [e.get("reason", e["type"]) for e in demo.read_log(tmp_path / "g.jsonl")]


def test_valid_message_is_acked_and_replay_is_not_redelivered(keys, tmp_path):
    g = gateway(keys, 1, tmp_path)
    ack = deliver(g, datagrams(keys, "ML-DSA-44", 5))
    assert v2.unpack_ack(HMAC, ack) == (5, 1)
    assert v2.unpack_ack(HMAC, deliver(g, datagrams(keys, "ML-DSA-44", 5, attempt=2))) == (5, 2)
    assert deliver(g, datagrams(keys, "ML-DSA-44", 4)) is None          # eski mesaj
    g.log.close()
    assert reasons(tmp_path) == ["kabul", "tekrar", "eski"]


def test_floor_and_bad_signature_are_rejected(keys, tmp_path):
    g = gateway(keys, 2, tmp_path)
    assert deliver(g, datagrams(keys, "Falcon-padded-512", 1)) is None  # kategori 1 < taban 2
    assert deliver(g, datagrams(keys, "ML-DSA-44", 2, tamper=True)) is None
    g.log.close()
    assert reasons(tmp_path) == ["taban", "imza"]


def test_short_loopback_run(tmp_path):
    """Gerçek süreçlerle kısa bir koşu (~15 s): mesajlar gider, ACK'lenir, özet yazılır."""
    from scripts import demo as runner
    raw = yaml.safe_load(demo.CONFIG.read_text())
    raw["demo"]["timeline_s"] = {"normal": 4, "attack": 4, "recovery": 3}
    config = tmp_path / "demo.yaml"
    config.write_text(yaml.safe_dump(raw, allow_unicode=True))
    r = runner.launch(tmp_path / "kosu", "surekli", 1, 5, True, port_offset=311, config=config)
    try:
        deadline = time.monotonic() + 60
        while not r.finished() and time.monotonic() < deadline:
            time.sleep(0.5)
    finally:
        summary = runner.finish(r)
    accepted = [e for e in demo.read_log(r.run_dir / "gateway.jsonl") if e["type"] == "kabul"]
    assert summary["messages"] >= 5
    assert len(accepted) >= summary["messages"] - 2       # birkaç mesaj kaybolabilir
    assert (r.run_dir / "ozet.json").exists()
