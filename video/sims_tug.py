"""sims_tug.py — 綱引き: 条件の違う 2 つの砲台が、陣地を押し合う（試作 2026-12-12）

上と下に砲台。1 発当たるごとに、相手の陣地を 1 つぶん自分の色に変える。相手の陣地を全部取ったら勝ち。
片方は「数秒ごとに撃つ速さが 2 倍」（最初は遅い）。もう片方は「どんどん門が増える」か「最初から何門もある」。
数字は、遅いほうが相手の陣地をほぼ全部（93〜103%）取った所で、速さ 2 倍がやっと追いつくように選んである。
= 最後の 1 段まで押し込まれてから巻き返すか、その前に押し切られるかが、回ごとに変わる。

`cannons`（3 つの砲台が別々の壁を撃つ。よく伸びた型）の「待つ型」版。ゴール（相手の陣地が 0）に向かって線が動く。
"""

import math

import numpy as np
import pygame

import variants
from engine import CX, W, mix
from sims_tower import COLOR_SETS, _fmt

BG = (5, 7, 13)
COLS, ROWS = 20, 20
CELL = 45
FX0 = CX - COLS * CELL // 2          # 陣地の左はし
FTOP = 450
FBOT = FTOP + ROWS * CELL            # 1350
PER_ROW = 16                         # 砲台を 1 列に並べる数

# （相手の種類, 1 門が 1 秒に撃つ数, 「何秒ごとに速さ 2 倍」, 「何秒ごとに 1 門追加」, 「最初から何門」, 陣地の半分の体力）
# 右の数字は、ばらつきがないとしたときに、相手がいちばん押し込む割合（100% を超えると、速さ 2 倍は間に合わない）。
# 総当たりで探した組。数字を変えたら、このファイルの末尾の試算（python sims_tug.py）で確かめる。
TUG_PRESETS = [
    ("add", 5, 4, 0.5, 0, 1200),      # 99.9%
    ("fixed", 4, 5, 0, 20, 1200),     # 98.4%
    ("add", 4, 4, 0.5, 0, 1000),      # 95.9%
    ("fixed", 5, 5, 0, 24, 2000),     # 96.1%
]


def _rate(kind, t, r, D, E, n):
    """（門の数, 全体で 1 秒に撃つ数）"""
    if kind == "double":
        return 1, r * 2 ** (t / D)
    if kind == "add":
        k = 1 + int(t / E)
        return k, r * k
    return n, r * n


def run_tug(v, rng, preset=None):
    nrng = np.random.default_rng(rng.randrange(1 << 30))
    other, r, D, E, n_fixed, H = preset or variants.pick(rng, TUG_PRESETS)
    cset = variants.pick(rng, COLOR_SETS, shift=3)
    pair = rng.sample(cset, 2)
    kinds = ["double", other]
    rng.shuffle(kinds)                              # どちらが上に来るかは回ごとに変わる
    order = []                                      # マスが上の色に変わっていく順（上の段から。段の中はばらばら）
    for row in range(ROWS):
        cs = list(range(COLS))
        rng.shuffle(cs)
        order += [(c, row) for c in cs]
    N = COLS * ROWS
    sides = []
    for i, kind in enumerate(kinds):
        label = {"double": f"x2 speed / {D:g}s", "add": f"+1 cannon / {E:g}s", "fixed": f"{n_fixed} cannons, no growth"}[kind]
        sides.append({"kind": kind, "label": label, "name": pair[i][0], "col": pair[i][1], "level": 0, "guns": 1,
                      "flash": 0.0, "shots": [], "sparks": [], "tick": -9.0, "low": 1.0})
    pos = 0.0                                       # + で上が押している。±H で決着
    t0 = 1.0
    step = 0                                        # 1/60 秒の通し番号（試し書き出しと本番で、同じ結果にするため）
    winner, win_at = None, None
    beat = 0.0
    stall = [0.0, 0.0]                              # 取り分が 8% を切ってから過ごした秒数（上, 下）
    chord = [60, 67]

    def gun_xs(i, k):
        xs = []
        for j in range(min(k, PER_ROW * 5)):
            row, col = divmod(j, PER_ROW)
            in_row = min(PER_ROW, k - row * PER_ROW)
            x = FX0 + COLS * CELL * (col + 0.5) / in_row
            xs.append((x, FTOP - 34 - row * 30) if i == 0 else (x, FBOT + 34 + row * 30))
        return xs

    for k_, m in enumerate((67, 72)):               # 出だしの合図（最初の 1 秒は条件を読む時間で、弾が出ない）
        v.audio.note(0.12 + 0.16 * k_, m, 0.5, "glock")
    while True:
        now = v.t
        dt = 1.0 / v.fps
        for _ in range(60 // v.fps):
            step += 1
            ts = step / 60.0
            t = ts - t0
            if winner is not None or t <= 0:
                continue
            for i, s in enumerate(sides):
                k, per_sec = _rate(s["kind"], t, r, D, E, n_fixed)
                lam = per_sec / 60.0
                shots = int(nrng.poisson(lam)) if lam < 50 else max(0, int(round(nrng.normal(lam, math.sqrt(lam)))))
                pos += shots if i == 0 else -shots
                if s["kind"] == "double" and int(t / D) != s["level"]:
                    s["level"] = int(t / D)
                    s["flash"] = 0.4
                    v.audio.note(ts, 72 + 2 * s["level"], 0.55, "piano", dur=0.5)
                if s["kind"] == "add" and k != s["guns"]:
                    s["flash"] = 0.25
                    v.audio.play(ts, 900 + 12 * k, 0.22, "click", channel=f"a{i}", min_gap=0.2)
                s["guns"] = k
                if shots and ts - s["tick"] > 0.085:
                    s["tick"] = ts
                    v.audio.note(ts, chord[i] + (12 if int(ts * 4) % 2 else 0), 0.2, "marimba")
                xs = gun_xs(i, k)
                for _k in range(min(shots, 3)):                     # 見た目の弾（多いときは一部だけ描く）
                    gx, gy = xs[int(nrng.integers(len(xs)))]
                    s["shots"].append([gx + float(nrng.uniform(-4, 4)), gy + (22 if i == 0 else -22)])
            share = (pos + H) / (2 * H)                             # 上の取り分 0〜1
            sides[0]["low"] = min(sides[0]["low"], share)
            sides[1]["low"] = min(sides[1]["low"], 1 - share)
            if share < 0.08:
                stall[0] += 1 / 60
            if 1 - share < 0.08:
                stall[1] += 1 / 60
            if abs(pos) >= H:
                winner, win_at = (0 if pos > 0 else 1), ts
                pos = H if pos > 0 else -H
                v.audio.play(ts, 110, 0.7, "thud")
                for k_, m in enumerate((60, 64, 67, 72, 76)):
                    v.audio.note(ts + 0.07 * k_, m, 0.8, "piano")
            elif min(share, 1 - share) < 0.12 and ts - beat > 0.25 + 2.0 * min(share, 1 - share):
                beat = ts                                           # 追い込まれると、鼓動のような低い音。近いほど速い
                v.audio.play(ts, 70, 0.5, "thud", channel="beat")
        share = (pos + H) / (2 * H)
        owned = int(round(share * N))
        front_y = FTOP + CELL * owned / COLS
        for i, s in enumerate(sides):
            sgn = 1 if i == 0 else -1
            for b in s["shots"]:
                b[1] += sgn * 2600 * dt
            hit = [b for b in s["shots"] if (b[1] >= front_y if i == 0 else b[1] <= front_y)]
            for b in hit[:3]:
                s["sparks"].append([b[0], front_y, 0.0])
            s["shots"] = [b for b in s["shots"] if not (b[1] >= front_y if i == 0 else b[1] <= front_y)]
            for sp_ in s["sparks"]:
                sp_[2] += dt
            s["sparks"] = [sp_ for sp_ in s["sparks"] if sp_[2] < 0.15][-30:]
            s["flash"] = max(0.0, s["flash"] - dt)

        if not v.dry:
            v.begin(bg=BG)
            t = max(0.0, (now if win_at is None else win_at) - t0)
            v.text("Who takes the whole field?", 80, (CX, 128))
            for idx, (c_, r_) in enumerate(order):
                col = sides[0]["col"] if idx < owned else sides[1]["col"]
                near = abs(idx - owned) < COLS                      # 境目の 1 段は明るく
                pygame.draw.rect(v.surf, mix(BG, col, 0.78 if near else 0.5),
                                 (FX0 + c_ * CELL + 1, FTOP + r_ * CELL + 1, CELL - 2, CELL - 2), border_radius=4)
            pygame.draw.rect(v.surf, (235, 238, 245), (FX0 - 4, FTOP - 4, COLS * CELL + 8, ROWS * CELL + 8), 3, border_radius=8)
            for i, s in enumerate(sides):
                col = s["col"]
                k, per_sec = _rate(s["kind"], t, r, D, E, n_fixed)
                ly = 226 if i == 0 else FBOT + 212
                v.text(s["label"], 62, (CX, ly), color=col, outline=4)
                v.text(f"{_fmt(per_sec)} shots/s", 44, (CX, ly + 54), color=mix(BG, col, 0.85), outline=2)
                mine = share if i == 0 else 1 - share
                if 0.06 < mine and winner is None:                                     # 取り分（%）を、自分の陣地の中に大きく出す
                    py = (FTOP + front_y) / 2 if i == 0 else (front_y + FBOT) / 2
                    warn = mine < 0.12 and winner is None
                    v.text(f"{mine * 100:.0f}%", 96 if not warn else 110, (CX, py),
                           color=(255, 255, 255) if not warn else (255, 235, 120), outline=6)
                for bx, by in s["shots"]:
                    pygame.draw.line(v.surf, mix(col, (255, 255, 255), 0.6), (bx, by), (bx, by + (26 if i == 0 else -26)), 4)
                for sx, sy, age in s["sparks"]:
                    v.circle(mix((255, 255, 255), col, age / 0.15), (sx, sy), 6 + 60 * age)
                glow = s["flash"] / 0.4
                up = -1 if i == 1 else 1                            # 砲身の向き（上の砲台は下向き）
                for gx, gy in gun_xs(i, k):
                    big = 1.0 + (0.3 * min(s["level"], 7) if s["kind"] == "double" else 0.0)
                    wdt = max(12, min(30, COLS * CELL / max(1, min(k, PER_ROW)) - 8)) * big
                    body_c = mix(mix((60, 66, 80), col, 0.6), (255, 255, 255), min(1.0, glow))
                    pygame.draw.rect(v.surf, body_c, (int(gx - wdt / 2), int(gy - 10), int(wdt), 20), border_radius=5)
                    bw_ = int(max(4, wdt * 0.4))
                    pygame.draw.rect(v.surf, body_c, (int(gx - bw_ / 2), int(gy + (8 if up == 1 else -24)), bw_, 16), border_radius=3)
            if winner is not None:
                band = pygame.Surface((W, 300), pygame.SRCALPHA)
                band.fill((0, 0, 0, 185))
                v.surf.blit(band, (0, 760))
                v.text(f"{sides[winner]['name']} WINS", 150, (CX, 865), color=sides[winner]["col"], outline=7)
                low = sides[winner]["low"]
                v.text(f"came back from {max(1, round(low * 100))}%" if low < 0.25 else f"in {win_at - t0:.1f}s",
                       80, (CX, 980), outline=5)
        v.end(glow=0.4)
        if winner is not None and now - win_at > 3.0:
            break
        if now > 90:
            break
    if winner is None:
        return {"result": "no winner", "winner": "nobody"}
    w = sides[winner]
    return {"result": f"{w['name']} ({w['label']}) takes the field at {win_at - t0:.1f}s; "
                      f"winner was down to {w['low'] * 100:.0f}%",
            "winner": w["kind"], "winner_name": w["name"], "low": round(w["low"], 3),
            "loser_low": round(sides[1 - winner]["low"], 3), "stall": round(stall[1 - winner], 2),
            "rules": [s["label"] for s in sides], "top": sides[0]["kind"]}


if __name__ == "__main__":                          # 試算: 組ごとに 40 回まわして、勝ち方と長さを見る
    import engine
    for p in TUG_PRESETS:
        wins, lens, lows = {}, [], []
        for seed in range(1, 41):
            vid = engine.Video("", fps=30, dry=True)
            m = run_tug(vid, engine.Rng(seed), preset=p)
            lens.append(vid.finish())
            wins[m["winner"]] = wins.get(m["winner"], 0) + 1
            lows.append(m.get("low", 0))
        print(p, wins, "長さ", round(min(lens), 1), "〜", round(max(lens), 1),
              "勝った側の最小の取り分（中央値）", f"{sorted(lows)[20] * 100:.0f}%")
