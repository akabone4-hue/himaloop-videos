"""sims_bridge.py — 橋は何個まで耐えられる？（試作 2026-12-12）

板をつないだ吊り橋に、玉を 1 個ずつ落としていく。つなぎ目にかかる力が限界を超えたら、橋が切れて全部落ちる。
「待つ型」（ゴール = 切れる瞬間）。上の目盛り（LOAD）が 100% に近づいては戻るので、惜しい場面が何度もある。

見どころ: 板は木琴になっていて、玉が当たると場所ごとの高さで鳴る。力のかかった板は赤くなる。
出来事の時刻は物理の刻み（1/240 秒）の通し番号で決めるので、試し書き出しと本番で同じ結果になる。
"""

import math

import pygame
import pymunk

from engine import CX, Particles, mix, penta
from sims_pack import _ball_sprite

BG = (8, 9, 16)
X0, X1 = 130.0, 950.0        # 橋の両はし（つけ根）
Y0 = 760.0                   # つけ根の高さ
N_PLANK = 15
PLANK_L = 58.0               # 15 枚 × 58 = 870。つけ根の間は 820 なので、少したるむ
PLANK_T = 16.0
RB = 27.0
RB_BIG = 42.0
BIG_EVERY = 8
FLOOR_Y = 1560.0             # 谷底
FORCE_LIMIT = 370000.0      # 試算（24 回）: 42〜69 個目で切れる（23〜32 秒）。大きい玉が落ちた直後に切れることが多い
SMOOTH = 0.05                # 力をならす秒数（1 回の衝突の一瞬の山では切れない）
FEED_A, FEED_T, FEED_MAX = 0.9, 9.0, 3.2
END_HOLD = 3.2
WOOD = (214, 170, 112)


def run_bridge(v, rng, limit=None, rec=None):
    limit = limit or FORCE_LIMIT
    sp = pymunk.Space()
    sp.gravity = (0.0, 1500.0)
    sp.iterations = 30
    st = sp.static_body
    walls = [((X0 - 30, 250), (X0 - 30, Y0)), ((X1 + 30, 250), (X1 + 30, Y0)),         # 玉が外へ出ないための壁
             ((X0 - 30, Y0), (X0, Y0)), ((X1, Y0), (X1 + 30, Y0)),                     # 崖の上
             ((X0, Y0), (X0, FLOOR_Y)), ((X1, Y0), (X1, FLOOR_Y)), ((X0, FLOOR_Y), (X1, FLOOR_Y))]
    for a, b in walls:
        s = pymunk.Segment(st, a, b, 6)
        s.friction, s.elasticity = 0.7, 0.2
        sp.add(s)
    # 板を、たるんだ形（放物線）に並べてからつなぐ
    span = X1 - X0
    sag = 96.0
    pts = []
    for k in range(N_PLANK + 1):
        u = k / N_PLANK
        pts.append((X0 + span * u, Y0 + sag * 4 * u * (1 - u)))
    planks, joints = [], []
    for k in range(N_PLANK):
        (ax, ay), (bx, by) = pts[k], pts[k + 1]
        ln = math.hypot(bx - ax, by - ay)
        body = pymunk.Body(0.5, pymunk.moment_for_box(0.5, (ln, PLANK_T)))
        body.position = ((ax + bx) / 2, (ay + by) / 2)
        body.angle = math.atan2(by - ay, bx - ax)
        shape = pymunk.Poly.create_box(body, (ln - 4, PLANK_T), radius=2)
        shape.friction, shape.elasticity = 0.8, 0.15
        shape.filter = pymunk.ShapeFilter(group=1)
        sp.add(body, shape)
        planks.append((body, shape, ln))
    for k in range(N_PLANK + 1):
        a = st if k == 0 else planks[k - 1][0]
        b = st if k == N_PLANK else planks[k][0]
        j = pymunk.PivotJoint(a, b, pts[k])
        j.collide_bodies = False
        sp.add(j)
        joints.append([j, 0.0, True])           # [つなぎ目, ならした力, つながっているか]

    balls = []                                   # [body, 番号, 前の速さ]
    fed, owed = 0, 1.0                           # 最初の 1 個は、始まってすぐ落とす（最初の音を 1.2 秒以内に）
    tick = 0
    broke_at, broke_k, broke_n = None, None, None
    peak = 0.0                                   # いまの、いちばん強い力の割合
    high = 0.0                                   # 85% を超えていた秒数（切れる前）
    parts = Particles()
    shake = 0.0
    spr = {}
    creak = 0.0
    landed = 0

    def color_of(n):
        import colorsys
        u = (n * 0.021) % 2.0                      # 水色 → 青 → 紫 → 桃色を行き来する（金色の大玉とまぎれない色だけ）
        r, g, b = colorsys.hsv_to_rgb(0.50 + 0.44 * (u if u < 1 else 2 - u), 0.62, 1.0)
        return (int(r * 255), int(g * 255), int(b * 255))

    while True:
        t = v.t
        for _ in range(v.sub):
            tick += 1
            ts = tick * v.dt
            if broke_at is None and ts > 0.3:
                rate = min(FEED_MAX, FEED_A * 2 ** ((ts - 0.3) / FEED_T))
                owed += rate * v.dt
                if owed >= 1.0:
                    owed -= 1.0
                    fed += 1
                    big = fed % BIG_EVERY == 0                 # 何個かに 1 個は、大きくて重い玉
                    rad, mass = (RB_BIG, 5.0) if big else (RB, 1.5)
                    body = pymunk.Body(mass, pymunk.moment_for_circle(mass, 0, rad))
                    body.position = (CX + rng.uniform(-250, 250), 300.0)
                    body.velocity = (rng.uniform(-40, 40), 200.0)
                    shape = pymunk.Circle(body, rad)
                    shape.friction, shape.elasticity = 0.6, 0.25
                    sp.add(body, shape)
                    balls.append([body, fed, (0.0, 200.0)])
            sp.step(v.dt)
            # つなぎ目の力
            worst = 0.0
            for k, jt in enumerate(joints):
                if not jt[2]:
                    continue
                f = jt[0].impulse / v.dt
                jt[1] += (f - jt[1]) * (v.dt / SMOOTH)
                worst = max(worst, jt[1] / limit)
                if broke_at is None and jt[1] > limit:
                    sp.remove(jt[0])
                    jt[2] = False
                    broke_at, broke_k, broke_n = ts, k, fed
                    shake = 0.5
                    v.audio.play(ts, 90, 0.9, "thud")
                    v.audio.play(ts, 1800, 0.5, "click")
                    v.audio.play(ts + 0.02, 140, 0.7, "thud")
                    px, py = jt[0].anchor_a if k == 0 else planks[k - 1][0].local_to_world(jt[0].anchor_a)
                    parts.burst(rng, (px, py), (255, 230, 170), n=60, speed=700, life=0.8, gravity=True)
            if broke_at is None:
                peak = worst
                if worst > 0.85:
                    high += v.dt
                    if ts - creak > 0.5 - 0.3 * min(1.0, (worst - 0.85) / 0.15):      # 限界が近いと、きしむ音
                        creak = ts
                        v.audio.play(ts, 180 + 60 * rng.random(), 0.4, "wood", channel="creak")
            # 玉が板に当たった音（板の場所ごとに高さが違う = 木琴）
            for item in balls:
                body = item[0]
                pvx, pvy = item[2]
                jolt = math.hypot(body.velocity.x - pvx, body.velocity.y - pvy - 1500.0 * v.dt)
                item[2] = (body.velocity.x, body.velocity.y)
                if jolt > 220:
                    x, y = body.position
                    if broke_at is None and y < Y0 + 260:
                        k = max(0, min(N_PLANK - 1, int((x - X0) / span * N_PLANK)))
                        near_plank = abs(planks[k][0].position.y - y) < RB + PLANK_T + 12
                        # 板に当たれば、その板の高さの音。玉の山に当たれば、同じ場所の 1 段低い音（山が高くなっても静かにならない）。
                        # 橋にかかる力が強いほど、音が少しずつ高くなる
                        up = int(min(1.0, peak) * 5)
                        v.audio.note(ts, penta(k + up, 55 if near_plank else 50),
                                     min(0.5, 0.14 + jolt / 2200) * (1.0 if near_plank else 0.85),
                                     "marimba", channel=f"p{k % 4}", min_gap=0.05)
                    elif broke_at is not None and y > FLOOR_Y - 220 and jolt > 500:
                        landed += 1
                        v.audio.play(ts, 150 + 12 * (landed % 9), 0.3, "thud", channel="land", min_gap=0.07)
        parts.step(1 / v.fps)
        shake = max(0.0, shake - 1 / v.fps)

        if rec is not None:
            rec.append({"b": [[round(b[0].position.x, 1), round(b[0].position.y, 1), b[1]] for b in balls],
                        "p": [[round(p[0].position.x, 1), round(p[0].position.y, 1), round(p[0].angle, 3)] for p in planks],
                        "load": round(peak, 3), "fed": fed, "broke": broke_at is not None})

        if not v.dry:
            v.begin(bg=BG)
            ox = int(rng.uniform(-1, 1) * 14 * shake) if shake > 0 else 0
            oy = int(rng.uniform(-1, 1) * 14 * shake) if shake > 0 else 0
            # 崖と谷
            cliff = (38, 44, 62)
            pygame.draw.rect(v.surf, cliff, (ox, int(Y0) + oy, int(X0), 1920 - int(Y0)))
            pygame.draw.rect(v.surf, cliff, (int(X1) + ox, int(Y0) + oy, 1080 - int(X1), 1920 - int(Y0)))
            pygame.draw.rect(v.surf, cliff, (ox, int(FLOOR_Y) + oy, 1080, 1920 - int(FLOOR_Y)))
            pygame.draw.lines(v.surf, (120, 132, 165), False,
                              [(X0 - 30 + ox, 250 + oy), (X0 - 30 + ox, Y0 + oy), (X0 + ox, Y0 + oy), (X0 + ox, FLOOR_Y + oy),
                               (X1 + ox, FLOOR_Y + oy), (X1 + ox, Y0 + oy), (X1 + 30 + ox, Y0 + oy), (X1 + 30 + ox, 250 + oy)], 5)
            for body, n, _pv in balls:
                col = color_of(n)
                big = n % BIG_EVERY == 0
                if big:
                    col = (255, 205, 70)
                key = (col, big)
                if key not in spr:
                    spr[key] = _ball_sprite(col, RB_BIG if big else RB)
                s = spr[key]
                v.surf.blit(s, (int(body.position.x - s.get_width() / 2) + ox, int(body.position.y - s.get_height() / 2) + oy))
            for k, (body, shape, ln) in enumerate(planks):
                r = max(joints[k][1] if joints[k][2] else 0.0, joints[k + 1][1] if joints[k + 1][2] else 0.0) / limit
                r = max(0.0, min(1.0, r)) if broke_at is None else 0.0
                col = mix(WOOD, (255, 70, 60), r ** 2.2)
                vs = [body.local_to_world(p) for p in shape.get_vertices()]
                pygame.draw.polygon(v.surf, col, [(p.x + ox, p.y + oy) for p in vs])
                pygame.draw.polygon(v.surf, mix(col, (0, 0, 0), 0.45), [(p.x + ox, p.y + oy) for p in vs], 3)
            for k, jt in enumerate(joints):
                if jt[2]:
                    p = jt[0].anchor_a if k == 0 else planks[k - 1][0].local_to_world(jt[0].anchor_a)
                    v.circle((235, 238, 245), (p[0] + ox, p[1] + oy), 7)
            parts.draw(v)
            v.text("How many balls until it breaks?", 72, (CX, 132))
            # 目盛り（LOAD）
            bw, bx, by = 720, CX - 360, 214
            shown = 1.0 if broke_at is not None else min(1.0, peak)
            gcol = mix((90, 220, 130), (255, 70, 60), min(1.0, max(0.0, (shown - 0.4) / 0.6)))
            pygame.draw.rect(v.surf, (30, 34, 50), (bx, by, bw, 34), border_radius=10)
            pygame.draw.rect(v.surf, gcol, (bx, by, int(bw * shown), 34), border_radius=10)
            pygame.draw.rect(v.surf, (235, 238, 245), (bx, by, bw, 34), 3, border_radius=10)
            v.text(f"LOAD {shown * 100:.0f}%", 52, (CX, by + 74), color=gcol, outline=3)
            if broke_at is None:
                v.text(f"{fed}", 150, (CX, 1700), outline=6)
                v.text("balls", 50, (CX, 1795), color=(200, 205, 220))
            else:
                pop = 1.0 + 0.25 * max(0.0, min(1.0, 1 - (t - broke_at) / 0.25))
                v.text(f"BROKE AT {broke_n}", int(130 * pop), (CX, 1700), color=(255, 110, 95), outline=7)
                v.text("balls", 50, (CX, 1795), color=(200, 205, 220))
        v.end(glow=0.3)
        if broke_at is not None and v.t - broke_at > END_HOLD:
            break
        if v.t > 80:
            break
    if broke_at is None:
        return {"result": f"held {fed} balls", "winner": "held", "balls": fed, "peak": round(peak, 2)}
    return {"result": f"bridge broke at ball #{broke_n} (joint {broke_k})", "winner": str(broke_k), "balls": broke_n,
            "joint": broke_k, "high": round(high, 2)}
