"""Loopback aktarıcısı: hız ve gecikme hesabı, saldırgan kararları."""

import random

import pytest

from src import demo, protocol_v2 as v2
from src.protocol import Header
from src.relay import Attacker, Link

CFG = demo.load_config()


def test_link_serializes_packets():
    link = Link(delay_ms=50, rate_kbit=250)
    # (58 + 42) byte * 8 / 250 kbit/s = 3,2 ms; ikinci paket birincinin arkasından
    assert link.arrival_ns(0, 58) == pytest.approx(3.2e6 + 50e6)
    assert link.arrival_ns(0, 58) == pytest.approx(6.4e6 + 50e6)
    assert link.arrival_ns(int(1e9), 58) == pytest.approx(1e9 + 3.2e6 + 50e6)   # hat boşalmış


def timeline(attack):
    return demo.Timeline(10, 10, 10, attack)


def test_loss_rate_follows_timeline():
    a = Attacker(CFG, timeline("surekli"), seed=1)
    assert a.state(5)[1] == pytest.approx(CFG["base_loss_pct"] / 100)
    assert a.state(15)[1] == pytest.approx(CFG["attacks"]["surekli"]["loss_pct"] / 100)
    assert a.state(25)[1] == pytest.approx(CFG["base_loss_pct"] / 100)


def test_pulsed_attack_is_off_in_second_half_period():
    a = Attacker(CFG, timeline("darbeli"), seed=1)
    period = CFG["attacks"]["darbeli"]["period_s"]
    assert a.state(10 + 0.5 * period)[1] > a.state(10 + 1.5 * period)[1]


def test_manual_command_overrides_timeline():
    a = Attacker(CFG, timeline("yok"), seed=1)
    a.manual, a.manual_since = "surekli", 3
    assert a.state(4)[0] == "surekli"


def test_targeted_attack_drops_at_most_one_fragment_per_attempt():
    cfg = {**CFG, "base_loss_pct": 0}
    a = Attacker(cfg, timeline("hedefli"), seed=2)
    hit = 0
    for msg in range(400):
        drops = sum(a.drop(15, v2.pack_data(Header(2, msg, 1, i, 28, 10), b"x" * 98), upstream=True)
                    for i in range(28))
        assert drops <= 1
        hit += drops
    assert hit / 400 == pytest.approx(CFG["attacks"]["hedefli"]["kill_attempt"], abs=0.08)


def test_attacker_is_reproducible():
    def run(seed):
        a = Attacker(CFG, timeline("surekli"), seed)
        rng = random.Random(0)
        return [a.drop(rng.uniform(0, 30), b"\x03" + bytes(20), True) for _ in range(500)]
    assert run(5) == run(5)


# --- Protokol saldırıları (katman 2) ---

def fragments(msg, attempt, count=6):
    return [v2.pack_data(Header(2, msg, attempt, i, count, 10), b"x" * 98) for i in range(count)]


def test_forged_ack_has_invalid_tag():
    a = Attacker(CFG, timeline("sahte_ack"), seed=3)
    out = a.inject(15, fragments(4, 1)[0])
    assert [t for t, _ in out] == ["sensor"]
    assert v2.unpack_ack(b"gercek-anahtar" * 2, out[0][1]) == "sahte"
    assert a.inject(15, fragments(4, 1)[1]) == []          # denemede bir kez


def test_fake_fragment_goes_behind_the_middle_fragment():
    a = Attacker(CFG, timeline("sahte_parca"), seed=3)
    out = [x for f in fragments(4, 1) for x in a.inject(15, f)]
    assert len(out) == 1 and out[0][0] == "gateway_arkasina"
    h, _ = v2.unpack_data(out[0][1])
    assert (h.msg_id, h.attempt, h.index) == (4, 255, 3)


def test_single_buffer_is_broken_by_one_inline_fake():
    """v1'in tek tamponu: araya giren tek sahte parça denemeyi boşa çıkarır; v2'nin iki tamponu dayanır."""
    fake = v2.pack_data(Header(2, 4, 255, 3, 6, 10), b"y" * 98)
    stream = fragments(4, 1)[:4] + [fake] + fragments(4, 1)[4:]
    for buffers, expected in ((1, None), (2, b"x" * 98 * 6)):
        r = v2.Reassembler(98, buffers)
        results = [r.add(*v2.unpack_data(p)) for p in stream]
        assert results[-1] == expected


def test_replay_sends_an_old_complete_attempt_periodically():
    a = Attacker(CFG, timeline("tekrar"), seed=3)
    for msg in range(3):
        for f in fragments(msg, 1):
            a.inject(11, f)
    first = a.replay(12)
    assert first == fragments(0, 1)                      # en eski tam deneme
    assert a.replay(12.5) == []                          # süre dolmadı
    assert a.replay(12 + CFG["attacks"]["tekrar"]["replay_period_s"]) == fragments(0, 1)


# --- netns modu (katman 3): root gerektirmeyen parçalar ---

def test_link_without_rate_only_delays():
    assert Link(delay_ms=0, rate_kbit=None).arrival_ns(123, 1500) == 123


def test_command_file_is_read_once_per_change(tmp_path):
    from src.relay import read_command
    path = tmp_path / "kontrol"
    assert read_command(path, 0) == (None, 0)
    path.write_text("saldiri surekli\n")
    command, stamp = read_command(path, 0)
    assert command == "saldiri surekli"
    assert read_command(path, stamp) == (None, stamp)


def test_netem_change_command(monkeypatch):
    from src import relay
    calls = []
    monkeypatch.setattr(relay.subprocess, "run", lambda args, **kw: calls.append(args))
    netem = relay.NetemControl(CFG, seed=7, suffix="-w1")
    netem.set(CFG["base_loss_pct"] / 100)               # değişiklik yok: komut yok
    assert calls == []
    netem.set(0.03)
    assert [c[3] for c in calls] == ["sensor-w1", "gateway-w1"]
    assert [c[4:9] for c in calls] == [["tc", "qdisc", "change", "dev", "veth-s"], ["tc", "qdisc", "change", "dev", "veth-g"]]
    assert all("3%" in c and "50ms" in c and "250kbit" in c for c in calls)
    assert calls[0][calls[0].index("seed") + 1] != calls[1][calls[1].index("seed") + 1]   # iki yön bağımsız


def test_netns_mode_requires_root(monkeypatch):
    from scripts import demo as runner
    monkeypatch.setattr(runner.os, "geteuid", lambda: 1000)
    with pytest.raises(SystemExit, match="root"):
        runner.check_netns("")


def test_netns_attacker_leaves_random_loss_to_netem():
    a = Attacker({**CFG, "base_loss_pct": 100}, timeline("yok"), seed=1, emulate_loss=False)
    assert not a.drop(5, b"\x03" + bytes(20), True)


def test_net_suffix_starting_with_dash():
    """netns ekleri "-w0" gibi tireyle başlar; demo bu yüzden "--net-suffix=-w0" biçiminde geçirir."""
    from src import relay
    args = relay.parse_args(["--run-dir", "x", "--t0", "0", "--net-suffix=-w0"])
    assert args.net_suffix == "-w0"
