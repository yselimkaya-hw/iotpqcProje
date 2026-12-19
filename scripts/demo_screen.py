"""Canlı ekran (curses): sensör, ağ geçidi ve aktarıcının kayıtlarını izler, saldırıyı tuşla değiştirir.

scripts/demo.py çağırır. Kayıtları okur, hiçbir sürece doğrudan karışmaz; yalnızca tuşa basılınca
koşu klasöründeki "kontrol" dosyasına "saldiri <ad>" yazar (aktarıcı okur).
"""

import curses
import json
import time
from pathlib import Path

BARS = " ▁▂▃▄▅▆▇█"
SHORT = {"ML-DSA-44": "M", "ML-DSA-65": "6", "Falcon-padded-512": "F", "SLH-DSA-SHA2-128s": "S"}
NAMES = {"yok": "yok", "surekli": "sürekli", "darbeli": "darbeli", "hedefli": "hedefli",
         "sahte_ack": "sahte ACK", "tekrar": "eski mesaj tekrarı", "sahte_parca": "sahte parça"}
KEYS = {ord("0"): "yok", ord("1"): "surekli", ord("2"): "darbeli", ord("3"): "hedefli",
        ord("4"): "sahte_ack", ord("5"): "tekrar", ord("6"): "sahte_parca"}
PHASES = {"normal": "SALDIRISIZ", "saldiri": "SALDIRI", "donus": "DÖNÜŞ"}


class Tail:
    """Bir JSON satırları dosyasının yeni satırlarını okur."""

    def __init__(self, path: Path):
        self.path, self.offset, self.rest = path, 0, ""

    def read(self) -> list[dict]:
        if not self.path.exists():
            return []
        with self.path.open() as f:
            f.seek(self.offset)
            text = self.rest + f.read()
            self.offset = f.tell()
        lines = text.split("\n")
        self.rest = lines.pop()                 # yarım kalmış son satır
        return [json.loads(line) for line in lines if line.strip()]


def pct(x: float) -> str:
    return f"%{x:.1f}".replace(".", ",")


def label(alg: str, impl: str, batch: int) -> str:
    return f"{alg} ({impl}), B = {batch}"


class State:
    def __init__(self, run):
        self.run = run
        self.tails = {k: Tail(run.run_dir / f"{k}.jsonl") for k in ("sensor", "gateway", "relay")}
        self.start, self.done = None, False
        self.messages, self.relay, self.events = [], [], []
        self.rejected = {}

    def update(self) -> None:
        for m in self.tails["sensor"].read():
            if m["type"] == "basla":
                self.start = m
            elif m["type"] == "bitti":
                self.done = True
            else:
                if self.messages:
                    p = self.messages[-1]
                    old = (p["algorithm"], p["implementation"], p["batch"])
                    new = (m["algorithm"], m["implementation"], m["batch"])
                    if old != new:
                        why = "uygun seçenek yok, yedek" if m["fallback"] else "seçim değişti"
                        self.events.append((m["sign_t"], f"{why}: {SHORT.get(old[0], '?')} B={old[2]} → "
                                                         f"{label(*new)}"))
                self.messages.append(m)
        for e in self.tails["gateway"].read():
            if e["type"] == "red":
                self.rejected[e["reason"]] = self.rejected.get(e["reason"], 0) + 1
                self.events.append((e["t"], f"ağ geçidi reddetti ({e['reason']}): mesaj {e['msg_id']}"))
        for r in self.tails["relay"].read():
            if self.relay and r["attack"] != self.relay[-1]["attack"]:
                self.events.append((r["t"], f"saldırı: {NAMES.get(r['attack'], r['attack'])}"))
            self.relay.append(r)


def spark(values: list[float | None], top: float) -> str:
    out = []
    for v in values:
        out.append(" " if v is None else BARS[min(len(BARS) - 1, round(v / top * (len(BARS) - 1)))])
    return "".join(out)


def draw(win, s: State) -> None:
    win.erase()
    height, width = win.getmaxyx()
    row = 0

    def put(text: str, attr=0) -> None:
        nonlocal row
        if row < height - 1:
            win.addnstr(row, 0, text, width - 1, attr)
        row += 1

    tl, t = s.run.timeline, (time.monotonic_ns() - s.run.t0_ns) / 1e9
    red, green, bold = curses.color_pair(1), curses.color_pair(2), curses.A_BOLD
    put(f"PQC imzalı uyarlamalı iletim — canlı demo ({s.run.info['mode']})    "
        f"t = {max(0, t):.0f} s / {tl.total_s:.0f} s", bold)
    put("ZAMAN HIZLANDIRILMIŞ: T_s = 0,1 s (stres senaryosu, deadline 2 s)", curses.A_REVERSE)
    info = s.run.info
    cap = "yok" if info["cap_multiple"] is None else f"{info['cap_multiple']:g}×"
    phase = PHASES[tl.phase(max(0.0, t))]
    put(f"Taban: {info['floor']}   Enerji sınırı: {cap}   Histerezis: {'açık' if info['hysteresis'] else 'kapalı'}"
        f"   Evre: {phase} (saldırı {tl.normal_s:.0f}-{tl.normal_s + tl.attack_s:.0f} s"
        f"{', elle' if tl.attack == 'elle' else ''})")
    attack = s.relay[-1] if s.relay else {"attack": "yok", "loss_pct": 0, "kill_attempt": 0}
    detail = (f"deneme başına %{attack['kill_attempt'] * 100:.0f} olasılıkla tek parça" if attack["kill_attempt"]
              else f"{pct(attack['loss_pct'])} kayıp")
    if attack["attack"] == "sahte_ack":
        detail += " + her denemeye sahte ACK"
    put(f"Saldırı: {NAMES.get(attack['attack'], attack['attack'])} ({detail})",
        (red | bold) if attack["attack"] != "yok" else green)
    put("Tuşlar: 0 yok   1 sürekli   2 darbeli   3 hedefli   4 sahte ACK   5 eski mesaj   6 sahte parça   q çıkış")
    put("")
    if not s.messages or not s.start:
        put("Sensör başlıyor...")
        win.refresh()
        return
    m = s.messages[-1]
    put(f"Kayıp       gerçek {pct(attack['loss_pct'])}   tahmin {pct(m['est_loss'])}      "
        f"Gecikme tahmini {m['est_delay']:.0f} ms")
    nominal = s.start["nominal"]
    line = f"Seçim       {label(m['algorithm'], m['implementation'], m['batch'])}   kategori {m['category']}"
    attr = 0
    if m["fallback"]:
        line += f"   UYGUN SEÇENEK YOK: yedek, en çok {m['max_attempts']} deneme"
        attr = red
    elif m["category"] < nominal["category"]:
        line += f"   KATEGORİ DÜŞTÜ (saldırısız: {nominal['algorithm']}, kategori {nominal['category']})"
        attr = red
    put(line, attr | bold)
    recent = s.messages[-10:]
    energy = sum(x["energy_uj"] for x in recent) / sum(x["batch"] for x in recent)
    put(f"Enerji      okuma başına {energy / 1000:.2f} mJ (son 10 mesaj)   saldırısız optimum "
        f"{s.start['nominal_uj'] / 1000:.2f} mJ   → {energy / s.start['nominal_uj']:.1f}×".replace(".", ","))
    readings = sum(x["batch"] for x in s.messages)
    delivered = sum(x["batch"] for x in s.messages if x["delivered"])
    on_time = sum(x["on_time"] for x in s.messages)
    put(f"Okumalar    üretilen {readings}   zamanında {on_time}   geç {delivered - on_time}   "
        f"kayıp {readings - delivered}")
    if m["pending"]:
        h = s.run.info["hysteresis_cfg"]
        put(f"Histerezis  daha ucuz seçenek {label(*m['pending'])} bekliyor: onay {m['agreed']}/{h['confirm']}, "
            f"son değişimden beri {m['since_change']}/{h['dwell_messages'] + 1} mesaj")
    else:
        put("Histerezis  bekleyen değişim yok")
    put(f"Reddedilen  ağ geçidi: {', '.join(f'{k} {v}' for k, v in sorted(s.rejected.items())) or 'yok'}   "
        f"sahte ACK (sensör): {m['forged_acks']}")
    inj = attack.get("injected", {})
    put(f"Saldırgan   sahte ACK {inj.get('sahte_ack', 0)} (v1'de sessiz kayıp olurdu: {inj.get('v1_sessiz_kayip', 0)})"
        f"   eski mesaj {inj.get('tekrar', 0)}   sahte parça {inj.get('sahte_parca', 0)}"
        f"   (birleştirici: {s.run.info['buffers']} tampon)")
    put("")
    # Son 'columns' saniye, sütun başına 2 s
    columns = max(10, min(90, width - 11))
    step = 2.0
    times = [t - (columns - i) * step for i in range(columns)]

    def at(rows, key, tkey, when):
        value = None
        for r in rows:
            if r[tkey] <= when:
                value = r[key]
            else:
                break
        return value

    true = [at(s.relay, "loss_pct", "t", w) for w in times]
    est = [at(s.messages, "est_loss", "sign_t", w) for w in times]
    top = 6.0
    put(f"Son {columns * step:.0f} s (sütun = {step:.0f} s, ölçek 0-%{top:.0f}):")
    put("  gerçek  " + spark(true, top))
    put("  tahmin  " + spark(est, top))
    chosen = []
    for w in times:
        x = next((r for r in reversed(s.messages) if r["sign_t"] <= w), None)
        chosen.append(" " if x is None else ("x" if x["fallback"] else SHORT.get(x["algorithm"], "?")))
    put("  seçim   " + "".join(chosen))
    put("  evre    " + "".join(" " if w < 0 else {"normal": "·", "saldiri": "#", "donus": "·"}[tl.phase(w)]
                               for w in times))
    put("  M ML-DSA-44 (kategori 2)   F Falcon (kategori 1)   6 ML-DSA-65   x yedek seçim   # saldırı penceresi")
    put("")
    put("Son olaylar:", bold)
    for when, text in sorted(s.events)[-6:]:
        put(f"  {when:6.1f} s  {text}")
    if s.done:
        put("")
        put("Koşu bitti. Çıkmak ve özeti görmek için q.", green | bold)
    win.refresh()


def show(run) -> None:
    """Ekranı açar; q'ya basılınca ya da koşu bitip q'ya basılınca döner."""
    def loop(win):
        curses.curs_set(0)
        curses.start_color()
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_RED, -1)
        curses.init_pair(2, curses.COLOR_GREEN, -1)
        win.timeout(250)
        state = State(run)
        while True:
            state.update()
            draw(win, state)
            key = win.getch()
            if key in (ord("q"), ord("Q")):
                return
            if key in KEYS:
                # Aktarıcı bu dosyayı saniyede 5 kez okur (netns modunda başka namespace'tedir)
                (run.run_dir / "kontrol").write_text(f"saldiri {KEYS[key]}\n")

    curses.wrapper(loop)
