"""A view drawn by Blender's path tracer, Cycles, from what prep.py and sb3.py made of the place's
data: the ground on rings round the camera, the drifted snow, SWISSIMAGE's colour where the snow
does not lie, swissBUILDINGS3D's roofs and walls with the facades of web/tex and the winter's snow
on the roofs, every tree of the lidar's canopy map as a spruce, the sky and the sun, and the air
between. Run inside Blender:
  blender -b --factory-startup -P blender/scene.py -- PREP.npz OUT.png [options]
Options: --buildings B.npz  --data DIR (the place's PNGs)  --tex DIR (web/tex)  --dem NAME
  --sunaz DEG --sunel DEG  --haze H  --samples N  --scale PERCENT  --crop X,Y,W,H (pixels of the
  full frame)  --exposure EV  --blend OUT.blend (the scene, to open and look round in)
  --thin N (every Nth ray and ring of the ground: a look on a machine with little memory)
  --probe X,Y[;X,Y...] (no frame: where the camera's rays through these pixels meet the scene,
  in the renderer's metres, to check the scene against the renderer)
The frame is linear light written as OpenEXR beside OUT.png and tone mapped here, in numpy: the
same on every machine, whatever colour management Blender has."""
import argparse, math, os, sys
import numpy as np
import bpy
from mathutils import Vector

def args():
    a = argparse.ArgumentParser()
    a.add_argument('prep'); a.add_argument('out')
    a.add_argument('--buildings'); a.add_argument('--data', default='data'); a.add_argument('--tex', default='web/tex')
    a.add_argument('--dem', default='matterhorn')
    a.add_argument('--sunaz', type=float, default=165); a.add_argument('--sunel', type=float, default=20)
    a.add_argument('--haze', type=float, default=.6); a.add_argument('--samples', type=int, default=256)
    a.add_argument('--scale', type=int, default=100); a.add_argument('--crop'); a.add_argument('--exposure', type=float, default=0)
    a.add_argument('--blend'); a.add_argument('--thin', type=int, default=1); a.add_argument('--probe')
    return a.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else [])

A = args()
P = np.load(A.prep)
EYE = P['eye'].astype(np.float64)

def local(x, y, z):
    """the renderer's metres to Blender's: x east, y north, z up, from the camera"""
    return np.stack([x - EYE[0], -(z - EYE[2]), y - EYE[1]], -1)

def mesh(name, verts, loops, sizes):
    """a mesh from flat arrays, without Python loops over its millions of faces"""
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(verts)); me.vertices.foreach_set('co', verts.astype(np.float32).ravel())
    me.loops.add(len(loops)); me.loops.foreach_set('vertex_index', loops.astype(np.int32))
    me.polygons.add(len(sizes)); me.polygons.foreach_set('loop_start', (np.cumsum(sizes) - sizes).astype(np.int32))
    me.update(calc_edges=True)
    ob = bpy.data.objects.new(name, me); bpy.context.scene.collection.objects.link(ob)
    return ob

def ring_grid(name, r, a, y):
    R, C = y.shape
    x = EYE[0] + r[:, None] * np.sin(a)[None, :]; z = EYE[2] - r[:, None] * np.cos(a)[None, :]
    v = local(x, np.nan_to_num(y, nan=-9999.), z).reshape(-1, 3)
    ok = ~np.isnan(y)
    q = ok[:-1, :-1] & ok[1:, :-1] & ok[:-1, 1:] & ok[1:, 1:]
    # the all-round grid has a gap where the view's is: no faces across it
    da = np.diff(a); q &= (da < 1.5 * np.median(da))[None, :]
    i, j = np.nonzero(q)
    k = i * C + j
    # up from the ground: across the rays first, then out along them
    loops = np.stack([k, k + 1, k + C + 1, k + C], 1).ravel()
    ob = mesh(name, v, loops, np.full(len(k), 4))
    ob.data.shade_smooth()
    return ob

# ---- materials

def nodes(mat):
    mat.use_nodes = True
    nt = mat.node_tree
    for n in list(nt.nodes): nt.nodes.remove(n)
    return nt

def new(nt, kind, **kw):
    n = nt.nodes.new(kind)
    for k, v in kw.items():
        if n.inputs.get(k) is not None: n.inputs[k].default_value = v
        else: setattr(n, k, v)
    return n

def link(nt, a, b): nt.links.new(a, b)

def math_node(nt, op, a, b=None):
    n = new(nt, 'ShaderNodeMath', operation=op)
    for slot, v in ((0, a), (1, b)):
        if v is None: continue
        if isinstance(v, (int, float)): n.inputs[slot].default_value = v
        else: link(nt, v, n.inputs[slot])
    return n.outputs[0]

def vmath(nt, op, a, b=None):
    n = new(nt, 'ShaderNodeVectorMath', operation=op)
    for slot, v in ((0, a), (1, b)):
        if v is None: continue
        if isinstance(v, (tuple, list)): n.inputs[slot].default_value = v
        else: link(nt, v, n.inputs[slot])
    return n.outputs[0] if op not in ('DOT_PRODUCT', 'LENGTH', 'DISTANCE') else n.outputs['Value']

def SUN_ROT(az):
    # Blender's sky turns its sun from north towards east: a compass bearing, as the renderer's (tried
    # with a pole's shadow)
    return math.radians(az)

def sky_node(nt):
    s = new(nt, 'ShaderNodeTexSky', sky_type='MULTIPLE_SCATTERING' if 'MULTIPLE_SCATTERING' in
            [e.identifier for e in bpy.types.ShaderNodeTexSky.bl_rna.properties['sky_type'].enum_items] else 'NISHITA')
    s.sun_elevation = math.radians(A.sunel)
    s.sun_rotation = SUN_ROT(A.sunaz)
    s.altitude = float(EYE[1]); s.sun_disc = True
    s.air_density = 1.; s.aerosol_density = max(.3, A.haze * 1.5)
    return s

def air(nt, surface):
    """the air between: what the surface sends, dimmed with distance, and the sky low over the
    horizon in the same direction in its place"""
    geo = new(nt, 'ShaderNodeNewGeometry'); cam = new(nt, 'ShaderNodeCameraData')
    d = cam.outputs['View Distance']
    # visibility of some 60 km at haze 0.6, less in hazier air
    t = math_node(nt, 'EXPONENT', math_node(nt, 'MULTIPLY', d, -A.haze / 36000.))
    fog = math_node(nt, 'SUBTRACT', 1., t)
    ray = vmath(nt, 'SCALE', geo.outputs['Incoming']); ray.node.inputs['Scale'].default_value = -1
    sep = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, ray, sep.inputs[0])
    comb = new(nt, 'ShaderNodeCombineXYZ')
    link(nt, sep.outputs[0], comb.inputs[0]); link(nt, sep.outputs[1], comb.inputs[1])
    link(nt, math_node(nt, 'MAXIMUM', sep.outputs[2], .03), comb.inputs[2])
    sky = sky_node(nt); link(nt, vmath(nt, 'NORMALIZE', comb.outputs[0]), sky.inputs[0])
    em = new(nt, 'ShaderNodeEmission'); link(nt, sky.outputs[0], em.inputs['Color'])
    mix = new(nt, 'ShaderNodeMixShader'); link(nt, fog, mix.inputs[0])
    link(nt, surface, mix.inputs[1]); link(nt, em.outputs[0], mix.inputs[2])
    out = new(nt, 'ShaderNodeOutputMaterial'); link(nt, mix.outputs[0], out.inputs['Surface'])

def snow_bsdf(nt):
    b = new(nt, 'ShaderNodeBsdfPrincipled')
    b.inputs['Base Color'].default_value = (.86, .89, .93, 1)
    b.inputs['Roughness'].default_value = .65
    b.inputs['Subsurface Weight'].default_value = .25
    b.inputs['Subsurface Radius'].default_value = (.6, .8, 1.)
    b.inputs['Subsurface Scale'].default_value = .02
    return b

def image(path, color=True):
    im = bpy.data.images.load(os.path.abspath(path), check_existing=True)
    if not color: im.colorspace_settings.name = 'Non-Color'
    return im

def world_xz(nt):
    """the renderer's x and z of the shaded point"""
    geo = new(nt, 'ShaderNodeNewGeometry')
    sep = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, geo.outputs['Position'], sep.inputs[0])
    x = math_node(nt, 'ADD', sep.outputs[0], float(EYE[0]))
    z = math_node(nt, 'SUBTRACT', float(EYE[2]), sep.outputs[1])
    return x, z, geo

def tex_at(nt, im, u, v, interp='Linear', ext='CLIP'):
    c = new(nt, 'ShaderNodeCombineXYZ'); link(nt, u, c.inputs[0]); link(nt, v, c.inputs[1])
    t = new(nt, 'ShaderNodeTexImage'); t.image = im; t.interpolation = interp; t.extension = ext
    link(nt, c.outputs[0], t.inputs['Vector'])
    return t

def ground_material():
    import json
    mat = bpy.data.materials.new('ground'); nt = nodes(mat)
    meta = json.load(open(os.path.join(A.data, A.dem + '.json'))); m = meta['m']
    x, z, geo = world_xz(nt)
    # the satellite's colour all over, SWISSIMAGE's where it reaches
    col = tex_at(nt, image(os.path.join(A.data, A.dem + '-color.png')),
                 math_node(nt, 'DIVIDE', x, m * meta['w']), math_node(nt, 'SUBTRACT', 1., math_node(nt, 'DIVIDE', z, m * meta['h'])), ext='EXTEND')
    base = col.outputs['Color']
    op = os.path.join(A.data, A.dem + '-ortho.json')
    if os.path.exists(op):
        o = json.load(open(op)); mpp = m / o['step']
        u = math_node(nt, 'DIVIDE', math_node(nt, 'SUBTRACT', x, o['x0'] * m), mpp * o['w'])
        v = math_node(nt, 'SUBTRACT', 1., math_node(nt, 'DIVIDE', math_node(nt, 'SUBTRACT', z, o['y0'] * m), mpp * o['h']))
        ot = tex_at(nt, image(os.path.join(A.data, A.dem + '-ortho.png')), u, v)
        mix = new(nt, 'ShaderNodeMix', data_type='RGBA'); link(nt, ot.outputs['Alpha'], mix.inputs['Factor'])
        link(nt, base, mix.inputs['A']); link(nt, ot.outputs['Color'], mix.inputs['B']); base = mix.outputs['Result']
    # the photos are of summer: their grass a winter's dun, a little darker
    hsv = new(nt, 'ShaderNodeHueSaturation'); link(nt, base, hsv.inputs['Color'])
    hsv.inputs['Saturation'].default_value = .45; hsv.inputs['Value'].default_value = .8
    rock = new(nt, 'ShaderNodeBsdfPrincipled'); link(nt, hsv.outputs['Color'], rock.inputs['Base Color']); rock.inputs['Roughness'].default_value = .9
    # the survey is a metre or two apart where it is finest: the cracks and lumps below that, as bump
    rough = new(nt, 'ShaderNodeTexNoise'); rough.inputs['Scale'].default_value = .6; rough.inputs['Detail'].default_value = 8.
    link(nt, geo.outputs['Position'], rough.inputs['Vector'])
    bump = new(nt, 'ShaderNodeBump'); bump.inputs['Strength'].default_value = .5; bump.inputs['Distance'].default_value = .6
    link(nt, rough.outputs['Factor'], bump.inputs['Height']); link(nt, bump.outputs['Normal'], rock.inputs['Normal'])
    # snow where the ground is not too steep to hold it, its edge ragged
    sep = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, geo.outputs['Normal'], sep.inputs[0])
    # in patches where the slope is middling: blown off the ribs, kept in the hollows, by noise
    # at two scales, the gullies' and the stones'
    noise = new(nt, 'ShaderNodeTexNoise'); noise.inputs['Scale'].default_value = .05; noise.inputs['Detail'].default_value = 6.
    link(nt, geo.outputs['Position'], noise.inputs['Vector'])
    fine = new(nt, 'ShaderNodeTexNoise'); fine.inputs['Scale'].default_value = .7; fine.inputs['Detail'].default_value = 4.
    link(nt, geo.outputs['Position'], fine.inputs['Vector'])
    jit = math_node(nt, 'ADD', math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', noise.outputs['Factor'], .5), .6),
                    math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', fine.outputs['Factor'], .5), .6))
    ny = math_node(nt, 'ADD', sep.outputs[2], jit)
    held = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, ny, held.inputs['Value'])
    # bare from some 45 degrees, whole below 33: the rock bands and cliffs stand out of it
    held.inputs['From Min'].default_value = .7; held.inputs['From Max'].default_value = .84
    mixs = new(nt, 'ShaderNodeMixShader'); link(nt, held.outputs['Result'], mixs.inputs[0])
    sn = snow_bsdf(nt)
    # the wind's ripples and the lumps of what lies under it
    sb = new(nt, 'ShaderNodeBump'); sb.inputs['Strength'].default_value = .25; sb.inputs['Distance'].default_value = .3
    link(nt, fine.outputs['Factor'], sb.inputs['Height']); link(nt, sb.outputs['Normal'], sn.inputs['Normal'])
    link(nt, rock.outputs[0], mixs.inputs[1]); link(nt, sn.outputs[0], mixs.inputs[2])
    air(nt, mixs.outputs[0])
    return mat

def snow_material():
    mat = bpy.data.materials.new('snow'); nt = nodes(mat)
    air(nt, snow_bsdf(nt).outputs[0])
    return mat

def wall_material():
    """the four walls of web/tex, one per house by its number, and windows a storey apart"""
    mat = bpy.data.materials.new('walls'); nt = nodes(mat)
    uv = new(nt, 'ShaderNodeUVMap'); uv.uv_map = 'wall'
    attr = new(nt, 'ShaderNodeAttribute'); attr.attribute_name = 'kind'
    sep = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, uv.outputs[0], sep.inputs[0])
    u, v = sep.outputs[0], sep.outputs[1]
    def tiled(name, w, h):
        c = new(nt, 'ShaderNodeCombineXYZ')
        link(nt, math_node(nt, 'DIVIDE', u, w), c.inputs[0]); link(nt, math_node(nt, 'DIVIDE', v, h), c.inputs[1])
        t = new(nt, 'ShaderNodeTexImage'); t.image = image(os.path.join(A.tex, name)); t.extension = 'REPEAT'
        link(nt, c.outputs[0], t.inputs['Vector']); return t.outputs['Color']
    kinds = [tiled('logs.png', 2.4, 2.4), tiled('planks.png', 2.4, 2.4), tiled('stone.png', 2.4, 2.4), None]
    plaster = new(nt, 'ShaderNodeRGB'); plaster.outputs[0].default_value = (.62, .58, .52, 1)
    kinds[3] = plaster.outputs[0]
    col = kinds[0]
    for k in (1, 2, 3):
        f = math_node(nt, 'GREATER_THAN', attr.outputs['Fac'], k - .5)
        mx = new(nt, 'ShaderNodeMix', data_type='RGBA'); link(nt, f, mx.inputs['Factor'])
        link(nt, col, mx.inputs['A']); link(nt, kinds[k], mx.inputs['B']); col = mx.outputs['Result']
    # a window 1.1 m wide and 1.3 m tall every 3 m along and 2.9 m up, from a metre over the foot
    fu = math_node(nt, 'FRACT', math_node(nt, 'DIVIDE', u, 3.)); fv = math_node(nt, 'FRACT', math_node(nt, 'DIVIDE', math_node(nt, 'SUBTRACT', v, 1.), 2.9))
    inu = math_node(nt, 'MULTIPLY', math_node(nt, 'GREATER_THAN', fu, .32), math_node(nt, 'LESS_THAN', fu, .68))
    inv = math_node(nt, 'MULTIPLY', math_node(nt, 'GREATER_THAN', fv, .2), math_node(nt, 'LESS_THAN', fv, .65))
    above = math_node(nt, 'GREATER_THAN', v, 1.)
    win = math_node(nt, 'MULTIPLY', math_node(nt, 'MULTIPLY', inu, inv), above)
    wc = new(nt, 'ShaderNodeCombineXYZ')
    link(nt, math_node(nt, 'DIVIDE', math_node(nt, 'SUBTRACT', fu, .32), .36), wc.inputs[0])
    link(nt, math_node(nt, 'DIVIDE', math_node(nt, 'SUBTRACT', fv, .2), .45), wc.inputs[1])
    wt = new(nt, 'ShaderNodeTexImage'); wt.image = image(os.path.join(A.tex, 'window.png')); wt.extension = 'EXTEND'
    link(nt, wc.outputs[0], wt.inputs['Vector'])
    wall = new(nt, 'ShaderNodeBsdfPrincipled'); link(nt, col, wall.inputs['Base Color']); wall.inputs['Roughness'].default_value = .85
    glass = new(nt, 'ShaderNodeBsdfPrincipled'); link(nt, wt.outputs['Color'], glass.inputs['Base Color'])
    glass.inputs['Roughness'].default_value = .08; glass.inputs['Specular IOR Level'].default_value = 1.
    mix = new(nt, 'ShaderNodeMixShader'); link(nt, win, mix.inputs[0])
    link(nt, wall.outputs[0], mix.inputs[1]); link(nt, glass.outputs[0], mix.inputs[2])
    air(nt, mix.outputs[0])
    return mat

def roof_material():
    mat = bpy.data.materials.new('roof'); nt = nodes(mat)
    b = new(nt, 'ShaderNodeBsdfPrincipled'); b.inputs['Base Color'].default_value = (.09, .08, .075, 1); b.inputs['Roughness'].default_value = .8
    air(nt, b.outputs[0])
    return mat

def tree_material():
    """dark needles, the snow on what faces up"""
    mat = bpy.data.materials.new('spruce'); nt = nodes(mat)
    geo = new(nt, 'ShaderNodeNewGeometry')
    sep = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, geo.outputs['Normal'], sep.inputs[0])
    noise = new(nt, 'ShaderNodeTexNoise'); noise.inputs['Scale'].default_value = 1.5
    link(nt, geo.outputs['Position'], noise.inputs['Vector'])
    f = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP')
    link(nt, math_node(nt, 'ADD', sep.outputs[2], math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', noise.outputs['Factor'], .5), .9)), f.inputs['Value'])
    # the skirts slope at some 30 degrees: only their flattest tops and a patch here and there hold it
    f.inputs['From Min'].default_value = .88; f.inputs['From Max'].default_value = 1.05
    needles = new(nt, 'ShaderNodeBsdfPrincipled'); needles.inputs['Base Color'].default_value = (.018, .035, .022, 1); needles.inputs['Roughness'].default_value = .75
    mix = new(nt, 'ShaderNodeMixShader'); link(nt, f.outputs['Result'], mix.inputs[0])
    link(nt, needles.outputs[0], mix.inputs[1]); link(nt, snow_bsdf(nt).outputs[0], mix.inputs[2])
    air(nt, mix.outputs[0])
    return mat

# ---- the scene

def clear():
    for c in (bpy.data.objects, bpy.data.meshes, bpy.data.materials, bpy.data.cameras, bpy.data.lights):
        for x in list(c): c.remove(x)

def ground():
    mat = ground_material()
    for key in ('fine', 'wide'):
        k = A.thin if key == 'fine' else 1
        ob = ring_grid(key, P[key + '_r'][::k].astype(np.float64), P[key + '_a'][::k].astype(np.float64), P[key + '_y'][::k, ::k])
        ob.data.materials.append(mat)

def buildings():
    if not A.buildings: return
    B = np.load(A.buildings)
    v = local(B['v'][:, 0].astype(np.float64), B['v'][:, 1].astype(np.float64), B['v'][:, 2].astype(np.float64))
    t, roof, bid = B['t'], B['roof'], B['bid']
    # only what the view can reach: the far sheets' houses are a pixel or none
    near = np.linalg.norm(v[:, :2], axis=1) < 6000
    keep = near[t].all(1)
    t, roof, bid = t[keep], roof[keep], bid[keep]
    # each wall's corners on its own: u along it, v up from the house's foot
    walls = ~roof
    tw = t[walls]; pw = v[tw]                                   # (n, 3, 3)
    nrm = np.cross(pw[:, 1] - pw[:, 0], pw[:, 2] - pw[:, 0])
    along = np.stack([-nrm[:, 1], nrm[:, 0]], 1); along /= np.maximum(np.linalg.norm(along, axis=1, keepdims=True), 1e-9)
    foot = np.full(bid.max() + 1, 1e9); np.minimum.at(foot, bid[walls], pw[:, :, 2].min(1))
    uv = np.stack([(pw[:, :, :2] * along[:, None, :]).sum(2), pw[:, :, 2] - foot[bid[walls]][:, None]], 2)
    me = mesh('walls', pw.reshape(-1, 3), np.arange(len(tw) * 3), np.full(len(tw), 3))
    lay = me.data.uv_layers.new(name='wall'); lay.data.foreach_set('uv', uv.reshape(-1).astype(np.float32))
    # the kind of wall: a hash of the house's number, mostly old logs and boards as in Zermatt
    h = (np.sin(bid[walls] * 12.9898) * 43758.5453) % 1
    kind = np.select([h < .4, h < .65, h < .75], [0, 1, 2], 3).astype(np.float32)
    at = me.data.attributes.new('kind', 'FLOAT', 'FACE'); at.data.foreach_set('value', kind)
    me.data.materials.append(wall_material())
    tr = t[roof]
    ro = mesh('roofs', v[tr].reshape(-1, 3), np.arange(len(tr) * 3), np.full(len(tr), 3))
    ro.data.materials.append(roof_material())
    # the winter's snow on them: a slab over every roof, welded so it closes at the ridges
    sn = mesh('roof-snow', v[tr].reshape(-1, 3), np.arange(len(tr) * 3), np.full(len(tr), 3))
    import bmesh
    bm = bmesh.new(); bm.from_mesh(sn.data); bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=.02)
    for f in bm.faces:
        if f.normal.z < 0: f.normal_flip()
    # none on a spire or a mansard's steep face: grown out along their normals, the slab stood off
    # them as a white fin
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.normal.z < .5], context='FACES')
    bm.to_mesh(sn.data); bm.free()
    sol = sn.modifiers.new('slab', 'SOLIDIFY'); sol.thickness = .45; sol.offset = 1.; sol.use_even_offset = True
    sn.data.materials.append(snow_material())

def spruce():
    """a spruce one metre tall: a trunk and tiers of drooping, ragged skirts"""
    import bmesh
    bm = bmesh.new(); rng = np.random.default_rng(7)
    # a Norway spruce's crown is narrow, about a sixth of its height across at the foot, and ragged:
    # each tier's branches of their own lengths and droop
    tiers = 16
    for k in range(tiers):
        top = 1. - k * .055; bottom = top - .11; rad = .015 + .17 * ((k + 1) / tiers) ** .9
        n = 11; apex = bm.verts.new((0, 0, top)); rim = []
        for i in range(n):
            a = 2 * math.pi * (i + rng.uniform(-.35, .35)) / n; r = rad * rng.uniform(.55, 1.15)
            rim.append(bm.verts.new((r * math.cos(a), r * math.sin(a), bottom - rng.uniform(0, .05))))
        for i in range(n): bm.faces.new((apex, rim[i], rim[(i + 1) % n]))
    trunk = bmesh.ops.create_cone(bm, segments=6, radius1=.025, radius2=.01, depth=.3)
    bmesh.ops.translate(bm, verts=trunk['verts'], vec=(0, 0, .15))
    me = bpy.data.meshes.new('spruce'); bm.to_mesh(me); bm.free()
    ob = bpy.data.objects.new('spruce', me); me.materials.append(tree_material())
    return ob

def trees():
    T = P['trees']
    if not len(T): return
    p = local(T[:, 0].astype(np.float64), T[:, 1].astype(np.float64), T[:, 2].astype(np.float64))
    me = bpy.data.meshes.new('tree-feet'); me.vertices.add(len(p)); me.vertices.foreach_set('co', p.astype(np.float32).ravel())
    hh = me.attributes.new('h', 'FLOAT', 'POINT'); hh.data.foreach_set('value', T[:, 3])
    ob = bpy.data.objects.new('trees', me); bpy.context.scene.collection.objects.link(ob)
    proto = spruce()
    gn = bpy.data.node_groups.new('forest', 'GeometryNodeTree')
    gn.interface.new_socket('Geometry', in_out='INPUT', socket_type='NodeSocketGeometry')
    gn.interface.new_socket('Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')
    gi = gn.nodes.new('NodeGroupInput'); go = gn.nodes.new('NodeGroupOutput')
    m2p = gn.nodes.new('GeometryNodeMeshToPoints')
    inst = gn.nodes.new('GeometryNodeInstanceOnPoints')
    oi = gn.nodes.new('GeometryNodeObjectInfo'); oi.inputs['Object'].default_value = proto
    na = gn.nodes.new('GeometryNodeInputNamedAttribute'); na.data_type = 'FLOAT'; na.inputs['Name'].default_value = 'h'
    rnd = gn.nodes.new('FunctionNodeRandomValue'); rnd.data_type = 'FLOAT'; rnd.inputs['Max'].default_value = 6.2832
    gn.links.new(gi.outputs[0], m2p.inputs['Mesh']); gn.links.new(m2p.outputs[0], inst.inputs['Points'])
    gn.links.new(oi.outputs['Geometry'], inst.inputs['Instance']); gn.links.new(na.outputs['Attribute'], inst.inputs['Scale'])
    ce = gn.nodes.new('ShaderNodeCombineXYZ'); gn.links.new(rnd.outputs['Value'], ce.inputs['Z'])
    gn.links.new(ce.outputs[0], inst.inputs['Rotation'])
    gn.links.new(inst.outputs[0], go.inputs[0])
    mod = ob.modifiers.new('forest', 'NODES'); mod.node_group = gn

def sky():
    w = bpy.data.worlds.new('sky'); bpy.context.scene.world = w; nt = nodes(w)
    s = sky_node(nt); bg = new(nt, 'ShaderNodeBackground'); out = new(nt, 'ShaderNodeOutputWorld')
    link(nt, s.outputs[0], bg.inputs['Color']); link(nt, bg.outputs[0], out.inputs['Surface'])

def camera():
    sc = bpy.context.scene
    cam = bpy.data.cameras.new('camera'); ob = bpy.data.objects.new('camera', cam); sc.collection.objects.link(ob); sc.camera = ob
    tgt = local(*[np.array([c]) for c in P['target']])[0]
    ob.location = (0, 0, 0); ob.rotation_euler = Vector(tgt).to_track_quat('-Z', 'Y').to_euler()
    cam.sensor_fit = 'HORIZONTAL'; cam.angle = math.radians(float(P['fov'])); cam.clip_start = .5; cam.clip_end = 80000
    sc.render.resolution_x = int(P['w']); sc.render.resolution_y = int(P['h']); sc.render.resolution_percentage = A.scale
    if A.crop:
        x, y, w, h = [float(c) for c in A.crop.split(',')]
        W, H = float(P['w']), float(P['h'])
        sc.render.use_border = True; sc.render.use_crop_to_border = True
        sc.render.border_min_x = x / W; sc.render.border_max_x = (x + w) / W
        sc.render.border_min_y = 1 - (y + h) / H; sc.render.border_max_y = 1 - y / H

def device():
    sc = bpy.context.scene; sc.render.engine = 'CYCLES'
    try:
        pr = bpy.context.preferences.addons['cycles'].preferences
        for kind in ('OPTIX', 'CUDA', 'HIP', 'METAL', 'ONEAPI'):
            try: pr.compute_device_type = kind
            except TypeError: continue
            pr.get_devices()
            gpus = [d for d in pr.devices if d.type != 'CPU']
            if gpus:
                for d in pr.devices: d.use = d.type != 'CPU'
                sc.cycles.device = 'GPU'; print('device', kind, [d.name for d in gpus]); return kind
    except Exception as e: print('no GPU:', e)
    sc.cycles.device = 'CPU'; print('device CPU'); return 'CPU'

def render():
    sc = bpy.context.scene; kind = device()
    sc.cycles.samples = A.samples; sc.cycles.use_denoising = True
    sc.cycles.denoiser = 'OPTIX' if kind == 'OPTIX' else 'OPENIMAGEDENOISE'
    sc.cycles.max_bounces = 6; sc.cycles.diffuse_bounces = 3; sc.cycles.glossy_bounces = 2; sc.cycles.transmission_bounces = 2
    sc.render.film_transparent = False
    sc.view_settings.view_transform = 'Standard' if 'Standard' in [e.identifier for e in sc.view_settings.bl_rna.properties['view_transform'].enum_items] else sc.view_settings.view_transform
    exr = os.path.splitext(A.out)[0] + '.exr'
    sc.render.image_settings.file_format = 'OPEN_EXR'; sc.render.image_settings.color_depth = '32'
    sc.render.filepath = os.path.abspath(exr)
    bpy.ops.render.render(write_still=True)
    tone(exr, A.out)

def tone(exr, png):
    """linear light to the frame: an exposure set by the scene's own brightness, and a filmic
    shoulder so sunlit snow keeps its shape"""
    im = bpy.data.images.load(os.path.abspath(exr)); w, h = im.size
    px = np.empty(w * h * 4, np.float32); im.pixels.foreach_get(px); px = px.reshape(h, w, 4)[..., :3]
    lum = px @ np.array([.2126, .7152, .0722], np.float32)
    key = np.exp(np.mean(np.log(np.clip(lum, 1e-4, None))))
    c = px * (.18 / key) * 2 ** A.exposure
    c = c * (1 + c / 4.) / (1 + c)                      # Reinhard, white at 2
    c = np.where(c <= .0031308, c * 12.92, 1.055 * np.power(np.clip(c, 0, None), 1 / 2.4) - .055)
    out = bpy.data.images.new('frame', w, h, alpha=False)
    rgba = np.concatenate([np.clip(c, 0, 1), np.ones((h, w, 1), np.float32)], 2)
    out.pixels.foreach_set(rgba.ravel()); out.filepath_raw = os.path.abspath(png); out.file_format = 'PNG'; out.save()
    print('key', key)

clear(); ground(); buildings(); trees(); sky(); camera()
def probe():
    sc = bpy.context.scene; cam = sc.camera; dg = bpy.context.evaluated_depsgraph_get()
    W, H = float(P['w']), float(P['h']); f = (W / 2) / math.tan(math.radians(float(P['fov'])) / 2)
    m = cam.matrix_world.to_3x3()
    for xy in A.probe.split(';'):
        x, y = [float(c) for c in xy.split(',')]
        d = (m @ Vector(((x - W / 2) / f, -(y - H / 2) / f, -1.))).normalized()
        hit, loc, nrm, _, ob, _ = sc.ray_cast(dg, Vector((0, 0, 0)), d)
        print('probe', xy, ob.name if hit else 'sky', None if not hit else
              (round(loc.x + EYE[0], 1), round(loc.z + EYE[1], 1), round(EYE[2] - loc.y, 1), round(loc.length, 1)))

if A.blend: bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(A.blend))
if A.probe: probe()
else: render()
