"""sims_dish.py — jackpot（3 段の皿。金の穴を 3 回続けて通る玉を待つ）

持ち主の参考動画（2026-12-09。皿が 4 段あり、玉を流し続けて、最後の段の当たりの穴に入るのを待つ）を受けて作った型。
「ゴールが 1 つあって、それを待つ」のが面白さ。見た目も仕掛けも自前で作ってある（他人の映像や素材は使っていない）。

決まり:
  ・玉は上の管から落ち、皿のふちの発射台から、ふちに沿って回り出す。勢いがなくなると、すり鉢の底の「穴の輪」へ寄っていく。
  ・穴は 1 段に数個。金の穴は 1 つだけ。金に入った玉は、真下の次の皿へ落ちる。黒い穴に入った玉は外れ。
  ・3 段目の金の穴に入ったら大当たり。そこで終わる。
  ・玉の色は「金の穴を通った回数」で決まる（0 回 = 銀、1 回 = 水色、2 回 = 桃色）。
  ・流す速さは、だんだん上がる（最初から速いと、最初の数秒で画面が埋まって何も分からない）。

絵は、上から見た皿の上の動き（2 次元の物理）を、斜め上から見た形に押しつぶして描いている（縦を KY 倍）。
"""

import math

import numpy as np
import pygame
import pymunk

import variants
from engine import CX, Particles, mix, penta
from sims_pack import _ball_sprite, _glow_sprite

RD = 390.0            # 皿の半径（上から見たとき）
KY = 0.36             # 斜めから見たときの、縦のつぶし具合
RB = 14.0             # 玉の半径
TIER_Y = (600, 960, 1320)      # 3 枚の皿の中心の高さ（画面）
R_RING = 150.0        # 穴が並ぶ輪の半径（すり鉢の底）
HOLE_R = 38.0         # 穴の半径
G_OUT = 900.0         # 輪より外側の傾き（内向きの加速）
G_IN = 1600.0         # 輪より内側の山の傾き（外向きの加速）
DRAG = 0.34           # 転がる玉が失う勢い（1 秒あたりの割合）
DRAG_RING = 2.6       # 底の輪のあたりでの減り方（底で落ち着く）
PULL = 520.0          # 底の輪の上で、いちばん近い穴へ寄る強さ（穴と穴のあいだは、ゆるい峠になっている）
LAUNCH = 900.0        # 発射台から出る速さ
LAUNCH_SPREAD = (0.5, 1.4)     # 速さのばらつき（倍率）。狭いと、1 個で転がる玉が毎回ほぼ同じ穴に入る（300 個の試しで確かめた）
LAUNCH_TILT = (0.0, 0.8)       # 内向きの角度のばらつき
FALL = 0.42           # 金の穴から次の皿へ落ちる秒数
FEED_A = 15.0         # 流す数: FEED_A × (2^(t / FEED_T) − 1) 個（t 秒までの合計）
FEED_T = 7.0
FEED_MAX = 30.0       # 1 秒に流す数の上限
END_HOLD = 2.8        # 大当たりのあと、終わるまでの秒数

# 回ごとに変わる組（variants.py）: 穴の数（上の段から）と、皿の色
JACKPOT_HOLES = [(3, 4, 6), (4, 4, 5), (3, 5, 5)]
JACKPOT_COLORS = [((70, 115, 255), (30, 195, 185), (160, 95, 255)),
                  ((255, 120, 70), (235, 190, 50), (230, 80, 150)),
                  ((60, 200, 120), (60, 150, 255), (255, 130, 90))]
BALL_COLORS = [(232, 236, 245), (90, 215, 255), (255, 125, 205)]
GOLD = (255, 205, 70)


def _dish_sprite(col, holes):
    """皿 1 枚の絵（すり鉢の陰影つき。穴も描き込む）。2 倍の大きさで描いて縮め、ふちをなめらかにする。"""
    s = 2
    w, h = int((RD * 2 + 16) * s), int((RD * 2 * KY + 16) * s)
    yy, xx = np.mgrid[0:h, 0:w].astype(float)
    x = (xx - w / 2) / s
    y = (yy - h / 2) / s / KY
    r = np.hypot(x, y) + 1e-6
    # 高さの傾き: 輪より外は外へ上がり、内は中心へ上がる（なめらかにつなぐ）
    k = np.tanh((r - R_RING) / 28.0)
    slope = np.where(k > 0, 0.42 * k, 0.85 * k)
    nx, ny = -slope * x / r, -slope * y / r
    nz = np.ones_like(r)
    n = np.sqrt(nx * nx + ny * ny + nz * nz)
    light = np.array([-0.45, -0.62, 0.64])
    lam = np.clip((nx * light[0] + ny * light[1] + nz * light[2]) / n, 0, 1)
    bright = 0.16 + 0.62 * lam ** 1.5 + 0.10 * (r / RD) ** 2
    rgb = np.clip(np.array(col, dtype=float)[None, None, :] * bright[..., None] * 0.95, 0, 255)
    a = np.clip((RD - r) * s * 0.9, 0, 1) * 238
    for j, (hx, hy) in enumerate(holes):                       # 穴。0 番が金
        d = np.hypot(x - hx, y - hy)
        if j == 0:
            ring = np.clip(1 - np.abs(d - (HOLE_R + 3)) / 6.0, 0, 1)[..., None]
            rgb = rgb * (1 - ring) + np.array(GOLD, dtype=float)[None, None, :] * ring
            inside = np.clip((HOLE_R - d) / 2.0, 0, 1)[..., None]
            rgb = rgb * (1 - inside) + np.array((70, 48, 6), dtype=float)[None, None, :] * inside
        else:
            edge = np.clip(1 - np.abs(d - (HOLE_R + 2)) / 4.0, 0, 1)[..., None] * 0.55
            rgb = rgb * (1 - edge) + 150.0 * edge
            inside = np.clip((HOLE_R - d) / 2.0, 0, 1)[..., None]
            rgb = rgb * (1 - inside) + np.array((3, 4, 8), dtype=float)[None, None, :] * inside
    big = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.surfarray.pixels3d(big)[:] = rgb.transpose(1, 0, 2).astype(np.uint8)
    pygame.surfarray.pixels_alpha(big)[:] = a.T.astype(np.uint8)
    spr = pygame.transform.smoothscale(big, (w // s, h // s))
    rect = pygame.Rect(0, 0, int(RD * 2), int(RD * 2 * KY))
    rect.center = (spr.get_width() // 2, spr.get_height() // 2)
    rim = mix(col, (255, 255, 255), 0.55)
    pygame.draw.ellipse(spr, rim, rect, 5)
    return spr


def _shadow_sprite():
    n = 64
    yy, xx = np.mgrid[0:n, 0:n].astype(float)
    d = np.hypot((xx - n / 2) / (n / 2), (yy - n / 2) / (n / 2 * 0.5))
    s = pygame.Surface((n, n), pygame.SRCALPHA)
    pygame.surfarray.pixels_alpha(s)[:] = (np.clip(1 - d, 0, 1) * 150).T.astype(np.uint8)
    return pygame.transform.smoothscale(s, (int(RB * 3.2), int(RB * 3.2)))


def _vel_func(kc):
    """皿の上の玉にかかる力（すり鉢の傾き、底の輪での減速、いちばん近い穴へ寄る力）。kc は穴の数。"""
    step_a = math.tau / kc

    def vel(body, _gravity, _damping, dt):
        x, y = body.position
        r = math.hypot(x, y) or 1e-6
        ux, uy = x / r, y / r
        k = max(-1.0, min(1.0, (r - R_RING) / 22.0))
        g = -G_OUT * k if k > 0 else -G_IN * k
        ax, ay = ux * g, uy * g
        near = max(0.0, 1.0 - abs(r - R_RING) / 60.0)
        drag = DRAG
        if near > 0:                                        # 底の輪の上: いちばん近い穴へ寄る
            th = math.atan2(y, x) - math.pi / 2
            d = (th + step_a / 2) % step_a - step_a / 2     # いちばん近い穴からの角度のずれ
            pull = -PULL * near * math.sin(d * kc)
            ax += -uy * pull
            ay += ux * pull
            drag += DRAG_RING * near
        pymunk.Body.update_velocity(body, (ax, ay), max(0.0, 1.0 - drag * dt), dt)
    return vel


def _dish_space():
    sp = pymunk.Space()
    sp.iterations = 10
    n_seg = 96
    for i in range(n_seg):                                      # ふちの壁
        a0, a1 = i * math.tau / n_seg, (i + 1) * math.tau / n_seg
        seg = pymunk.Segment(sp.static_body, (RD * math.cos(a0), RD * math.sin(a0)), (RD * math.cos(a1), RD * math.sin(a1)), 3)
        seg.elasticity, seg.friction = 0.25, 0.0
        sp.add(seg)
    return sp


def run_jackpot(v, rng, rec=None):
    """rec にリストを渡すと、コマごとの玉の場所などを書き足す（3D 版 jackpot3d が、これを Blender で描く）。"""
    hole_counts = variants.pick(rng, JACKPOT_HOLES)
    colors = variants.pick(rng, JACKPOT_COLORS, shift=1)
    n_tiers = len(TIER_Y)
    spin = [1 if k % 2 == 0 else -1 for k in range(n_tiers)]   # 発射の向き（段ごとに逆）
    # 穴の場所（上から見た座標）。0 番が金で、手前のまん中（真下の皿の発射台の真上）
    holes = [[(R_RING * math.cos(math.pi / 2 + j * math.tau / kc), R_RING * math.sin(math.pi / 2 + j * math.tau / kc))
              for j in range(kc)] for kc in hole_counts]
    spaces = [_dish_space() for _ in range(n_tiers)]
    vel_funcs = [_vel_func(kc) for kc in hole_counts]
    balls = [[] for _ in range(n_tiers)]        # 段ごと: [body, 玉の番号]
    drops = []                                  # 落ちている途中の玉 [行き先の段, 玉の番号, 始まり, 出発点(画面), 色の番号]
    sinks = []                                  # 黒い穴に沈む玉 [x(画面), y(画面), 色の番号, 経過, 穴の番号]
    flashes = []                                # 穴に入った瞬間の輪 [x(画面), y(画面), 色, 経過, 大きさ]
    passed = [0] * n_tiers                      # 金の穴に入った数
    tried = [0] * n_tiers                       # その段に入った数
    fed = 0
    done_at = win_ball = None
    parts = Particles()
    loose = []                                  # 大当たりのあと、弾け飛ぶ玉 [x, y, vx, vy, 色の番号]
    land_y = -(RD - RB - 8)                     # 発射台（奥のまん中）の場所（上から見た y）
    pipe_top = 262.0

    def to_screen(k, x, y):
        return CX + x, TIER_Y[k] + y * KY

    def launch(k, number):
        body = pymunk.Body(1.0, float("inf"))
        body.position = (rng.uniform(-3, 3), land_y)
        a = rng.uniform(*LAUNCH_TILT)                           # ふちに沿って、少し内向きに出る
        s = LAUNCH * rng.uniform(*LAUNCH_SPREAD)
        body.velocity = (spin[k] * s * math.cos(a), s * math.sin(a))
        body.velocity_func = vel_funcs[k]
        shape = pymunk.Circle(body, RB)
        shape.elasticity, shape.friction = 0.5, 0.0
        spaces[k].add(body, shape)
        balls[k].append([body, number])
        tried[k] += 1

    if not v.dry:
        dish = [_dish_sprite(colors[k], holes[k]) for k in range(n_tiers)]
        shadow = _shadow_sprite()
        halo = pygame.transform.smoothscale(_glow_sprite(), (int(RB * 9), int(RB * 9))).copy()      # 最後の皿の玉を目立たせる光
        halo.fill(BALL_COLORS[-1], special_flags=pygame.BLEND_RGB_MULT)

    while True:
        t = v.t
        # ---- 玉を流す（だんだん速く。上限あり）
        if done_at is None:
            want = FEED_A * (2 ** (t / FEED_T) - 1) + 1
            cap_t = FEED_T * math.log2(FEED_MAX * FEED_T / (FEED_A * math.log(2)))      # ここから先は一定の速さ
            if t > cap_t:
                want = FEED_A * (2 ** (cap_t / FEED_T) - 1) + 1 + FEED_MAX * (t - cap_t)
            while fed < int(want):
                fed += 1
                drops.append([0, fed, t, (CX, pipe_top), 0])
        # ---- 落ちてきた玉が皿に着く
        still = []
        for d in drops:
            if t - d[2] >= FALL:
                if done_at is None:
                    launch(d[0], d[1])
                    if d[0] == 0:
                        v.audio.play(t, 1500, 0.10, "click", channel="in", min_gap=0.07)
                    elif d[0] == n_tiers - 1:               # 最後の皿に玉が来た: 期待の音
                        for i, m in enumerate((72, 76, 79)):
                            v.audio.note(t + 0.06 * i, m, 0.5, "marimba")
            else:
                still.append(d)
        drops = still
        # ---- 物理
        for _ in range(v.sub):
            if done_at is not None:
                break
            for k in range(n_tiers):
                if not balls[k]:
                    continue
                spaces[k].step(v.dt)
                keep = []
                for item in balls[k]:
                    body = item[0]
                    x, y = body.position
                    r = math.hypot(x, y)
                    hit = None
                    if abs(r - R_RING) < HOLE_R:
                        for j, (hx, hy) in enumerate(holes[k]):
                            if math.hypot(x - hx, y - hy) < HOLE_R - 6:
                                hit = j
                                break
                    if hit is None:
                        keep.append(item)
                        continue
                    spaces[k].remove(body, *body.shapes)
                    sx, sy = to_screen(k, *holes[k][hit])
                    if hit == 0:                                # 金の穴
                        passed[k] += 1
                        flashes.append([sx, sy, GOLD, 0.0, 1.0 + 0.5 * k])
                        if k == n_tiers - 1:
                            done_at, win_ball = t, item[1]
                        else:
                            drops.append([k + 1, item[1], t, (sx, sy), k + 1])
                            v.audio.note(t, penta(5 + 3 * k + passed[k] % 3, 60), 0.34 + 0.2 * k, "glock",
                                         channel=f"gold{k}", min_gap=0.05)
                    else:                                       # 黒い穴: 外れ
                        sinks.append([sx, sy, k, 0.0, hit])
                        if k == n_tiers - 1:                    # 最後の段の外れは、はっきり鳴らす
                            v.audio.note(t, 43 - (hit % 3) * 2, 0.6, "thud", channel="miss2", min_gap=0.05)
                            flashes.append([sx, sy, (150, 155, 170), 0.0, 0.8])
                        else:
                            v.audio.note(t, penta(hit + 2 * k, 45), 0.11 + 0.06 * k, "wood", channel=f"miss{k}", min_gap=0.09)
                balls[k] = keep
                if done_at is not None:
                    break
        if rec is not None:
            rec.append({"b": [[k, round(b.position.x, 1), round(b.position.y, 1)] for k in range(n_tiers) for b, _n in balls[k]],
                        "d": [[d[0], round((t - d[2]) / FALL, 3), d[4]] for d in drops],
                        "s": [[s_[2], s_[4], round(s_[3], 3)] for s_ in sinks],
                        "fed": fed, "passed": list(passed), "missed": tried[-1] - len(balls[-1]) - passed[-1],
                        "done": done_at is not None, "win": win_ball})
        # ---- 大当たり: 全部の玉が弾け飛ぶ
        if done_at is not None and not loose and (balls[0] or balls[1] or balls[2] or v.t == done_at):
            for k in range(n_tiers):
                for body, _n in balls[k]:
                    sx, sy = to_screen(k, *body.position)
                    a = math.atan2(body.position.y, body.position.x) + rng.uniform(-0.5, 0.5)
                    s = rng.uniform(500, 1500)
                    loose.append([sx, sy, math.cos(a) * s, math.sin(a) * s * 0.6 - rng.uniform(300, 1100), k])
                balls[k] = []
            for d in drops:
                loose.append([d[3][0], d[3][1], rng.uniform(-400, 400), -rng.uniform(200, 900), d[4]])
            drops = []
            gx, gy = to_screen(n_tiers - 1, *holes[-1][0])
            parts.burst(rng, (gx, gy), GOLD, n=160, speed=1500, life=1.6, size=9)
            parts.burst(rng, (gx, gy), (255, 255, 255), n=60, speed=900, life=1.0, size=6)
            v.audio.play(t, 70, 1.0, "thud")
            for i, m in enumerate((60, 64, 67, 72, 76, 79, 84)):
                v.audio.note(t + 0.08 * i, m, 0.85, "piano")
            for i, m in enumerate((84, 88, 91, 96)):
                v.audio.note(t + 0.62 + 0.09 * i, m, 0.6, "glock")
        fdt = 1 / v.fps
        for p in loose:
            p[3] += 2400 * fdt
            p[0] += p[2] * fdt
            p[1] += p[3] * fdt
        parts.step(fdt)
        for f in flashes:
            f[3] += fdt
        flashes = [f for f in flashes if f[3] < 0.45]
        for s_ in sinks:
            s_[3] += fdt
        sinks = [s_ for s_ in sinks if s_[3] < 0.14]

        # ---- 絵
        if not v.dry:
            v.begin(bg=(6, 7, 14))
            v.text(f"{n_tiers} dishes, 1 gold hole each", 84, (CX, 130))
            if done_at is None:
                v.text("Which ball makes it through all 3?", 60, (CX, 205), color=(200, 205, 220), outline=4)
            else:
                v.text(f"Ball #{win_ball:,} made it through all 3", 60, (CX, 205), color=GOLD, outline=4)
            # 上の管
            pygame.draw.line(v.surf, (120, 125, 140), (CX - 22, pipe_top - 14), (CX - 22, TIER_Y[0] - RD * KY - 44), 4)
            pygame.draw.line(v.surf, (120, 125, 140), (CX + 22, pipe_top - 14), (CX + 22, TIER_Y[0] - RD * KY - 44), 4)
            # 落ちている途中の玉（皿より先に描く = 上の皿の下を通るあいだは、皿ごしにうっすら見える）
            for k_to, _n, t0, (x0, y0), ci in drops:
                u = (t - t0) / FALL
                tx, ty = to_screen(k_to, 0.0, land_y)
                spr = _ball_sprite(BALL_COLORS[ci], RB)
                v.surf.blit(spr, (x0 + (tx - x0) * u - spr.get_width() / 2, y0 + (ty - y0) * u * u - spr.get_height() / 2))
            for k in range(n_tiers):
                cy = TIER_Y[k]
                v.surf.blit(dish[k], (CX - dish[k].get_width() / 2, cy - dish[k].get_height() / 2))
                # 発射台（奥のふち。出る向きへ伸びる明るい弧）
                rect = pygame.Rect(0, 0, int(RD * 2), int(RD * 2 * KY))
                rect.center = (int(CX), int(cy))
                a_mid = math.pi / 2
                a0, a1 = (a_mid - 0.34, a_mid + 0.04) if spin[k] > 0 else (a_mid - 0.04, a_mid + 0.34)
                pygame.draw.arc(v.surf, (255, 255, 255), rect, a0, a1, 9)
                # 金の穴の光（ゆっくり明滅）
                gx, gy = to_screen(k, *holes[k][0])
                pulse = 0.55 + 0.45 * math.sin(t * 5.0 + k)
                pygame.draw.ellipse(v.surf, mix((120, 90, 20), GOLD, pulse),
                                    (gx - HOLE_R - 4, gy - (HOLE_R + 4) * KY, (HOLE_R + 4) * 2, (HOLE_R + 4) * 2 * KY), 4)
                for sx, sy, k_, age, _j in sinks:                   # 黒い穴へ沈む玉
                    if k_ == k:
                        rr = RB * (1 - age / 0.14)
                        v.circle(mix(BALL_COLORS[k], (0, 0, 0), 0.4 + 0.6 * age / 0.14), (sx, sy), max(1, rr))
                order = sorted(balls[k], key=lambda it: it[0].position.y)
                for body, _n in order:
                    sx, sy = to_screen(k, *body.position)
                    v.surf.blit(shadow, (sx - shadow.get_width() / 2 + 5, sy - shadow.get_height() / 2 + 7))
                spr = _ball_sprite(BALL_COLORS[k], RB)
                for body, _n in order:
                    sx, sy = to_screen(k, *body.position)
                    if k == n_tiers - 1:
                        v.surf.blit(halo, (sx - halo.get_width() / 2, sy - halo.get_height() / 2), special_flags=pygame.BLEND_RGB_ADD)
                    v.surf.blit(spr, (sx - spr.get_width() / 2, sy - RB * 0.35 - spr.get_height() / 2))
                if k < n_tiers - 1:                             # 金の穴を通った数（最後の皿は、通ったら終わりなので出さない）
                    lab_col = mix(colors[k], (255, 255, 255), 0.45)
                    v.text(f"GOLD x{passed[k]}", 46, (CX + 300, cy + RD * KY + 30), color=GOLD if passed[k] else lab_col, outline=3)
                elif done_at is None:
                    v.text(f"MISSED x{tried[k] - len(balls[k])}", 46, (CX + 280, cy + RD * KY + 30),
                           color=mix(colors[k], (255, 255, 255), 0.45), outline=3)
            for x, y, col, age, size in flashes:
                kf = age / 0.45
                rr = (HOLE_R + 8 + 150 * kf) * size
                if kf < 0.85:
                    pygame.draw.ellipse(v.surf, mix(col, (40, 44, 60), kf), (x - rr, y - rr * KY, rr * 2, rr * 2 * KY),
                                        max(1, int(6 * (1 - kf))))
            for x, y, _vx, _vy, ci in loose:
                if -30 < x < 1110 and -30 < y < 1950:
                    spr = _ball_sprite(BALL_COLORS[ci], RB)
                    v.surf.blit(spr, (x - spr.get_width() / 2, y - spr.get_height() / 2))
            parts.draw(v)
            if done_at is None:
                v.text(f"BALL #{fed:,}", 120, (CX, 1570))
            else:
                v.text("JACKPOT!", 190, (CX, 1575), color=GOLD, outline=8)
        v.end(glow=0.26)
        if done_at is not None and v.t - done_at > END_HOLD:
            break
        if v.t > 70:
            break
    if win_ball is None:
        return {"result": f"no jackpot after {fed} balls", "winner": "none", "tried": tried, "passed": passed}
    return {"result": f"jackpot: ball #{win_ball} of {fed} ({tried[1]} reached dish 2, {tried[2]} reached dish 3)",
            "winner": "jackpot", "tried": tried, "passed": passed, "last_tries": tried[-1],
            "fill": {"holes": "-".join(str(c) for c in hole_counts)}, "colors": [list(c) for c in colors]}
