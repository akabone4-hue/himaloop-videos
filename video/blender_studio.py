"""blender_studio.py — 自作の「撮影スタジオの光」（3D の型で使う部品）

つやのある玉は、まわりに映りこむ物がないと「作り物」に見える。ふつうは写真の背景（HDRI）を使うが、
この作業環境からは素材サイトに届かない（`ASSETS.md`）。そこで、撮影スタジオの照明（四角い大きな明かり）を
数式で描いた背景を、その場で作る。自作なので、許可の心配がない。

使い方（各 blender_*.py の中で、world を作ったあと）:
    import blender_studio
    blender_studio.studio_world(scene.world, look="soft", camera_color=(0.012, 0.014, 0.022))

- 照らす光と映りこみは、この背景から来る。カメラに直接見える背景は camera_color の単色（今までと同じ見え方）。
- 太陽（SUN）は、影を作るために残してよい。そのときは強さを今までの 6 割くらいに下げる。
- look: "soft"（上と左右に大きな明かり。標準）／"warm"（夕方のような色）／"neon"（左右に色つきの明かり。暗い場面向け）
"""

import math

import bpy          # noqa: F401  (bmesh などより先に読む)
import numpy as np

W, H = 512, 256


def _box(img, lon, lat, w, h, color, power, soft=0.25):
    """経度 lon・緯度 lat（度）を中心に、幅 w・高さ h（度）の四角い明かりを足す。ふちは soft の割合でぼかす。"""
    xs = (np.arange(W) + 0.5) / W * 360.0 - 180.0
    ys = (np.arange(H) + 0.5) / H * 180.0 - 90.0
    dx = np.abs((xs[None, :] - lon + 180.0) % 360.0 - 180.0) / (w / 2)
    dy = np.abs(ys[:, None] - lat) / (h / 2)
    edge = np.clip((1.0 - np.maximum(dx, dy)) / soft, 0.0, 1.0)
    m = edge * edge * (3 - 2 * edge)
    for k in range(3):
        img[:, :, k] += m * color[k] * power


LOOKS = {
    # (経度, 緯度, 幅, 高さ, 色, 強さ)。経度 0 = カメラの正面の奥、-90 = 左、90 = 右、±180 = カメラの後ろ
    "soft": [(-120, 48, 70, 46, (1.00, 0.96, 0.90), 9.0),      # 主の明かり: 左うしろの上
             (110, 30, 50, 60, (0.85, 0.92, 1.00), 3.5),       # 影をやわらげる明かり: 右
             (0, 78, 150, 22, (1.00, 1.00, 1.00), 4.0),        # 真上の大きな明かり
             (20, 22, 26, 34, (1.00, 0.98, 0.95), 6.0)],       # 奥からの明かり（玉のふちが光る）
    "warm": [(-110, 35, 80, 40, (1.00, 0.78, 0.52), 10.0),
             (100, 40, 60, 50, (0.60, 0.72, 1.00), 3.0),
             (0, 80, 140, 18, (1.00, 0.92, 0.82), 3.5),
             (30, 15, 24, 26, (1.00, 0.70, 0.45), 7.0)],
    "neon": [(-95, 20, 36, 70, (0.25, 0.85, 1.00), 9.0),
             (95, 20, 36, 70, (1.00, 0.30, 0.75), 9.0),
             (0, 80, 120, 18, (0.90, 0.92, 1.00), 3.0),
             (180, 40, 60, 30, (1.00, 1.00, 1.00), 3.0)],
}


def studio_image(look="soft", ambient=(0.035, 0.045, 0.075)):
    img = np.zeros((H, W, 3), dtype=np.float32)
    ys = (np.arange(H) + 0.5) / H                               # 0 = 真下、1 = 真上
    for k in range(3):                                          # 下は暗く、上は少し明るい（床からの照り返しの代わり）
        img[:, :, k] = ambient[k] * (0.35 + 1.3 * ys[:, None])
    for lon, lat, w, h, color, power in LOOKS[look]:
        _box(img, lon, lat, w, h, color, power)
    out = bpy.data.images.new(f"studio_{look}", W, H, alpha=False, float_buffer=True)
    rgba = np.concatenate([img, np.ones((H, W, 1), dtype=np.float32)], axis=2)
    out.pixels.foreach_set(rgba.ravel())
    out.pack()
    return out


def studio_world(world, look="soft", strength=1.0, camera_color=(0.012, 0.014, 0.022), turn=0.0, flat=None):
    """world の中身を、スタジオの光に作り替える。turn（度）で、明かり全体を左右に回せる。
    flat に色を渡すと「映りこみだけ」スタジオの光にして、物を照らす光は今までどおりその単色にする。
    = 少ない光線の数（1 コマ 6〜8 本）でも、ざらつきが増えない。本番はこちらを使う。"""
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    coord = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(90.0 + turn))   # 経度 0 を、奥（+Y）に合わせる
    env = nt.nodes.new("ShaderNodeTexEnvironment")
    env.image = studio_image(look)
    light = nt.nodes.new("ShaderNodeBackground")
    light.inputs["Strength"].default_value = strength
    seen = nt.nodes.new("ShaderNodeBackground")
    seen.inputs["Color"].default_value = (*camera_color, 1.0)
    path = nt.nodes.new("ShaderNodeLightPath")
    mix = nt.nodes.new("ShaderNodeMixShader")
    out = nt.nodes.new("ShaderNodeOutputWorld")
    nt.links.new(coord.outputs["Generated"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], env.inputs["Vector"])
    nt.links.new(env.outputs["Color"], light.inputs["Color"])
    nt.links.new(path.outputs["Is Camera Ray"], mix.inputs["Fac"])
    src = light.outputs["Background"]
    if flat is not None:                                        # 映りこみ（つやの光線）だけスタジオ、ほかは単色
        amb = nt.nodes.new("ShaderNodeBackground")
        amb.inputs["Color"].default_value = (*flat, 1.0)
        mix2 = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(path.outputs["Is Glossy Ray"], mix2.inputs["Fac"])
        nt.links.new(amb.outputs["Background"], mix2.inputs[1])
        nt.links.new(light.outputs["Background"], mix2.inputs[2])
        src = mix2.outputs["Shader"]
    nt.links.new(src, mix.inputs[1])
    nt.links.new(seen.outputs["Background"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return world
