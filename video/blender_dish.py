"""blender_dish.py — 「大当たりを待つ」（jackpot）の 3D 版の絵を、Blender（bpy）で描く。

玉の動きは sims_dish.run_jackpot が先に全部決めて、record.json として渡してくる（コマごとの玉の場所）。
ここでは物理の計算はせず、その記録どおりに玉を置いて描くだけ（KNOWHOW_3D.md §6「物理と描くを分ける」）。

  python video/blender_dish.py --record record.json --out DIR [--quality final|preview] [--step N] [--only F]

皿は 3 枚を縦に重ねる。奇数の段は 180 度回して置く（金の穴を抜けた玉が、真下の皿のふちへ短く落ちるように）。
書き出すもの: f_0001.png …、dish.json（文字を重ねる場所: 皿ごとの札の位置、金の穴の位置）。
"""

import argparse
import json
import math
import os
import random

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

U = 0.01                # 記録の 1 ピクセル = 1 cm
SPACING = 4.9           # 皿と皿の高さの差
RIM_H = 0.85            # ふちの高さ（底の輪から）
HILL_H = 0.45           # まん中の山の高さ
ELEV = math.radians(28) # カメラが見下ろす角度
TUBE = 0.7              # 穴の下の筒の長さ
W, H = 1080, 1920


def linear(c):
    return tuple((x / 255.0) ** 2.2 for x in c)


def material(name, color, rough=0.3, metallic=0.0, emit=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1.0)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metallic
    b.inputs["Emission Color"].default_value = (*color, 1.0)
    b.inputs["Emission Strength"].default_value = emit
    return m


def emission(mat, strength):
    mat.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = strength


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--record", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--quality", default="preview", choices=["final", "preview", "none"])
    ap.add_argument("--step", type=int, default=1)
    ap.add_argument("--only", type=int, default=0, help="このコマだけ描く（見た目の確認用）")
    ap.add_argument("--slides", type=int, default=1, help="1 = 金の穴から次の皿まで、滑り台でつなぐ。0 = 前の形（空中を落ちる）")
    a = ap.parse_args()
    with open(a.record) as f:
        rec = json.load(f)
    os.makedirs(a.out, exist_ok=True)
    frames, fps = rec["frames"], rec["fps"]
    RD, RING, HOLE, RB = rec["rd"] * U, rec["ring"] * U, rec["hole_r"] * U, rec["rb"] * U
    land = rec["land_y"] * U
    holes = [[(x * U, y * U) for x, y in tier] for tier in rec["holes"]]
    n_tiers = len(holes)
    rng = random.Random(a.seed)

    def height(r):                                  # 皿の面の高さ（底の輪が 0）
        if r >= RING:
            return RIM_H * ((r - RING) / (RD - RING)) ** 1.7
        return HILL_H * 0.5 * (1 + math.cos(math.pi * r / RING))

    def tier_z(k):
        return (n_tiers - 1 - k) * SPACING

    # 皿ごとの向き（上から見た回転）。滑り台なし: 奇数の段は 180 度回っている。
    # 滑り台あり: 金の穴と次の皿の発射台が、どちらもカメラから見える側に来るように回す
    # （1 段目の金の穴は手前 → 2 段目の発射台は右。2 段目の金の穴は左 → 3 段目の発射台も左）
    if a.slides:
        TH = [0.0] + [(-math.pi / 2 if k % 2 else math.pi / 2) for k in range(1, n_tiers)]
    else:
        TH = [0.0 if k % 2 == 0 else math.pi for k in range(n_tiers)]

    def world(k, x, y, lift=0.0):
        """段 k の皿の上の点（上から見た座標。y の正が手前）→ 3D の場所。"""
        ca, sa = math.cos(TH[k]), math.sin(TH[k])
        return Vector((x * ca + y * sa, x * sa - y * ca, tier_z(k) + height(math.hypot(x, y)) + lift))

    scene = bpy.context.scene
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    scene.render.fps = fps

    # ---- 皿（回転体の面を作り、厚みをつけて、穴をくり抜く）
    NR, NA = 56, 160
    gold_mats, dish_obs = [], []
    tier_obs = [[] for _ in range(n_tiers)]          # 段ごとの部品（その段の光だけを受ける）
    rim_mat = material("rim", linear((235, 238, 245)), 0.25, 0.6)
    tube_mat = material("tube", (0.012, 0.013, 0.018), 0.6)
    ring_mat = material("ring", linear((150, 155, 170)), 0.3, 0.9)
    for k in range(n_tiers):
        verts, faces = [(0.0, 0.0, height(0.0))], []
        for i in range(1, NR + 1):
            r = RD * i / NR
            for j in range(NA):
                th = math.tau * j / NA
                verts.append((r * math.cos(th), r * math.sin(th), height(r)))
        for j in range(NA):
            faces.append((0, 1 + j, 1 + (j + 1) % NA))
        for i in range(1, NR):
            for j in range(NA):
                p, q = 1 + (i - 1) * NA, 1 + i * NA
                faces.append((p + j, q + j, q + (j + 1) % NA, p + (j + 1) % NA))
        me = bpy.data.meshes.new(f"dish{k}")
        me.from_pydata(verts, [], faces)
        me.update()
        ob = bpy.data.objects.new(f"dish{k}", me)
        scene.collection.objects.link(ob)
        bpy.context.view_layer.objects.active = ob
        ob.select_set(True)
        sol = ob.modifiers.new("solid", "SOLIDIFY")
        sol.thickness, sol.offset = 0.16, -1.0
        cutters = []
        for hx, hy in holes[k]:
            bpy.ops.mesh.primitive_cylinder_add(radius=HOLE, depth=3.0, vertices=48, location=(hx, -hy, 0.0))
            cutters.append(bpy.context.object)
        for cobj in cutters:
            cobj.select_set(True)
        bpy.context.view_layer.objects.active = cutters[0]
        if len(cutters) > 1:
            bpy.ops.object.join()
        cut = bpy.context.object
        cut.hide_render = True
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
        bo = ob.modifiers.new("holes", "BOOLEAN")
        bo.operation, bo.object, bo.solver = "DIFFERENCE", cut, "EXACT"
        bpy.ops.object.modifier_apply(modifier="solid")
        bpy.ops.object.modifier_apply(modifier="holes")
        bpy.data.objects.remove(cut, do_unlink=True)
        try:
            bpy.ops.object.shade_auto_smooth(angle=math.radians(40))
        except Exception:
            for poly in ob.data.polygons:
                poly.use_smooth = True
        ob.data.materials.clear()
        ob.data.materials.append(material(f"dishmat{k}", linear(rec["colors"][k]), 0.32, 0.15))
        ob.visible_shadow = False                   # 皿は影を落とさない（上の皿の影で、下の皿が暗くならないように）。玉の影は落ちる
        ob.rotation_euler = (0.0, 0.0, TH[k])
        ob.location = (0.0, 0.0, tier_z(k))
        dish_obs.append(ob)
        tier_obs[k].append(ob)
        # ふちの輪
        bpy.ops.mesh.primitive_torus_add(major_radius=RD, minor_radius=0.075, major_segments=128, minor_segments=10,
                                         location=(0.0, 0.0, tier_z(k) + RIM_H))
        bpy.ops.object.shade_smooth()
        bpy.context.object.data.materials.append(rim_mat)
        tier_obs[k].append(bpy.context.object)
        # 穴のふちの輪と、下の筒。0 番が金
        for j, (hx, hy) in enumerate(holes[k]):
            p = world(k, hx, hy)
            gold = j == 0
            bpy.ops.mesh.primitive_torus_add(major_radius=HOLE + 0.03, minor_radius=0.06 if gold else 0.035,
                                             major_segments=48, minor_segments=8, location=(p.x, p.y, tier_z(k) + 0.02))
            bpy.ops.object.shade_smooth()
            tier_obs[k].append(bpy.context.object)
            if gold:
                gm = material(f"gold{k}", linear((255, 205, 70)), 0.25, 0.8, emit=2.0)
                gold_mats.append(gm)
                bpy.context.object.data.materials.append(gm)
                bpy.context.object.visible_diffuse = False      # 光る物は、まわりを照らさない（ざらつきの元になる）
            else:
                bpy.context.object.data.materials.append(ring_mat)
            bpy.ops.mesh.primitive_cylinder_add(radius=HOLE + 0.02, depth=TUBE, vertices=40, end_fill_type="NOTHING",
                                                location=(p.x, p.y, tier_z(k) - 0.1 - TUBE / 2))
            bpy.ops.object.shade_smooth()
            bpy.context.object.data.materials.append(gold_mats[-1] if gold else tube_mat)
            bpy.context.object.visible_diffuse = not gold
            tier_obs[k].append(bpy.context.object)
            bpy.context.object.visible_shadow = False

    # ---- 玉を流す管（いちばん上の皿の、奥のふちの真上）
    top = world(0, 0.0, land)
    bpy.ops.mesh.primitive_cylinder_add(radius=RB * 1.7, depth=12.0, vertices=32, end_fill_type="NOTHING",
                                        location=(top.x, top.y, top.z + 1.5 + 6.0))
    bpy.ops.object.shade_smooth()
    bpy.context.object.data.materials.append(material("pipe", linear((150, 158, 178)), 0.45, 0.0))
    bpy.context.object.visible_shadow = False
    tier_obs[0].append(bpy.context.object)
    pipe_z = top.z + 1.5

    # ---- 滑り台（金の穴の下から、次の皿の発射台まで。皿の外側を回って、ふちに沿う向きで着く）
    # 2026-12-12 の指摘「上から下に落ちる時に、滑り台みたいにする等にしてみて」「今は上から直接穴に落ちているように見える」
    SL_END = 0.9                                    # 道のりのこの割合まで、といがある（残りは、ふちを越えて皿に落ちる）
    TR = RB * 2.3                                   # といの半径。浅い「とい」にする（深いと、横から見たときに壁で玉が隠れる）
    TR_ARC = 0.27                                   # といの断面の弧（半円に対する割合の半分）。壁の高さは玉の半径の約 0.8 倍
    slides = {}
    if a.slides:
        def smooth(x):
            x = min(1.0, max(0.0, x))
            return x * x * (3 - 2 * x)
        slide_mat = material("slide", linear((255, 200, 80)), 0.35, 0.75, emit=0.25)
        for k in range(1, n_tiers):
            ph = world(k - 1, *holes[k - 1][0])
            pl = world(k, 0.0, land, RB)
            turn = 1.0 if k % 2 else -1.0           # 着くときの回る向き（上から見て、+ が左回り）。発射の向き（段ごとに逆）と同じ
            a_h, a_l = math.atan2(ph.y, ph.x), math.atan2(pl.y, pl.x)
            da = (a_l - a_h) % math.tau if turn > 0 else -((a_h - a_l) % math.tau)
            hook = max(0.0, 1.05 - abs(da))         # 穴と発射台が同じ向きにあるときは、いったん横へふくらんで戻る
            r_h, r_l, r_out = math.hypot(ph.x, ph.y), math.hypot(pl.x, pl.y), RD + 0.45
            z0 = tier_z(k - 1) - 0.3
            z_end = tier_z(k) + RIM_H + 0.075 + RB + 0.14
            slides[k] = (a_h, da, hook, turn, r_h, r_l, r_out, z0, z_end, pl.z)

        def slide_pos(k, s):
            """滑り台の上の玉の中心（s = 0 が穴の下、1 が発射台）。"""
            a_h, da, hook, turn, r_h, r_l, r_out, z0, z_end, z_l = slides[k]
            ang = a_h + da * s - turn * hook * math.sin(math.pi * s)
            r = r_h + (r_out - r_h) * smooth(s / 0.45) if s < 0.75 else r_out + (r_l - r_out) * smooth((s - 0.75) / 0.25)
            if s <= SL_END:
                z = z_end + (z0 - z_end) * (1 - s / SL_END) ** 1.4
            else:
                z = z_end + (z_l - z_end) * ((s - SL_END) / (1 - SL_END)) ** 2
            return Vector((r * math.cos(ang), r * math.sin(ang), z))

        for k in range(1, n_tiers):
            NS, NC = 64, 9
            verts, faces = [], []
            s_from = 0.05
            for i in range(NS + 1):
                s_ = s_from + (SL_END - s_from) * i / NS
                p = slide_pos(k, s_)
                tan = (slide_pos(k, min(SL_END, s_ + 0.004)) - slide_pos(k, max(0.0, s_ - 0.004))).normalized()
                side = tan.cross(Vector((0.0, 0.0, 1.0)))
                side = side.normalized() if side.length > 1e-4 else Vector((1.0, 0.0, 0.0))
                up = side.cross(tan).normalized()
                c0 = p + up * (TR - RB)             # といの円の中心（玉は底に乗る）
                for j in range(NC):
                    al = math.pi * (0.5 - TR_ARC + 2 * TR_ARC * j / (NC - 1))
                    verts.append(tuple(c0 + side * (TR * math.cos(al)) - up * (TR * math.sin(al))))
            for i in range(NS):
                for j in range(NC - 1):
                    p_, q_ = i * NC + j, (i + 1) * NC + j
                    faces.append((p_, q_, q_ + 1, p_ + 1))
            me = bpy.data.meshes.new(f"slide{k}")
            me.from_pydata(verts, [], faces)
            me.update()
            for poly in me.polygons:
                poly.use_smooth = True
            ob = bpy.data.objects.new(f"slide{k}", me)
            scene.collection.objects.link(ob)
            sol = ob.modifiers.new("solid", "SOLIDIFY")
            sol.thickness, sol.offset = 0.035, -1.0
            ob.data.materials.append(slide_mat)
            ob.visible_shadow = False
            tier_obs[k].append(ob)

    # ---- 玉（色ごとに、いちばん多いコマの数だけ用意して使い回す）
    looks = [material("ball0", linear((240, 242, 248)), 0.18, 0.0),
             material("ball1", linear((70, 205, 255)), 0.18, 0.0, emit=0.25),
             material("ball2", linear((255, 105, 200)), 0.2, 0.0, emit=1.6)]
    need = [1] * n_tiers
    for fr in frames:
        cnt = [0] * n_tiers
        for k, _x, _y in fr["b"]:
            cnt[k] += 1
        for _k, _u, ci in fr["d"]:
            cnt[ci] += 1
        for k, _j, _age in fr["s"]:
            cnt[k] += 1
        need = [max(p, q) for p, q in zip(need, cnt)]
    base = bpy.data.meshes.new("ball")
    import bmesh
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=20, v_segments=10, radius=RB)
    bm.to_mesh(base)
    bm.free()
    for poly in base.polygons:
        poly.use_smooth = True
    pools = []
    for ci in range(n_tiers):
        me = base.copy()
        me.materials.append(looks[ci])
        obs = []
        for i in range(need[ci]):
            ob = bpy.data.objects.new(f"b{ci}_{i}", me)
            scene.collection.objects.link(ob)
            ob.visible_diffuse = ci == 0
            obs.append(ob)
        pools.append(obs)
    AWAY = Vector((0.0, 0.0, -500.0))

    def drop_pos(k_to, u):
        """落ちている途中の玉。段 0 へは管から、ほかは上の段の金の穴から、行き先の皿の発射台（ふち）へ。"""
        end = world(k_to, 0.0, land, RB)
        if k_to == 0:
            if a.slides:                            # 落ちる時間が長い版: 管の中の高い所から落とす（見えるのは最後だけ）
                return Vector((end.x, end.y, pipe_z + 7.0 + (end.z - pipe_z - 7.0) * u * u))
            return Vector((end.x, end.y, pipe_z + 2.2 + (end.z - pipe_z - 2.2) * (0.35 * u + 0.65 * u * u)))
        if a.slides:
            return slide_pos(k_to, u ** 1.25)
        start = world(k_to - 1, *holes[k_to - 1][0], RB)
        w = u ** 2.4
        return Vector((start.x + (end.x - start.x) * w, start.y + (end.y - start.y) * w,
                       start.z + (end.z - start.z) * u * u))

    def place(fr):
        used = [0] * n_tiers
        out = []                                    # [色, 場所]
        for k, x, y in fr["b"]:
            out.append((k, world(k, x * U, y * U, RB), True))
        for k_to, u, ci in fr["d"]:             # 滑り台の上の玉は、影を落とさない（下の皿の離れた所に、点の影が出てしまう）
            out.append((ci, drop_pos(k_to, min(1.0, u)), not (a.slides and k_to > 0)))
        for k, j, age in fr["s"]:
            p = world(k, *holes[k][j], RB)
            p.z -= 0.75 * min(1.0, age / 0.14)
            out.append((k, p, True))
        return out, used

    # ---- 大当たりのあと: 残っていた玉が弾け飛ぶ（ここだけ、こちらで動かす）
    done_f = next((i for i, fr in enumerate(frames) if fr["done"]), None)
    burst = []
    if done_f is not None:
        start, _ = place(frames[done_f])
        for ci, p, _sh in start:
            ang = math.atan2(p.y, p.x) + rng.uniform(-0.6, 0.6)
            sp = rng.uniform(3.0, 11.0)
            burst.append([ci, p.copy(), Vector((math.cos(ang) * sp, math.sin(ang) * sp - rng.uniform(0.0, 3.0), rng.uniform(5.0, 15.0)))])

    # ---- 描画の設定
    scene.render.engine = "CYCLES"
    c = scene.cycles
    c.device = "CPU"
    c.use_adaptive_sampling = False
    c.max_bounces, c.diffuse_bounces, c.glossy_bounces = 3, 1, 2
    c.transmission_bounces, c.transparent_max_bounces = 0, 2
    c.caustics_reflective = c.caustics_refractive = False
    c.use_denoising = False
    scene.render.use_persistent_data = True
    scene.view_settings.view_transform = "Standard"
    if a.quality == "final":
        scene.render.resolution_x, scene.render.resolution_y, c.samples = 810, 1440, 8
    else:
        scene.render.resolution_x, scene.render.resolution_y, c.samples = 360, 640, 4
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.compression = 15
    wd = bpy.data.worlds.new("world")
    scene.world = wd
    wd.use_nodes = True
    wd.node_tree.nodes["Background"].inputs[0].default_value = (0.014, 0.018, 0.045, 1.0)
    wd.node_tree.nodes["Background"].inputs[1].default_value = 1.0
    # 太陽は段ごとに 1 つずつ（向きは同じ）。その段の物だけを照らし、その段の玉だけが影を落とす。
    # こうしないと、上の皿やその玉の影が下の皿に落ちて、何の影か分からない模様になる。
    for k in range(n_tiers):
        bpy.ops.object.light_add(type="SUN")
        sun = bpy.context.object
        sun.data.energy = 2.3
        sun.data.angle = math.radians(2.0)
        sun.rotation_euler = (math.radians(38), 0.0, math.radians(-32))
        recv = bpy.data.collections.new(f"recv{k}")
        block = bpy.data.collections.new(f"block{k}")
        for ob in tier_obs[k] + pools[k]:
            recv.objects.link(ob)
        for ob in pools[k]:
            block.objects.link(ob)
        sun.light_linking.receiver_collection = recv
        sun.light_linking.blocker_collection = block
    bpy.ops.object.light_add(type="SUN")           # 影の中が真っ黒にならないように、反対側から弱い光（影は落とさない）
    fill = bpy.context.object
    fill.data.energy = 0.7
    fill.data.angle = math.radians(20.0)
    fill.data.color = (0.6, 0.7, 1.0)
    fill.data.use_shadow = False
    fill.rotation_euler = (math.radians(55), 0.0, math.radians(140))
    bpy.ops.object.camera_add()
    cam = bpy.context.object
    cam.data.sensor_fit = "HORIZONTAL"
    cam.data.sensor_width = 36
    dist = 34.0
    cam.data.lens = 36 * dist / (RD * 2 / 0.73)                 # 皿の幅が、画面の幅の約 73% になる
    aim = Vector((0.0, 0.0, tier_z(1) + 0.55))
    cam.location = aim + Vector((0.0, -math.cos(ELEV) * dist, math.sin(ELEV) * dist))
    cam.rotation_euler = (aim - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam
    bpy.context.view_layer.update()

    def screen(p):
        q = world_to_camera_view(scene, cam, p)
        return [round(q.x * W, 1), round((1 - q.y) * H, 1)]

    info = {"fps": fps, "n_frames": len(frames),
            "label": [screen(Vector((RD * 0.80, -RD * 0.62, tier_z(k) + RIM_H * 0.3))) for k in range(n_tiers)],
            "gold": [screen(world(k, *holes[k][0])) for k in range(n_tiers)],
            "top": screen(Vector((0.0, RD, tier_z(0) + RIM_H))), "bottom": screen(Vector((0.0, -RD, tier_z(n_tiers - 1) + RIM_H)))}
    with open(os.path.join(a.out, "dish.json"), "w") as f:
        json.dump(info, f)
    print("DISH frames", len(frames), "balls", need, "label", info["label"], "top", info["top"], "bottom", info["bottom"], flush=True)
    if a.quality == "none":
        return

    prev_passed = [0] * n_tiers
    pulse_at = [-9.0] * n_tiers
    g = Vector((0.0, 0.0, -26.0))
    for f, fr in enumerate(frames, start=1):
        t = (f - 1) / fps
        for k in range(n_tiers):                    # 金の穴に入った瞬間を覚えておく（輪を光らせる）
            if fr["passed"][k] > prev_passed[k]:
                pulse_at[k] = t
            prev_passed[k] = fr["passed"][k]
        if a.only and f != a.only:
            continue
        if (f - 1) % a.step and not a.only:
            continue
        scene.frame_set(f)
        if done_f is not None and f - 1 >= done_f:
            age = (f - 1 - done_f) / fps
            items = [(ci, p + vel * age + g * (0.5 * age * age), True) for ci, p, vel in burst]
        else:
            items, _ = place(fr)
        used = [0] * n_tiers
        for ci, p, shadow in items:
            if used[ci] < len(pools[ci]):
                pools[ci][used[ci]].location = p
                pools[ci][used[ci]].visible_shadow = shadow
                used[ci] += 1
        for ci in range(n_tiers):
            for ob in pools[ci][used[ci]:]:
                ob.location = AWAY
        for k in range(n_tiers):
            age = t - pulse_at[k]
            win = done_f is not None and f - 1 >= done_f and k == n_tiers - 1
            emission(gold_mats[k], 2.0 + 1.0 * math.sin(t * 5.0 + k) + (14.0 * math.exp(-age / 0.25) if age >= 0 else 0.0)
                     + (10.0 if win else 0.0))
        scene.render.filepath = os.path.join(a.out, f"f_{f:04d}.png")
        bpy.ops.render.render(write_still=True)
    print("RENDERED", flush=True)


if __name__ == "__main__":
    main()
