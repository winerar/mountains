"""Banks of fog for the phone, by the path tracer: three of them seen from the side, one over another in the
sheet, each repeating across (Parallax.kt lays them at three distances). Red how much a bank hides, green
how bright it is, half as a rule. Drawn once, for every place and time.

Usage: python3 fog.py OUT.png [SAMPLES]   (Python with Blender's bpy, or blender -b -P fog.py -- OUT.png)"""
import os, sys
import numpy as np
import bpy
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clouds

WIDE, TALL, DEEP, VOX = 2048., 512., 900., 10.   # metres: a bank's repeat, its room, how thick it is ahead
W, H = 1024, 256                                  # its picture

def bank(seed, vdb, mat):
    side = 512.; x = np.arange(int((WIDE + 2 * side) / VOX)) * VOX - side; z = np.arange(int(DEEP / VOX)) * VOX; y = np.arange(int(TALL / VOX)) * VOX
    roll = lambda cell, k: clouds.rolls(np.random.default_rng([seed, k]), x, z, y, cell)
    # its top heaves, and here and there it is torn down to the ground; past it a scrap or two on its own
    top = 150. + 170. * roll(1024., 1)[..., :1] + 90. * roll(512., 2)[..., :1]
    f = top - y + 150. * roll(256., 3) + 110. * (.45 - 1.5 * abs(roll(128., 4))) + 60. * (.45 - 1.5 * abs(roll(64., 5)))
    edge = np.minimum(z, DEEP - z)[None, :, None]; f = np.minimum(f, edge - 60.)
    ob = bpy.data.objects.new('bank', clouds.volume(vdb, f'bank{seed}', (np.clip(.5 + f / 200., 0, 1) * 255 + .5).astype(np.uint8), VOX, None, mat))
    ob.location = (-side - WIDE / 2, 0, 0); bpy.context.scene.collection.objects.link(ob); return ob

def main(out, samples=48):
    import openvdb as vdb
    from PIL import Image
    clouds.SPAN = WIDE
    for ob in list(bpy.data.objects): bpy.data.objects.remove(ob)
    sc = bpy.context.scene; sc.render.engine = 'CYCLES'
    world = bpy.data.worlds.new('sky'); sc.world = world; world.use_nodes = True; world.node_tree.nodes['Background'].inputs[0].default_value = (1, 1, 1, 1)
    sun = bpy.data.lights.new('sun', 'SUN'); sun.energy = 3.; sun.angle = .3; s = bpy.data.objects.new('sun', sun); s.rotation_euler = (.5, .5, 0); sc.collection.objects.link(s)
    cam = bpy.data.cameras.new('side'); cam.type = 'ORTHO'; m = W // 16; cam.ortho_scale = WIDE * (1 + 2 * m / W); cam.clip_end = 9000.
    c = bpy.data.objects.new('side', cam); c.location = (0, -2000., WIDE * H / W / 2); c.rotation_euler = (np.pi / 2, 0, 0); sc.collection.objects.link(c); sc.camera = c
    mat = bpy.data.materials.new('fog'); mat.use_nodes = True; nt = mat.node_tree; nt.nodes.clear()
    # thin all through and with no edge to speak of
    dens, lit = clouds.droplets(nt, 100., ((90., 70.), (40., 34.), (18., 14.)), 160., .008)
    end = nt.nodes.new('ShaderNodeOutputMaterial').inputs['Volume']; flat = clouds.unlit(nt, dens, (1, 1, 1, 1))
    rows = []
    for seed in range(3):
        ob = bank(seed, vdb, mat)
        shot = lambda shader, bounces: (nt.links.new(shader.outputs[0], end), clouds.joined(clouds.shoot(f'{out}.exr', samples, W + 2 * m, H, bounces), m)[::-1])[1]
        light = shot(lit, 12)[..., 1]; a = shot(flat, 0)[..., 1]; ob.hide_render = True
        light = light / np.maximum(a, 1e-2); light = np.where(a > .05, light / np.median(light[a > .3]) / 2, .5)
        rows.append(np.stack([a, light, np.zeros_like(a)], -1))
    os.remove(f'{out}.exr')
    Image.fromarray((np.clip(np.concatenate(rows), 0, 1) * 255 + .5).astype(np.uint8)).save(out)

if __name__ == '__main__':
    a = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:]
    main(os.path.abspath(a[0]), *map(int, a[1:]))
