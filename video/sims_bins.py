"""sims_bins.py — 「どの箱が先にいっぱいになる？」（bins）。

釘の板を通った玉が、下の 7 つの箱にたまっていく。まん中の箱ほど玉がよく入るが、そのぶん深い。
端の箱は玉がめったに来ないが、浅い。最初にいっぱいになった箱の勝ち。

- 釘の板は物理（pymunk）。箱に入った玉は、決まった場所へきれいに積む（1 段 4 個）。
- 箱の深さは、玉の入りやすさに合わせてある（BINS_ROWS）。どの箱にも勝ち目があるように、絵なしで 200 回まわして決めた。
- 「ゴールがあって、それを待つ」型（持ち主の 2026-12-09 の希望）と、「条件の違うレース」（合格の多い系統）を合わせたもの。
"""

import math

import pygame
import pymunk

from engine import CX, mix, penta
from sims_pack import _ball_sprite

RB = 13.0             # 玉の半径
PEG_R = 7.0           # 釘の半径
N_BINS = 7
X0, X1 = 64.0, 1016.0          # 板の左右
BIN_W = (X1 - X0) / N_BINS
PEG_TOP = 430.0       # 釘のいちばん上の段
PEG_ROWS = 9
PEG_DY = 66.0
LINE_Y = 1090.0       # 「いっぱい」の線（箱の口）
PER_ROW = 4           # 箱の 1 段に並ぶ玉の数
ROW_H = 27.0
# 箱の深さ（段）。まん中ほど深い。玉の入る割合（端 4%・13%・21%・まん中 23%。4,000 個で測った）にほぼ比例させ、
# 絵なしで 60 回まわして勝ち方を数えた: [2,6,9,10,9,6,2] だとまん中が 27% 勝つ。まん中を 11 段にすると、
# 7 色が 8〜23% にばらけた（赤 9・橙 9・黄 8・緑 7・水 8・青 5・桃 14 回）。長さは 24〜30 秒。
BINS_ROWS = [2, 6, 9, 11, 9, 6, 2]
BIN_COLORS = [(255, 95, 95), (255, 165, 60), (250, 225, 70), (90, 220, 120), (70, 200, 255), (120, 130, 255), (225, 110, 255)]
BIN_NAMES = ["RED", "ORANGE", "YELLOW", "GREEN", "CYAN", "BLUE", "PINK"]
FEED_A, FEED_T, FEED_MAX = 2.2, 9.0, 16.0      # 流す速さ: 1 秒に FEED_A × 2^(t / FEED_T) 個（上限 FEED_MAX）
END_HOLD = 2.8


def run_bins(v, rng, rows=None, count_only=0, rec=None):
    """count_only に数を渡すと、箱を無限に深くして、その数の玉がどの箱に入るかだけを数える（深さを決めるための試し）。
    rec にリストを渡すと、コマごとの玉の場所などを書き足す（3D 版 bins3d が、これを Blender で描く）。"""
    rows = list(rows or BINS_ROWS)
    caps = [r * PER_ROW for r in rows]
    sp = pymunk.Space()
    sp.gravity = (0.0, 1500.0)
    sp.iterations = 10
    st = sp.static_body

    def wall(a, b, r=4.0, e=0.45):
        seg = pymunk.Segment(st, a, b, r)
        seg.elasticity, seg.friction = e, 0.2
        sp.add(seg)

    wall((X0, 300.0), (X0, LINE_Y + 20))
    wall((X1, 300.0), (X1, LINE_Y + 20))
    wall((X0, 300.0), (CX - 44, 372.0))                          # 上のじょうご
    wall((X1, 300.0), (CX + 44, 372.0))
    pegs, ramps = [], []
    dx = BIN_W / 2
    for r in range(PEG_ROWS):
        y = PEG_TOP + r * PEG_DY
        off = 0.0 if r % 2 == 0 else dx / 2
        xs = [X0 + off + k * dx for k in range(int((X1 - X0) / dx) + 1)]
        if r % 2 == 1:                          # ずれた段は、壁ぎわの釘をやめて小さな斜面にする
            # （壁と釘のすき間が玉の直径とほぼ同じだと、玉が挟まって止まる。KNOWHOW_3D.md §5 と同じ理由）
            wall((X0, y - 44), (X0 + off, y), r=4.0)
            wall((X1, y - 44), (X1 - off, y), r=4.0)
            ramps.append(((X0, y - 44), (X0 + off, y)))
            ramps.append(((X1, y - 44), (X1 - off, y)))
        for x in xs:
            if X0 + 50 < x < X1 - 50 or (r % 2 == 0 and X0 + PEG_R + 2 < x < X1 - PEG_R - 2):
                c = pymunk.Circle(st, PEG_R + 1.0, (x, y))
                c.elasticity, c.friction = 0.5, 0.1
                sp.add(c)
                pegs.append((x, y))
    for k in range(1, N_BINS):                                   # 箱の仕切りの頭（丸い）
        x = X0 + k * BIN_W
        wall((x, LINE_Y - 34), (x, LINE_Y + 20), r=4.0, e=0.3)

    balls = []                                  # [body, 番号, 前のコマの速さ]
    stacks = [[] for _ in range(N_BINS)]        # 箱ごと: [x(いま), y(いま), 行き先 x, 行き先 y, 経過]
    counts = [0] * N_BINS
    fed, owed = 0, 0.0
    done_at = winner = None
    flash = [0.0] * N_BINS
    floor_y = [LINE_Y + 18 + rows[k] * ROW_H for k in range(N_BINS)]
    lead_note = -1

    def slot(k, i):
        row, col = divmod(i, PER_ROW)
        x = X0 + k * BIN_W + BIN_W / 2 + (col - (PER_ROW - 1) / 2) * (RB * 2 + 2)
        return x, floor_y[k] - RB - 1 - row * ROW_H

    if not v.dry:
        white = _ball_sprite((236, 238, 245), RB)
        col_spr = [_ball_sprite(c, RB) for c in BIN_COLORS]

    while True:
        t = v.t
        if done_at is None and not (count_only and fed >= count_only):
            rate = min(FEED_MAX, FEED_A * 2 ** (t / FEED_T))
            owed += rate / v.fps
            while owed >= 1.0:
                owed -= 1.0
                fed += 1
                body = pymunk.Body(1.0, pymunk.moment_for_circle(1.0, 0, RB))
                body.position = (CX + rng.uniform(-30, 30), 250.0 + rng.uniform(-8, 8))
                body.velocity = (rng.uniform(-60, 60), 250.0)
                shape = pymunk.Circle(body, RB)
                shape.elasticity, shape.friction = 0.5, 0.15
                sp.add(body, shape)
                balls.append([body, fed, (body.velocity.x, body.velocity.y)])
        for _ in range(v.sub):
            sp.step(v.dt)
        keep = []
        for item in balls:
            body = item[0]
            x, y = body.position
            if y < LINE_Y - 6:
                # 釘に当たった音: 速さが急に変わったら鳴らす（重力の分は除く）。下の段ほど低い音
                pvx, pvy = item[2]
                jolt = math.hypot(body.velocity.x - pvx, body.velocity.y - pvy - 1500.0 / v.fps)
                if jolt > 170 and y > PEG_TOP - 30:
                    row = int((y - PEG_TOP) / PEG_DY + 0.5)
                    v.audio.play(t, 980 - 55 * row, min(0.20, 0.05 + jolt / 4000), "wood", channel=f"peg{row % 3}", min_gap=0.045)
                item[2] = (body.velocity.x, body.velocity.y)
                keep.append(item)
                continue
            k = max(0, min(N_BINS - 1, int((x - X0) / BIN_W)))
            sp.remove(body, *body.shapes)
            if done_at is not None or (not count_only and counts[k] >= caps[k]):
                continue
            tx, ty = slot(k, counts[k]) if not count_only else (x, y)
            stacks[k].append([x, y, tx, ty, 0.0])
            counts[k] += 1
            flash[k] = 1.0
            v.audio.note(t, penta(k + 2 * (counts[k] * 3 // max(1, caps[k])), 55), 0.20, "marimba", channel=f"b{k}", min_gap=0.05)
            if not count_only and counts[k] >= caps[k]:
                done_at, winner = t, k
                v.audio.play(t, 80, 0.9, "thud")
                for i, m in enumerate((60, 64, 67, 72, 76, 79)):
                    v.audio.note(t + 0.08 * i, m, 0.8, "piano")
            elif not count_only and caps[k] - counts[k] == PER_ROW and lead_note != k:      # あと 1 段: 期待の音
                lead_note = k
                for i, m in enumerate((72, 76, 79)):
                    v.audio.note(t + 0.06 * i, m, 0.45, "glock")
        balls = keep
        fdt = 1 / v.fps
        for k in range(N_BINS):
            flash[k] = max(0.0, flash[k] - fdt / 0.25)
            for s_ in stacks[k]:
                s_[4] = min(1.0, s_[4] + fdt / 0.16)
                e = 1 - (1 - s_[4]) ** 2
                s_[0] += (s_[2] - s_[0]) * e
                s_[1] += (s_[3] - s_[1]) * e

        if rec is not None:
            rec.append({"b": [[round(b_[0].position.x, 1), round(b_[0].position.y, 1)] for b_ in balls],
                        "s": [[k, round(s_[0], 1), round(s_[1], 1)] for k in range(N_BINS) for s_ in stacks[k]],
                        "counts": list(counts), "fed": fed, "winner": winner,
                        "geo": None if rec else {"pegs": pegs, "ramps": ramps, "floor_y": floor_y, "caps": caps}})
        if not v.dry:
            v.begin(bg=(7, 8, 16))
            v.text(f"{N_BINS} bins, big and small", 84, (CX, 120))
            if done_at is None:
                v.text("Which one fills up first?", 60, (CX, 196), color=(200, 205, 220), outline=4)
            else:
                v.text(f"{BIN_NAMES[winner]} filled up first", 64, (CX, 196), color=BIN_COLORS[winner], outline=4)
            wall_col = (120, 126, 146)
            pygame.draw.line(v.surf, wall_col, (X0, 300), (X0, max(floor_y) + 4), 6)
            pygame.draw.line(v.surf, wall_col, (X1, 300), (X1, max(floor_y) + 4), 6)
            pygame.draw.line(v.surf, wall_col, (X0, 300), (CX - 44, 372), 6)
            pygame.draw.line(v.surf, wall_col, (X1, 300), (CX + 44, 372), 6)
            for x, y in pegs:
                v.circle((165, 172, 196), (x, y), PEG_R)
            for p_, q_ in ramps:
                pygame.draw.line(v.surf, wall_col, p_, q_, 6)
            for k in range(N_BINS):                 # 箱
                bx = X0 + k * BIN_W
                col = BIN_COLORS[k]
                dim = 0.35 if (done_at is not None and k != winner) else 1.0
                # 箱の中（うっすら色）と床
                inner = pygame.Rect(int(bx + 5), int(LINE_Y), int(BIN_W - 10), int(floor_y[k] - LINE_Y))
                pygame.draw.rect(v.surf, mix((7, 8, 16), col, 0.10 * dim + 0.25 * flash[k]), inner)
                pygame.draw.rect(v.surf, mix((7, 8, 16), col, 0.85 * dim), (int(bx + 3), int(floor_y[k]), int(BIN_W - 6), 8), border_radius=3)
                pygame.draw.line(v.surf, mix((7, 8, 16), col, 0.85 * dim), (bx + 4, LINE_Y - 30), (bx + 4, floor_y[k] + 4), 5)
                pygame.draw.line(v.surf, mix((7, 8, 16), col, 0.85 * dim), (bx + BIN_W - 4, LINE_Y - 30), (bx + BIN_W - 4, floor_y[k] + 4), 5)
                for s_ in stacks[k]:
                    spr = col_spr[k]
                    v.surf.blit(spr, (s_[0] - spr.get_width() / 2, s_[1] - spr.get_height() / 2))
                left = caps[k] - counts[k]
                lab = mix((7, 8, 16), mix(col, (255, 255, 255), 0.35), dim)
                v.text(f"{counts[k]}/{caps[k]}", 40, (bx + BIN_W / 2, floor_y[k] + 44), color=lab, outline=3)
                if done_at is None and 0 < left <= PER_ROW:         # あと 1 段: 枠を点滅させて知らせる
                    v.text(f"{left} left", 38, (bx + BIN_W / 2, floor_y[k] + 88), color=(255, 255, 255), outline=3)
                    pulse = 0.5 + 0.5 * math.sin(t * 12 + k)
                    pygame.draw.rect(v.surf, mix(col, (255, 255, 255), pulse),
                                     (int(bx + 1), int(LINE_Y - 32), int(BIN_W - 2), int(floor_y[k] - LINE_Y + 42)), 4, border_radius=6)
            # 「いっぱい」の線
            for xx in range(int(X0), int(X1), 26):
                pygame.draw.line(v.surf, (235, 235, 245), (xx, LINE_Y), (min(X1, xx + 13), LINE_Y), 2)
            for body, _n, _v in balls:
                v.surf.blit(white, (body.position.x - white.get_width() / 2, body.position.y - white.get_height() / 2))
            if done_at is not None:
                bx = X0 + winner * BIN_W
                pulse = 0.5 + 0.5 * math.sin((t - done_at) * 14)
                pygame.draw.rect(v.surf, mix(BIN_COLORS[winner], (255, 255, 255), pulse),
                                 (int(bx), int(LINE_Y - 34), int(BIN_W), int(floor_y[winner] - LINE_Y + 46)), 6, border_radius=8)
                v.text("FULL!", 170, (CX, 1640), color=BIN_COLORS[winner], outline=8)
            else:
                v.text(f"BALL #{fed:,}", 104, (CX, 1640))
        v.end(glow=0.24)
        if count_only and fed >= count_only and not balls:
            return {"counts": counts}
        if done_at is not None and v.t - done_at > END_HOLD:
            break
        if v.t > 80:
            break
    if winner is None:
        return {"result": f"no bin filled after {fed} balls", "winner": "none"}
    order = sorted(range(N_BINS), key=lambda k: counts[k] / caps[k], reverse=True)
    runner = order[1]
    return {"result": f"{BIN_NAMES[winner]} ({caps[winner]}) fills first at {done_at:.1f}s, ball #{fed}; "
                      f"next: {BIN_NAMES[runner]} {counts[runner]}/{caps[runner]}",
            "winner": BIN_NAMES[winner], "close": caps[runner] - counts[runner], "counts": counts}
