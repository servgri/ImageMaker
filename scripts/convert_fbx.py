import sys

import bpy

argv = sys.argv
argv = argv[argv.index("--") + 1:]
glb_path, fbx_path = argv[0], argv[1]

# Clay material for DCC tools that ignore embedded textures
CLAY_DIFFUSE = (0.91, 0.86, 0.78, 1.0)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=glb_path)

clay_mat = bpy.data.materials.new(name="Clay")
clay_mat.diffuse_color = CLAY_DIFFUSE
if hasattr(clay_mat, "use_nodes") and clay_mat.use_nodes:
    clay_mat.use_nodes = False

for obj in bpy.context.scene.objects:
    if obj.type != "MESH":
        continue
    obj.data.materials.clear()
    obj.data.materials.append(clay_mat)

bpy.ops.export_scene.fbx(
    filepath=fbx_path,
    use_selection=False,
    embed_textures=False,
    path_mode="COPY",
)
