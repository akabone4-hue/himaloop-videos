"""blender_slice.py — 「立方体を 15 回切る」（slice）の絵を、Blender（bpy）で描く。

物理は使わない。切る時刻（plan.json）から、コマごとの全部の小さな立方体の場所を計算で出して、1 つのメッシュとして描く。
（数万個を物理で回すと重すぎる。KNOWHOW_3D.md §13）

  python video/blender_slice.py --plan plan.json --out DIR [--quality final|preview] [--step N] [--only F]

切り方: 1 回切るたびに、全部のかけらが半分になる（x → y → z の順に、光る線が通る）。15 回で 32×32×32 = 32,768 個。
切られたかけらは少し離れて浮く。最後に全部が落ちて、山になる。
"""

import argparse
import colorsys
import json
import math
import os

import bpy
import numpy as np
from mathutils import Vector

L = 4.0                  # 元の立方体の一辺
BASE_Z = 3.3             # 立方体の中心の高さ
G = 30.0                 # 落ちるときの重力
CORNERS = np.array([[sx, sy, sz] for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)], dtype=np.float32)
QUADS = np.array([[0, 1, 3, 2], [4, 6, 7, 5], [0, 4, 5, 1], [2, 3, 7, 6], [0, 2, 6, 4], [1, 5, 7, 3]], dtype=np.int32)


def sigma(m):
    """m 回切ったあとの、すき間の合計（一辺に対する割合）。"""
    return 0.45 * (1 - 0.55 ** m)


def centers(m):
    n = 2 ** m
    if n == 1:
        return np.zeros(1, dtype=np.float32)
    pitch = L / n + L * sigma(m) / (n - 1)
    return ((np.arange(n) - (n - 1) / 2) * pitch).astype(np.float32)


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--quality", default="preview", choices=["final", "preview", "none"])
    ap.add_argument("--step", type=int, default=1)
    ap.add_argument("--only", type=int, default=0, help="このコマだけ描く（見た目の確認用）")
    a = ap.parse_args()
    with open(a.plan) as f:
        plan = json.load(f)
    os.makedirs(a.out, exist_ok=True)
    fps, total = plan["fps"], plan["total"]
    cuts, sweep, part = plan["cuts"], plan["sweep"], plan["part"]      # 切り始めの時刻、線が通る秒数、離れる秒数
    fall_at, hue0 = plan["fall_at"], plan["hue"]
    n_frames = int(total * fps)
    with open(os.path.join(a.out, "slice.json"), "w") as f:
        json.dump({"fps": fps, "n_frames": n_frames}, f)
    print("SLICE frames", n_frames, "cuts", len(cuts), flush=True)
    if a.quality == "none":
        return
    rs = np.random.RandomState(a.seed % (2 ** 31))

    scene = bpy.context.scene
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    scene.render.fps = fps

    # ---- 床
    bpy.ops.mesh.primitive_plane_add(size=4000.0, location=(0.0, 0.0, 0.0))
    floor_mat = material("floor", (0.020, 0.025, 0.045), 0.62)
    floor_mat.node_tree.nodes["Principled BSDF"].inputs["Specular IOR Level"].default_value = 0.2      # 床の白っぽい照り返しを抑える
    bpy.context.object.data.materials.append(floor_mat)

    # ---- かけら全部を 1 つのメッシュにする（切るたびに作り直す）。色は頂点に持たせる
    mat = bpy.data.materials.new("piece")
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    attr = nt.nodes.new("ShaderNodeAttribute")
    attr.attribute_name = "col"
    nt.links.new(attr.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(attr.outputs["Color"], bsdf.inputs["Emission Color"])
    bsdf.inputs["Emission Strength"].default_value = 0.10
    bsdf.inputs["Roughness"].default_value = 0.22
    holder = {"ob": None, "key": None}

    def color_of(u):
        """元の立方体の中での場所（0〜1 の 3 つ組）→ 色。場所で少しずつ色が変わる。"""
        h = (hue0 + 0.30 * u[:, 0] + 0.16 * u[:, 1] + 0.22 * u[:, 2]) % 1.0
        v = 0.78 + 0.22 * u[:, 2]
        out = np.empty((len(u), 4), dtype=np.float32)
        for i in range(len(u)):
            out[i, :3] = colorsys.hsv_to_rgb(float(h[i]), 0.80, float(v[i]))
        out[:, :3] **= 2.2
        out[:, 3] = 1.0
        return out

    def rebuild(ms):
        nx, ny, nz = (2 ** m for m in ms)
        n = nx * ny * nz
        ix, iy, iz = np.meshgrid(np.arange(nx), np.arange(ny), np.arange(nz), indexing="ij")
        u = np.stack([(ix.ravel() + 0.5) / nx, (iy.ravel() + 0.5) / ny, (iz.ravel() + 0.5) / nz], axis=1)
        me = bpy.data.meshes.new("pieces")
        faces = (QUADS[None, :, :] + (np.arange(n) * 8)[:, None, None]).reshape(-1, 4)
        me.vertices.add(n * 8)
        me.loops.add(len(faces) * 4)
        me.polygons.add(len(faces))
        me.polygons.foreach_set("loop_start", np.arange(len(faces), dtype=np.int32) * 4)
        me.polygons.foreach_set("loop_total", np.full(len(faces), 4, dtype=np.int32))
        me.loops.foreach_set("vertex_index", faces.ravel())
        col = me.color_attributes.new("col", "FLOAT_COLOR", "POINT")
        col.data.foreach_set("color", np.repeat(color_of(u), 8, axis=0).ravel())
        me.materials.append(mat)
        old = holder["ob"]
        ob = bpy.data.objects.new("pieces", me)
        scene.collection.objects.link(ob)
        if old is not None:
            old_me = old.data
            bpy.data.objects.remove(old, do_unlink=True)
            bpy.data.meshes.remove(old_me)
        holder["ob"], holder["key"] = ob, tuple(ms)
        holder["u"], holder["paint"] = u, "own"
        return ob

    def put(cen, half, rot=None):
        """かけらの中心（N×3）と半分の大きさ（3）→ 頂点を置く。rot は 1 個ずつの回転（N×3×3）。"""
        local = CORNERS[None, :, :] * half[None, None, :]
        if rot is not None:
            local = np.einsum("nij,nkj->nki", rot, np.broadcast_to(local, (len(cen), 8, 3)))
        co = (cen[:, None, :] + local).astype(np.float32).reshape(-1)
        me = holder["ob"].data
        me.vertices.foreach_set("co", co)
        me.update()

    def grid(ms, t):
        """時刻 t の、落ちる前のかけらの中心（N×3）。ms は軸ごとの「もう済んだ切る回数」（いま切っている分を含む）。
        いま切っている軸は、線が通った所から順に離れていく。"""
        k = sum(1 for c in cuts if t >= c) - 1                 # いま（最後に）始まった切り
        axes = [centers(m) for m in ms]
        X, Y, Z = np.meshgrid(*axes, indexing="ij")
        P = np.stack([X.ravel(), Y.ravel(), Z.ravel()], axis=1)
        holder["cut"] = None
        if k < 0:
            return P
        ax, m_new = k % 3, ms[k % 3]
        n = 2 ** m_new
        old = centers(m_new - 1)
        idx = np.arange(n)
        p0 = old[idx // 2] + ((idx % 2) - 0.5) * (L / n)       # 切られた直後（まだくっついている）
        p1 = centers(m_new)
        I = np.meshgrid(*[np.arange(len(x)) for x in axes], indexing="ij")[ax].ravel()
        b = 2 if ax < 2 else 1                                 # 線が進む向き: x・y を切る線は上から下へ、z を切る線は手前から奥へ
        q = P[:, b]
        lo, hi = float(q.min()), float(q.max())
        frac = (hi - q) / (hi - lo + 1e-6) if b == 2 else (q - lo) / (hi - lo + 1e-6)
        if hi - lo < 1e-6:
            frac = np.full(len(q), 0.5)
        w = np.clip((t - cuts[k] - sweep[k] * (0.1 + 0.8 * frac)) / part[k], 0.0, 1.0)
        holder["cut"] = (ax, I, n, (t - cuts[k] - sweep[k] * (0.1 + 0.8 * frac)) > 0)      # 線がもう通ったかけら
        e = 1 - (1 - w) ** 3
        P[:, ax] = p0[I] + (p1[I] - p0[I]) * e
        return P

    def paint(final=False):
        """かけらの色を塗る。いま切っている最中は、線がまだ通っていないかけらを「切る前の色」（2 つで 1 つだった時の色）のままにする。
        こうしないと、切りが始まった瞬間に左右の色が分かれて、線が通る前に切れたように見える
        （2026-12-12 の指摘「切られる前に色が変わっていて、切った感が無い」）。"""
        info = holder.get("cut")
        u = holder["u"]
        if final or info is None or info[3].all():
            key, uu = "own", u
        else:
            ax, I, n, passed = info
            key = passed.tobytes()
            uu = u.copy()
            uu[~passed, ax] = (((I // 2) + 0.5) / (n / 2))[~passed]
        if holder["paint"] == key:
            return
        me = holder["ob"].data
        me.color_attributes["col"].data.foreach_set("color", np.repeat(color_of(uu), 8, axis=0).ravel())
        me.update()
        holder["paint"] = key

    # ---- 切る線（光る細い棒）
    wire_mat = material("wire", (0.75, 0.95, 1.0), 0.3, 0.0, emit=14.0)
    wires = []
    for i in range(16):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, -100.0))
        ob = bpy.context.object
        ob.data.materials.append(wire_mat)
        ob.visible_diffuse = False
        ob.visible_shadow = False
        wires.append(ob)

    def place_wires(t):
        used = 0
        for k, c in enumerate(cuts):
            if not (c <= t <= c + sweep[k]):
                continue
            ax, m_old = k % 3, k // 3
            ms = [(k + 3 - j) // 3 for j in range(3)]          # この切りが終わったあとの回数
            ext = [L * (1 + sigma(m)) / 2 + 0.8 for m in ms]
            w = (t - c) / sweep[k]
            for pos in centers(m_old):
                ob = wires[used]
                used += 1
                if ax == 0:      # x を切る: 線は y の向きに伸び、上から下へ
                    ob.location = (pos, 0.0, BASE_Z + ext[2] - 2 * ext[2] * w)
                    ob.scale = (0.075, 2 * ext[1], 0.075)
                elif ax == 1:    # y を切る: 線は x の向きに伸び、上から下へ
                    ob.location = (0.0, pos, BASE_Z + ext[2] - 2 * ext[2] * w)
                    ob.scale = (2 * ext[0], 0.075, 0.075)
                else:            # z を切る: 線は x の向きに伸び、手前から奥へ
                    ob.location = (0.0, -ext[1] + 2 * ext[1] * w, BASE_Z + pos)
                    ob.scale = (2 * ext[0], 0.075, 0.075)
        for ob in wires[used:]:
            ob.location = (0.0, 0.0, -100.0)

    # ---- 最後に落ちて山になる（行き先を先に決めておく）
    n_cut = len(cuts)
    ms_end = [(n_cut + 2 - j) // 3 for j in range(3)]
    N = int(np.prod([2 ** m for m in ms_end]))
    half_end = np.array([L / 2 ** m / 2 for m in ms_end], dtype=np.float32)
    s_end = float(half_end.mean() * 2)
    vol = L ** 3 / 0.72
    Rp = (vol / (math.pi / 3 * 0.80)) ** (1 / 3)
    Hp = 0.80 * Rp
    cand = rs.uniform(-1, 1, size=(N * 8, 3))
    cand[:, 2] = (cand[:, 2] + 1) / 2
    r = np.hypot(cand[:, 0], cand[:, 1])
    cand = cand[(r < 1) & (cand[:, 2] < 1 - r)][:N]
    heap = np.stack([cand[:, 0] * Rp, cand[:, 1] * Rp, cand[:, 2] * Hp + s_end / 2], axis=1).astype(np.float32)
    start = grid(ms_end, fall_at) + np.array([0.0, 0.0, BASE_Z], dtype=np.float32)

    def match(src, dst, layers=24):             # 低い物は低い所へ、同じ向きの物は同じ向きへ
        out = np.empty(len(src), dtype=np.int64)
        so, do = np.argsort(src[:, 2], kind="stable"), np.argsort(dst[:, 2], kind="stable")
        for ch_s, ch_d in zip(np.array_split(so, layers), np.array_split(do, layers)):
            a_s = np.argsort(np.arctan2(src[ch_s, 1], src[ch_s, 0]), kind="stable")
            a_d = np.argsort(np.arctan2(dst[ch_d, 1], dst[ch_d, 0]), kind="stable")
            out[ch_s[a_s]] = ch_d[a_d]
        return out
    target = heap[match(start, heap)]
    delay = rs.uniform(0.0, 0.22, size=N).astype(np.float32) + 0.10 * (start[:, 2] - start[:, 2].min()) / L
    drop = np.maximum(start[:, 2] - target[:, 2], 0.05)
    t_fall = np.sqrt(2 * drop / G).astype(np.float32)
    axis = rs.normal(size=(N, 3))
    axis /= np.linalg.norm(axis, axis=1, keepdims=True)
    spin = rs.uniform(2.0, 9.0, size=N)

    def rotations(angle):
        kx, ky, kz = axis[:, 0], axis[:, 1], axis[:, 2]
        cth, sth = np.cos(angle), np.sin(angle)
        v = 1 - cth
        Rm = np.empty((N, 3, 3), dtype=np.float32)
        Rm[:, 0, 0], Rm[:, 0, 1], Rm[:, 0, 2] = cth + kx * kx * v, kx * ky * v - kz * sth, kx * kz * v + ky * sth
        Rm[:, 1, 0], Rm[:, 1, 1], Rm[:, 1, 2] = ky * kx * v + kz * sth, cth + ky * ky * v, ky * kz * v - kx * sth
        Rm[:, 2, 0], Rm[:, 2, 1], Rm[:, 2, 2] = kz * kx * v - ky * sth, kz * ky * v + kx * sth, cth + kz * kz * v
        return Rm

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
    # 空は、照らす色（青みのある明るい色）と、カメラに見える色（床の遠くと同じ暗い色）を分ける。
    # 分けないと、画面の上に明るい帯（地平線の上の空）が出る
    wn = wd.node_tree
    bg = wn.nodes["Background"]
    bg.inputs[0].default_value = (0.11, 0.14, 0.24, 1.0)
    bg2 = wn.nodes.new("ShaderNodeBackground")
    bg2.inputs[0].default_value = (0.012, 0.015, 0.028, 1.0)
    lp = wn.nodes.new("ShaderNodeLightPath")
    mix = wn.nodes.new("ShaderNodeMixShader")
    wn.links.new(lp.outputs["Is Camera Ray"], mix.inputs[0])
    wn.links.new(bg.outputs[0], mix.inputs[1])
    wn.links.new(bg2.outputs[0], mix.inputs[2])
    wn.links.new(mix.outputs[0], wn.nodes["World Output"].inputs["Surface"])
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.object
    sun.data.energy = 3.2
    sun.data.angle = math.radians(2.5)
    sun.rotation_euler = (math.radians(46), 0.0, math.radians(-40))
    bpy.ops.object.camera_add()
    cam = bpy.context.object
    cam.data.sensor_fit = "HORIZONTAL"
    cam.data.sensor_width = 36
    cam.data.lens = 70          # 長めのレンズで、少し高い所から見る（地平線が画面に入らないように）
    scene.camera = cam

    for f in range(1, n_frames + 1):
        t = (f - 1) / fps
        if a.only and f != a.only:
            continue
        if (f - 1) % a.step and not a.only:
            continue
        scene.frame_set(f)
        k = sum(1 for cu in cuts if t >= cu)                   # もう始まった切りの数
        ms = [(k + 2 - j) // 3 for j in range(3)]
        if holder["key"] != tuple(ms):
            rebuild(ms)
        half = np.array([L / 2 ** m / 2 for m in ms], dtype=np.float32)
        if t < fall_at:
            P = grid(ms, t) + np.array([0.0, 0.0, BASE_Z], dtype=np.float32)
            put(P, half)
            paint()
        else:
            paint(final=True)
            tau = np.clip(t - fall_at - delay, 0.0, None)
            w = np.clip(tau / t_fall, 0.0, 1.0)
            P = start + (target - start) * (w ** 2)[:, None]
            P[:, :2] = start[:, :2] + (target[:, :2] - start[:, :2]) * (w * w * (3 - 2 * w))[:, None]
            put(P, half, rotations(spin * np.minimum(tau, t_fall)))
        place_wires(t)
        # カメラ: ゆっくり回りこむ。山になるときは、少し引いて見下ろす
        z = min(1.0, max(0.0, (t - fall_at) / 1.4))
        z = z * z * (3 - 2 * z)
        az = math.radians(-58) + 0.10 * t
        el = math.radians(27 + 8 * z)
        dist = 22.7 + 1.2 * z
        aim = Vector((0.0, 0.0, BASE_Z - 0.2 - 1.9 * z))
        cam.location = aim + Vector((math.cos(az) * math.cos(el) * dist, math.sin(az) * math.cos(el) * dist, math.sin(el) * dist))
        cam.rotation_euler = (aim - cam.location).to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = os.path.join(a.out, f"f_{f:04d}.png")
        bpy.ops.render.render(write_still=True)
    print("RENDERED", flush=True)


if __name__ == "__main__":
    main()
