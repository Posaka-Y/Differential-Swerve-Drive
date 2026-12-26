"""Blender worker: pinhole images from the arm camera, one JSON request per stdin line.

blender --background --factory-startup --python-exit-code 1 --python arm_eye.py -- WORK
WORK/meshes comes from cad_export.py. A request holds the lens pose, joints, balls and output path.
"""

import json
import sys
from pathlib import Path

import bpy
from mathutils import Matrix

sys.path.insert(0, str(Path(__file__).resolve().parent))
from studio import field, robot, studio

work = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
bpy.ops.wm.read_factory_settings(use_empty=True)
robot(work / "meshes", "opening")
field(work / "meshes")
studio("opening")
sc = bpy.context.scene
sc.render.engine = "BLENDER_EEVEE"
sc.eevee.taa_render_samples = 8
sc.view_settings.view_transform = "Standard"  # keep sensor-like colours for the detector
sc.view_settings.look = "None"
sc.view_settings.exposure = 0.0
sc.camera.data.sensor_fit = "HORIZONTAL"
print("EYE READY", flush=True)
for text in sys.stdin:
    q = json.loads(text)
    base = bpy.data.objects["Robot"]
    base.location = q["root"][:3]
    base.rotation_euler.z = q["root"][3]
    for name, value in q["joints"].items():
        o = bpy.data.objects[name]
        i = max(range(3), key=lambda k: abs(o["axis"][k]))
        if o["slide"]:
            o.location[i] = o["axis"][i] * value
        else:
            o.rotation_euler[i] = o["axis"][i] * value
    for name, xyz in q["balls"].items():
        bpy.data.objects["Supplies/" + name].location = xyz
    right, up, back = q["axes"]
    sc.camera.matrix_world = Matrix(
        [[right[i], up[i], back[i], q["lens"][i]] for i in range(3)] + [[0, 0, 0, 1]]
    )
    sc.render.resolution_x, sc.render.resolution_y = q["size"]
    sc.camera.data.lens = sc.camera.data.sensor_width * q["focal_px"] / q["size"][0]
    sc.render.filepath = q["path"]
    bpy.ops.render.render(write_still=True)
    print("EYE DONE", flush=True)
