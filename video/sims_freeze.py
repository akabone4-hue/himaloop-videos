"""sims_freeze.py — 時間切れの玉は、その場で固まる（試作 2026-12-12）

回る輪に、すき間が 1 つ。玉は 3 秒のあいだに、すき間から外へ出ないといけない。
間に合わなかった玉は、その場で固まって、次の玉のじゃまになる（足場にもなる）。
1 個が外へ出たら終わり。「待つ型」（ゴールがあって、それを待つ）の 1 つ。

見どころ: 固まった玉が増えるほど、跳ね返りが細かく速くなる。何個目で出られるかは、最後まで分からない。
"""

import colorsys
import math

import pygame

from engine import CX, Particles, mix, penta

R = 475.0            # 輪の半径
CY0 = 900.0          # 輪の中心の高さ
RB = 48.0            # 玉の半径
LIMIT = 3.0          # 持ち時間（秒）
GAP = 0.16           # すき間の広さ（半分の角度、ラジアン）。0.16 で、およそ玉 1.6 個ぶん。試算: 中央値 7 個目で出る
SPIN = 0.55          # 輪の回る速さ（ラジアン/秒）
SPEED = 1270.0       # 玉の出だしの速さ
GRAV = 550.0
WAIT = 0.35          # 固まってから、次の玉が出るまで
END_HOLD = 2.8
MAX_BALLS = 16       # ここまで固まったら「出口なし」で終わる（固まった玉に囲まれて、いつまでも出られない回があるため。
                     # 投稿に選ばれるのは 11 個目までに出る回なので、選ばれた回では起きない）
BG = (8, 9, 16)


def _hue(k, shift):
    r, g, b = colorsys.hsv_to_rgb((shift + k * 0.089) % 1.0, 0.72, 1.0)
    return (int(r * 255), int(g * 255), int(b * 255))


def run_freeze(v, rng, rec=None):
    shift = rng.uniform(0, 1)
    spin = SPIN * rng.choice([-1, 1])
    gap0 = rng.uniform(0, math.tau)
    frozen = []                  # [x, y, 番号, 固まってからの秒]
    parts = Particles()
    flashes = []                 # [x, y, 色, 経過]
    n = 0                        # いまの玉の番号
    ball = None                  # [x, y, vx, vy, 残り秒]
    next_at = 0.5
    hits = 0
    done_at = None
    escaped = None               # 外へ出た玉 [x, y, vx, vy]
    stuck = False
    near = 0                     # すき間のふちに当たって戻った回数（惜しい場面）
    pops = []                    # 終わりに、固まった玉が順にはじける [時刻, 添字]
    gone = set()
    last_tick = 9
    tick = 0                     # 物理の刻みの通し番号（1/240 秒）。出来事の時刻はすべてこれで決める
                                 # = 試し書き出し（30 コマ）と本番（60 コマ）で、同じ結果になる

    def gap_at(t):
        return gap0 + spin * t

    def spawn():
        """中心から出す。中心がふさがっていたら、いちばん近い空きを探す。"""
        for rr in range(0, 220, 12):
            for k in range(max(1, int(rr / 6))):
                a = k * math.tau / max(1, int(rr / 6)) + rr
                x, y = CX + rr * math.cos(a), CY0 + rr * math.sin(a)
                if all(math.hypot(x - f[0], y - f[1]) > 2 * RB + 3 for f in frozen):
                    a2 = rng.uniform(0, math.tau)
                    return [x, y, SPEED * math.cos(a2), SPEED * math.sin(a2), LIMIT]
        return None

    while True:
        t = v.t
        # ---- 物理（玉は 1 個だけ動く。固まった玉と輪は動かない相手）
        for _ in range(v.sub):
            tick += 1
            ts = tick * v.dt
            if done_at is None and ball is None and ts >= next_at:
                ball = spawn()
                if ball is None:
                    stuck, done_at = True, ts
                    v.audio.play(ts, 110, 0.7, "thud")
                else:
                    n += 1
                    last_tick = 9
                    v.audio.play(ts, 520 + 14 * n, 0.35, "pop")
            if ball is None:
                continue
            ball[3] += GRAV * v.dt
            ball[0] += ball[2] * v.dt
            ball[1] += ball[3] * v.dt
            ball[4] -= v.dt
            for f in frozen:
                dx, dy = ball[0] - f[0], ball[1] - f[1]
                d = math.hypot(dx, dy)
                if 0 < d < 2 * RB:
                    nx, ny = dx / d, dy / d
                    vn = ball[2] * nx + ball[3] * ny
                    ball[0], ball[1] = f[0] + nx * 2 * RB, f[1] + ny * 2 * RB
                    if vn < 0:
                        ball[2] -= 2 * vn * nx
                        ball[3] -= 2 * vn * ny
                        hits += 1
                        f[3] = 0.0001                                    # 当たられた玉が、少し光る
                        flashes.append([f[0] + nx * RB, f[1] + ny * RB, _hue(f[2], shift), 0.0])
                        v.audio.note(ts, penta(6 + (f[2] * 2) % 9, 57), 0.34, "glock", channel="fz", min_gap=0.04)
            dx, dy = ball[0] - CX, ball[1] - CY0
            d = math.hypot(dx, dy)
            if d > R:                                       # 中心が輪を越えた = 外へ出た
                escaped = ball[:4]
                ball = None
                done_at = ts
                continue
            if d + RB > R:
                g = gap_at(ts)
                diff = (math.atan2(dy, dx) - g + math.pi) % math.tau - math.pi
                if abs(diff) < GAP:
                    # すき間の中。両はし（点）にだけ当たる
                    for s in (-1, 1):
                        px, py = CX + R * math.cos(g + s * GAP), CY0 + R * math.sin(g + s * GAP)
                        ex, ey = ball[0] - px, ball[1] - py
                        e = math.hypot(ex, ey)
                        if 0 < e < RB:
                            nx, ny = ex / e, ey / e
                            vn = ball[2] * nx + ball[3] * ny
                            ball[0], ball[1] = px + nx * RB, py + ny * RB
                            if vn < 0:
                                ball[2] -= 2 * vn * nx
                                ball[3] -= 2 * vn * ny
                                near += 1
                                flashes.append([px, py, (255, 255, 255), 0.0])
                                v.audio.note(ts, penta(14, 57), 0.4, "glock", channel="edge", min_gap=0.05)
                else:
                    nx, ny = dx / d, dy / d
                    vn = ball[2] * nx + ball[3] * ny
                    ball[0], ball[1] = CX + nx * (R - RB), CY0 + ny * (R - RB)
                    if vn > 0:
                        ball[2] -= 2 * vn * nx
                        ball[3] -= 2 * vn * ny
                        hits += 1
                        flashes.append([CX + nx * R, CY0 + ny * R, _hue(n, shift), 0.0])
                        v.audio.note(ts, penta(hits % 10, 57), 0.42, "marimba", channel="wall", min_gap=0.04)
            if ball[4] <= 0:                                # 時間切れ。その場で固まる
                frozen.append([ball[0], ball[1], n, 0.0001])
                parts.burst(rng, (ball[0], ball[1]), (210, 235, 255), n=14, speed=260, life=0.45, gravity=False)
                v.audio.play(ts, 300, 0.5, "click")
                v.audio.note(ts, penta(2, 45), 0.5, "piano")
                ball = None
                next_at = ts + WAIT
                if len(frozen) >= MAX_BALLS:
                    stuck, done_at = True, ts
                    v.audio.play(ts, 110, 0.7, "thud")
        if ball is not None and ball[4] < 1.0:              # 残り 1 秒から、こつこつ鳴らす
            k = int(ball[4] / 0.25)
            if k < last_tick:
                last_tick = k
                v.audio.play(t, 1500, 0.16, "click", channel="tick")
        if done_at is not None and escaped is not None:
            if not pops:
                for k, m in enumerate((60, 64, 67, 72, 76)):
                    v.audio.note(t + 0.06 * k, m, 0.8, "piano")
                parts.burst(rng, (escaped[0], escaped[1]), _hue(n, shift), n=50, speed=700, life=0.9, gravity=False)
                pops = [[t + 0.55 + 0.085 * k, k] for k in range(len(frozen))] or [[t, -1]]
            escaped[3] += GRAV * 2.2 / v.fps
            escaped[0] += escaped[2] / v.fps
            escaped[1] += escaped[3] / v.fps
            if -100 < escaped[0] < 1180 and -100 < escaped[1] < 2020:      # 出た玉のあとに、光の尾を引く
                parts.burst(rng, (escaped[0], escaped[1]), _hue(n, shift), n=max(1, 120 // v.fps), speed=140, life=0.5,
                            gravity=False)
            for when, k in pops:
                if k >= 0 and k not in gone and t >= when:
                    gone.add(k)
                    f = frozen[k]
                    parts.burst(rng, (f[0], f[1]), _hue(f[2], shift), n=22, speed=520, life=0.6, gravity=False)
                    v.audio.note(t, penta(k, 60), 0.45, "glock", channel="endpop", min_gap=0.0)
        parts.step(1 / v.fps)
        for f in flashes:
            f[3] += 1 / v.fps
        flashes = [f for f in flashes if f[3] < 0.3]
        for f in frozen:
            if f[3] > 0:
                f[3] += 1 / v.fps

        if rec is not None:
            rec.append({"b": None if ball is None else [round(ball[0] - CX, 1), round(ball[1] - CY0, 1), round(ball[4], 2)],
                        "f": [[round(f[0] - CX, 1), round(f[1] - CY0, 1), f[2]] for k, f in enumerate(frozen) if k not in gone],
                        "gap": round(gap_at(t), 4), "n": n, "done": done_at is not None})

        # ---- 絵
        if not v.dry:
            v.begin(bg=BG)
            g = gap_at(t)
            ring_col = (245, 245, 245)
            if done_at is not None and not stuck:
                ring_col = mix((255, 255, 255), _hue(n, shift), max(0.0, min(1.0, (t - done_at) / 0.5)))
            # 輪（すき間を除いた弧）を、短い線でつなぐ
            steps = 150
            a0, a1 = g + GAP, g + math.tau - GAP
            pts = [(CX + R * math.cos(a0 + (a1 - a0) * k / steps), CY0 + R * math.sin(a0 + (a1 - a0) * k / steps))
                   for k in range(steps + 1)]
            pygame.draw.lines(v.surf, ring_col, False, pts, 7)
            for s in (-1, 1):
                v.circle(ring_col, (CX + R * math.cos(g + s * GAP), CY0 + R * math.sin(g + s * GAP)), 9)
            for x, y, col, age in flashes:
                v.circle(mix(col, BG, age / 0.3), (x, y), 10 + 110 * age, width=3)
            for k, f in enumerate(frozen):
                if k in gone:
                    continue
                col = _hue(f[2], shift)
                glow = max(0.0, 1.0 - f[3] / 0.35)          # 固まった直後と、当たられた直後に明るい
                body = mix(mix(col, (40, 46, 66), 0.62), (255, 255, 255), 0.45 * glow)
                v.circle(mix((150, 190, 230), (255, 255, 255), glow), (f[0], f[1]), RB)
                v.circle(body, (f[0], f[1]), RB - 4)
                v.text(str(f[2]), 38, (f[0], f[1]), color=mix(col, (255, 255, 255), 0.35), outline=2)
            parts.draw(v)
            if ball is not None:
                col = _hue(n, shift)
                left = max(0.0, ball[4] / LIMIT)
                warn = ball[4] < 1.0 and int(ball[4] / 0.125) % 2 == 0
                v.circle((255, 255, 255), (ball[0], ball[1]), RB + 3)
                v.circle(mix(col, (255, 255, 255), 0.5) if warn else col, (ball[0], ball[1]), RB)
                # 残り時間: 玉の中の黒い扇が広がっていく（時計の針のように）
                if left < 1.0:
                    seg = max(2, int(40 * (1 - left)))
                    fan = [(ball[0], ball[1])] + [
                        (ball[0] + (RB - 7) * math.cos(-math.pi / 2 + math.tau * (1 - left) * k / seg),
                         ball[1] + (RB - 7) * math.sin(-math.pi / 2 + math.tau * (1 - left) * k / seg)) for k in range(seg + 1)]
                    pygame.draw.polygon(v.surf, mix(col, (10, 12, 22), 0.72), fan)
                v.text(str(n), 40, (ball[0], ball[1]), outline=3)
            if escaped is not None:
                v.circle((255, 255, 255), (escaped[0], escaped[1]), RB + 3)
                v.circle(_hue(n, shift), (escaped[0], escaped[1]), RB)
                v.text(str(n), 40, (escaped[0], escaped[1]), outline=3)
            v.text(f"{LIMIT:g} seconds to escape", 84, (CX, 150))
            v.text("Too slow = frozen", 62, (CX, 248), color=(170, 205, 240))
            if done_at is None:
                v.text(f"BALL #{max(1, n)}", 104, (CX, 1500))
                if ball is not None:
                    v.text(f"{max(0.0, ball[4]):.1f}", 76, (CX, 1610),
                           color=(255, 120, 110) if ball[4] < 1.0 else (220, 225, 235))
            elif stuck:
                v.text("NO WAY OUT", 130, (CX, 1520), color=(255, 120, 110), outline=6)
            else:
                pop = 1.0 + 0.25 * max(0.0, min(1.0, 1 - (t - done_at) / 0.25))
                v.text("ESCAPED!", int(140 * pop), (CX, 1500), color=_hue(n, shift), outline=7)
                v.text(f"ball #{n}", 84, (CX, 1625))
        v.end(glow=0.3)
        if done_at is not None and v.t - done_at > END_HOLD:
            break
        if v.t > 80:
            break
    ok = escaped is not None
    return {"result": (f"ball #{n} escapes ({len(frozen)} frozen)" if ok else f"nobody escaped ({n} balls)"),
            "winner": f"{n}" if ok else "stuck", "balls": n, "frozen": len(frozen), "near": near, "escaped": ok}
