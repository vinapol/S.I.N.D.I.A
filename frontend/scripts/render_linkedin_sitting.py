"""Pose Sitting Mixamo — rendu LinkedIn style Guilty Gear (cel-shade + outlines)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import bpy
from mathutils import Vector

# frontend/ (script dans frontend/scripts/)
_FRONTEND = Path(__file__).resolve().parents[1]
_AVATAR = _FRONTEND / "design" / "avatar"
_PUBLIC_AVATAR = _FRONTEND / "public" / "avatar"

SITTING_FBX = Path(
    os.environ.get(
        "SINDIA_SITTING_FBX",
        str(_AVATAR / "poses" / "Female_Sitting_Pose.fbx"),
    )
)
TEX_DIR = Path(os.environ.get("SINDIA_AVATAR_TEX", str(_PUBLIC_AVATAR)))
OUT_DIR = Path(os.environ.get("SINDIA_LINKEDIN_OUT", str(_AVATAR / "linkedin")))
OUT_PNG = OUT_DIR / "sindia_sitting_linkedin.png"
OUT_CROP = OUT_DIR / "sindia_sitting_linkedin_crop.png"
# Blend hors dépôt possible via SINDIA_BLEND_DIR ; défaut sous design/avatar/blender/
OUT_BLEND = Path(
    os.environ.get(
        "SINDIA_SITTING_BLEND",
        str(_AVATAR / "blender" / "SINDIA_Human_Sitting.blend"),
    )
)


def srgb_to_lin(c):
    return tuple(
        (x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4) for x in c
    )


def mul_rgb(c, f):
    return tuple(max(0.0, min(1.0, x * f)) for x in c)


PINK = srgb_to_lin((0xE9 / 255, 0x1E / 255, 0x8C / 255))
PINK_HAIR = srgb_to_lin((0xC8 / 255, 0x58 / 255, 0xAA / 255))
PINK_HAIR_SHADOW = srgb_to_lin((0x8A / 255, 0x28 / 255, 0x72 / 255))
SKIN = srgb_to_lin((0xC8 / 255, 0x8E / 255, 0x6E / 255))
SKIN_SHADOW = srgb_to_lin((0x9A / 255, 0x5A / 255, 0x4C / 255))
WHITE = srgb_to_lin((0xF7 / 255, 0xF5 / 255, 0xF8 / 255))
WHITE_SHADOW = srgb_to_lin((0xC4 / 255, 0xB0 / 255, 0xC8 / 255))
CHARCOAL = srgb_to_lin((0x12 / 255, 0x12 / 255, 0x16 / 255))
CHARCOAL_LIT = srgb_to_lin((0x3A / 255, 0x3C / 255, 0x48 / 255))
EYE_W = (1.0, 1.0, 1.0)
OUTLINE_RGB = (0.015, 0.015, 0.02)

# mesh → (lit, shadow, tex|None, mix, unlit?)
MESH_LOOK = {
    "Body": (SKIN, SKIN_SHADOW, None, 0, False),
    "Boots": (CHARCOAL_LIT, CHARCOAL, "sindia_boots.png", 0.85, False),
    "Eyes": (EYE_W, EYE_W, "sindia_iris.png", 1.0, True),
    # Cils/sourcils : sombre pour laisser voir l’iris (pas un masque rose)
    "Eyesbrows": (OUTLINE_RGB, OUTLINE_RGB, None, 0, True),
    "Hair": (PINK_HAIR, PINK_HAIR_SHADOW, None, 0, False),
    "Hair_scalp": (PINK_HAIR, PINK_HAIR_SHADOW, None, 0, False),
    "Hoodie": (WHITE, WHITE_SHADOW, None, 0, False),
    "Necktie": (PINK, mul_rgb(PINK, 0.45), None, 0, False),
    "Short": (CHARCOAL_LIT, CHARCOAL, "sindia_short.png", 0.85, False),
    "Socks": (CHARCOAL_LIT, CHARCOAL, None, 0, False),
}


def main_armature():
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if not arms:
        raise RuntimeError("Aucune armature")
    for a in arms:
        if any(c.type == "MESH" for c in a.children_recursive):
            return a
    return arms[0]


def import_pose(target_arm, fbx_path: str | Path, action_name: str) -> int:
    path = Path(fbx_path)
    if not path.is_file():
        raise FileNotFoundError(fbx_path)

    before = set(bpy.data.objects.keys())
    before_actions = set(bpy.data.actions.keys())
    bpy.ops.import_scene.fbx(
        filepath=str(path),
        use_anim=True,
        automatic_bone_orientation=False,
        ignore_leaf_bones=False,
    )
    imported = [bpy.data.objects[n] for n in bpy.data.objects.keys() if n not in before]
    new_actions = [
        bpy.data.actions[n] for n in bpy.data.actions.keys() if n not in before_actions
    ]

    pose_action = None
    for a in new_actions:
        if a.frame_range[1] >= a.frame_range[0]:
            pose_action = a
            break
    if pose_action is None:
        for o in imported:
            if o.type == "ARMATURE" and o.animation_data and o.animation_data.action:
                pose_action = o.animation_data.action
                break
    if pose_action is None:
        raise RuntimeError("Pas d'action dans le FBX Sitting")

    pose_action.name = action_name
    if not target_arm.animation_data:
        target_arm.animation_data_create()
    target_arm.animation_data.action = pose_action
    try:
        if pose_action.slots:
            target_arm.animation_data.action_slot = pose_action.slots[0]
    except Exception as e:
        print("slot warn", e)

    fr = pose_action.frame_range
    frame = int(fr[1])
    bpy.context.scene.frame_set(frame)
    print(f"Pose OK action={pose_action.name} frames={tuple(fr)} frame={frame}")

    for o in imported:
        bpy.data.objects.remove(o, do_unlink=True)
    return frame


def load_image(path: Path):
    img = bpy.data.images.load(str(path), check_existing=True)
    img.colorspace_settings.name = "sRGB"
    return img


def set_gg_toon(mat, lit, shadow, tex_path: Path | None = None, mix=0.85, unlit=False):
    """Cel GG : Diffuse blanc → ShaderToRGB → ColorRamp(couleurs ombre/lit/hi) → Emission.

    Si texture : Mix albedo dans les stops lit/hi (pas de multiply×0).
    """
    mat.use_nodes = True
    mat.use_backface_culling = True
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (900, 0)

    mid = mul_rgb(lit, 0.78)
    hi = tuple(min(1.0, c * 1.25) for c in lit)

    # Albedo lit (+ tex optionnelle)
    rgb_lit = nodes.new("ShaderNodeRGB")
    rgb_lit.location = (-750, 220)
    rgb_lit.outputs[0].default_value = (*lit, 1.0)
    albedo = rgb_lit.outputs[0]
    if tex_path and tex_path.is_file():
        tex = nodes.new("ShaderNodeTexImage")
        tex.location = (-950, 320)
        tex.image = load_image(tex_path)
        mixn = nodes.new("ShaderNodeMix")
        mixn.data_type = "RGBA"
        mixn.location = (-700, 280)
        mixn.inputs["Factor"].default_value = mix
        mixn.inputs["A"].default_value = (*lit, 1.0)
        links.new(tex.outputs["Color"], mixn.inputs["B"])
        albedo = mixn.outputs["Result"]

    if unlit:
        emis = nodes.new("ShaderNodeEmission")
        emis.location = (600, 0)
        emis.inputs["Strength"].default_value = 1.0
        links.new(albedo, emis.inputs["Color"])
        links.new(emis.outputs[0], out.inputs[0])
        print(f"  GG-unlit {mat.name}" + (f" {tex_path.name}" if tex_path else ""))
        return

    # N·L explicite (world) — Geometry.Normal est déjà en world space
    geom = nodes.new("ShaderNodeNewGeometry")
    geom.location = (-520, -20)

    # L = direction key (haut-droite-avant)
    lvec = nodes.new("ShaderNodeVectorMath")
    lvec.operation = "NORMALIZE"
    lvec.location = (-300, -200)
    lvec.inputs[0].default_value = (0.72, -0.28, 0.63)

    dot = nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    dot.location = (-80, -60)
    links.new(geom.outputs["Normal"], dot.inputs[0])
    links.new(lvec.outputs[0], dot.inputs[1])

    map_nl = nodes.new("ShaderNodeMapRange")
    map_nl.location = (140, -60)
    map_nl.clamp = True
    map_nl.inputs["From Min"].default_value = -0.15
    map_nl.inputs["From Max"].default_value = 1.0
    map_nl.inputs["To Min"].default_value = 0.0
    map_nl.inputs["To Max"].default_value = 1.0
    # Blender 4+/5 : sortie Dot = "Value"
    dout = "Value" if "Value" in dot.outputs else 1
    links.new(dot.outputs[dout], map_nl.inputs["Value"])

    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.location = (380, -40)
    ramp.color_ramp.interpolation = "CONSTANT"
    while len(ramp.color_ramp.elements) > 2:
        ramp.color_ramp.elements.remove(ramp.color_ramp.elements[-1])
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (*shadow, 1.0)
    ramp.color_ramp.elements[1].position = 0.38
    ramp.color_ramp.elements[1].color = (*mid, 1.0)
    e_lit = ramp.color_ramp.elements.new(0.50)
    e_lit.color = (*lit, 1.0)
    e_hi = ramp.color_ramp.elements.new(0.80)
    e_hi.color = (*hi, 1.0)
    links.new(map_nl.outputs["Result"], ramp.inputs["Fac"])

    if tex_path and tex_path.is_file():
        mapr = nodes.new("ShaderNodeMapRange")
        mapr.location = (380, 160)
        mapr.clamp = True
        mapr.inputs["From Min"].default_value = 0.45
        mapr.inputs["From Max"].default_value = 0.65
        links.new(map_nl.outputs["Result"], mapr.inputs["Value"])
        mix_tex = nodes.new("ShaderNodeMix")
        mix_tex.data_type = "RGBA"
        mix_tex.location = (620, 60)
        links.new(mapr.outputs["Result"], mix_tex.inputs["Factor"])
        links.new(ramp.outputs["Color"], mix_tex.inputs["A"])
        links.new(albedo, mix_tex.inputs["B"])
        color_out = mix_tex.outputs["Result"]
    else:
        color_out = ramp.outputs["Color"]

    emis = nodes.new("ShaderNodeEmission")
    emis.location = (820, 0)
    emis.inputs["Strength"].default_value = 1.2
    links.new(color_out, emis.inputs["Color"])
    links.new(emis.outputs[0], out.inputs[0])
    out.location = (1020, 0)
    print(f"  GG-toon {mat.name}" + (f" {tex_path.name}" if tex_path else ""))


def outline_material():
    """Inverted-hull GG : noir + backface culling (seul le rim silhouette reste visible)."""
    name = "SINDIA_GG_Outline"
    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.use_backface_culling = True  # critique : sinon hull opaque noir
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (300, 0)
    emis = nodes.new("ShaderNodeEmission")
    emis.location = (80, 0)
    emis.inputs["Color"].default_value = (*OUTLINE_RGB, 1.0)
    emis.inputs["Strength"].default_value = 1.0
    links.new(emis.outputs[0], out.inputs[0])
    if hasattr(mat, "shadow_method"):
        mat.shadow_method = "NONE"
    if hasattr(mat, "surface_render_method"):
        try:
            mat.surface_render_method = "DITHERED"
        except Exception:
            pass
    return mat


def mesh_avg_edge_len(obj) -> float:
    me = obj.data
    if not me.edges or not me.vertices:
        return 0.01
    total = 0.0
    n = 0
    verts = me.vertices
    for e in me.edges:
        v0 = verts[e.vertices[0]].co
        v1 = verts[e.vertices[1]].co
        total += (v0 - v1).length
        n += 1
        if n >= 200:
            break
    return max(total / max(n, 1), 1e-4)


def add_inverted_hull(obj, scale=0.35):
    """Outline fin proportionnel à la maille (évite la silhouette noire)."""
    if obj.type != "MESH":
        return
    bare = obj.name.split(".")[0]
    if bare in ("Eyes", "Eyesbrows"):
        return
    for m in list(obj.modifiers):
        if m.name.startswith("GG_Outline"):
            obj.modifiers.remove(m)

    avg = mesh_avg_edge_len(obj)
    # ~25–40 % d'une arête moyenne, plafonné
    thickness = min(max(avg * scale, 0.0025), 0.012)
    solid = obj.modifiers.new(name="GG_Outline", type="SOLIDIFY")
    solid.thickness = thickness
    solid.offset = 1.0
    solid.use_flip_normals = True
    solid.use_quality_normals = True
    try:
        solid.material_offset = 1
        solid.material_offset_rim = 1
    except Exception:
        pass

    out_mat = outline_material()
    if not obj.data.materials:
        return
    while len(obj.data.materials) < 2:
        obj.data.materials.append(obj.data.materials[0])
    obj.data.materials[1] = out_mat
    print(f"  outline {obj.name} th={thickness:.4f} (avg_edge={avg:.4f})")


def look_for_mesh(name: str):
    bare = name.split(".")[0]
    if bare in MESH_LOOK:
        return MESH_LOOK[bare]
    for key, spec in sorted(MESH_LOOK.items(), key=lambda kv: -len(kv[0])):
        if bare.startswith(key):
            return spec
    return None


def apply_gg_materials():
    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        if obj.name.endswith("_1") or "outline" in obj.name.lower():
            obj.hide_render = True
            obj.hide_viewport = True
            continue
        spec = look_for_mesh(obj.name)
        if not spec:
            print("skip", obj.name)
            continue
        lit, shadow, tex_name, mix, unlit = spec
        tex = (TEX_DIR / tex_name) if tex_name else None
        print(f"mesh {obj.name}")
        if not obj.data.materials:
            obj.data.materials.append(bpy.data.materials.new(name=f"SINDIA_{obj.name}"))
        base = obj.data.materials[0] or bpy.data.materials.new(name=f"SINDIA_{obj.name}")
        own = base.copy()
        own.name = f"SINDIA_GG_{obj.name}"
        obj.data.materials[0] = own
        # clear extra slots then rebuild for outline
        while len(obj.data.materials) > 1:
            obj.data.materials.pop()
        set_gg_toon(own, lit, shadow, tex, mix, unlit=unlit)
        if not unlit:
            add_inverted_hull(obj)


def setup_world_transparent():
    scene = bpy.context.scene
    scene.render.film_transparent = True
    world = bpy.data.worlds.get("World") or bpy.data.worlds.new("World")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (0.04, 0.03, 0.05, 1)
    bg.inputs["Strength"].default_value = 0.05
    out = nt.nodes.new("ShaderNodeOutputWorld")
    nt.links.new(bg.outputs[0], out.inputs[0])


def setup_gg_lights(center: Vector, cam_loc: Vector | None = None):
    """Key latérale haute (pas frontale) pour des bandes d'ombre GG lisibles."""
    for o in list(bpy.data.objects):
        if o.type == "LIGHT":
            bpy.data.objects.remove(o, do_unlink=True)

    def aim_sun(obj, target: Vector):
        # SUN éclaire vers -Z local
        direction = (target - obj.location).normalized()
        obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

    def add_sun(name, energy, loc, color, angle=0.01):
        data = bpy.data.lights.new(name=name, type="SUN")
        data.energy = energy
        data.color = color
        if hasattr(data, "angle"):
            data.angle = angle
        obj = bpy.data.objects.new(name, data)
        bpy.context.collection.objects.link(obj)
        obj.location = loc
        aim_sun(obj, center)
        return obj

    # Key : côté caméra-droite + haut (3/4) — contraste max
    key = add_sun(
        "GG_Key",
        12.0,
        center + Vector((4.5, -1.2, 5.5)),
        (1.0, 0.97, 0.99),
        0.005,
    )
    # Rim arrière rose
    add_sun(
        "GG_Rim",
        5.0,
        center + Vector((-3.5, 4.0, 2.0)),
        (1.0, 0.55, 0.85),
        0.02,
    )
    # Kick bas pour bottes / short
    add_sun(
        "GG_Kick",
        2.5,
        center + Vector((1.5, -4.0, 0.3)),
        (0.95, 0.9, 1.0),
        0.02,
    )

    # Fill très faible (évite d'aplatir)
    fill = bpy.data.lights.new(name="GG_Fill", type="AREA")
    fill.energy = 8
    fill.color = (0.85, 0.55, 0.75)
    fill.size = 3.0
    fo = bpy.data.objects.new("GG_Fill", fill)
    bpy.context.collection.objects.link(fo)
    fo.location = center + Vector((-2.5, -2.5, 1.8))
    print("lights key@", tuple(key.location), "→ center", tuple(center))


def evaluated_bbox(frame: int):
    scene = bpy.context.scene
    scene.frame_set(frame)
    depsgraph = bpy.context.evaluated_depsgraph_get()
    mins = Vector((1e9, 1e9, 1e9))
    maxs = Vector((-1e9, -1e9, -1e9))
    count = 0
    for obj in bpy.data.objects:
        if obj.type != "MESH" or obj.hide_render or obj.name.endswith("_1"):
            continue
        eo = obj.evaluated_get(depsgraph)
        me = eo.to_mesh()
        try:
            for v in me.vertices:
                w = eo.matrix_world @ v.co
                mins.x = min(mins.x, w.x)
                mins.y = min(mins.y, w.y)
                mins.z = min(mins.z, w.z)
                maxs.x = max(maxs.x, w.x)
                maxs.y = max(maxs.y, w.y)
                maxs.z = max(maxs.z, w.z)
                count += 1
        finally:
            eo.to_mesh_clear()
    if count == 0:
        raise RuntimeError("bbox vide")
    return mins, maxs


def frame_camera(frame: int) -> Vector:
    scene = bpy.context.scene
    if "LinkedInCam" in bpy.data.objects:
        bpy.data.objects.remove(bpy.data.objects["LinkedInCam"], do_unlink=True)

    cam_data = bpy.data.cameras.new("LinkedInCam")
    cam_data.lens = 55
    cam = bpy.data.objects.new("LinkedInCam", cam_data)
    bpy.context.collection.objects.link(cam)
    scene.camera = cam

    mins, maxs = evaluated_bbox(frame)
    center = (mins + maxs) * 0.5
    size = maxs - mins
    height = max(size.z, size.y, 0.1)
    width = max(size.x, 0.1)
    print("bbox h", height, "w", width)

    dist = max(height * 1.35, width * 2.2)
    cam.location = Vector(
        (
            center.x + dist * 0.65,
            center.y - dist * 1.15,
            center.z + height * 0.08,
        )
    )
    target = center + Vector((0, 0, height * 0.02))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    return center


def setup_render():
    scene = bpy.context.scene
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 1600
    scene.render.resolution_y = 2000
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.filepath = str(OUT_PNG)
    scene.render.film_transparent = True
    try:
        scene.view_settings.view_transform = "Standard"
    except Exception:
        pass
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.2
    ee = getattr(scene, "eevee", None)
    if ee:
        if hasattr(ee, "taa_render_samples"):
            ee.taa_render_samples = 16  # bandes cel nettes
        if hasattr(ee, "use_gtao"):
            ee.use_gtao = False
        if hasattr(ee, "use_bloom"):
            ee.use_bloom = False
        if hasattr(ee, "use_soft_shadows"):
            ee.use_soft_shadows = False


def main():
    arm = main_armature()
    print("armature", arm.name)
    frame = import_pose(arm, SITTING_FBX, "SINDIA_Sitting")
    apply_gg_materials()
    setup_world_transparent()
    mins, maxs = evaluated_bbox(frame)
    center = (mins + maxs) * 0.5
    # Caméra d'abord, puis lumières orientées par rapport au cadrage
    frame_camera(frame)
    cam = bpy.data.objects.get("LinkedInCam")
    setup_gg_lights(center, cam.location if cam else None)
    setup_render()
    bpy.context.scene.frame_set(frame)

    OUT_BLEND.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT_BLEND))
    print("SAVED", OUT_BLEND)
    bpy.ops.render.render(write_still=True)
    print(
        "RENDERED",
        OUT_PNG,
        "size=",
        OUT_PNG.stat().st_size if OUT_PNG.is_file() else 0,
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("FATAL", e)
        import traceback

        traceback.print_exc()
        sys.exit(1)
