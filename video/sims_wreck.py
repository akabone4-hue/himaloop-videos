"""sims_wreck.py — 鉄球は、何回目で王様を落とせるか（試作 2026-12-12）

振り子の鉄球が、れんがの塔にぶつかる。1 回ごとに鉄球は 15% ずつ重くなる。
塔のてっぺんに金色の「王様」が載っていて、それが地面に落ちたら終わり。「待つ型」（ゴール = 王様が落ちる）。

見どころ: 最初の数回は塔がびくともしない。当たるたびに、れんがが少しずつずれていき、王様がぐらつく。
出来事の時刻は物理の刻み（1/240 秒）の通し番号で決めるので、試し書き出しと本番で同じ結果になる。
"""

import math

import pygame
import pymunk

from engine import CX, Particles, mix, penta

BG = (8, 9, 16)
GROUND = 1500.0
PIVOT = (350.0, 390.0)
ROPE = 670.0
ANGLE = math.radians(32)      # 引き上げる角度
R0, R_GROW = 44.0, 1.06       # 鉄球の半径と、1 回ごとの伸び
M0, M_GROW = 8.0, 1.15        # 鉄球の重さと、1 回ごとの伸び（15% ずつ重くなる）
COLS, ROWS = 3, 12
BW, BH = 84.0, 60.0
TOWER_X = 620.0               # 塔の左はし
BRICK_M = 3.0
BRICK_F = 0.35                # れんがの摩擦。低めにして、当たるたびに少しずつずれるようにする（0.75 だと、5 回目まで何も起きない）
KING = 90.0
PULL = 0.7                    # 引き上げにかける秒数
SWING_MAX = 2.3               # 放してから、次の引き上げまでの最長の秒数
MAX_HITS = 18
END_HOLD = 3.0
DROP = 150.0                  # 王様がこれだけ下がったら「落ちた」


def run_wreck(v, rng, rec=None):
    sp = pymunk.Space()
    sp.gravity = (0.0, 1500.0)
    sp.iterations = 30
    st = sp.static_body
    for a, b in (((-200, GROUND), (1300, GROUND)), ((1084, 0), (1084, GROUND))):
        s = pymunk.Segment(st, a, b, 8)
        s.friction, s.elasticity = 0.9, 0.05
        sp.add(s)
    bricks = []
    for row in range(ROWS):
        # 互い違いに積む: 奇数の段は、両はしが半分の幅
        spans = [(c * BW, BW) for c in range(COLS)] if row % 2 == 0 else (
            [(0.0, BW / 2)] + [(BW / 2 + c * BW, BW) for c in range(COLS - 1)] + [(BW * (COLS - 0.5), BW / 2)])
        for col, (x_left, wd) in enumerate(spans):
            m = BRICK_M * (wd / BW) * rng.uniform(0.92, 1.08)
            body = pymunk.Body(m, pymunk.moment_for_box(m, (wd, BH)))
            body.position = (TOWER_X + x_left + wd / 2 + rng.uniform(-1.0, 1.0), GROUND - 8 - BH * (row + 0.5))
            shape = pymunk.Poly.create_box(body, (wd - 1.5, BH - 1.5), radius=0.7)
            shape.friction, shape.elasticity = BRICK_F, 0.02
            sp.add(body, shape)
            bricks.append([body, shape, (row * 3 + col * 5) % 7, (0.0, 0.0)])
    kb = pymunk.Body(1.6, pymunk.moment_for_box(1.6, (KING, KING)))
    kb.position = (TOWER_X + BW * COLS / 2, GROUND - 8 - BH * ROWS - KING / 2)
    ks = pymunk.Poly.create_box(kb, (KING - 1.5, KING - 1.5), radius=0.7)
    ks.friction, ks.elasticity = 0.8, 0.02
    sp.add(kb, ks)
    king_y0 = kb.position.y

    start = (PIVOT[0] - ROPE * math.sin(ANGLE), PIVOT[1] + ROPE * math.cos(ANGLE))
    hit_n = 0                    # いま何回目か
    ball = None                  # (body, shape, joint, 半径)
    phase, phase_at = "pull", 0.25          # pull: 引き上げ中 / swing: 放したあと
    pull_from = (PIVOT[0], PIVOT[1] + ROPE)
    drawn = [pull_from[0], pull_from[1], R0]
    tick = 0
    done_at = None
    parts = Particles()
    shake = 0.0
    struck = False               # この回、塔に当たったか
    king_tilt_max = 0.0
    wobble = 0                   # 王様が大きく傾いて、持ちこたえた回数

    def radius(n):
        return R0 * R_GROW ** (n - 1)

    def mass(n):
        return M0 * M_GROW ** (n - 1)

    while True:
        t = v.t
        for _ in range(v.sub):
            tick += 1
            ts = tick * v.dt
            if phase == "pull" and done_at is None:
                u = (ts - phase_at) / PULL
                if u < 0:
                    pass
                elif u < 1.0:
                    e = u * u * (3 - 2 * u)
                    nr = radius(hit_n + 1)
                    drawn = [pull_from[0] + (start[0] - pull_from[0]) * e, pull_from[1] + (start[1] - pull_from[1]) * e,
                             drawn[2] + (nr - drawn[2]) * min(1.0, 6 * v.dt / PULL * 2)]
                else:                                           # 放す
                    hit_n += 1
                    r, m = radius(hit_n), mass(hit_n)
                    jit = math.radians(rng.uniform(-1.5, 1.5))
                    pos = (PIVOT[0] - ROPE * math.sin(ANGLE + jit), PIVOT[1] + ROPE * math.cos(ANGLE + jit))
                    body = pymunk.Body(m, pymunk.moment_for_circle(m, 0, r))
                    body.position = pos
                    shape = pymunk.Circle(body, r)
                    shape.friction, shape.elasticity = 0.4, 0.1
                    joint = pymunk.PinJoint(st, body, PIVOT, (0, 0))
                    sp.add(body, shape, joint)
                    ball = (body, shape, joint, r)
                    phase, phase_at, struck = "swing", ts, False
                    v.audio.play(ts, 500 + 20 * hit_n, 0.3, "pop")
            sp.step(v.dt)
            if phase == "swing" and ball is not None:
                body = ball[0]
                drawn = [body.position.x, body.position.y, ball[3]]
                if not struck and body.position.x + ball[3] > TOWER_X - 30:
                    # 当たった瞬間（塔のすぐ手前に来たとき）
                    struck = True
                    power = min(1.0, mass(hit_n) / 40.0)
                    shake = 0.12 + 0.4 * power
                    v.audio.play(ts, 150 - 60 * power, 0.5 + 0.45 * power, "thud")
                    v.audio.note(ts, penta(hit_n - 1, 48), 0.5, "piano")
                    parts.burst(rng, (body.position.x + ball[3], body.position.y), (255, 220, 160), n=int(10 + 50 * power),
                                speed=300 + 500 * power, life=0.5, gravity=True)
                back = struck and body.velocity.x < 0 and body.position.x < PIVOT[0] - 40 and abs(body.velocity.y) < 60
                settle = struck and ts - phase_at > 1.2 and abs(kb.angular_velocity) > 0.3    # 王様がぐらついている間は、次を始めない
                if (back or ts - phase_at > SWING_MAX) and not settle and done_at is None and hit_n < MAX_HITS:
                    pull_from = (body.position.x, body.position.y)
                    sp.remove(*ball[:3])
                    ball = None
                    phase, phase_at = "pull", ts
            # れんがどうしが当たった音
            for b in bricks:
                body = b[0]
                pvx, pvy = b[3]
                jolt = math.hypot(body.velocity.x - pvx, body.velocity.y - pvy)
                b[3] = (body.velocity.x, body.velocity.y)
                if jolt > 260 and ts > 0.5:
                    v.audio.play(ts, 240 + 45 * b[2], min(0.3, 0.06 + jolt / 5000), "wood", channel=f"bk{b[2] % 4}", min_gap=0.06)
            tilt = abs(kb.angle)
            king_tilt_max = max(king_tilt_max, tilt)
            if done_at is None and kb.position.y > king_y0 + DROP:          # 王様が、塔の上から落ちた
                done_at = ts
                shake = 0.5
                v.audio.play(ts, 95, 0.9, "thud")
                for k_, m_ in enumerate((60, 64, 67, 72, 76)):
                    v.audio.note(ts + 0.07 * k_, m_, 0.8, "piano")
                parts.burst(rng, (kb.position.x, kb.position.y), (255, 205, 70), n=70, speed=650, life=0.9, gravity=True)
            if done_at is None and hit_n >= MAX_HITS and phase == "swing" and ts - phase_at > SWING_MAX + 1.0:
                done_at = ts
        parts.step(1 / v.fps)
        shake = max(0.0, shake - 1 / v.fps)

        if rec is not None:
            rec.append({"ball": [round(drawn[0], 1), round(drawn[1], 1), round(drawn[2], 1)],
                        "k": [round(kb.position.x, 1), round(kb.position.y, 1), round(kb.angle, 3)],
                        "b": [[round(b[0].position.x, 1), round(b[0].position.y, 1), round(b[0].angle, 3)] for b in bricks],
                        "hit": hit_n, "done": done_at is not None})

        if not v.dry:
            v.begin(bg=BG)
            ox = int(math.sin(t * 90) * 12 * shake)
            oy = int(math.cos(t * 77) * 12 * shake)
            pygame.draw.rect(v.surf, (38, 44, 62), (0, int(GROUND) - 8 + oy, 1080, 1920))
            pygame.draw.line(v.surf, (120, 132, 165), (0, GROUND - 8 + oy), (1080, GROUND - 8 + oy), 5)
            for body, shape, tone, _pv in bricks:
                vs = [body.local_to_world(p) for p in shape.get_vertices()]
                base = mix((196, 96, 72), (150, 70, 60), tone / 6)
                pygame.draw.polygon(v.surf, base, [(p.x + ox, p.y + oy) for p in vs])
                pygame.draw.polygon(v.surf, mix(base, (0, 0, 0), 0.45), [(p.x + ox, p.y + oy) for p in vs], 3)
            vs = [kb.local_to_world(p) for p in ks.get_vertices()]
            pygame.draw.polygon(v.surf, (255, 205, 70), [(p.x + ox, p.y + oy) for p in vs])
            pygame.draw.polygon(v.surf, (255, 245, 200), [(p.x + ox, p.y + oy) for p in vs], 4)
            # 王冠（王様のしるし）: 上の辺に、三角を 3 つ
            c, s_ = math.cos(kb.angle), math.sin(kb.angle)

            def kp(lx, ly):
                return (kb.position.x + lx * c - ly * s_ + ox, kb.position.y + lx * s_ + ly * c + oy)
            h = KING / 2
            pygame.draw.polygon(v.surf, (255, 245, 200),
                                [kp(-h, -h), kp(-h, -h - 26), kp(-h / 2, -h - 8), kp(0, -h - 30), kp(h / 2, -h - 8), kp(h, -h - 26),
                                 kp(h, -h)])
            for ex in (-14, 14):
                v.circle((60, 40, 10), kp(ex, -6), 6)
            # 綱と鉄球
            bx, by, br = drawn
            pygame.draw.line(v.surf, (170, 178, 200), (PIVOT[0] + ox, PIVOT[1] + oy), (bx + ox, by + oy), 5)
            v.circle((235, 238, 245), (PIVOT[0] + ox, PIVOT[1] + oy), 12)
            v.circle((225, 230, 240), (bx + ox, by + oy), br + 3)
            v.circle((92, 102, 128), (bx + ox, by + oy), br)
            v.circle((150, 160, 186), (bx - br * 0.3 + ox, by - br * 0.3 + oy), br * 0.35)
            n_show = max(1, hit_n + (1 if phase == "pull" and done_at is None and hit_n < MAX_HITS else 0))
            v.text(f"x{M_GROW ** (n_show - 1):.1f}" if n_show > 1 else "x1", max(26, int(br * 0.62)), (bx + ox, by + oy), outline=3)
            parts.draw(v)
            v.text("Which hit knocks the king down?", 70, (CX, 132))
            v.text("Every swing: 15% heavier", 56, (CX, 228), color=(170, 205, 240))
            if done_at is None:
                v.text(f"HIT #{n_show}", 120, (CX, 1660), outline=6)
            else:
                pop = 1.0 + 0.25 * max(0.0, min(1.0, 1 - (t - done_at) / 0.25))
                v.text("KING DOWN!", int(130 * pop), (CX, 1640), color=(255, 205, 70), outline=7)
                v.text(f"hit #{hit_n}", 76, (CX, 1760))
        v.end(glow=0.3)
        if done_at is not None and v.t - done_at > END_HOLD:
            break
        if v.t > 80:
            break
    down = done_at is not None and kb.position.y > king_y0 + DROP
    return {"result": f"king down at hit #{hit_n}" if down else f"king survived {hit_n} hits",
            "winner": str(hit_n) if down else "survived", "hits": hit_n, "down": down, "wobble": wobble,
            "tilt": round(king_tilt_max, 2)}
