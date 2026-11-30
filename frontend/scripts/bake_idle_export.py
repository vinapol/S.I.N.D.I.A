"""Colorise SINDIA_Human, remplace l'anim par Idle.fbx, exporte le GLB chat."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import bpy

_FRONTEND = Path(__file__).resolve().parents[1]
_AVATAR = _FRONTEND / "design" / "avatar"

IDLE_FBX = Path(
    os.environ.get("SINDIA_IDLE_FBX", str(_AVATAR / "poses" / "Idle.fbx"))
)
BLEND_OUT = Path(
    os.environ.get(
        "SINDIA_HUMAN_BLEND",
        str(_AVATAR / "blender" / "SINDIA_Human.blend"),
    )
)
GLB_OUT = Path(
    os.environ.get(
        "SINDIA_GLB_OUT",
        str(_FRONTEND / "public" / "avatar" / "sindia.glb"),
    )
)


def srgb_to_lin(c):
    return tuple(
        (x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4) for x in c
    )


PINK = srgb_to_lin((0xE9 / 255, 0x1E / 255, 0x8C / 255))
SKIN = srgb_to_lin((0xC8 / 255, 0x8E / 255, 0x6E / 255))
WHITE = srgb_to_lin((0xF2 / 255, 0xF0 / 255, 0xF4 / 255))
CHARCOAL = srgb_to_lin((0x12 / 255, 0x12 / 255, 0x16 / 255))
BLACK = (0.001, 0.001, 0.001)

# Slots actuels après rig
MAT_SPEC = {
    "Material.010": ("SINDIA_Skin", SKIN, 0.75),
    "Material.011": ("SINDIA_Outline", BLACK, 1.0),
    "Material.012": ("SINDIA_Dark", CHARCOAL, 0.8),
    "Material.013": ("SINDIA_PinkTrim", PINK, 0.55),
    "Material.014": ("SINDIA_Eyes", PINK, 0.35),
    "Material.015": ("SINDIA_PinkAccent", PINK, 0.55),
    "Material.016": ("SINDIA_OutlineSoft", BLACK, 1.0),
    "Material.017": ("SINDIA_Hair", PINK, 0.55),
    "Material.018": ("SINDIA_Shirt", WHITE, 0.7),
}


def set_principled(mat, base, roughness):
    mat.use_nodes = True
    nt = mat.node_tree
    principled = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if principled is None:
        nt.nodes.clear()
        principled = nt.nodes.new("ShaderNodeBsdfPrincipled")
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(principled.outputs[0], out.inputs[0])
    for link in list(nt.links):
        if link.to_node == principled and link.to_socket.name == "Base Color":
            nt.links.remove(link)
    principled.inputs["Base Color"].default_value = (*base, 1.0)
    principled.inputs["Roughness"].default_value = roughness
    if "Metallic" in principled.inputs:
        principled.inputs["Metallic"].default_value = 0.0


def colorize():
    for old, (new, base, rough) in MAT_SPEC.items():
        mat = bpy.data.materials.get(old) or bpy.data.materials.get(new)
        if not mat:
            continue
        set_principled(mat, base, rough)
        if mat.name != new:
            mat.name = new
        print(f"colored {old} -> {mat.name}")


def main_armature():
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if not arms:
        raise RuntimeError("Aucune armature dans le blend")
    for a in arms:
        if any(c.type == "MESH" for c in a.children_recursive):
            return a
    return arms[0]


def import_idle(target_arm):
    path = Path(IDLE_FBX)
    if not path.is_file():
        raise FileNotFoundError(IDLE_FBX)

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

    idle_action = None
    for a in new_actions:
        if a.frame_range[1] > a.frame_range[0] + 10:
            idle_action = a
            break
    if idle_action is None:
        for o in imported:
            if o.type == "ARMATURE" and o.animation_data and o.animation_data.action:
                idle_action = o.animation_data.action
                break
    if idle_action is None:
        cands = sorted(
            bpy.data.actions,
            key=lambda a: float(a.frame_range[1] - a.frame_range[0]),
            reverse=True,
        )
        idle_action = cands[0] if cands else None
    if idle_action is None:
        raise RuntimeError("Pas d'action Idle trouvée dans le FBX")

    idle_action.name = "SINDIA_Idle"
    if not target_arm.animation_data:
        target_arm.animation_data_create()
    target_arm.animation_data.action = idle_action
    try:
        if idle_action.slots:
            target_arm.animation_data.action_slot = idle_action.slots[0]
    except Exception as e:
        print("slot warn", e)

    print(
        f"Idle OK action={idle_action.name} frames={tuple(idle_action.frame_range)} "
        f"on {target_arm.name}"
    )

    for o in imported:
        bpy.data.objects.remove(o, do_unlink=True)


def export_glb():
    GLB_OUT.parent.mkdir(parents=True, exist_ok=True)
    kw = dict(
        filepath=str(GLB_OUT),
        export_format="GLB",
        use_selection=False,
        export_animations=True,
        export_materials="EXPORT",
        export_texcoords=True,
        export_normals=True,
    )
    try:
        bpy.ops.export_scene.gltf(
            **kw, export_morph=True, export_skins=True, export_apply=False
        )
    except TypeError:
        bpy.ops.export_scene.gltf(**kw)
    print("EXPORTED", GLB_OUT, "size=", GLB_OUT.stat().st_size)


def main():
    colorize()
    arm = main_armature()
    import_idle(arm)
    try:
        BLEND_OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_OUT))
        print("SAVED", BLEND_OUT)
    except Exception as e:
        print("SAVE_WARN", e)
    export_glb()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("FATAL", e)
        sys.exit(1)
