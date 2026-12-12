"""blender_bins.py — 「どの箱が先にいっぱいになる？」（bins）の 3D 版の絵を、Blender（bpy）で描く。

玉の動きは sims_bins.run_bins が先に全部決めて、record.json として渡してくる。
ここでは物理の計算はせず、記録どおりに置いて描くだけ（KNOWHOW_3D.md §12「2D の型を、そのまま 3D で描く」）。

  python video/blender_bins.py --record record.json --out DIR [--quality final|preview] [--step N] [--only F]

壁掛けの釘の板を、正面の少し斜めから見る。釘は板から突き出た丸棒、箱は色つきの枠。
書き出すもの: f_0001.png …、bins.json（文字を重ねる場所: 箱ごとの札の位置）。
"""

import argparse
import json
import math
import os

import bpy
import bmesh           # bpy のあとで読み込む（先だと見つからない）
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

U = 0.01                # 記録の 1 ピクセル = 1 cm
DEPTH = 0.17            # 板から手前のガラスまでの半分（玉はこのまん中を通る）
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--record", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--quality", default="preview", choices=["final", "preview", "none"])
    ap.add_argument("--step", type=int, default=1)
    ap.add_argument("--only", type=int, default=0, help="このコマだけ描く（見た目の確認用）")
    a = ap.parse_args()
    with open(a.record) as f:
        rec = json.load(f)
    os.makedirs(a.out, exist_ok=True)
    frames, fps, geo = rec["frames"], rec["fps"], rec["geo"]
    x0, x1, line_y, bin_w, rb = rec["x0"], rec["x1"], rec["line_y"], rec["bin_w"], rec["rb"] * U
    n_bins = len(geo["floor_y"])
    colors = [linear(c) for c in rec["colors"]]

    def P(x, y, depth=0.0):
        """記録の場所（画面のピクセル）→ 3D。板は X（横）と Z（高さ）の面。手前が −Y。"""
        return Vector(((x - 540.0) * U, depth, (1100.0 - y) * U))

    scene = bpy.context.scene
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    scene.render.fps = fps

    def box(p, q, thick, depth, mat):
        """2 点（記録の座標）を結ぶ、板から突き出た棒。"""
        a_, b_ = P(*p), P(*q)
        mid, d = (a_ + b_) / 2, b_ - a_
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(mid.x, 0.0, mid.z))
        ob = bpy.context.object
        ob.scale = (d.length + thick, depth * 2, thick)
        ob.rotation_euler = (0.0, -math.atan2(d.z, d.x), 0.0)
        ob.data.materials.append(mat)
        return ob

    # ---- 奥の板
    bottom_y = max(geo["floor_y"]) + 40
    c_top, c_bot = P(540, 250), P(540, bottom_y)
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, DEPTH + 0.02, (c_top.z + c_bot.z) / 2), rotation=(math.pi / 2, 0.0, 0.0))
    back = bpy.context.object
    back.scale = ((x1 - x0) * U + 0.5, c_top.z - c_bot.z + 0.5, 1.0)
    back.data.materials.append(material("back", (0.016, 0.020, 0.040), 0.55))

    # ---- 壁・じょうご・壁ぎわの斜面
    wall_mat = material("wall", linear((150, 158, 185)), 0.35, 0.3)
    box((x0, 300), (x0, bottom_y - 36), 0.07, DEPTH, wall_mat)
    box((x1, 300), (x1, bottom_y - 36), 0.07, DEPTH, wall_mat)
    box((x0, 300), (540 - 44, 372), 0.07, DEPTH, wall_mat)
    box((x1, 300), (540 + 44, 372), 0.07, DEPTH, wall_mat)
    for p, q in geo["ramps"]:
        box(p, q, 0.07, DEPTH, wall_mat)

    # ---- 釘（板から突き出た丸棒）
    peg_mat = material("peg", linear((225, 230, 245)), 0.22, 0.85)
    peg_me = bpy.data.meshes.new("peg")
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=16, radius1=rec["peg_r"] * U, radius2=rec["peg_r"] * U, depth=DEPTH * 2)
    bm.to_mesh(peg_me)
    bm.free()
    for poly in peg_me.polygons:
        poly.use_smooth = len(poly.vertices) == 4
    peg_me.materials.append(peg_mat)
    for x, y in geo["pegs"]:
        ob = bpy.data.objects.new("peg", peg_me)
        ob.location = P(x, y)
        ob.rotation_euler = (math.pi / 2, 0.0, 0.0)
        scene.collection.objects.link(ob)

    # ---- 箱（色つきの枠）と、「いっぱい」の線
    bin_mats = []
    for k in range(n_bins):
        m = material(f"bin{k}", colors[k], 0.3, 0.0, emit=0.5)
        bin_mats.append(m)
        bx, fy = x0 + k * bin_w, geo["floor_y"][k]
        for ob in (box((bx + 4, line_y - 30), (bx + 4, fy + 4), 0.05, DEPTH, m),
                   box((bx + bin_w - 4, line_y - 30), (bx + bin_w - 4, fy + 4), 0.05, DEPTH, m),
                   box((bx + 4, fy + 4), (bx + bin_w - 4, fy + 4), 0.07, DEPTH, m)):
            ob.visible_diffuse = False
    line_mat = material("line", (1.0, 1.0, 1.0), 0.4, 0.0, emit=2.0)
    for xx in range(int(x0), int(x1), 26):
        ob = box((xx, line_y), (min(x1, xx + 13), line_y), 0.018, 0.01, line_mat)
        ob.location.y = DEPTH
        ob.visible_diffuse = False
        ob.visible_shadow = False

    # ---- 玉。形は 1 つを使い回し、色は 1 個ずつ「物の色」で付ける
    ball_mat = bpy.data.materials.new("ball")
    ball_mat.use_nodes = True
    nt = ball_mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    oi = nt.nodes.new("ShaderNodeObjectInfo")
    nt.links.new(oi.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(oi.outputs["Color"], bsdf.inputs["Emission Color"])
    bsdf.inputs["Emission Strength"].default_value = 0.15
    bsdf.inputs["Roughness"].default_value = 0.16
    base = bpy.data.meshes.new("ball")
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=20, v_segments=10, radius=rb)
    bm.to_mesh(base)
    bm.free()
    for poly in base.polygons:
        poly.use_smooth = True
    base.materials.append(ball_mat)
    n_max = max(len(fr["b"]) + len(fr["s"]) for fr in frames)
    pool = []
    for i in range(n_max):
        ob = bpy.data.objects.new(f"b{i}", base)
        scene.collection.objects.link(ob)
        ob.visible_diffuse = False
        pool.append(ob)
    white = (*linear((238, 240, 248)), 1.0)
    ball_cols = [(*c, 1.0) for c in colors]
    AWAY = Vector((0.0, 0.0, -500.0))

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
    wn = wd.node_tree
    bg = wn.nodes["Background"]
    bg.inputs[0].default_value = (0.10, 0.13, 0.22, 1.0)
    bg2 = wn.nodes.new("ShaderNodeBackground")                  # カメラに見える空は暗い色にする（照らす色とは分ける）
    bg2.inputs[0].default_value = (0.006, 0.008, 0.016, 1.0)
    lp = wn.nodes.new("ShaderNodeLightPath")
    mix = wn.nodes.new("ShaderNodeMixShader")
    wn.links.new(lp.outputs["Is Camera Ray"], mix.inputs[0])
    wn.links.new(bg.outputs[0], mix.inputs[1])
    wn.links.new(bg2.outputs[0], mix.inputs[2])
    wn.links.new(mix.outputs[0], wn.nodes["World Output"].inputs["Surface"])
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.object
    sun.data.energy = 3.0
    sun.data.angle = math.radians(2.5)
    sun.rotation_euler = (math.radians(62), 0.0, math.radians(-24))     # 左上の手前から。釘と玉の影が板に落ちる
    bpy.ops.object.camera_add()
    cam = bpy.context.object
    cam.data.sensor_fit = "HORIZONTAL"
    cam.data.sensor_width = 36
    cam.data.lens = 60
    dist = ((x1 - x0) * U / 0.88) * 60 / 36                     # 板の幅が、画面の幅の約 88% になる
    aim = Vector((0.0, 0.0, (c_top.z + c_bot.z) / 2 - 0.55))
    cam.location = aim + Vector((1.3, -dist, 1.6))
    cam.rotation_euler = (aim - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam
    bpy.context.view_layer.update()

    def screen(p):
        q = world_to_camera_view(scene, cam, p)
        return [round(q.x * W, 1), round((1 - q.y) * H, 1)]

    info = {"fps": fps, "n_frames": len(frames),
            "label": [screen(P(x0 + (k + 0.5) * bin_w, geo["floor_y"][k] + 46, -DEPTH)) for k in range(n_bins)],
            "top": screen(P(540, 300)), "bottom": screen(P(540, bottom_y))}
    with open(os.path.join(a.out, "bins.json"), "w") as f:
        json.dump(info, f)
    print("BINS frames", len(frames), "balls", n_max, "top", info["top"], "bottom", info["bottom"], flush=True)
    if a.quality == "none":
        return

    win_f = next((i for i, fr in enumerate(frames) if fr["winner"] is not None), None)
    for f, fr in enumerate(frames, start=1):
        t = (f - 1) / fps
        if a.only and f != a.only:
            continue
        if (f - 1) % a.step and not a.only:
            continue
        scene.frame_set(f)
        i = 0
        for x, y in fr["b"]:
            pool[i].location = P(x, y)
            pool[i].color = white
            i += 1
        for k, x, y in fr["s"]:
            pool[i].location = P(x, y)
            pool[i].color = ball_cols[k]
            i += 1
        for ob in pool[i:]:
            ob.location = AWAY
        for k in range(n_bins):
            bsdf_k = bin_mats[k].node_tree.nodes["Principled BSDF"]
            if fr["winner"] is None:
                left = geo["caps"][k] - fr["counts"][k]
                e = 0.5 + (1.6 * (0.5 + 0.5 * math.sin(t * 12 + k)) if 0 < left <= 4 else 0.0)    # あと 1 段: 点滅
            elif k == fr["winner"]:
                e = 2.0 + 3.0 * (0.5 + 0.5 * math.sin((t - win_f / fps) * 14))
            else:
                e = 0.08
            bsdf_k.inputs["Emission Strength"].default_value = e
        scene.render.filepath = os.path.join(a.out, f"f_{f:04d}.png")
        bpy.ops.render.render(write_still=True)
    print("RENDERED", flush=True)


if __name__ == "__main__":
    main()
