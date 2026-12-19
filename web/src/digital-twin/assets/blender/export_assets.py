"""Generate the branch-a pipe kit with Blender 4.3, from the repository root."""
import argparse
import json
import math
from pathlib import Path
import sys

import bpy

ROOT = next(path for path in Path(__file__).resolve().parents
            if (path / "physics/network/facility.synthetic.json").is_file())
FACILITY = json.loads((ROOT / "physics/network/facility.synthetic.json").read_text())
PIPE = next(pipe for pipe in FACILITY["pipes"] if pipe["id"] == "branch-a")
BORE = PIPE["id_m"] / 2
OUTSIDE = PIPE["od_m"] / 2


def material(name, color, metallic, roughness):
    result = bpy.data.materials.new(name)
    result.diffuse_color = (*color, 1)
    result.use_nodes = True
    bsdf = result.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    return result


def revolve(name, profile, surface, sides=96, angle_start=0, angle_end=360):
    """Revolve a closed machining profile around X. Open arcs get two end caps."""
    is_full = angle_end - angle_start == 360
    count = sides if is_full else sides + 1
    angles = [math.radians(angle_start + i * (angle_end - angle_start) / sides)
              for i in range(count)]
    vertices = [(x, -radius * math.cos(angle), radius * math.sin(angle))
                for angle in angles for x, radius in profile]
    size = len(profile)
    faces = []
    for i in range(sides):
        start = i * size
        following = ((i + 1) % count) * size
        for j in range(size):
            next_j = (j + 1) % size
            faces.append((start + j, following + j, following + next_j, start + next_j))
    if not is_full:
        faces.extend((tuple(reversed(range(size))), tuple(range((count - 1) * size, count * size))))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(surface)

    # Smooth around the circumference while keeping the machined shoulders crisp.
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.normals_make_consistent(inside=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    for polygon in mesh.polygons:
        polygon.use_smooth = abs(polygon.normal.x) < 0.82 and polygon.index < sides * size
    obj.select_set(False)
    return obj


def wall_profile(start, end):
    bevel = 0.0011
    return [(start, BORE + bevel), (start + bevel, BORE), (end - bevel, BORE),
            (end, BORE + bevel), (end, OUTSIDE - bevel), (end - bevel, OUTSIDE),
            (start + bevel, OUTSIDE), (start, OUTSIDE - bevel)]


def flange(sign, steel, dark):
    label = "Right" if sign > 0 else "Left"
    profile = [(0.322, .108), (.326, .113), (.342, .118), (.354, .142),
               (.358, .148), (.381, .148), (.385, .144), (.385, .102), (.322, .102)]
    revolve(f"Flange_{label}", [(x * sign, r) for x, r in profile], steel)
    revolve(f"Seal_{label}", [(x * sign, r) for x, r in
            [(0.385, .102), (.390, .102), (.390, .139), (.385, .139)]], dark)
    revolve(f"Backing_{label}", [(x * sign, r) for x, r in
            [(.391, .104), (.411, .104), (.416, .109), (.416, .144),
             (.413, .149), (.394, .149), (.391, .145)]], steel)



def install_fasteners(hardware):
    """Instance one reusable metal assembly around each flange."""
    pieces = []
    for sides, radius, depth, x in [
        (16, .010, .003, .353),
        (6, .008, .012, .346),
        (16, .010, .003, .417),
        (6, .0085, .009, .423),
        (12, .0049, .005, .429),
    ]:
        bpy.ops.mesh.primitive_cylinder_add(vertices=sides, radius=radius, depth=depth,
                                           rotation=(0, math.pi / 2, 0), location=(x, 0, 0))
        obj = bpy.context.object
        obj.data.materials.append(hardware)
        bevel = obj.modifiers.new("Machined edges", "BEVEL")
        bevel.width = .0008
        bevel.segments = 1
        bpy.ops.object.modifier_apply(modifier=bevel.name)
        pieces.append(obj)
    bpy.ops.object.select_all(action="DESELECT")
    for obj in pieces:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = pieces[0]
    bpy.ops.object.join()
    base = bpy.context.object
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    mesh = base.data
    mesh.name = "Shared bolt, washers and nut"
    bpy.data.objects.remove(base, do_unlink=True)

    for sign, label in ((-1, "Left"), (1, "Right")):
        for index in range(12):
            angle = math.tau * index / 12 + math.pi / 12
            obj = bpy.data.objects.new(f"Fastener_{label}_{index + 1:02d}", mesh)
            bpy.context.collection.objects.link(obj)
            obj.location = (0, -.129 * math.cos(angle), .129 * math.sin(angle))
            if sign < 0:
                obj.rotation_euler.z = math.pi


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--blend", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.system = "METRIC"

    hdpe = material("Black HDPE", (.030, .036, .046), .0, .52)
    steel = material("Brushed flange steel", (.33, .38, .45), .89, .32)
    dark = material("Graphite gasket", (.023, .024, .028), .04, .73)
    hardware = material("Zinc fasteners", (.42, .45, .48), .86, .26)

    revolve("CutawayShell", wall_profile(-.322, .322), hdpe, 68, 55, 305)
    revolve("FullShell", wall_profile(-.322, .322), hdpe)
    revolve("Inlet", wall_profile(-.55, -.322), hdpe)
    revolve("Outlet", wall_profile(.322, .55), hdpe)
    flange(-1, steel, dark)
    flange(1, steel, dark)
    install_fasteners(hardware)

    output = ROOT / "web/public/models/branch-a.glb"
    output.parent.mkdir(parents=True, exist_ok=True)
    if args.blend:
        args.blend.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=str(args.blend.resolve()))
    bpy.ops.export_scene.gltf(filepath=str(output), export_format="GLB",
                              export_yup=True, export_materials="EXPORT")
    print(f"Exported {output} ({output.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
