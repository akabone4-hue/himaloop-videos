"""blender_gear.py — 「挟まれると 2 倍」（gear）の 3D 版の絵を、Blender（bpy）で描く。

玉とアームの動きは sims_pack.run_gear が先に全部決めて、record.json として渡してくる。
ここでは物理の計算はせず、記録どおりに置いて描くだけ（KNOWHOW_3D.md §12「2D の型を、そのまま 3D で描く」）。

  python video/blender_gear.py --record record.json --out DIR [--quality final|preview] [--step N] [--only F]

円い盆の上に玉が 1 層で並ぶ。斜め上から見下ろす。円が割れたら、ふちが沈んで玉が外へ転がり出る。
"""

import argparse
import json
import math
import os

import bpy
import bmesh           # bpy のあとで読み込む（先だと見つからない）
from mathutils import Vector

U = 0.01                 # 記録の 1 ピクセル = 1 cm
ELEV = math.radians(64)  # カメラが見下ろす角度
ARM_R = 0.09             # アームの太さ（半径。2D の当たり判定と同じ）
ARM_H = 0.10             # アームを上下に伸ばす量（玉より少し高い壁にする）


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
    ap.add_argument("--studio", default="", help="自作のスタジオの光を使う（soft / warm / neon。blender_studio.py）。空なら今までの光")
    a = ap.parse_args()
    with open(a.record) as f:
        rec = json.load(f)
    os.makedirs(a.out, exist_ok=True)
    frames, fps = rec["frames"], rec["fps"]
    R = rec["R"] * U
    with open(os.path.join(a.out, "gear.json"), "w") as f:
        json.dump({"fps": fps, "n_frames": len(frames)}, f)
    n_max = max(len(fr["p"]) for fr in frames)
    print("GEAR frames", len(frames), "balls", n_max, flush=True)
    if a.quality == "none":
        return

    scene = bpy.context.scene
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    scene.render.fps = fps

    # ---- 床（広い。玉が外へ転がり出ても受ける）と、盆
    bpy.ops.mesh.primitive_plane_add(size=400.0, location=(0.0, 0.0, -0.06))
    bpy.context.object.data.materials.append(material("floor", (0.010, 0.012, 0.022), 0.35))
    bpy.ops.mesh.primitive_cylinder_add(radius=R + 0.10, depth=0.06, vertices=160, location=(0.0, 0.0, -0.03))
    bpy.context.object.data.materials.append(material("tray", (0.030, 0.036, 0.062), 0.22))
    bpy.ops.mesh.primitive_torus_add(major_radius=R + 0.06, minor_radius=0.075, major_segments=160, minor_segments=12,
                                     location=(0.0, 0.0, 0.075))
    bpy.ops.object.shade_smooth()
    rim = bpy.context.object
    rim_mat = material("rim", linear((240, 240, 245)), 0.3, 0.0, emit=0.6)
    rim.data.materials.append(rim_mat)
    rim.visible_diffuse = False
    rim_bsdf = rim_mat.node_tree.nodes["Principled BSDF"]

    # ---- アーム（太い丸棒。記録の点をつないだ曲線）
    arm_mat = material("arm", linear((238, 238, 244)), 0.25, 0.5)
    arm_obs = []
    for pts in rec["pts"]:
        cu = bpy.data.curves.new("arm", "CURVE")
        cu.dimensions = "3D"
        cu.bevel_depth, cu.bevel_resolution, cu.use_fill_caps, cu.extrude = ARM_R, 4, True, ARM_H
        sp = cu.splines.new("POLY")
        sp.points.add(len(pts) - 1)
        for q, (x, y) in zip(sp.points, pts):
            q.co = (x * U, -y * U, 0.0, 1.0)
        ob = bpy.data.objects.new("arm", cu)
        ob.location = (0.0, 0.0, ARM_R + ARM_H + 0.01)
        ob.data.materials.append(arm_mat)
        scene.collection.objects.link(ob)
        arm_obs.append(ob)

    # ---- まん中の歯車
    bm = bmesh.new()
    n_t = 12
    ring = []
    for i in range(n_t * 4):
        ang = math.tau * i / (n_t * 4)
        rr = 0.36 if (i % 4) in (0, 1) else 0.26
        ring.append(bm.verts.new((math.cos(ang) * rr, math.sin(ang) * rr, 0.0)))
    face = bm.faces.new(ring)
    ext = bmesh.ops.extrude_face_region(bm, geom=[face])
    bmesh.ops.translate(bm, vec=(0.0, 0.0, 0.34), verts=[e for e in ext["geom"] if isinstance(e, bmesh.types.BMVert)])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("gear")
    bm.to_mesh(me)
    bm.free()
    gear = bpy.data.objects.new("gear", me)
    gear.data.materials.append(material("gearmat", linear((232, 232, 238)), 0.3, 0.9))
    scene.collection.objects.link(gear)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.12, depth=0.44, vertices=24, location=(0.0, 0.0, 0.22))
    bpy.context.object.data.materials.append(material("hub", linear((90, 92, 100)), 0.3, 1.0))

    # ---- 玉。形は 1 つを使い回し、色は 1 個ずつ「物の色」で付ける
    ball_mat = bpy.data.materials.new("ball")
    ball_mat.use_nodes = True
    nt = ball_mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    info = nt.nodes.new("ShaderNodeObjectInfo")
    nt.links.new(info.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(info.outputs["Color"], bsdf.inputs["Emission Color"])
    bsdf.inputs["Emission Strength"].default_value = 0.18
    bsdf.inputs["Roughness"].default_value = 0.16
    base = bpy.data.meshes.new("ball")
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=20, v_segments=10, radius=1.0)
    bm.to_mesh(base)
    bm.free()
    for poly in base.polygons:
        poly.use_smooth = True
    base.materials.append(ball_mat)
    pool = []
    for i in range(n_max):
        ob = bpy.data.objects.new(f"b{i}", base)
        scene.collection.objects.link(ob)
        ob.visible_diffuse = False              # 少し光らせているので、まわりは照らさない（ざらつき防止）
        pool.append(ob)
    palette = [(*linear(c), 1.0) for c in rec["palette"]]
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
        scene.render.resolution_x, scene.render.resolution_y, c.samples = 810, 1440, 6
    else:
        scene.render.resolution_x, scene.render.resolution_y, c.samples = 360, 640, 4
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.compression = 15
    wd = bpy.data.worlds.new("world")
    scene.world = wd
    wd.use_nodes = True
    wd.node_tree.nodes["Background"].inputs[0].default_value = (0.10, 0.13, 0.22, 1.0)
    wd.node_tree.nodes["Background"].inputs[1].default_value = 1.0
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.object
    sun.data.energy = 3.0
    if a.studio:                                                # 試し中（2026-12-12）。玉に明かりが映りこむ
        import blender_studio
        blender_studio.studio_world(wd, look=a.studio, camera_color=(0.10, 0.13, 0.22), flat=(0.10, 0.13, 0.22))
    sun.data.angle = math.radians(2.5)
    sun.rotation_euler = (math.radians(42), 0.0, math.radians(-35))
    bpy.ops.object.camera_add()
    cam = bpy.context.object
    cam.data.sensor_fit = "HORIZONTAL"
    cam.data.sensor_width = 36
    dist = 20.0
    cam.data.lens = 36 * dist / (R * 2 / 0.90)                  # 円の幅が、画面の幅の約 90% になる
    aim = Vector((0.0, 0.0, 0.0))
    cam.location = aim + Vector((0.0, -math.cos(ELEV) * dist, math.sin(ELEV) * dist))
    cam.rotation_euler = (aim - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.shift_y = 0.012                                    # 円を、画面のまん中より少し下に置く（上に題名が入る）
    scene.camera = cam

    for f, fr in enumerate(frames, start=1):
        t = (f - 1) / fps
        if a.only and f != a.only:
            continue
        if (f - 1) % a.step and not a.only:
            continue
        scene.frame_set(f)
        rad = fr["rad"] * U
        pts = fr["p"]
        for ob, (x, y, ci) in zip(pool, pts):
            ob.location = (x * U, -y * U, rad)
            ob.scale = (rad, rad, rad)
            ob.color = palette[ci]
        for ob in pool[len(pts):]:
            ob.location = AWAY
        for ob, ang in zip(arm_obs, fr["arms"]):
            ob.rotation_euler = (0.0, 0.0, -ang)
        gear.rotation_euler = (0.0, 0.0, -t * 1.6)
        done = fr["done"]
        if done is not None:                    # 円が割れた: ふちが沈む。4 本版はアームも沈む
            rim.location = (0.0, 0.0, 0.075 - min(1.0, done / 0.18) * 0.4)
            if rec["pairs"] > 1:
                for ob in arm_obs:
                    ob.location = (0.0, 0.0, ARM_R + ARM_H + 0.01 - min(1.0, done / 0.3) * 0.5)
        warn = fr["warn"]
        flash = 0.0 if warn is None else min(1.0, warn / 1.2) * (0.5 + 0.5 * math.sin(t * 40))
        col = (1.0, 1.0 - 0.85 * flash, 1.0 - 0.85 * flash, 1.0)
        rim_bsdf.inputs["Base Color"].default_value = col
        rim_bsdf.inputs["Emission Color"].default_value = col
        rim_bsdf.inputs["Emission Strength"].default_value = 0.6 + 2.5 * flash
        scene.render.filepath = os.path.join(a.out, f"f_{f:04d}.png")
        bpy.ops.render.render(write_still=True)
    print("RENDERED", flush=True)


if __name__ == "__main__":
    main()
