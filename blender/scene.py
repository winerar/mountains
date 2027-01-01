"""A view drawn by Blender's path tracer, Cycles, from what prep.py and sb3.py made of the place's
data: the ground on rings round the camera, the drifted snow, SWISSIMAGE's colour where the snow
does not lie, swissBUILDINGS3D's roofs and walls with the facades of blender/tex and the winter's snow
on the roofs, every tree of the lidar's canopy map as a spruce, the sky and the sun, and the air
between. Run inside Blender:
  blender -b --factory-startup -P blender/scene.py -- PREP.npz OUT.png [options]
Options: --buildings B.npz  --data DIR (the place's PNGs)  --tex DIR (blender/tex)  --dem NAME
  --sunaz DEG --sunel DEG  --haze H  --samples N  --scale PERCENT  --crop X,Y,W,H (pixels of the
  full frame)  --exposure EV  --blend OUT.blend (the scene, to open and look round in)
  --thin N (every Nth ray and ring of the ground: a look on a machine with little memory)
  --probe X,Y[;X,Y...] (no frame: where the camera's rays through these pixels meet the scene,
  in the renderer's metres, to check the scene against the renderer)
  --moon SHARE (its light as a share of the sun's, as the renderer's ?moon=, once the sun is 6
  degrees down)  --lights 0..1 (windows lit, as ?lights=)  --tsnow 1 (fresh snow on the trees)
  --ridge H,D (a ridge H metres high, D metres off towards the sun: its shadow leaves
  only the heights in a low sun)  --key K (the frame's mean brightness: lower for dusk and night)
  --overcast 1 (no sun: the land in the even grey light of a closed deck; the sky stays clear, for
  the phone draws the deck over it)
  --clouds OUT.npz [--plan WxH --cover 0..1] (no frame: the deck of clouds, clouds.py)
  --depth D.png (no frame: the app's depth map, as the renderer's ?depth=1 draws it)
The frame is linear light written as OpenEXR beside OUT.png and tone mapped here, in numpy: the
same on every machine, whatever colour management Blender has."""
import argparse, glob, math, os, sys
import numpy as np
import bpy
from mathutils import Matrix, Vector

def args():
    a = argparse.ArgumentParser()
    a.add_argument('prep'); a.add_argument('out')
    a.add_argument("--dice", type=float, default=1.5, help='pixels an edge of the near ground is diced to')
    a.add_argument('--buildings'); a.add_argument('--lamps', help='default DATA/DEM-lamps.npz, if there is one'); a.add_argument('--data', default='data'); a.add_argument('--tex', default='blender/tex')
    a.add_argument('--dem', default='matterhorn')
    a.add_argument('--sunaz', type=float, default=165); a.add_argument('--sunel', type=float, default=20)
    a.add_argument('--haze', type=float, default=.6); a.add_argument('--samples', type=int, default=256)
    a.add_argument('--scale', type=int, default=100); a.add_argument('--crop'); a.add_argument('--exposure', type=float, default=0)
    a.add_argument('--blend'); a.add_argument('--thin', type=int, default=1); a.add_argument('--probe')
    a.add_argument('--moon', type=float, default=.0025); a.add_argument('--lights', type=float, default=0)
    a.add_argument('--tsnow', type=float, default=0); a.add_argument('--key', type=float, default=.18)
    a.add_argument('--ridge', default='0,0'); a.add_argument('--depth')
    a.add_argument('--overcast', type=int, default=0)
    a.add_argument('--dim', type=float, default=1, help='how much of the sky\'s light is left: a storm\'s noon is dark enough for lamps to show')
    a.add_argument('--snowline', type=float, default=0, help='metres: a summer, with snow only from about there up')
    a.add_argument('--ice', type=int, default=0, help='1: a summer among glaciers: snow and ice where the satellite sees them white, walls of granite')
    a.add_argument('--dusted', type=int, default=0, help="1: the first snow of a winter: thin among the stones, whole on the high faces")
    a.add_argument('--water', default='.002,.01,.014,6', help="r,g,b,clear: a still lake's own colour, and how many metres out from the shore its bed shows")
    a.add_argument('--flour', help='r,g,b: the colour of a lake full of the rock a glacier grinds')
    a.add_argument('--stars', default="46,.6", help='latitude and sidereal time, hours, of the night sky')
    a.add_argument('--waves', type=float, default=0, help='how steep the lake\'s waves are, 0..1, for a still picture: in the frames the phone draws them, live')
    a.add_argument('--hazetop', type=float, default=0, help="metres over the eye in which the haze thins to a third; 0: the same all the way up")
    a.add_argument('--clouds'); a.add_argument('--plan', default='4096x1024'); a.add_argument('--bounces', type=int, default=32); a.add_argument('--cover', type=float, default=.08)
    a.add_argument('--deck', default='5200,.015,.5', help="the clouds' base over the sea, metres, and the plan's lowest and highest rows, its height over the eye per metre ahead")
    a.add_argument('--sheet', type=int, default=0, help='1: --clouds draws a closed overcast, the same for every time')
    a.add_argument('--mask', help="--clouds: how much the clouds hide and whose turn it is, kept here for the place's other hours")
    a.add_argument('--band', help='from,to: metres ahead of a belt of clouds before a mountain, in place of a sky full of them')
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

def ring_grid(name, r, a, y, attrs={}, faces=None):
    R, C = y.shape
    x = EYE[0] + r[:, None] * np.sin(a)[None, :]; z = EYE[2] - r[:, None] * np.cos(a)[None, :]
    v = local(x, np.nan_to_num(y, nan=-9999.), z).reshape(-1, 3)
    ok = ~np.isnan(y)
    q = ok[:-1, :-1] & ok[1:, :-1] & ok[:-1, 1:] & ok[1:, 1:]
    # the all-round grid has a gap where the view's is: no faces across it
    da = np.diff(a); q &= (da < 1.5 * np.median(da))[None, :]
    if faces is not None: q &= faces
    i, j = np.nonzero(q)
    k = i * C + j
    # up from the ground: across the rays first, then out along them
    loops = np.stack([k, k + 1, k + C + 1, k + C], 1).ravel()
    # only the points some face has
    used = np.zeros(len(v), bool); used[loops] = True
    ob = mesh(name, v[used], (np.cumsum(used) - 1)[loops], np.full(len(k), 4))
    for key, val in attrs.items():
        ob.data.attributes.new(key, 'FLOAT', 'POINT').data.foreach_set('value', np.asarray(val, np.float32).ravel()[used])
    ob.data.shade_smooth()
    return ob

# ---- materials

def nodes(mat, lamp=False):
    mat.use_nodes = True
    # the haze over a slope is an emission too (air), and Cycles made a lamp to sample of each of the
    # ground's millions of triangles: gigabytes of them, more than a card has. It is still seen
    if isinstance(mat, bpy.types.Material): mat.cycles.emission_sampling = 'AUTO' if lamp else 'NONE'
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

# the deck's brightness overhead, in the sky model's units: the snow under it as bright against the clear sky
# as a frame of the day has it; and how much brighter it is towards the sun
DECK_LIGHT, DECK_SIDE = 12., .6

def SUN_ROT(az):
    # Blender's sky turns its sun from north towards east: a compass bearing, as the renderer's (tried
    # with a pole's shadow)
    return math.radians(az)

def sky_node(nt):
    s = new(nt, 'ShaderNodeTexSky', sky_type='MULTIPLE_SCATTERING' if 'MULTIPLE_SCATTERING' in
            [e.identifier for e in bpy.types.ShaderNodeTexSky.bl_rna.properties['sky_type'].enum_items] else 'NISHITA')
    # just after sunset the peaks still have the sun: from 4000 m the horizon lies a couple of degrees
    # down, and the low red sun over it makes the alpenglow. The sky is drawn at the eye's height,
    # where it has set; so it is held at the horizon, fainter the lower it really is, and the ridges'
    # shadows leave only the heights in it. From three degrees down, nothing
    s.sun_elevation = math.radians(max(A.sunel, .4) if A.sunel > -3 else A.sunel)
    if -3 < A.sunel < .4: s.sun_intensity = max(0., 1 + (A.sunel - .4) / 3.4) ** 2
    s.sun_rotation = SUN_ROT(A.sunaz)
    s.altitude = float(EYE[1]); s.sun_disc = not A.overcast
    s.air_density = 1.; s.aerosol_density = .5 if A.hazetop else max(.3, A.haze * 1.5)
    return s

def sky_colour(nt, d):
    """the sky towards d: the model's, with a low sun's colours brought up, as a camera set for the
    dusk has them. The model's own sunset is pale with haze, and too bright a sky burns its colour out. On the sun's side orange at the horizon
    through rose higher up; opposite, the pink belt over the earth's shadow"""
    s = sky_node(nt); link(nt, d, s.inputs[0]); c = s.outputs[0]
    k = max(0., 1. - abs(A.sunel + 1.) / 6.)
    if k == 0.:
        if not (A.hazetop or A.ice) or A.sunel < 0: return c
        # the dust lies under the summits: over them the summer's sky is a deep clean blue
        deep = new(nt, 'ShaderNodeHueSaturation'); deep.inputs['Saturation'].default_value = 1.1; link(nt, c, deep.inputs['Color'])
        # as a polariser has it, in the south's clean air
        return vmath(nt, 'MULTIPLY', deep.outputs[0], (.8, .86, 1.1)) if A.ice else deep.outputs[0]
    deep = new(nt, 'ShaderNodeHueSaturation'); deep.inputs['Saturation'].default_value = 1 + .6 * k; link(nt, c, deep.inputs['Color']); c = deep.outputs[0]
    n = vmath(nt, 'NORMALIZE', d); sp = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, n, sp.inputs[0])
    up = math_node(nt, 'MAXIMUM', sp.outputs[2], 0.)
    az = math.radians(A.sunaz)
    to = math_node(nt, 'ADD', math_node(nt, 'MULTIPLY', sp.outputs[0], math.sin(az)), math_node(nt, 'MULTIPLY', sp.outputs[1], math.cos(az)))
    def step(v, a, b, lo=0., hi=1.):
        m = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, v, m.inputs['Value'])
        for f, x in (('From Min', a), ('From Max', b), ('To Min', lo), ('To Max', hi)): m.inputs[f].default_value = x
        return m.outputs['Result']
    bw = new(nt, 'ShaderNodeRGBToBW'); link(nt, c, bw.inputs[0])
    def tinted(c, stops, weight, dim):
        r = new(nt, 'ShaderNodeValToRGB'); link(nt, up, r.inputs[0]); e = r.color_ramp.elements
        while len(e) < len(stops): e.new(.5)
        for x, (p, col) in zip(e, stops): x.position = p; x.color = (*col, 1)
        lit = vmath(nt, 'SCALE', r.outputs[0]); link(nt, math_node(nt, 'MULTIPLY', bw.outputs[0], dim), lit.node.inputs['Scale'])
        m = new(nt, 'ShaderNodeMix', data_type='RGBA'); link(nt, weight, m.inputs['Factor'])
        link(nt, c, m.inputs['A']); link(nt, lit, m.inputs['B']); return m.outputs['Result']
    sunny = math_node(nt, 'MULTIPLY', step(to, 0., .8), step(up, .12, .5, .9 * k, 0.))
    if A.hazetop:
        # over a plain, the whole of a sunset stands in the frame, as from Yeraskh: a narrow fire along
        # the horizon, peach and mauve over it, and the blue of the coming night above the summits
        c = tinted(c, [(0., (3.1, .85, .1)), (.055, (2.9, .98, .26)), (.1, (1.9, .92, .72)), (.165, (.95, .82, 1.1)), (.3, (.3, .55, 1.25))],
                   math_node(nt, 'MULTIPLY', step(to, 0., .8), min(1., 1.35 * k)), .55)
    elif A.ice:
        # among high mountains the horizon is out of sight: the fire stands up behind the peaks
        c = tinted(c, [(0., (2.9, .8, .1)), (.2, (2.7, .86, .25)), (.32, (2., .84, .62)), (.46, (1.05, .8, 1.1)), (.72, (.4, .6, 1.25))],
                   math_node(nt, 'MULTIPLY', step(to, 0., .8), min(1., 1.35 * k)), .6)
    elif A.dusted:
        # in the clear cold air after a snowfall it is no fire: a pale peach over the ridges, rose above it
        pale = tinted(c, [(0., (2.35, .88, .6)), (.14, (2.15, .74, .82)), (.3, (1.6, .72, 1.08)), (.5, (.9, .82, 1.35))], sunny, .6)
        # what it sends to the summits is the low sun's gold all the same: the peach on them was no sunrise
        gold = tinted(c, [(0., (2.85, .82, .16)), (.12, (2.6, .68, .3)), (.3, (1.8, .64, .8)), (.5, (1., .8, 1.3))], sunny, .6)
        lp = new(nt, 'ShaderNodeLightPath'); m = new(nt, 'ShaderNodeMix', data_type='RGBA'); link(nt, math_node(nt, 'MAXIMUM', lp.outputs['Is Camera Ray'], lp.outputs['Is Glossy Ray']), m.inputs['Factor'])
        link(nt, gold, m.inputs['A']); link(nt, pale, m.inputs['B']); c = m.outputs['Result']
    else: c = tinted(c, [(0., (2.9, .8, .1)), (.12, (2.7, .62, .2)), (.3, (1.9, .6, .7)), (.5, (1.1, .8, 1.3))], sunny, .55)
    belt = math_node(nt, 'MULTIPLY', math_node(nt, 'MULTIPLY', step(to, -.3, -.8), step(up, .0, .06, .9 if A.hazetop else .35, 1.)), step(up, .1, .42, min(1., 1.3 * k) if A.hazetop else .75 * k, 0.))
    return tinted(c, [(0., (.75, .85, 1.35)), (.07, (1.52, .95, .76) if A.hazetop else (2.2, .66, .72)), (.2, (.92, .94, 1.2) if A.hazetop else (1.7, .66, 1.05)), (.42, (.75, .85, 1.5))], belt, .7)

def under_deck(nt, d):
    """the light of a closed deck of clouds from d: brightest overhead, a third of that at the horizon
    (the CIE's overcast sky), and a little brighter where the sun stands behind it, without which
    the mountain had no shape at all. A low sun leaves little of it, and that blue: beside it the
    village's lamps count, as they do not by day"""
    low = min(1., max(0., (20. - A.sunel) / 20.)); dim = .05 ** low
    n = vmath(nt, 'NORMALIZE', d); sp = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, n, sp.inputs[0])
    up = math_node(nt, 'MAXIMUM', sp.outputs[2], 0.)
    az, el = math.radians(A.sunaz), math.radians(max(A.sunel, 25.))
    to = vmath(nt, 'DOT_PRODUCT', n, (math.sin(az) * math.cos(el), math.cos(az) * math.cos(el), math.sin(el)))
    side = math_node(nt, 'ADD', math_node(nt, 'MULTIPLY', math_node(nt, 'POWER', math_node(nt, 'MAXIMUM', to, 0.), 2.), DECK_SIDE), 1.)
    l = math_node(nt, 'MULTIPLY', math_node(nt, 'MULTIPLY', math_node(nt, 'ADD', math_node(nt, 'MULTIPLY', up, 2.), 1.), DECK_LIGHT * dim / 3.), side)
    c = new(nt, 'ShaderNodeCombineXYZ')
    for i, k in enumerate((.95 - .08 * low, 1. - .01 * low, 1.07 + .1 * low)): link(nt, math_node(nt, 'MULTIPLY', l, k), c.inputs[i])
    return c.outputs[0]

CLEAN = (2.05, 2.75, 3.2)   # the clean air's own light, to the sky's a third of the way up
CLEAN_LOW = (.62, .68, .82)  # and with the sun at the horizon, whose own warm light is still on the slopes
CLEAN_REACH = 75000.       # metres in which it dims to a third

def air(nt, surface):
    """the air between: what the surface sends, dimmed with distance, and the sky low over the
    horizon in the same direction in its place"""
    geo = new(nt, 'ShaderNodeNewGeometry'); cam = new(nt, 'ShaderNodeCameraData')
    d = cam.outputs['View Distance']
    # visibility of some 60 km at haze 0.6, less in hazier air
    if A.hazetop:
        # a plain's dust lies low: a summit stands out of it, its foot sunk in it. The way to a point
        # z over the eye through air thinning as exp(-z / top): the mean of that between 0 and z
        hs = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, geo.outputs['Position'], hs.inputs[0])
        q = math_node(nt, 'DIVIDE', math_node(nt, 'MAXIMUM', hs.outputs[2], 1.), A.hazetop)
        d = math_node(nt, 'MULTIPLY', d, math_node(nt, 'DIVIDE', math_node(nt, 'SUBTRACT', 1., math_node(nt, 'EXPONENT', math_node(nt, 'MULTIPLY', q, -1.))), q))
    t = math_node(nt, 'EXPONENT', math_node(nt, 'MULTIPLY', d, -A.haze / 36000.))
    if A.hazetop:
        # and over the dust the clean air itself, which goes as high as any summit: over forty kilometres it
        # lays its blue on all that is dark and takes little from the snow
        cs = new(nt, 'ShaderNodeSeparateXYZ'); clean = new(nt, 'ShaderNodeEmission', Strength=A.dim)
        link(nt, geo.outputs['Incoming'], cs.inputs[0]); up = new(nt, 'ShaderNodeCombineXYZ')
        link(nt, math_node(nt, 'MULTIPLY', cs.outputs[0], -1.), up.inputs[0]); link(nt, math_node(nt, 'MULTIPLY', cs.outputs[1], -1.), up.inputs[1]); up.inputs[2].default_value = .35
        link(nt, vmath(nt, 'MULTIPLY', (under_deck if A.overcast else sky_colour)(nt, vmath(nt, 'NORMALIZE', up.outputs[0])), CLEAN if A.sunel > 5 and not A.overcast else CLEAN_LOW), clean.inputs['Color'])
        over = new(nt, 'ShaderNodeMixShader'); link(nt, math_node(nt, 'SUBTRACT', 1., math_node(nt, 'EXPONENT', math_node(nt, 'DIVIDE', cam.outputs['View Distance'], -CLEAN_REACH))), over.inputs[0])
        # low down the dust hides most of it
        low = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, hs.outputs[2], low.inputs['Value'])
        for f, v in (('From Min', 0.), ('From Max', 1100.), ('To Min', .3), ('To Max', 1.)): low.inputs[f].default_value = v
        link(nt, math_node(nt, 'MULTIPLY', over.inputs[0].links[0].from_socket, low.outputs['Result']), over.inputs[0])
        link(nt, surface, over.inputs[1]); link(nt, clean.outputs[0], over.inputs[2]); surface = over.outputs[0]
    fog = math_node(nt, 'SUBTRACT', 1., t)
    ray = vmath(nt, 'SCALE', geo.outputs['Incoming']); ray.node.inputs['Scale'].default_value = -1
    sep = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, ray, sep.inputs[0])
    comb = new(nt, 'ShaderNodeCombineXYZ')
    link(nt, sep.outputs[0], comb.inputs[0]); link(nt, sep.outputs[1], comb.inputs[1])
    # a plain's dust with the sun at the horizon lies in the earth's shadow: it has the mauve of the
    # sky higher up, not the glow beside the sun
    link(nt, math_node(nt, 'MAXIMUM', sep.outputs[2], .17 if A.hazetop and A.sunel < 5 else .03), comb.inputs[2])
    em = new(nt, 'ShaderNodeEmission', Strength=A.dim); lit = (under_deck if A.overcast else sky_colour)(nt, vmath(nt, 'NORMALIZE', comb.outputs[0]))
    # the dust is the steppe's own, and by day as dun: white as the sky at the horizon it lay on it like a fog
    # (but not under a closed deck, whose own light is as grey as they come: there it was a brown smog)
    if A.hazetop and A.sunel > 5: lit = vmath(nt, 'MULTIPLY', lit, (.92, .88, .84) if A.overcast else (.68, .46, .3))
    link(nt, lit, em.inputs['Color'])
    mix = new(nt, 'ShaderNodeMixShader'); link(nt, fog, mix.inputs[0])
    link(nt, surface, mix.inputs[1]); link(nt, em.outputs[0], mix.inputs[2])
    out = new(nt, 'ShaderNodeOutputMaterial'); link(nt, mix.outputs[0], out.inputs['Surface'])
    return out

def snow_bsdf(nt, normal=None):
    """snow as it is: grains of ice that pass the light deep into it, bluer the deeper (soft and a
    little bluish in the shade), bright at a grazing look, and the odd grain a mirror turned just so
    that the sun flashes in it: the sparkle, a few grains in each square centimetre, each its own"""
    b = new(nt, 'ShaderNodeBsdfPrincipled')
    b.inputs['Base Color'].default_value = (.88, .91, .95, 1)
    b.inputs['Roughness'].default_value = .6
    b.inputs['Subsurface Weight'].default_value = .6
    b.inputs['Subsurface Radius'].default_value = (.5, .8, 1.4)
    b.inputs['Subsurface Scale'].default_value = .03
    b.inputs['Sheen Weight'].default_value = .25; b.inputs['Sheen Roughness'].default_value = .4
    geo = new(nt, 'ShaderNodeNewGeometry')
    n = normal if normal is not None else geo.outputs['Normal']
    if normal is not None: link(nt, normal, b.inputs['Normal'])
    vor = new(nt, 'ShaderNodeTexVoronoi'); vor.inputs['Scale'].default_value = 90.; vor.inputs['Randomness'].default_value = 1.
    link(nt, geo.outputs['Position'], vor.inputs['Vector'])
    grain = math_node(nt, 'LESS_THAN', vor.outputs['Distance'], .12)
    tilt = vmath(nt, 'SUBTRACT', vor.outputs['Color'], (.5, .5, .5))
    facet = vmath(nt, 'NORMALIZE', vmath(nt, 'ADD', n, vmath(nt, 'MULTIPLY', tilt, (1.6, 1.6, 1.6))))
    b.inputs['Coat IOR'].default_value = 1.31; b.inputs['Coat Roughness'].default_value = .01
    link(nt, math_node(nt, 'MULTIPLY', grain, .9), b.inputs['Coat Weight'])
    link(nt, facet, b.inputs['Coat Normal'])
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

NEAR_R = 90. if A.ice else 180.   # metres: the ground nearer than this diced to the pixel and its scanned relief displaced

def scanned(nt, pos, name, size, proj='BOX', color=True):
    """one of Poly Haven's scanned maps (blender/tex/ph) laid over the ground, a tile every size metres:
    from above (FLAT) or from the face's own side (BOX)"""
    mp = new(nt, 'ShaderNodeMapping'); mp.inputs['Scale'].default_value = (1 / size,) * 3; link(nt, pos, mp.inputs['Vector'])
    t = new(nt, 'ShaderNodeTexImage'); t.image = image(os.path.join(A.tex, 'ph', name), color)
    t.projection = proj; t.projection_blend = .3; link(nt, mp.outputs[0], t.inputs['Vector'])
    return t.outputs['Color']

def mean_grey(name, color=True):
    im = image(os.path.join(A.tex, 'ph', name), color); px = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(px)
    return float(px.reshape(-1, 4)[:, :3].mean())

def ground_material(near=False):
    import json
    mat = bpy.data.materials.new('ground-near' if near else 'ground'); nt = nodes(mat)
    # Zermatt's: the middle of a winter, snow on all that holds it and grey cliffs out of it
    winter = not (A.dusted or A.snowline)
    meta = json.load(open(os.path.join(A.data, A.dem + '.json'))); m = meta['m']
    x, z, geo = world_xz(nt)
    # the satellite's colour all over, SWISSIMAGE's where it reaches
    col = tex_at(nt, image(os.path.join(A.data, A.dem + '-color.png')),
                 math_node(nt, 'DIVIDE', x, m * meta['w']), math_node(nt, 'SUBTRACT', 1., math_node(nt, 'DIVIDE', z, m * meta['h'])), ext='EXTEND')
    base = col.outputs['Color']; grove = None
    op = os.path.join(A.data, A.dem + '-ortho.json')
    if os.path.exists(op):
        o = json.load(open(op)); mpp = m / o['step']
        u = math_node(nt, 'DIVIDE', math_node(nt, 'SUBTRACT', x, o['x0'] * m), mpp * o['w'])
        v = math_node(nt, 'SUBTRACT', 1., math_node(nt, 'DIVIDE', math_node(nt, 'SUBTRACT', z, o['y0'] * m), mpp * o['h']))
        ot = tex_at(nt, image(os.path.join(A.data, A.dem + '-ortho.png')), u, v)
        mix = new(nt, 'ShaderNodeMix', data_type='RGBA')
        if A.snowline:
            # its detail over the wide colour drawn half as strong again: forty kilometres of air and the
            # satellite's own blur take that much off it
            mix.clamp_factor = False
            link(nt, math_node(nt, 'MULTIPLY', ot.outputs['Alpha'], 1.6), mix.inputs['Factor'])
        else: link(nt, ot.outputs['Alpha'], mix.inputs['Factor'])
        link(nt, base, mix.inputs['A']); link(nt, ot.outputs['Color'], mix.inputs['B']); base = vmath(nt, 'MAXIMUM', mix.outputs['Result'], (.008, .007, .005))
        if A.snowline:
            # woods and thickets, as the satellite sees them on a mountain burnt brown: green and dark
            # (Ararat's one birch wood stands on the smaller summit's flank)
            rgb = new(nt, 'ShaderNodeSeparateColor'); link(nt, ot.outputs['Color'], rgb.inputs[0])
            leafy = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, math_node(nt, 'DIVIDE', rgb.outputs[1], math_node(nt, 'MAXIMUM', rgb.outputs[0], .004)), leafy.inputs['Value'])
            leafy.inputs['From Min'].default_value = 1.1; leafy.inputs['From Max'].default_value = 1.35
            dark = new(nt, 'ShaderNodeMapRange'); link(nt, rgb.outputs[1], dark.inputs['Value'])
            for f, v in (('From Min', .1), ('From Max', .16), ('To Min', 1.), ('To Max', 0.)): dark.inputs[f].default_value = v
            grove = math_node(nt, 'MULTIPLY', math_node(nt, 'MULTIPLY', leafy.outputs['Result'], dark.outputs['Result']), ot.outputs['Alpha'])
    pos = geo.outputs['Position']
    def noise(scale, detail, stretch=(1., 1., 1.), rough=.55):
        m = new(nt, 'ShaderNodeMapping'); m.inputs['Scale'].default_value = stretch
        link(nt, pos, m.inputs['Vector'])
        n = new(nt, 'ShaderNodeTexNoise'); n.inputs['Scale'].default_value = scale; n.inputs['Detail'].default_value = detail
        n.inputs['Roughness'].default_value = rough; link(nt, m.outputs[0], n.inputs['Vector']); return n.outputs['Factor']
    # the photos are of summer and, on the high faces, some 13 m a pixel: their grass a winter's dun,
    # and the rock's grain drawn in: gneiss in bands, streaked down the cliffs by water, broken in
    # blocks, at scales from tens of metres to a hand
    hsv = new(nt, 'ShaderNodeHueSaturation'); link(nt, base, hsv.inputs['Color'])
    hsv.inputs['Saturation'].default_value = .45; hsv.inputs['Value'].default_value = .45
    if A.snowline:
        # a summer's: the plain's fields green, the slopes over them burnt pale
        zs = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, pos, zs.inputs[0])
        for key, low, high in (('Saturation', .8, .75), ('Value', .75, .72)):
            m = new(nt, 'ShaderNodeMapRange'); link(nt, zs.outputs[2], m.inputs['Value'])
            for f, v in (('From Min', 8.), ('From Max', 50.), ('To Min', low), ('To Max', high)): m.inputs[f].default_value = v
            link(nt, m.outputs['Result'], hsv.inputs[key])
        # the plain this side of the slopes is dry steppe, a pinkish straw once the ponds' green is behind
        dry = new(nt, 'ShaderNodeMix', data_type='RGBA'); dry.inputs['B'].default_value = (.36, .245, .165, 1)
        def ramp(v, a, b, lo, hi):
            m = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, v, m.inputs['Value'])
            for f, c in (('From Min', a), ('From Max', b), ('To Min', lo), ('To Max', hi)): m.inputs[f].default_value = c
            return m.outputs['Result']
        link(nt, math_node(nt, 'MULTIPLY', ramp(vmath(nt, 'LENGTH', pos), 700., 3000., 0., .8), ramp(zs.outputs[2], 150., 900., 1., 0.)), dry.inputs['Factor'])
        # and about them reeds and salty meadow, more yellow than the satellite's grey
        lush = new(nt, 'ShaderNodeMix', data_type='RGBA'); lush.inputs['Factor'].default_value = .65; link(nt, base, lush.inputs['A']); lush.inputs['B'].default_value = (.24, .22, .07, 1)
        link(nt, lush.outputs['Result'], dry.inputs['A']); base = dry.outputs['Result']
        # no ground paler than dry clay: a pumice quarry on the slope shone like a patch of snow
        clay = new(nt, 'ShaderNodeMix', data_type='RGBA', blend_type='DARKEN'); clay.inputs['Factor'].default_value = 1.
        link(nt, base, clay.inputs['A']); clay.inputs['B'].default_value = (.4, .3, .2, 1)
        # the lava's brown under the blue of forty kilometres of air came out mauve; with the thin
        # pasture on it, it is an olive grey
        olive = new(nt, 'ShaderNodeMix', data_type='RGBA', blend_type='MULTIPLY'); olive.inputs['Factor'].default_value = 1.
        link(nt, clay.outputs['Result'], olive.inputs['A']); olive.inputs['B'].default_value = (.8, 1., .76, 1)
        # the ravines hold the scrub and the dark scree, the ribs between them are bare and pale
        ga = new(nt, 'ShaderNodeAttribute'); ga.attribute_name = 'dip'
        gm = new(nt, 'ShaderNodeMapRange'); link(nt, ga.outputs['Fac'], gm.inputs['Value'])
        for f, v in (('From Min', -6.), ('From Max', 22.), ('To Min', 1.05), ('To Max', .85)): gm.inputs[f].default_value = v
        shaded = vmath(nt, 'SCALE', olive.outputs['Result']); link(nt, gm.outputs['Result'], shaded.node.inputs['Scale'])
        link(nt, shaded, hsv.inputs['Color'])
        if grove is not None:
            # crowns some metres across, thinning out at the wood's edge into single bushes
            crowns = new(nt, 'ShaderNodeTexVoronoi'); crowns.inputs['Scale'].default_value = .09; link(nt, pos, crowns.inputs['Vector'])
            edge = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, math_node(nt, 'ADD', grove, math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', noise(.03, 6., rough=.7), .5), 1.2)), edge.inputs['Value'])
            edge.inputs['From Min'].default_value = .3; edge.inputs['From Max'].default_value = .5
            wood = math_node(nt, 'MULTIPLY', edge.outputs['Result'], math_node(nt, 'MINIMUM', math_node(nt, 'MULTIPLY', grove, 4.), 1.))
            leaf = new(nt, 'ShaderNodeMix', data_type='RGBA'); link(nt, crowns.outputs['Distance'], leaf.inputs['Factor'])
            leaf.inputs['A'].default_value = (.12, .17, .015, 1); leaf.inputs['B'].default_value = (.025, .04, .006, 1)
    if not A.snowline:
        # a photograph and a map of heights, both taken from above, run down a wall in long hairs, a
        # texel each: where it is that steep the rock has its own colour and its own relief
        wn = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, geo.outputs['Normal'], wn.inputs[0])
        laid = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, wn.outputs[2], laid.inputs['Value'])
        laid.inputs['From Min'].default_value = .42; laid.inputs['From Max'].default_value = .72
        plain = new(nt, 'ShaderNodeMix', data_type='RGBA'); link(nt, laid.outputs['Result'], plain.inputs['Factor'])
        plain.inputs['A'].default_value = (.19, .172, .154, 1); link(nt, base, plain.inputs['B']); link(nt, plain.outputs['Result'], hsv.inputs['Color'])
        # wet and cold beside new snow the gneiss is a dark grey brown, not the dry summer's sand
        hsv.inputs['Saturation'].default_value = .4; hsv.inputs['Value'].default_value = .3
    if winter:
        # the cliffs over the village are grey, with rust and ochre only in patches
        hsv.inputs['Value'].default_value = .38
        rust = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, noise(.012, 6., rough=.65), rust.inputs['Value'])
        rust.inputs['From Min'].default_value = .52; rust.inputs['From Max'].default_value = .68
        ochre = new(nt, 'ShaderNodeMix', data_type='RGBA'); link(nt, rust.outputs['Result'], ochre.inputs['Factor'])
        ochre.inputs['A'].default_value = (.34, .335, .32, 1); ochre.inputs['B'].default_value = (.47, .33, .17, 1)
        link(nt, ochre.outputs['Result'], plain.inputs['A'])
    bands = noise(.03, 10., (1., 1., 5.))            # Z is up here: the bands lie level
    # and the water's streaks hang down (fine and long over the whole of a wall in the snow they were a fur on it)
    streaks = noise(.06, 8., (1., 1., .12)) if A.snowline else noise(.05, 6., (1., 1., .4))
    vor = new(nt, 'ShaderNodeTexVoronoi'); vor.feature = 'DISTANCE_TO_EDGE'; vor.inputs['Scale'].default_value = .35
    link(nt, pos, vor.inputs['Vector'])
    blocks = math_node(nt, 'MINIMUM', math_node(nt, 'MULTIPLY', vor.outputs['Distance'], 6.), 1.)
    grain = math_node(nt, 'ADD', math_node(nt, 'MULTIPLY', bands, .5), math_node(nt, 'MULTIPLY', streaks, .5))
    shade = math_node(nt, 'MULTIPLY', math_node(nt, 'ADD', .35, math_node(nt, 'MULTIPLY', grain, 1.3)),
                      math_node(nt, 'ADD', .65, math_node(nt, 'MULTIPLY', blocks, .35)))
    if not A.snowline:
        # the beds the great faces are built of, tens of metres thick and seen right across them
        beds = noise(.011, 7., (.3, .3, 3.2), .62)
        shade = math_node(nt, 'MULTIPLY', shade, math_node(nt, 'ADD', .3, math_node(nt, 'MULTIPLY', beds, 1.4)))
        if winter:
            # and in the cliffs a kilometre or two off, the courses these are laid in, some metres each
            # (not on the Matterhorn, nine off: there they striped it like a cake)
            near_by = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, vmath(nt, 'LENGTH', pos), near_by.inputs['Value'])
            near_by.inputs['From Min'].default_value = 7000.; near_by.inputs['From Max'].default_value = 3500.
            course = math_node(nt, 'ADD', .5, math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', noise(.05, 6., (.18, .18, 3.), .6), .5), near_by.outputs['Result']))
            shade = math_node(nt, 'MULTIPLY', shade, math_node(nt, 'MAXIMUM', math_node(nt, 'ADD', -.6, math_node(nt, 'MULTIPLY', course, 3.2)), .3))
        # and what breaks them up, cracks and buttresses at the size a pixel shows from the lake: scanned cliffs
        # (their mean as linear light, as the texture gives it: mean_grey's is the file's own, twice as bright)
        crags = [(n, size, deep, mean_grey(n + '_diff_2k.jpg') ** 2.2) for n, size, deep in (('marble_cliff_02', 420., 60.), ('rock_face_03', 150., 20.)) + ((('marble_cliff_04', 60., 9.),) if winter else ())]
        for n, size, _, mean in crags:
            g = new(nt, 'ShaderNodeRGBToBW'); link(nt, scanned(nt, pos, n + '_diff_2k.jpg', size), g.inputs[0])
            shade = math_node(nt, 'MULTIPLY', shade, math_node(nt, 'MINIMUM', math_node(nt, 'MAXIMUM', math_node(nt, 'POWER', math_node(nt, 'DIVIDE', g.outputs[0], mean), 1.3), .25), 2.2))
    sh3 = new(nt, 'ShaderNodeCombineXYZ')
    for i in range(3): link(nt, shade, sh3.inputs[i])
    rc = new(nt, 'ShaderNodeMix', data_type='RGBA', blend_type='MULTIPLY'); rc.inputs['Factor'].default_value = 1.
    link(nt, hsv.outputs['Color'], rc.inputs['A']); link(nt, sh3.outputs[0], rc.inputs['B'])
    rockc = rc.outputs['Result']
    if grove is not None:
        gm = new(nt, 'ShaderNodeMix', data_type='RGBA'); link(nt, wood, gm.inputs['Factor'])
        link(nt, rockc, gm.inputs['A']); link(nt, leaf.outputs['Result'], gm.inputs['B']); rockc = gm.outputs['Result']
    if A.dusted:
        # the slopes about the lake are fallen stones, and between them on the flats the autumn's grass, rusty
        stones = vmath(nt, 'SCALE', scanned(nt, pos, 'gray_rocks_diff_2k.jpg', 9.)); stones.node.inputs['Scale'].default_value = 1 / mean_grey('gray_rocks_diff_2k.jpg')
        up = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, geo.outputs['Normal'], up.inputs[0])
        turf = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, math_node(nt, 'ADD', up.outputs[2], math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', noise(.12, 6., rough=.7), .5), .35)), turf.inputs['Value'])
        turf.inputs['From Min'].default_value = .88; turf.inputs['From Max'].default_value = .96
        here = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, vmath(nt, 'LENGTH', pos), here.inputs['Value'])
        here.inputs['From Min'].default_value = 3000.; here.inputs['From Max'].default_value = 1500.
        rusty = new(nt, 'ShaderNodeMix', data_type='RGBA'); link(nt, turf.outputs['Result'], rusty.inputs['Factor'])
        link(nt, vmath(nt, 'MULTIPLY', rockc, stones), rusty.inputs['A']); link(nt, vmath(nt, 'MULTIPLY', stones, (.2, .1, .036)), rusty.inputs['B'])
        about = new(nt, 'ShaderNodeMix', data_type='RGBA'); link(nt, here.outputs['Result'], about.inputs['Factor'])
        link(nt, rockc, about.inputs['A']); link(nt, rusty.outputs['Result'], about.inputs['B']); rockc = about.outputs['Result']
    # at the waterline the stones are wet and dark, and glossy (wet, from blender/prep.py's height over
    # the nearest water; 0 off the lakes)
    wa = new(nt, 'ShaderNodeAttribute'); wa.attribute_name = 'wet'; wet = wa.outputs['Fac']
    if near:
        # up close the rock is a scanned one, its grain and its cracks, the photo's colour kept
        g = mean_grey('rock_face_03_diff_2k.jpg')
        det = vmath(nt, 'SCALE', scanned(nt, pos, 'rock_face_03_diff_2k.jpg', 2.5)); det.node.inputs['Scale'].default_value = 1 / g
        dm = new(nt, 'ShaderNodeMix', data_type='RGBA', blend_type='MULTIPLY'); dm.inputs['Factor'].default_value = .85
        link(nt, rockc, dm.inputs['A']); link(nt, det, dm.inputs['B']); rockc = dm.outputs['Result']
    dk = new(nt, 'ShaderNodeMix', data_type='RGBA', blend_type='MULTIPLY'); link(nt, math_node(nt, 'MULTIPLY', wet, .6), dk.inputs['Factor'])
    link(nt, rockc, dk.inputs['A']); dk.inputs['B'].default_value = (.35, .35, .36, 1); rockc = dk.outputs['Result']
    rock = new(nt, 'ShaderNodeBsdfPrincipled'); link(nt, rockc, rock.inputs['Base Color'])
    rr = scanned(nt, pos, 'rock_face_03_rough_2k.jpg', 2.5, color=False) if near else .9
    link(nt, math_node(nt, 'SUBTRACT', rr, math_node(nt, 'MULTIPLY', wet, .55)), rock.inputs['Roughness'])
    # the survey's own ribs and gullies, from its heights over the mesh's: the mesh far off is a few
    # of its texels apart, smooth shaded, and the faces looked melted
    survey = None
    rp = os.path.splitext(A.prep)[0] + '-relief.png'
    # (up close the mesh has them all, and the map's coarser ones over them were a comb across the snow)
    if not near and 'relief_box' in P and os.path.exists(rp):
        bx = P['relief_box']
        ru = math_node(nt, 'DIVIDE', math_node(nt, 'SUBTRACT', x, float(bx[0])), float(bx[2]))
        rv = math_node(nt, 'SUBTRACT', 1., math_node(nt, 'DIVIDE', math_node(nt, 'SUBTRACT', z, float(bx[1])), float(bx[3])))
        rt = tex_at(nt, image(rp, color=False), ru, rv, ext='EXTEND')
        hgt = math_node(nt, 'ADD', math_node(nt, 'MULTIPLY', rt.outputs['Color'], float(P['relief_range'])), float(P['relief_lo']))
        sp = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, pos, sp.inputs[0])
        resid = math_node(nt, 'SUBTRACT', hgt, math_node(nt, 'ADD', sp.outputs[2], float(EYE[1])))
        # faded out at the map's edge, where its heights stop
        edge = math_node(nt, 'MINIMUM', math_node(nt, 'MINIMUM', ru, rv), math_node(nt, 'MINIMUM', math_node(nt, 'SUBTRACT', 1., ru), math_node(nt, 'SUBTRACT', 1., rv)))
        fade = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, edge, fade.inputs['Value'])
        fade.inputs['From Min'].default_value = 0.; fade.inputs['From Max'].default_value = .04
        survey = math_node(nt, 'MULTIPLY', resid, fade.outputs['Result'])
        if not A.snowline: survey = math_node(nt, 'MULTIPLY', survey, math_node(nt, 'MAXIMUM', laid.outputs['Result'], .2))
    relief = math_node(nt, 'ADD', math_node(nt, 'MULTIPLY', grain, 2.), math_node(nt, 'MULTIPLY', blocks, .8))
    relief = math_node(nt, 'ADD', relief, math_node(nt, 'MULTIPLY', noise(1.5, 6.), .25))
    if not A.snowline:
        rough = 0.
        for n, size, deep, _ in crags:
            rough = math_node(nt, 'ADD', rough, math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', scanned(nt, pos, n + '_disp_2k.png', size, color=False), mean_grey(n + '_disp_2k.png', False)), deep))
        if A.dusted: rough = math_node(nt, 'MULTIPLY', rough, math_node(nt, 'SUBTRACT', 1., here.outputs['Result']))
        if winter: rough = math_node(nt, 'ADD', rough, math_node(nt, 'MULTIPLY', course, 14.))
        relief = math_node(nt, 'ADD', relief, rough)
    if A.dusted:
        big, small = (scanned(nt, pos, 'gray_rocks_disp_2k.png', size, color=False) for size in (31., 9.))
        tops = math_node(nt, 'ADD', math_node(nt, 'MULTIPLY', big, .6), math_node(nt, 'MULTIPLY', small, .4))
        relief = math_node(nt, 'ADD', relief, math_node(nt, 'MULTIPLY', math_node(nt, 'MULTIPLY', tops, here.outputs['Result']), 7.))
    # the survey's relief turns the snow too; the rock's own grain only its light: by the grain the
    # snow flickered from pixel to pixel, a grey salt over the slopes
    landN = geo.outputs['Normal']
    if survey is not None:
        sbump = new(nt, 'ShaderNodeBump'); sbump.inputs['Distance'].default_value = 1.
        link(nt, survey, sbump.inputs['Height']); landN = sbump.outputs['Normal']
    crest = None
    if A.snowline and 'ribs_box' in P:
        # a summit's ribs and chutes (blender/prep.py): they turn the light on the snow and the rock both
        bx = P['ribs_box']
        ru = math_node(nt, 'DIVIDE', math_node(nt, 'SUBTRACT', x, float(bx[0])), float(bx[2]))
        rv = math_node(nt, 'SUBTRACT', 1., math_node(nt, 'DIVIDE', math_node(nt, 'SUBTRACT', z, float(bx[1])), float(bx[3])))
        crest, chute = (tex_at(nt, image(os.path.splitext(A.prep)[0] + n, color=False), ru, rv).outputs['Color'] for n in ('-ribs.png', '-chutes.png'))
        rbump = new(nt, 'ShaderNodeBump'); rbump.inputs['Distance'].default_value = 1.
        # the frost's work, deep by the snow; farther down only the scree's low runnels, under what the
        # survey can tell, and among them the lava's blocks and tongues
        up = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, pos, up.inputs[0])
        high = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, up.outputs[2], high.inputs['Value'])
        for f, v in (('From Min', A.snowline - EYE[1] - 650.), ('From Max', A.snowline - EYE[1] - 50.), ('To Min', 16.), ('To Max', 60.)): high.inputs[f].default_value = v
        foot = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, up.outputs[2], foot.inputs['Value'])
        for f, v in (('From Min', 100.), ('From Max', 900.), ('To Min', 0.), ('To Max', 26.)): foot.inputs[f].default_value = v
        lava = math_node(nt, 'MULTIPLY', noise(.012, 9., rough=.68), foot.outputs['Result'])
        link(nt, math_node(nt, 'ADD', math_node(nt, 'MULTIPLY', crest, high.outputs['Result']), lava), rbump.inputs['Height']); link(nt, landN, rbump.inputs['Normal']); landN = rbump.outputs['Normal']
    bump = new(nt, 'ShaderNodeBump'); bump.inputs['Strength'].default_value = .6; bump.inputs['Distance'].default_value = 1.
    link(nt, relief, bump.inputs['Height']); link(nt, landN, bump.inputs['Normal']); link(nt, bump.outputs['Normal'], rock.inputs['Normal'])
    # snow where the ground is not too steep to hold it, blown off the ribs, kept in the hollows and
    # on the bands' ledges, its edge ragged
    sep = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, landN, sep.inputs[0])
    coarse = noise(.05, 6.); fine = noise(.7, 4.)
    jit = math_node(nt, 'ADD', math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', coarse, .5), .2),
                    math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', fine, .5), .3))
    jit = math_node(nt, 'ADD', jit, math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', bands, .5), .25))
    ny = math_node(nt, 'ADD', sep.outputs[2], jit)
    held = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, ny, held.inputs['Value'])
    # bare from some 42 degrees, whole below 30: the rock bands and cliffs stand out of it
    held.inputs['From Min'].default_value = .78; held.inputs['From Max'].default_value = .88
    # and on the steep faces, in the ledges and gullies a few metres apart: from afar a face speckled
    # white, as the Matterhorn's in winter, but the rock still the most of it: speckled any more
    # densely, from the valley the faces were one white sheet
    lm = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, noise(.08, 5., (1., 1., 3.5)), lm.inputs['Value'])
    lm.inputs['From Min'].default_value = .6; lm.inputs['From Max'].default_value = .66
    steep = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, sep.outputs[2], steep.inputs['Value'])
    steep.inputs['From Min'].default_value = .3; steep.inputs['From Max'].default_value = .55
    ledges = math_node(nt, 'MULTIPLY', math_node(nt, 'MULTIPLY', lm.outputs['Result'], steep.outputs['Result']), .75)
    hold = math_node(nt, 'MAXIMUM', held.outputs['Result'], ledges)
    if not A.snowline:
        def ramp(v, a, b, lo=0., hi=1.):
            m = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP')
            for f, c in (('Value', v), ('From Min', a), ('From Max', b), ('To Min', lo), ('To Max', hi)):
                if isinstance(c, (int, float)): m.inputs[f].default_value = c
                else: link(nt, c, m.inputs[f])
            return m.outputs['Result']
        def blend(f, a, b): return math_node(nt, 'ADD', math_node(nt, 'MULTIPLY', a, math_node(nt, 'SUBTRACT', 1., f)), math_node(nt, 'MULTIPLY', b, f))
        far = vmath(nt, 'LENGTH', pos)
        # high up it has stuck to all but the walls, plastered along the beds and down the runnels; the sun
        # has taken it off again where the face looks south
        south = math_node(nt, 'MAXIMUM', math_node(nt, 'MULTIPLY', sep.outputs[1], -1.), 0.)
        stuck = math_node(nt, 'ADD', math_node(nt, 'SUBTRACT', sep.outputs[2], math_node(nt, 'MULTIPLY', south, .15 if winter else .45)),
                          math_node(nt, 'ADD', math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', beds, .5), .9), math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', streaks, .5), .6)))
        # and on a wall, wherever a crag juts out of it far enough to hold some
        shelf = new(nt, 'ShaderNodeBump'); shelf.inputs['Distance'].default_value = 1.; link(nt, rough, shelf.inputs['Height'])
        sh = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, shelf.outputs['Normal'], sh.inputs[0]); fl = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, geo.outputs['Normal'], fl.inputs[0])
        stuck = math_node(nt, 'ADD', stuck, math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', sh.outputs[2], fl.outputs[2]), math_node(nt, 'MAXIMUM', math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', noise(.006, 5., rough=.65), .42), 1.6), 0.)))
        if winter:
            # a course's top is a ledge, and white, on all but the sheer; and all over the slopes the rock
            # comes through in patches, more of them the steeper
            stuck = math_node(nt, 'ADD', stuck, math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', course, .5), 2.3))
            patch = ramp(noise(.022, 9., (1., 1., 1.6), .72), .5, .62)
            stuck = math_node(nt, 'SUBTRACT', stuck, math_node(nt, 'MULTIPLY', patch, ramp(sep.outputs[2], .93, .7, 0., .42)))
        high = ramp(stuck, .43, .5) if winter else ramp(stuck, .4, .52); hold = high
    if A.dusted:
        # about the lake it has sunk in between the stones, whose tops stand out: on the flats the great
        # ones only, on the slopes most of them
        # (half of the scan's stones are higher than .4, one in twenty than .54)
        depth = math_node(nt, 'ADD', ramp(sep.outputs[2], .72, .97, .275, .46), math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', noise(.03, 6., rough=.65), .5), .6))
        low = ramp(math_node(nt, 'SUBTRACT', depth, tops), -.01, .02)
        hold = blend(ramp(far, 1800., 3500.), low, high)
    # the snow stops a hand over the open water: the wave wash and the warmth of the lake keep its
    # edge bare
    ba = new(nt, 'ShaderNodeAttribute'); ba.attribute_name = 'bare'
    hold = math_node(nt, 'MULTIPLY', hold, math_node(nt, 'SUBTRACT', 1., ba.outputs['Fac']))
    if A.snowline:
        # what the summer left: whole on the cap, lower down in tongues along the gullies and in
        # patches, the ribs between melted out. Over the eye's sea level, the earth's curve added back
        zs = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, pos, zs.inputs[0]); far = vmath(nt, 'LENGTH', pos)
        alt = math_node(nt, 'ADD', math_node(nt, 'ADD', zs.outputs[2], float(EYE[1])), math_node(nt, 'MULTIPLY', math_node(nt, 'MULTIPLY', far, far), .87 / (2 * 6371000.)))
        da = new(nt, 'ShaderNodeAttribute'); da.attribute_name = 'dip'
        # a rib melts out sooner by so much and no more: the summit, the most of a rib there is, keeps its
        # ice; and no gully keeps it more than so far under the line
        lift = math_node(nt, 'ADD', math_node(nt, 'MINIMUM', math_node(nt, 'MAXIMUM', math_node(nt, 'MULTIPLY', da.outputs['Fac'], 10.), -200.), 200.), math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', noise(.004, 8., rough=.65), .5), 700.))
        # the edge itself frayed by rocks and runnels, down the slope more than across it
        # and the cap over 4500 m is a glacier's, whole
        lift = math_node(nt, 'ADD', lift, math_node(nt, 'MULTIPLY', math_node(nt, 'MAXIMUM', math_node(nt, 'SUBTRACT', alt, A.snowline + 480.), 0.), 1.5))
        lift = math_node(nt, 'ADD', lift, math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', noise(.01, 9., (1., 1., .15), .75), .5), 900.))
        left = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, math_node(nt, 'ADD', alt, lift), left.inputs['Value'])
        left.inputs['From Min'].default_value = A.snowline - 200.; left.inputs['From Max'].default_value = A.snowline + 420.
        # it does not end at a line: patch after patch of it is gone, each no wider than the eye can tell from there
        patch = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, math_node(nt, 'ADD', left.outputs['Result'], math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', noise(.03, 8., (1., 1., .5), .75), .5), 1.6)), patch.inputs['Value'])
        patch.inputs['From Min'].default_value = .4; patch.inputs['From Max'].default_value = .6; left = patch
        # ice and old snow hold on steeper ground than the winter's
        held.inputs['From Min'].default_value = .5; held.inputs['From Max'].default_value = .62
        # the cap's ice hangs on walls the old snow slides off
        ice = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, math_node(nt, 'ADD', alt, math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', noise(.012, 6., (1., 1., .3), .7), .5), 500.)), ice.inputs['Value'])
        ice.inputs['From Min'].default_value = A.snowline + 80.; ice.inputs['From Max'].default_value = A.snowline + 330.
        hold = math_node(nt, 'MULTIPLY', math_node(nt, 'MAXIMUM', hold, ice.outputs['Result']), left.outputs['Result'])
        if crest is not None:
            # the ribs' crests stand bare in the snow: most of them at its lower edge, few near the top
            bare = new(nt, 'ShaderNodeMapRange'); link(nt, alt, bare.inputs['Value'])
            for f, v in (('From Min', A.snowline - 100.), ('From Max', A.snowline + 900.), ('To Min', .62), ('To Max', 1.2)): bare.inputs[f].default_value = v
            over = math_node(nt, 'SUBTRACT', math_node(nt, 'ADD', crest, math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', noise(.025, 9., rough=.8), .5), .9)), bare.outputs['Result'])
            gone = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, over, gone.inputs['Value'])
            gone.inputs['From Min'].default_value = 0.; gone.inputs['From Max'].default_value = .06
            hold = math_node(nt, 'MULTIPLY', hold, math_node(nt, 'SUBTRACT', 1., gone.outputs['Result']))
            # early in the summer white streaks run on down the deepest chutes well under the line, narrower the
            # lower: all the snow the smaller summit has left
            thin = new(nt, 'ShaderNodeMapRange'); link(nt, math_node(nt, 'ADD', alt, math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', noise(.004, 5.), .5), 300.)), thin.inputs['Value'])
            for f, v in (('From Min', A.snowline - 620.), ('From Max', A.snowline - 160.), ('To Min', 1.), ('To Max', .78)): thin.inputs[f].default_value = v
            deep = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, math_node(nt, 'SUBTRACT', chute, thin.outputs['Result']), deep.inputs['Value'])
            deep.inputs['From Min'].default_value = 0.; deep.inputs['From Max'].default_value = .04
            hold = math_node(nt, 'MAXIMUM', hold, deep.outputs['Result'])
    mixs = new(nt, 'ShaderNodeMixShader'); link(nt, hold, mixs.inputs[0])
    sn = snow_bsdf(nt)
    # wind packed and fresh snow a shade apart, in drifts
    drift = noise(.15, 4., (1., .25, 1.))
    sc = new(nt, 'ShaderNodeMix', data_type='RGBA'); link(nt, drift, sc.inputs['Factor'])
    sc.inputs['A'].default_value = (.80, .84, .89, 1); sc.inputs['B'].default_value = (.9, .92, .95, 1)
    if A.snowline:
        # a summer's snow is old: coarse grained and dusty, greyer than the winter's
        sc.inputs['A'].default_value = (.80, .82, .85, 1); sc.inputs['B'].default_value = (.92, .93, .94, 1)
        link(nt, noise(.012, 8., rough=.7), sc.inputs['Factor'])
    if A.dusted: sc.inputs['A'].default_value = (.70, .73, .78, 1); sc.inputs['B'].default_value = (.8, .82, .85, 1)
    link(nt, sc.outputs['Result'], sn.inputs['Base Color'])
    # the wind's ripples, long across it, and the lumps of the stones under it
    ripple = noise(2.5, 3., (1., .15, 1.))
    sr = math_node(nt, 'ADD', math_node(nt, 'MULTIPLY', ripple, .3), math_node(nt, 'MULTIPLY', fine, 1.))
    sb = new(nt, 'ShaderNodeBump'); sb.inputs['Strength'].default_value = .3; sb.inputs['Distance'].default_value = .4
    link(nt, sr, sb.inputs['Height']); link(nt, landN, sb.inputs['Normal'])
    link(nt, sb.outputs['Normal'], sn.inputs['Normal'])
    link(nt, rock.outputs[0], mixs.inputs[1]); link(nt, sn.outputs[0], mixs.inputs[2])
    out = air(nt, mixs.outputs[0])
    if near:
        # the scanned relief as geometry, diced to the pixel: the rock's blocks and cracks a hand deep,
        # the snow's wind crust and lumps a few centimetres, faded out before NEAR_R where the
        # undiced ground goes on
        rh = math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', scanned(nt, pos, 'rock_face_03_disp_2k.png', 2.5, color=False), .5), .16)
        sh = math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', scanned(nt, pos, 'snow_02_disp_2k.png', 1.6, color=False), .5), .05)
        h = math_node(nt, 'ADD', math_node(nt, 'MULTIPLY', rh, math_node(nt, 'SUBTRACT', 1., hold)), math_node(nt, 'MULTIPLY', sh, hold))
        fade = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, vmath(nt, 'LENGTH', pos), fade.inputs['Value'])
        fade.inputs['From Min'].default_value = NEAR_R * .97; fade.inputs['From Max'].default_value = NEAR_R * .7
        d = new(nt, 'ShaderNodeDisplacement'); d.inputs['Midlevel'].default_value = 0.; d.inputs['Scale'].default_value = 1.
        # the stones that stand out of the first snow
        if A.dusted: h = math_node(nt, 'ADD', h, math_node(nt, 'MULTIPLY', math_node(nt, 'MAXIMUM', math_node(nt, 'SUBTRACT', tops, depth), 0.), math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', 1., ba.outputs['Fac']), 2.)))
        link(nt, math_node(nt, 'MULTIPLY', h, fade.outputs['Result']), d.inputs['Height'])
        link(nt, d.outputs[0], out.inputs['Displacement'])
        mat.displacement_method = 'BOTH'; mat.max_vertex_displacement = 1.4 if A.dusted else .2
    return mat

def glacier_material(near=False):
    """a summer's ground among glaciers: bare rock and scree in the satellite's own colours, ice and old
    snow where it sees them white, and the walls it cannot see, looking down, of granite: pale, warm
    where the weather has rusted it, split by long upright cracks"""
    import json
    mat = bpy.data.materials.new('ground-near' if near else 'ground'); nt = nodes(mat)
    meta = json.load(open(os.path.join(A.data, A.dem + '.json'))); m = meta['m']
    x, z, geo = world_xz(nt); pos = geo.outputs['Position']
    def noise(scale, detail, stretch=(1., 1., 1.), rough=.55):
        mp = new(nt, 'ShaderNodeMapping'); mp.inputs['Scale'].default_value = stretch; link(nt, pos, mp.inputs['Vector'])
        n = new(nt, 'ShaderNodeTexNoise'); n.inputs['Scale'].default_value = scale; n.inputs['Detail'].default_value = detail
        n.inputs['Roughness'].default_value = rough; link(nt, mp.outputs[0], n.inputs['Vector']); return n.outputs['Factor']
    def step(v, a, b, lo=0., hi=1.):
        r = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, v, r.inputs['Value'])
        for f, c in (('From Min', a), ('From Max', b), ('To Min', lo), ('To Max', hi)): r.inputs[f].default_value = c
        return r.outputs['Result']
    def mix(f, a, b, how='MIX'):
        n = new(nt, 'ShaderNodeMix', data_type='RGBA', blend_type=how)
        for v, i in ((f, 'Factor'), (a, 'A'), (b, 'B')):
            if hasattr(v, 'node'): link(nt, v, n.inputs[i])
            else: n.inputs[i].default_value = v if i == 'Factor' else (*v, 1)
        return n.outputs['Result']
    def times(c, f):
        v = vmath(nt, 'SCALE', c)
        if hasattr(f, 'node'): link(nt, f, v.node.inputs['Scale'])
        else: v.node.inputs['Scale'].default_value = f
        return v
    def mul(a, b): return math_node(nt, 'MULTIPLY', a, b)
    def add(a, b): return math_node(nt, 'ADD', a, b)
    def off(n, by): return mul(math_node(nt, 'SUBTRACT', n, .5), by)
    # the satellite's texels, 12 m across, lost their squares: read a little aside, more or less by a noise
    u = math_node(nt, 'DIVIDE', add(x, off(noise(.045, 6., rough=.7), 34.)), m * meta['w'])
    v = math_node(nt, 'SUBTRACT', 1., math_node(nt, 'DIVIDE', add(z, off(noise(.05, 6., rough=.7), 34.)), m * meta['h']))
    sat = tex_at(nt, image(os.path.join(A.data, A.dem + '-color.png')), u, v, interp='Cubic', ext='EXTEND').outputs['Color']
    up = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, pos, up.inputs[0]); up = up.outputs[2]
    fine = noise(.7, 5.); mid = noise(.05, 7., rough=.62)
    # its own rough ground, from the survey's relief where the mesh is coarser, and from scans of rock
    landN = geo.outputs['Normal']; rp = os.path.splitext(A.prep)[0] + '-relief.png'
    bx = P['relief_box']
    ru, rv = math_node(nt, 'DIVIDE', math_node(nt, 'SUBTRACT', x, float(bx[0])), float(bx[2])), math_node(nt, 'SUBTRACT', 1., math_node(nt, 'DIVIDE', math_node(nt, 'SUBTRACT', z, float(bx[1])), float(bx[3])))
    if not near:
        hgt = add(mul(tex_at(nt, image(rp, color=False), ru, rv, ext='EXTEND').outputs['Color'], float(P['relief_range'])), float(P['relief_lo']))
        edge = math_node(nt, 'MINIMUM', math_node(nt, 'MINIMUM', ru, rv), math_node(nt, 'MINIMUM', math_node(nt, 'SUBTRACT', 1., ru), math_node(nt, 'SUBTRACT', 1., rv)))
        b = new(nt, 'ShaderNodeBump'); b.inputs['Distance'].default_value = 1.
        link(nt, mul(math_node(nt, 'SUBTRACT', hgt, add(up, float(EYE[1]))), step(edge, 0., .04)), b.inputs['Height']); landN = b.outputs['Normal']
    ns = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, landN, ns.inputs[0]); flat = ns.outputs[2]
    # how steep it lies by its own lie (ground), not by what stands out of it: by that one the masks
    # flickered, the rock stood up in spines and snow stuck to the walls in scratches
    la = new(nt, 'ShaderNodeAttribute'); la.attribute_name = 'lie'; lie = la.outputs['Fac']
    wall = step(add(lie, off(mid, .1)), .66, .42)
    wob = new(nt, 'ShaderNodeTexNoise'); wob.inputs['Scale'].default_value = .02; wob.inputs['Detail'].default_value = 5.; link(nt, pos, wob.inputs['Vector'])
    bent = vmath(nt, 'ADD', pos, vmath(nt, 'MULTIPLY', vmath(nt, 'SUBTRACT', wob.outputs['Color'], (.5, .5, .5)), (26., 26., 70.)))
    # the granite stands in ribs and pillars, straight up for hundreds of metres, with sharp corners and
    # cracks between them, and whole smooth faces; cells of any shape made bark of it
    lean = vmath(nt, 'ADD', pos, vmath(nt, 'MULTIPLY', vmath(nt, 'SUBTRACT', wob.outputs['Color'], (.5, .5, .5)), (16., 16., 0.)))
    def rib(size, tall, aside=0.):
        mp = new(nt, 'ShaderNodeMapping'); mp.inputs['Scale'].default_value = (1 / size, 1 / size, 1 / tall); mp.inputs['Location'].default_value = (aside,) * 3; link(nt, lean, mp.inputs['Vector'])
        n = new(nt, 'ShaderNodeTexNoise'); n.inputs['Scale'].default_value = 1.; n.inputs['Detail'].default_value = 1.; n.inputs['Roughness'].default_value = .35; link(nt, mp.outputs[0], n.inputs['Vector'])
        return math_node(nt, 'ABSOLUTE', off(n.outputs['Factor'], 2.)), n.outputs['Factor']
    (r1, t1), (r2, t2), (r3, t3) = rib(120., 1500.), rib(46., 620., 3.), rib(17., 260., 7.)
    whole = step(noise(.009, 4., (1., 1., .4)), .42, .6, 1., .25)      # here broken up, there one smooth face
    joint = math_node(nt, 'MAXIMUM', math_node(nt, 'MAXIMUM', step(r1, .035, .008), mul(step(r2, .05, .01), .85)), mul(mul(step(r3, .07, .015), whole), .6))
    slab = add(add(add(mul(r1, 60.), mul(r2, 24.)), mul(mul(r3, 7.), whole)), mul(joint, -1.6))
    # grey, cream where it is dry, rust in places, darker where water runs
    tall = noise(.007, 7., (1., 1., .3), .6); streak = noise(.03, 5., (1., 1., .06), .55)
    granite = mix(step(add(tall, off(t1, .16)), .4, .62), (.60, .63, .665), (.73, .715, .68))
    granite = mix(mul(step(add(noise(.005, 6., (1., 1., .5)), add(off(t2, .3), mul(ns.outputs[1], .22))), .46, .6), step(up, 1000., 1500., .1, .8)), granite, (.72, .57, .395))
    granite = times(granite, add(add(.62, mul(t2, .24)), add(mul(t3, .2), mul(streak, .3))))
    granite = times(granite, add(1.1, mul(joint, -.38)))
    # as photographs have it beside the snow: at its own full paleness the two ran together in the sun
    granite = vmath(nt, 'MULTIPLY', times(granite, step(streak, .3, .42, .8, 1.)), (.62, .59, .55))
    cliff = 'marble_cliff_05'; bw = new(nt, 'ShaderNodeRGBToBW'); link(nt, scanned(nt, pos, cliff + '_diff_2k.jpg', 90.), bw.inputs[0])
    granite = times(granite, add(.35, mul(bw.outputs[0], .65 / mean_grey(cliff + '_diff_2k.jpg'))))
    # under the towers and by the lake the rock is older and darker, and the satellite has its colour; a
    # wall it saw as snow or as the shade behind a summit has only the granite's
    hi = new(nt, 'ShaderNodeSeparateColor'); link(nt, sat, hi.inputs[0])
    least = math_node(nt, 'MINIMUM', math_node(nt, 'MINIMUM', hi.outputs[0], hi.outputs[1]), hi.outputs[2]); most = math_node(nt, 'MAXIMUM', hi.outputs[0], hi.outputs[1])
    # its colours are a map's, stretched to tell the ground apart: near them the rock is greyer
    grey = new(nt, 'ShaderNodeHueSaturation'); grey.inputs['Saturation'].default_value = .85; link(nt, sat, grey.inputs['Color'])
    # scree: grey stones, no two alike, over a darker bed; rusty here and there
    def stones(scale):
        vo = new(nt, 'ShaderNodeTexVoronoi'); vo.inputs['Scale'].default_value = scale; link(nt, pos, vo.inputs['Vector'])
        sc = new(nt, 'ShaderNodeSeparateColor'); link(nt, vo.outputs['Color'], sc.inputs[0]); return sc.outputs[0], vo.outputs['Distance']
    (s1, d1), (s2, d2) = stones(1.5), stones(.45)
    speck = add(add(.68, mul(math_node(nt, 'POWER', s1, 2.), .6)), mul(math_node(nt, 'POWER', s2, 10.), .5))
    scree = mix(.35, (.10, .095, .09), times(grey.outputs['Color'], .42))
    scree = mix(step(add(noise(.012, 9., (1., 1., .5), .72), off(s1, .1)), .55, .66, 0., .6), scree, (.17, .085, .05))
    scree = times(scree, speck)
    # crags: gneiss and granite, pink and rust or near black, by what the satellite sees there
    pink = mix(step(noise(.05, 9., rough=.72), .4, .62), (.30, .25, .205), (.26, .175, .12))
    warm = step(add(math_node(nt, 'DIVIDE', hi.outputs[0], math_node(nt, 'MAXIMUM', hi.outputs[2], .01)), off(noise(.018, 8., rough=.7), 1.6)), 1.45, 2.3)
    crags = mix(warm, (.095, .09, .086), pink)
    gn = 'rock_face_03_diff_2k.jpg'; bw = new(nt, 'ShaderNodeRGBToBW'); link(nt, scanned(nt, pos, gn, 17.), bw.inputs[0])
    crags = times(crags, mul(bw.outputs[0], 1 / mean_grey(gn)))
    crags = times(crags, step(noise(.09, 8., (1., 1., .3), .72), .34, .6, .5, 1.2))
    patch = tex_at(nt, image(os.path.join(A.data, A.dem + '-detail-w.png'), color=False), ru, rv, ext='EXTEND')
    ps = new(nt, 'ShaderNodeSeparateColor'); link(nt, patch.outputs['Color'], ps.inputs[0])
    out_ = step(add(ps.outputs[2], off(fine, .5)), .4, .6)
    stone = mix(out_, scree, crags)
    # and where photographs have measured the rock (tarn.py), the colour they have there. That is a few metres
    # wide; what is finer comes off scans of rock from the air, as large as they were in life
    on = lambda f, a, b: add(mul(a, math_node(nt, 'SUBTRACT', 1., f)), mul(b, f))
    known = 0.; broken = carved = None
    gp = os.path.join(A.data, A.dem + '-ground.png')
    if os.path.exists(gp):
        im = image(gp); im.alpha_mode = 'CHANNEL_PACKED'
        gt = tex_at(nt, im, ru, rv, interp='Cubic', ext='EXTEND'); known = step(add(gt.outputs['Alpha'], off(noise(.06, 8., rough=.7), .5)), .3, .7)
        wv = new(nt, 'ShaderNodeTexNoise'); wv.inputs['Scale'].default_value = .016; wv.inputs['Detail'].default_value = 0.; link(nt, pos, wv.inputs['Vector'])
        bent_ = vmath(nt, 'ADD', pos, vmath(nt, 'MULTIPLY', vmath(nt, 'SUBTRACT', wv.outputs['Color'], (.5, .5, .5)), (11., 11., 11.)))
        # laid askew, for along the compass their tiles showed; and turned within the face each lies on. Turned
        # before BOX chose the face, they were drawn out along the slopes like fur
        bs = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, bent_, bs.inputs[0]); bs = bs.outputs
        fn = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, geo.outputs['Normal'], fn.inputs[0])
        fw = [math_node(nt, 'POWER', math_node(nt, 'ABSOLUTE', o), 5.) for o in fn.outputs]; total = add(add(fw[0], fw[1]), fw[2]); fw = [math_node(nt, 'DIVIDE', o, total) for o in fw]
        def laid(name, size, turn, color=True):
            c = (0., 0., 0.)
            for (p, q), much in zip(((1, 2), (0, 2), (0, 1)), fw):
                cb = new(nt, 'ShaderNodeCombineXYZ'); link(nt, bs[p], cb.inputs[0]); link(nt, bs[q], cb.inputs[1])
                mp = new(nt, 'ShaderNodeMapping'); mp.inputs['Scale'].default_value = (1 / size,) * 3; mp.inputs['Rotation'].default_value[2] = math.radians(turn); link(nt, cb.outputs[0], mp.inputs['Vector'])
                t = new(nt, 'ShaderNodeTexImage'); t.image = image(os.path.join(A.tex, 'ph', name), color); link(nt, mp.outputs[0], t.inputs['Vector'])
                c = vmath(nt, 'ADD', times(t.outputs['Color'], much), c)
            return c
        def shade(turn, name, size, lo, hi):
            """a scan's light and dark, about one, and its height"""
            c = new(nt, 'ShaderNodeRGBToBW'); link(nt, laid(name + '_diff_2k.jpg', size, turn), c.inputs[0])
            return math_node(nt, 'MINIMUM', math_node(nt, 'MAXIMUM', mul(c.outputs[0], 1 / mean_grey(name + '_diff_2k.jpg')), lo), hi), math_node(nt, 'SUBTRACT', laid(name + '_disp_2k.png', size, turn, False), mean_grey(name + '_disp_2k.png', False))
        ledge_, ledge_h = shade(17., 'rock_face_03', 74., .3, 2.)
        slab_, slab_h = shade(-24., 'marble_cliff_02', 38., .35, 1.7)
        split_, split_h = shade(38., 'marble_cliff_04', 9., .35, 1.5)
        firm = step(add(ps.outputs[2], off(noise(.09, 7., rough=.7), .7)), .2, .8)
        here = step(noise(.022, 6., rough=.65), .42, .58)
        rock_ = mul(mul(ledge_, on(here, add(.6, mul(slab_, .4)), slab_)), add(.3, mul(split_, .7)))
        # scree is broken stones of every size
        big_, big_h = shade(63., 'gray_rocks', 27., .3, 2.2); small_, small_h = shade(11., 'gray_rocks', 10., .3, 2.2)
        rubble = mul(mul(mul(big_, small_), add(.6, mul(ledge_, .4))), 1.3)
        # grit, down to what a pixel shows
        grit = mul(step(noise(1.3, 4., (1., 1., 1.6), .72), .3, .7, .66, 1.34), step(noise(.33, 5., (1., 1., 1.6), .72), .3, .7, .76, 1.24))
        told = times(gt.outputs['Color'], mul(on(firm, rubble, mul(rock_, 1.22)), mul(grit, 1.45)))
        # the air between took some of the colour, and so did the mean of many photographs
        hs = new(nt, 'ShaderNodeHueSaturation'); hs.inputs['Saturation'].default_value = 1.42; link(nt, told, hs.inputs['Color']); told = hs.outputs['Color']
        broken = mul(big_h, on(firm, 1.6, .4))
        carved = on(firm, add(mul(big_h, 2.2), mul(small_h, .9)), add(mul(ledge_h, 5.), add(mul(slab_h, 2.6), mul(split_h, .9))))
        stone = mix(known, stone, told)
    seen = math_node(nt, 'MAXIMUM', mul(step(most, .03, .09), step(least, .5, .36)), known)
    high = step(add(up, off(mid, 300.)), 420., 640.)
    dark = times(mix(step(tall, .4, .6), (.12, .112, .105), (.21, .185, .16)), add(.55, mul(t2, .8)))
    face = mix(high, dark, granite)
    bare = mix(seen, face, mix(mul(high, wall), stone, granite))
    wa = new(nt, 'ShaderNodeAttribute'); wa.attribute_name = 'wet'; wet = wa.outputs['Fac']
    if near:
        # the lake's beach: fine broken stone, paler where it has dried
        bare = times(scanned(nt, pos, 'river_small_rocks_diff_2k.jpg', 2.9), step(noise(.22, 6., rough=.65), .35, .65, 1.2, 1.75))
        # and its bed: cobbles the water has washed clean and rounded, larger and paler
        sa = new(nt, 'ShaderNodeAttribute'); sa.attribute_name = 'sunk'; sunk = sa.outputs['Fac']
        bare = mix(sunk, bare, times(scanned(nt, pos, 'river_small_rocks_diff_2k.jpg', 9.), 2.1))
    bare = mix(mul(wet, .6), bare, (.35, .35, .36), 'MULTIPLY')
    rock = new(nt, 'ShaderNodeBsdfPrincipled'); link(nt, bare, rock.inputs['Base Color'])
    rr = scanned(nt, pos, 'river_small_rocks_rough_2k.jpg', 2.9, color=False) if near else .88
    link(nt, math_node(nt, 'SUBTRACT', rr, mul(wet, .55)), rock.inputs['Roughness'])
    # what stands out of the ground, in metres: the scree's stones; the crags' blocks, a scan's at two sizes
    rough = lambda size, high: mul(off(scanned(nt, pos, 'rock_face_03_disp_2k.png', size, color=False), 1.), high)
    blocks = add(rough(31., 5.5), rough(9., 1.6))
    pebbles = add(mul(d1, -.4), mul(d2, -.8))
    towers = add(slab, mul(off(scanned(nt, pos, cliff + '_disp_2k.png', 90., color=False), 1.), 2.6))
    # polished slabs are nearly smooth, beds and spires blocky, scree stones
    near_rock = math_node(nt, 'MAXIMUM', out_, wall)
    relief = on(step(vmath(nt, 'LENGTH', pos), 1500., 2100.), on(near_rock, pebbles, blocks), on(wall, mul(blocks, .25), towers))
    if broken: relief = on(known, relief, broken)
    # by the water the mesh falls steeply off to the lake's bed: pushed out there, it tore into a fringe of grass
    relief = mul(relief, step(up, 0., 9., .08, 1.))
    if near:
        b = new(nt, 'ShaderNodeBump'); b.inputs['Strength'].default_value = .25; b.inputs['Distance'].default_value = 1.
        link(nt, add(relief, mul(fine, .3)), b.inputs['Height']); link(nt, landN, b.inputs['Normal']); link(nt, b.outputs['Normal'], rock.inputs['Normal'])
    elif carved:
        b = new(nt, 'ShaderNodeBump'); b.inputs['Distance'].default_value = 1.
        link(nt, mul(carved, known), b.inputs['Height']); link(nt, landN, b.inputs['Normal']); link(nt, b.outputs['Normal'], rock.inputs['Normal'])
    else: link(nt, landN, rock.inputs['Normal'])
    # snow where it is white from above and not too steep to lie; on the walls, in the cracks and on ledges
    white = step(add(least, off(add(mul(mid, .6), mul(noise(.012, 8., rough=.7), .4)), .5)), .52, .6)
    lies = step(add(lie, add(off(flat, .3), add(off(mid, .3), off(fine, .1)))), .45, .59)
    ledge = mul(mul(step(noise(.012, 6., (1., 1., 2.2), .6), .6, .66), high), step(lie, .25, .45))
    # and the wind's frost on every little ledge near the tops
    rime = mul(mul(step(add(up, off(mid, 500.)), 1500., 2150.), step(noise(.045, 7., (1., 1., 1.7), .7), .5, .6)), step(flat, .12, .4))
    hold = math_node(nt, 'MAXIMUM', math_node(nt, 'MAXIMUM', mul(white, lies), mul(ledge, .8)), mul(rime, .9))
    ba = new(nt, 'ShaderNodeAttribute'); ba.attribute_name = 'bare'; hold = mul(mul(hold, math_node(nt, 'SUBTRACT', 1., ba.outputs['Fac'])), math_node(nt, 'SUBTRACT', 1., known))
    sn = snow_bsdf(nt)
    # old snow, dusty in drifts, and low down the glacier's own ice, grey blue, crevassed across its flow
    low = step(add(up, off(mid, 260.)), 800., 400.)
    old = mix(noise(.012, 8., rough=.7), (.70, .73, .77), (.86, .875, .89))
    icy = mix(noise(.03, 8., rough=.7), (.36, .45, .52), (.68, .73, .77))
    wave = new(nt, 'ShaderNodeTexWave', wave_type='BANDS', bands_direction='X'); wave.inputs['Scale'].default_value = .012
    wave.inputs['Distortion'].default_value = 14.; wave.inputs['Detail'].default_value = 5.; wave.inputs['Detail Scale'].default_value = .8; link(nt, pos, wave.inputs['Vector'])
    split = mul(step(add(wave.outputs['Fac'], off(noise(.03, 5.), .3)), .08, .01), mul(step(noise(.004, 4.), .52, .66), add(.25, mul(low, .75))))
    # an icefall, where it goes over a step, is all broken; and the tongue's end is grey with grit
    # the ice runs south-east to the lake: how far along that way a point is, and how far across it
    sp = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, bent, sp.inputs[0]); fl = new(nt, 'ShaderNodeCombineXYZ')
    link(nt, mul(add(sp.outputs[0], mul(sp.outputs[1], -1.)), .7071), fl.inputs[0]); link(nt, mul(add(sp.outputs[0], sp.outputs[1]), .7071), fl.inputs[1]); flow = fl.outputs[0]
    def run(node, along, across):
        mp = new(nt, 'ShaderNodeMapping'); mp.inputs['Scale'].default_value = (1 / along, 1 / across, 0.); link(nt, flow, mp.inputs['Vector']); link(nt, mp.outputs[0], node.inputs['Vector']); return node
    def grain(along, across, detail=5.):
        n = run(new(nt, 'ShaderNodeTexNoise'), along, across); n.inputs['Scale'].default_value = 1.; n.inputs['Detail'].default_value = detail; n.inputs['Roughness'].default_value = .62; return n.outputs['Factor']
    def cracks(along, across, gap):
        n = run(new(nt, 'ShaderNodeTexVoronoi', feature='DISTANCE_TO_EDGE'), along, across); n.inputs['Scale'].default_value = 1.; return step(mul(n.outputs['Distance'], along), gap, gap * .25)
    # crevasses across the way it runs, in fields where it goes over a step, and fine ones all over the bare ice
    steep = step(add(lie, off(mid, .16)), .92, .82)
    field = mul(steep, step(noise(.007, 5.), .5, .62))
    split = math_node(nt, 'MAXIMUM', mul(split, .5), math_node(nt, 'MAXIMUM', mul(cracks(13., 60., 1.5), field), mul(mul(cracks(4.5, 22., .5), low), step(noise(.013, 6.), .46, .62, 0., .6))))
    # bare ice: its yearly bands across, dust drawn out in lines along, grey with grit by the rock and at its end
    bands = grain(7., 160.); lines_ = grain(140., 5.); swell = grain(55., 80., 3.)
    icy = mix(step(bands, .36, .66), (.44, .53, .59), (.74, .78, .81))
    icy = mix(mul(step(lines_, .48, .7), .55), icy, (.40, .40, .39))
    edge_ = math_node(nt, 'MAXIMUM', step(add(least, off(lines_, .3)), .86, .60), mul(step(add(up, off(mid, 160.)), 210., 70.), .7))
    icy = mix(mul(edge_, .8), icy, times(mix(fine, (.20, .185, .165), (.36, .34, .31)), 1.)); old = mix(mul(step(lines_, .55, .75), .3), old, (.62, .62, .60))
    # blue in the depth of a crevasse
    link(nt, mix(mul(split, .65), mix(low, old, icy), (.30, .52, .64)), sn.inputs['Base Color'])
    sb = new(nt, 'ShaderNodeBump'); sb.inputs['Strength'].default_value = .7; sb.inputs['Distance'].default_value = 1.
    link(nt, add(add(mul(noise(.02, 8., rough=.6), 9.), mul(split, -5.)), add(mul(fine, .3), mul(low, add(mul(bands, 1.6), mul(lines_, .8))))), sb.inputs['Height']); link(nt, landN, sb.inputs['Normal']); link(nt, sb.outputs['Normal'], sn.inputs['Normal'])
    ms = new(nt, 'ShaderNodeMixShader'); link(nt, hold, ms.inputs[0]); link(nt, rock.outputs[0], ms.inputs[1]); link(nt, sn.outputs[0], ms.inputs[2])
    out = air(nt, ms.outputs[0])
    if near:
        # the shore's stones as geometry, faded out where the undiced ground goes on
        h = mul(on(sunk, off(scanned(nt, pos, 'river_small_rocks_disp_2k.png', 2.9, color=False), .12), off(scanned(nt, pos, 'river_small_rocks_disp_2k.png', 9., color=False), .3)), step(vmath(nt, 'LENGTH', pos), NEAR_R * .97, NEAR_R * .7))
        d = new(nt, 'ShaderNodeDisplacement'); d.inputs['Midlevel'].default_value = 0.; d.inputs['Scale'].default_value = 1.
        link(nt, h, d.inputs['Height']); link(nt, d.outputs[0], out.inputs['Displacement'])
        mat.displacement_method = 'BOTH'; mat.max_vertex_displacement = .2
    else:
        # and all the rest as geometry too, so that every slab and block throws its own shadow and stands in
        # the skyline; under the snow only what is as deep as it
        h = mul(add(mul(relief, math_node(nt, 'SUBTRACT', 1., mul(hold, .8))), mul(hold, add(mul(split, -4.), mul(low, add(mul(off(swell, 1.), 9.), mul(off(bands, 1.), 1.6)))))), step(vmath(nt, 'LENGTH', pos), NEAR_R, NEAR_R * 1.5))
        d = new(nt, 'ShaderNodeDisplacement'); d.inputs['Midlevel'].default_value = 0.; d.inputs['Scale'].default_value = 1.
        link(nt, h, d.inputs['Height']); link(nt, d.outputs[0], out.inputs['Displacement'])
        mat.displacement_method = 'BOTH'; mat.max_vertex_displacement = 32.
    return mat

def snow_material():
    """the snow on the roofs: crusted by the wind, and at its broken edge the layers of one snowfall on another"""
    mat = bpy.data.materials.new('snow'); nt = nodes(mat); geo = new(nt, 'ShaderNodeNewGeometry'); last = None
    def bump(h, dist):
        nonlocal last
        b = new(nt, 'ShaderNodeBump'); link(nt, h, b.inputs['Height']); b.inputs['Distance'].default_value = dist
        if last: link(nt, last, b.inputs['Normal'])
        last = b.outputs['Normal']
    for size, dist in ((.8, .16), (4., .025), (22., .004)):
        n = new(nt, 'ShaderNodeTexNoise'); n.inputs['Scale'].default_value = size; n.inputs['Detail'].default_value = 3.; link(nt, geo.outputs['Position'], n.inputs['Vector'])
        bump(n.outputs['Factor'], dist)
    flat = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, geo.outputs['Normal'], flat.inputs[0])
    steep = new(nt, 'ShaderNodeMapRange'); link(nt, math_node(nt, 'ABSOLUTE', flat.outputs[2]), steep.inputs['Value']); steep.inputs['From Min'].default_value = .75; steep.inputs['From Max'].default_value = .4
    m = new(nt, 'ShaderNodeMapping'); m.inputs['Scale'].default_value = (.5, .5, 9.); link(nt, geo.outputs['Position'], m.inputs['Vector'])
    beds = new(nt, 'ShaderNodeTexNoise'); beds.inputs['Scale'].default_value = 1.; link(nt, m.outputs[0], beds.inputs['Vector'])
    bump(math_node(nt, 'MULTIPLY', beds.outputs['Factor'], steep.outputs['Result']), .12)
    air(nt, snow_bsdf(nt, last).outputs[0])
    return mat

def wall_material():
    """Zermatt's walls as the renderer draws them from photographs: old larch burnt near black, the
    new houses' honey boards, on a storey or two of whitewash or dry laid stone; the hotels rendered
    in white, cream, ochre or salmon up to a wooden top floor or gable. Each house with its own shade, its
    windows' spacing and size, shutters on some"""
    mat = bpy.data.materials.new('walls'); nt = nodes(mat, A.lights > 0)
    uv = new(nt, 'ShaderNodeUVMap'); uv.uv_map = 'wall'
    def at(name):
        n = new(nt, 'ShaderNodeAttribute'); n.attribute_name = name; return n.outputs['Fac']
    kind, tint, pitch, plinth, wfrom = at('kind'), at('tint'), at('pitch'), at('plinth'), at('wfrom')
    def hashed(k): return math_node(nt, 'FRACT', math_node(nt, 'MULTIPLY', tint, k))
    sep = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, uv.outputs[0], sep.inputs[0])
    # each house's boards and stones start somewhere of their own
    u = math_node(nt, 'ADD', sep.outputs[0], math_node(nt, 'MULTIPLY', tint, 17.)); v = sep.outputs[1]
    def scan(name, size):
        """a scanned material of Poly Haven's (blender/tex/ph, CC0): its colour, its relief as a normal
        and its roughness, a tile of size metres"""
        c = new(nt, 'ShaderNodeCombineXYZ')
        link(nt, math_node(nt, 'DIVIDE', u, size), c.inputs[0]); link(nt, math_node(nt, 'DIVIDE', v, size), c.inputs[1])
        out = []
        for m, colr in (('diff', True), ('nor_gl', False), ('rough', False)):
            t = new(nt, 'ShaderNodeTexImage'); t.image = image(os.path.join(A.tex, 'ph', f'{name}_{m}_1k.jpg'), color=colr)
            t.extension = 'REPEAT'; link(nt, c.outputs[0], t.inputs['Vector']); out.append(t.outputs['Color'])
        nm = new(nt, 'ShaderNodeNormalMap'); nm.uv_map = 'wall'; link(nt, out[1], nm.inputs['Color'])
        return out[0], nm.outputs['Normal'], out[2]
    def vpick(f, a, b):
        mx = new(nt, 'ShaderNodeMix', data_type='VECTOR'); link(nt, f, mx.inputs['Factor'])
        link(nt, a, mx.inputs[4]); link(nt, b, mx.inputs[5]); return mx.outputs[1]
    def fpick(f, a, b):
        mx = new(nt, 'ShaderNodeMix', data_type='FLOAT'); link(nt, f, mx.inputs['Factor'])
        link(nt, a, mx.inputs[2]); link(nt, b, mx.inputs[3]); return mx.outputs[0]
    def grey(c, mean):
        g = new(nt, 'ShaderNodeRGBToBW'); link(nt, c, g.inputs[0]); return math_node(nt, 'DIVIDE', g.outputs[0], mean)
    def rgb(c):
        n = new(nt, 'ShaderNodeRGB'); n.outputs[0].default_value = (*c, 1); return n.outputs[0]
    def pick(f, a, b):
        mx = new(nt, 'ShaderNodeMix', data_type='RGBA'); link(nt, f, mx.inputs['Factor'])
        link(nt, a, mx.inputs['A']); link(nt, b, mx.inputs['B']); return mx.outputs['Result']
    def scale(c, f):
        mx = new(nt, 'ShaderNodeMix', data_type='RGBA', blend_type='MULTIPLY'); mx.inputs['Factor'].default_value = 1.
        link(nt, c, mx.inputs['A'])
        cc = new(nt, 'ShaderNodeCombineXYZ')
        for i in range(3): link(nt, f, cc.inputs[i])
        link(nt, cc.outputs[0], mx.inputs['B']); return mx.outputs['Result']
    def is_kind(k): return math_node(nt, 'COMPARE', kind, float(k))
    tone = hashed(7.31)
    # scanned boards, render and stone: their grain and relief, their colour that of the house's larch
    # (the renderer's albedos)
    logs_c, logs_n, logs_r = scan('weathered_plank_siding', 1.57)
    brd_c, brd_n, brd_r = scan('planks_brown_10', 1.)
    pl_c, pl_n, pl_r = scan('white_plaster_rough_01', 1.)
    st_c, st_n, st_r = scan('rustic_stone_wall', 1.52)
    dark = scale(pick(tone, rgb((.05, .027, .015)), rgb((.125, .06, .031))), grey(logs_c, .0522))
    honey = scale(pick(tone, rgb((.115, .056, .026)), rgb((.2, .102, .046))), grey(brd_c, .1465))
    # some boards silvered by the weather
    silver = math_node(nt, 'MULTIPLY', math_node(nt, 'GREATER_THAN', hashed(41.), .75), .6)
    dark = pick(silver, dark, scale(rgb((.085, .066, .05)), grey(logs_c, .0522)))
    olddark = math_node(nt, 'MAXIMUM', is_kind(0), math_node(nt, 'MULTIPLY', is_kind(2), math_node(nt, 'GREATER_THAN', hashed(19.), .5)))
    wood = pick(olddark, honey, dark)
    wood_n = vpick(olddark, brd_n, logs_n); wood_r = fpick(olddark, brd_r, logs_r)
    # and the scan's own stones are a dry country's, yellow: the Alps' are grey
    stone = pick(math_node(nt, 'ADD', .65, 0.), st_c, scale(rgb((.17, .165, .155)), grey(st_c, .17)))
    ramp = new(nt, 'ShaderNodeValToRGB'); link(nt, hashed(23.1), ramp.inputs['Fac'])
    el = ramp.color_ramp.elements; ramp.color_ramp.interpolation = 'CONSTANT'
    el[0].position = 0.; el[0].color = (.78, .77, .74, 1); el[1].position = .45; el[1].color = (.80, .72, .58, 1)
    for pos, c in ((.7, (.80, .64, .44, 1)), (.85, (.82, .66, .60, 1))):
        e = el.new(pos); e.color = c
    # render greyed and streaked under the windows and the eaves
    stain = new(nt, 'ShaderNodeTexNoise'); stain.inputs['Scale'].default_value = 1.; stain.inputs['Detail'].default_value = 5.
    sc3 = new(nt, 'ShaderNodeCombineXYZ'); link(nt, math_node(nt, 'DIVIDE', u, .6), sc3.inputs[0]); link(nt, math_node(nt, 'DIVIDE', v, 4.), sc3.inputs[1])
    link(nt, sc3.outputs[0], stain.inputs['Vector'])
    plaster = scale(ramp.outputs['Color'], math_node(nt, 'SUBTRACT', 1., math_node(nt, 'MULTIPLY', math_node(nt, 'MAXIMUM', math_node(nt, 'SUBTRACT', stain.outputs['Factor'], .5), 0.), .4)))
    # the render's own trowelled grain, a shade either way
    plaster = scale(plaster, math_node(nt, 'ADD', .94, math_node(nt, 'MULTIPLY', grey(pl_c, .1727), .06)))
    base = pick(plinth, stone, plaster)
    low = math_node(nt, 'LESS_THAN', v, wfrom)
    col = pick(low, wood, base)
    # (the scan's relief held back: over a white wall its metre showed as a grid)
    geo = new(nt, 'ShaderNodeNewGeometry'); pl_n = vmath(nt, 'NORMALIZE', vmath(nt, 'ADD', vmath(nt, 'MULTIPLY', pl_n, (.25, .25, .25)), vmath(nt, 'MULTIPLY', geo.outputs['Normal'], (.75, .75, .75))))
    nrm = vpick(low, wood_n, vpick(plinth, st_n, pl_n))
    rgh = fpick(low, wood_r, fpick(plinth, st_r, pl_r))
    # windows: the house's own spacing along, its size by the spacing, a storey of 2.9 m from a metre
    # over the foot; shutters beside them on some houses, green or the boards' brown
    fu = math_node(nt, 'FRACT', math_node(nt, 'DIVIDE', u, pitch))
    fv = math_node(nt, 'FRACT', math_node(nt, 'DIVIDE', math_node(nt, 'SUBTRACT', v, 1.), 2.9))
    half = math_node(nt, 'DIVIDE', math_node(nt, 'ADD', .45, math_node(nt, 'MULTIPLY', hashed(5.), .3)), pitch)
    du = math_node(nt, 'ABSOLUTE', math_node(nt, 'SUBTRACT', fu, .5))
    inu = math_node(nt, 'LESS_THAN', du, half)
    inv = math_node(nt, 'MULTIPLY', math_node(nt, 'GREATER_THAN', fv, .2), math_node(nt, 'LESS_THAN', fv, .65))
    # a storey's window only where the whole of it is under the wall's top, settled per bay
    # (window_bays): under a gable's slope or a lower roof the row stops, never into the roof
    storey = math_node(nt, 'FLOOR', math_node(nt, 'DIVIDE', math_node(nt, 'SUBTRACT', v, 1.), 2.9))
    bit = math_node(nt, 'FLOORED_MODULO', math_node(nt, 'FLOOR', math_node(nt, 'DIVIDE', at('mask'), math_node(nt, 'POWER', 2., storey))), 2.)
    floors = math_node(nt, 'MULTIPLY', math_node(nt, 'GREATER_THAN', v, 1.), bit)
    # not every bay has a window: a stair, a bathroom, a chimney breast, the house's own
    bay = math_node(nt, 'FLOOR', math_node(nt, 'DIVIDE', u, pitch))
    bh = math_node(nt, 'FRACT', math_node(nt, 'MULTIPLY', math_node(nt, 'SINE', math_node(nt, 'ADD', math_node(nt, 'MULTIPLY', bay, 12.9898), math_node(nt, 'MULTIPLY', tint, 78.233))), 43758.5453))
    floors = math_node(nt, 'MULTIPLY', floors, math_node(nt, 'GREATER_THAN', bh, math_node(nt, 'MULTIPLY', hashed(29.), .35)))
    # and only a bay the wall holds whole, its shutters too: at a corner or the end of a wall the
    # frame was cut, a white stroke left standing on the boards
    span = math_node(nt, 'MULTIPLY', math_node(nt, 'ADD', .45, math_node(nt, 'MULTIPLY', hashed(5.), .3)), 1.9)
    cu = math_node(nt, 'SUBTRACT', math_node(nt, 'MULTIPLY', math_node(nt, 'ADD', bay, .5), pitch), math_node(nt, 'MULTIPLY', tint, 17.))
    whole = math_node(nt, 'MULTIPLY', math_node(nt, 'GREATER_THAN', math_node(nt, 'SUBTRACT', cu, span), math_node(nt, 'ADD', at('amin'), .2)),
                      math_node(nt, 'LESS_THAN', math_node(nt, 'ADD', cu, span), math_node(nt, 'SUBTRACT', at('amax'), .2)))
    floors = math_node(nt, 'MULTIPLY', floors, whole)
    win = math_node(nt, 'MULTIPLY', math_node(nt, 'MULTIPLY', inu, inv), floors)
    shut = math_node(nt, 'MULTIPLY', math_node(nt, 'MULTIPLY', math_node(nt, 'LESS_THAN', du, math_node(nt, 'MULTIPLY', half, 1.9)), inv), floors)
    shut = math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', shut, win), math_node(nt, 'GREATER_THAN', hashed(3.), .55))
    shc = pick(math_node(nt, 'GREATER_THAN', hashed(11.), .5), rgb((.03, .07, .035)), rgb((.07, .035, .018)))
    slat = math_node(nt, 'GREATER_THAN', math_node(nt, 'FRACT', math_node(nt, 'MULTIPLY', v, 12.)), .3)
    col = pick(math_node(nt, 'MULTIPLY', shut, math_node(nt, 'ADD', .75, math_node(nt, 'MULTIPLY', slat, .25))), col, shc)
    # the frame white on the whitewashed and rendered houses, the larch's on the wooden
    frame = math_node(nt, 'MULTIPLY', math_node(nt, 'LESS_THAN', du, math_node(nt, 'ADD', half, .03)),
                      math_node(nt, 'MULTIPLY', math_node(nt, 'GREATER_THAN', fv, .18), math_node(nt, 'LESS_THAN', fv, .67)))
    frame = math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', math_node(nt, 'MULTIPLY', frame, floors), win), 1.)
    # white, or on a third of the houses the larch's own
    fcol = pick(math_node(nt, 'GREATER_THAN', hashed(53.), .66), rgb((.62, .61, .58)), rgb((.24, .11, .045)))
    col = pick(frame, col, fcol)
    wc = new(nt, 'ShaderNodeCombineXYZ')
    link(nt, math_node(nt, 'ADD', .5, math_node(nt, 'DIVIDE', math_node(nt, 'SUBTRACT', fu, .5), math_node(nt, 'MULTIPLY', half, 2.))), wc.inputs[0])
    link(nt, math_node(nt, 'DIVIDE', math_node(nt, 'SUBTRACT', fv, .2), .45), wc.inputs[1])
    # two casements of three panes each, their bars the frame's white
    wx, wy = wc.inputs[0].links[0].from_socket, wc.inputs[1].links[0].from_socket
    def bar(q, at, w): return math_node(nt, 'LESS_THAN', math_node(nt, 'ABSOLUTE', math_node(nt, 'SUBTRACT', q, at)), w)
    bars = bar(wx, .5, .035)
    for q, at, w in ((wx, 0., .05), (wx, 1., .05), (wy, 0., .04), (wy, 1., .04), (wy, .34, .013), (wy, .67, .013)): bars = math_node(nt, 'MAXIMUM', bars, bar(q, at, w))
    bars = math_node(nt, 'MULTIPLY', bars, win); win = math_node(nt, 'SUBTRACT', win, bars); col = pick(bars, col, fcol)
    # behind the glass a dark room and white curtains, drawn aside, half or altogether, each window its own way
    ch = math_node(nt, 'FRACT', math_node(nt, 'MULTIPLY', math_node(nt, 'SINE', math_node(nt, 'ADD', math_node(nt, 'ADD', math_node(nt, 'MULTIPLY', bay, 41.17), math_node(nt, 'MULTIPLY', storey, 17.93)), math_node(nt, 'MULTIPLY', tint, 91.7))), 24634.6345))
    aside = math_node(nt, 'ABSOLUTE', math_node(nt, 'SUBTRACT', wx, .5))
    drawn = math_node(nt, 'GREATER_THAN', math_node(nt, 'ADD', aside, math_node(nt, 'MULTIPLY', wy, .06)), math_node(nt, 'SUBTRACT', .52, math_node(nt, 'MULTIPLY', math_node(nt, 'MULTIPLY', ch, ch), .55)))
    fold = math_node(nt, 'ADD', .72, math_node(nt, 'MULTIPLY', math_node(nt, 'SINE', math_node(nt, 'ADD', math_node(nt, 'MULTIPLY', wx, 46.), math_node(nt, 'MULTIPLY', ch, 9.))), .2))
    # the frame's own shadow falls on their top
    fold = math_node(nt, 'MULTIPLY', fold, math_node(nt, 'SUBTRACT', 1., math_node(nt, 'MULTIPLY', math_node(nt, 'GREATER_THAN', wy, .88), .6)))
    pane = pick(drawn, rgb((.012, .013, .016)), scale(rgb((.42, .41, .39)), fold))
    wall = new(nt, 'ShaderNodeBsdfPrincipled'); link(nt, col, wall.inputs['Base Color'])
    # the scans' own relief and sheen: logs' grooves and the stones' joints catch the low sun
    link(nt, nrm, wall.inputs['Normal']); link(nt, rgh, wall.inputs['Roughness'])
    glass = new(nt, 'ShaderNodeBsdfPrincipled'); link(nt, pane, glass.inputs['Base Color'])
    glass.inputs['Roughness'].default_value = .05; glass.inputs['Specular IOR Level'].default_value = 1.
    if A.lights > 0:
        # lit rooms, some of them, each window its own: mostly lamplight, now and then a screen's blue
        fl = math_node(nt, 'FLOOR', math_node(nt, 'DIVIDE', math_node(nt, 'SUBTRACT', v, 1.), 2.9))
        wh = math_node(nt, 'FRACT', math_node(nt, 'MULTIPLY', math_node(nt, 'SINE', math_node(nt, 'ADD', math_node(nt, 'ADD',
             math_node(nt, 'MULTIPLY', bay, 12.9898), math_node(nt, 'MULTIPLY', fl, 39.346)), math_node(nt, 'MULTIPLY', tint, 78.233))), 43758.5453))
        lit = math_node(nt, 'GREATER_THAN', wh, 1. - .7 * A.lights)
        # each room its own lamp: amber, gold, a warm white, a curtain's orange or rose, now and then a screen's blue
        pal = new(nt, 'ShaderNodeValToRGB'); link(nt, math_node(nt, 'FRACT', math_node(nt, 'MULTIPLY', wh, 7.)), pal.inputs['Fac'])
        el = pal.color_ramp.elements; pal.color_ramp.interpolation = 'CONSTANT'
        el[0].position = 0.; el[0].color = (1., .5, .16, 1); el[1].position = .35; el[1].color = (1., .64, .26, 1)
        for pos, c in ((.62, (1., .76, .42, 1)), (.8, (1., .42, .14, 1)), (.9, (1., .5, .36, 1)), (.97, (.5, .62, 1., 1))):
            e = el.new(pos); e.color = c
        link(nt, pal.outputs['Color'], glass.inputs['Emission Color'])
        link(nt, math_node(nt, 'MULTIPLY', lit, math_node(nt, 'ADD', 6., math_node(nt, 'MULTIPLY', math_node(nt, 'FRACT', math_node(nt, 'MULTIPLY', wh, 13.)), 9.))),
             glass.inputs['Emission Strength'])
    mix = new(nt, 'ShaderNodeMixShader'); link(nt, win, mix.inputs[0])
    link(nt, wall.outputs[0], mix.inputs[1]); link(nt, glass.outputs[0], mix.inputs[2])
    air(nt, mix.outputs[0])
    return mat

def balcony_material():
    """balusters of sawn larch a hand wide with gaps, the dark old larch's or the honey's; a hotel's
    parapet of dark stained boards; snow on what faces up"""
    mat = bpy.data.materials.new('balconies'); nt = nodes(mat, A.lights > 0)
    geo = new(nt, 'ShaderNodeNewGeometry')
    sep = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, geo.outputs['Normal'], sep.inputs[0])
    uvn = new(nt, 'ShaderNodeUVMap'); uvn.uv_map = 'rail'
    m = new(nt, 'ShaderNodeMapping'); m.inputs['Scale'].default_value = (1 / 1.5, 1., 1.)
    link(nt, uvn.outputs[0], m.inputs['Vector'])
    wood = new(nt, 'ShaderNodeTexImage'); wood.image = image(os.path.join(A.tex, 'rail.png')); wood.extension = 'REPEAT'
    link(nt, m.outputs[0], wood.inputs['Vector'])
    dk = new(nt, 'ShaderNodeAttribute'); dk.attribute_name = 'dark'
    # the photo's grain in the colour of the house's larch, as its walls
    tone = new(nt, 'ShaderNodeMix', data_type='RGBA'); link(nt, dk.outputs['Fac'], tone.inputs['Factor'])
    tone.inputs['A'].default_value = (.2, .095, .037, 1); tone.inputs['B'].default_value = (.06, .036, .021, 1)
    g = new(nt, 'ShaderNodeRGBToBW'); link(nt, wood.outputs['Color'], g.inputs[0])
    gv = new(nt, 'ShaderNodeCombineXYZ')
    for i in range(3): link(nt, math_node(nt, 'DIVIDE', g.outputs[0], .111), gv.inputs[i])
    mx = new(nt, 'ShaderNodeMix', data_type='RGBA', blend_type='MULTIPLY'); mx.inputs['Factor'].default_value = 1.
    link(nt, tone.outputs['Result'], mx.inputs['A']); link(nt, gv.outputs[0], mx.inputs['B'])
    # sawn slats, dark between them, under a handrail and over a sill
    ru = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, uvn.outputs[0], ru.inputs[0])
    gap = math_node(nt, 'MULTIPLY', math_node(nt, 'GREATER_THAN', math_node(nt, 'FRACT', math_node(nt, 'DIVIDE', ru.outputs[0], .2)), .66),
                    math_node(nt, 'MULTIPLY', math_node(nt, 'GREATER_THAN', ru.outputs[1], .12), math_node(nt, 'LESS_THAN', ru.outputs[1], .88)))
    gap = math_node(nt, 'MULTIPLY', gap, math_node(nt, 'LESS_THAN', math_node(nt, 'ABSOLUTE', sep.outputs[2]), .5))
    cut = new(nt, 'ShaderNodeMix', data_type='RGBA'); link(nt, math_node(nt, 'MULTIPLY', gap, .85), cut.inputs['Factor'])
    link(nt, mx.outputs['Result'], cut.inputs['A']); cut.inputs['B'].default_value = (.006, .005, .004, 1)
    b = new(nt, 'ShaderNodeBsdfPrincipled'); link(nt, cut.outputs['Result'], b.inputs['Base Color']); b.inputs['Roughness'].default_value = .85
    up = new(nt, 'ShaderNodeMapRange'); link(nt, sep.outputs[2], up.inputs['Value'])
    up.inputs['From Min'].default_value = .6; up.inputs['From Max'].default_value = .8
    if A.lights > 0:
        # the lamps set under the balconies and eaves, as the chalets have them: warm light down the
        # boards and onto the snow below, on most houses of an evening
        down = new(nt, 'ShaderNodeMapRange'); link(nt, sep.outputs[2], down.inputs['Value'])
        down.inputs['From Min'].default_value = -.6; down.inputs['From Max'].default_value = -.9
        # a house's lamps on or off together: the balcony's own place, hashed
        px = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, geo.outputs['Position'], px.inputs[0])
        cell = math_node(nt, 'ADD', math_node(nt, 'FLOOR', math_node(nt, 'DIVIDE', px.outputs[0], 12.)), math_node(nt, 'MULTIPLY', math_node(nt, 'FLOOR', math_node(nt, 'DIVIDE', px.outputs[1], 12.)), 57.))
        on = math_node(nt, 'GREATER_THAN', math_node(nt, 'FRACT', math_node(nt, 'MULTIPLY', math_node(nt, 'SINE', cell), 43758.5453)), .4)
        b.inputs['Emission Color'].default_value = (1., .58, .24, 1)
        link(nt, math_node(nt, 'MULTIPLY', math_node(nt, 'MULTIPLY', down.outputs['Result'], on), 4. * A.lights), b.inputs['Emission Strength'])
    mix = new(nt, 'ShaderNodeMixShader'); link(nt, up.outputs['Result'], mix.inputs[0])
    link(nt, b.outputs[0], mix.inputs[1]); link(nt, snow_bsdf(nt).outputs[0], mix.inputs[2])
    air(nt, mix.outputs[0])
    return mat

def balconies(pw, bw, kind, foot, eave, wfrom, dark, rows, roof_tree):
    """pw the wall triangles' corners, bw, eave and wfrom each one's. a balcony on each wooden storey of the long fronts: a floor of boards 1.2 m out with snow on
    it and a rail of boards; the old houses one bay in the middle, the hotels' all along; and the rows given"""
    nb = len(kind)
    centre = np.zeros((nb, 2)); cnt = np.zeros(nb)
    np.add.at(centre, bw, pw[:, :, :2].mean(1)); np.add.at(cnt, bw, 1); centre /= np.maximum(cnt, 1)[:, None]
    boxes = []
    for i in range(3):
        a, b = pw[:, i], pw[:, (i + 1) % 3]
        on = (np.abs(a[:, 2] - foot[bw]) < .3) & (np.abs(b[:, 2] - foot[bw]) < .3)
        for p, q, h, top, wf in zip(a[on], b[on], bw[on], eave[on], wfrom[on]):
            if wf > 50: continue                                  # a side of bare render
            L = np.linalg.norm(q[:2] - p[:2])
            if L < 6: continue
            d = (q[:2] - p[:2]) / L; n = np.array([d[1], -d[0]])
            if np.dot((p[:2] + q[:2]) / 2 - centre[h], n) < 0: n = -n
            hotel = kind[h] == 2
            if not hotel and (np.sin(h * 78.233) * 43758.5453) % 1 < .3: continue
            lo, hi = (.06, .94) if hotel or L < 9 else (.25, .75)
            z0 = foot[h] + (3.9 if hotel else wf)              # a storey's floor, as the windows count them
            for z in np.arange(z0, foot[h] + top - 2.2, 2.9):
                boxes.append((p[:2] + d * L * lo, p[:2] + d * L * hi, n, z, dark[h]))
    boxes += rows
    # none where a roof lies in front: a main wall over an annex's roof had its balconies over it
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    tree = roof_tree
    def clear_in_front(c0, c1, n, z):
        for f in (.2, .5, .8):
            p = c0 + (c1 - c0) * f + n * .8
            # from its rail down to a storey under it: the house's own eaves overhang it, as they should
            hit = tree.ray_cast(Vector((p[0], p[1], z + 1.5)), Vector((0, 0, -1)), 4.)
            if hit[0] is not None: return False
        return True
    boxes = [b for b in boxes if clear_in_front(*b[:4])]
    if not boxes: return
    verts, faces, uvs, dk = [], [], [], []
    def box(c0, c1, n, z0, z1, out0, out1, zf, dval):
        k = len(verts); d = (c1 - c0) / max(np.linalg.norm(c1 - c0), 1e-6)
        for zz in (z0, z1):
            for o in (out0, out1):
                for c in (c0, c1): verts.append((*(c + n * o), zz))
        # corners: index = z*4 + out*2 + end
        for f in ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)):
            faces.append([k + i for i in f]); dk.append(dval)
            for i in f:
                p = np.array(verts[k + i])
                uvs.append((np.dot(p[:2], d) + np.dot(p[:2], n), 1. - np.clip(p[2] - zf, 0, 1)))
    for c0, c1, n, z, dval in boxes:
        d = (c1 - c0) / np.linalg.norm(c1 - c0)
        box(c0, c1, n, z - .16, z, 0., 1.2, z, dval)              # the floor
        box(c0, c1, n, z, z + 1., 1.12, 1.2, z, dval)             # the rail
        box(c0, c0 + d * .08, n, z, z + 1., 0., 1.2, z, dval)     # its ends
        box(c1 - d * .08, c1, n, z, z + 1., 0., 1.2, z, dval)
    faces = np.array(faces)
    ob = mesh('balconies', np.array(verts), faces.ravel(), np.full(len(faces), 4))
    lay = ob.data.uv_layers.new(name='rail'); lay.data.foreach_set('uv', np.array(uvs, np.float32).ravel())
    at = ob.data.attributes.new('dark', 'FLOAT', 'FACE'); at.data.foreach_set('value', np.array(dk, np.float32))
    ob.data.materials.append(balcony_material())
    print(len(boxes), 'balconies')

def timbers(pw, along, bw, plane, prof, foot, wfrom, pitch, tint, dark, reach=900.):
    """on the near houses' boards the upright beams that hold the logs in line, one every other bay, and
    a gutter's pipe down a corner of each long wall"""
    verts, faces, cols = [], [], []
    def post(p, d, n, w, out, z0, z1, c):
        k = len(verts)
        for z in (z0, z1):
            for a, o in ((-w / 2, -.05), (w / 2, -.05), (w / 2, out), (-w / 2, out)): verts.append((*(p + d * a + n * o), z))
        for f in ((0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7), (4, 5, 6, 7), (3, 2, 1, 0)): faces.append([k + i for i in f]); cols.append(c)
    _, first = np.unique(plane, return_index=True)
    for k, f in zip(plane[first], first):
        b = bw[f]; p0 = pw[f, 0, :2]; d = along[f]; n = np.array([d[1], -d[0]]); lo, top = prof[k]
        if np.hypot(*p0) > reach or len(top) < 6: continue
        a0, a1 = lo * .5, (lo + len(top) - 1) * .5; at = lambda x: p0 + d * (x - p0 @ d)
        xs = lo * .5 + np.arange(len(top)) * .5; off = -17. * tint[b]
        wood = (.045, .025, .014) if dark[b] else (.085, .043, .021)
        inner = off + pitch[b] * np.arange(np.ceil((a0 + .6 - off) / pitch[b]), np.floor((a1 - .6 - off) / pitch[b]) + 1)
        for x in [a0 + .1, *inner[::2], a1 - .1]:
            z1 = np.interp(x, xs, top) - .05
            if z1 - foot[b] - wfrom[f] > 1.2: post(at(x), d, n, .2, .13, foot[b] + wfrom[f], z1, wood)
        if a1 - a0 > 7: post(at(a0 + .45), d, n, .1, .16, foot[b], top[1] - .1, (.12, .1, .09))
    if not verts: return
    ob = mesh('timbers', np.array(verts), np.array(faces).ravel(), np.full(len(faces), 4))
    at = ob.data.attributes.new('tone', 'FLOAT_COLOR', 'FACE'); at.data.foreach_set('color', np.array([(*c, 1.) for c in cols], np.float32).ravel())
    mat = bpy.data.materials.new('timbers'); nt = nodes(mat); c = new(nt, 'ShaderNodeAttribute'); c.attribute_name = 'tone'
    b = new(nt, 'ShaderNodeBsdfPrincipled'); link(nt, c.outputs['Color'], b.inputs['Base Color']); b.inputs['Roughness'].default_value = .8; air(nt, b.outputs[0])
    ob.data.materials.append(mat); print(len(faces) // 6, 'posts and pipes')

def roof_material():
    mat = bpy.data.materials.new('roof'); nt = nodes(mat)
    b = new(nt, 'ShaderNodeBsdfPrincipled'); b.inputs['Base Color'].default_value = (.09, .08, .075, 1); b.inputs['Roughness'].default_value = .8
    air(nt, b.outputs[0])
    return mat

def tree_material(name, needles, bare=False):
    """needles (or a larch's bare twigs) a shade apart from tree to tree, the snow on what faces up"""
    mat = bpy.data.materials.new(name); nt = nodes(mat)
    geo = new(nt, 'ShaderNodeNewGeometry'); oi = new(nt, 'ShaderNodeObjectInfo')
    sep = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, geo.outputs['Normal'], sep.inputs[0])
    noise = new(nt, 'ShaderNodeTexNoise'); noise.inputs['Scale'].default_value = 2.; noise.inputs['Detail'].default_value = 4.
    link(nt, geo.outputs['Position'], noise.inputs['Vector'])
    f = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP')
    link(nt, math_node(nt, 'ADD', sep.outputs[2], math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', noise.outputs['Factor'], .5), .8)), f.inputs['Value'])
    # the boughs' tops slope a little: the snow lies on them in pads, the drooping tips and the
    # hanging twigs stay dark; a larch's twigs hold only a little in their forks
    f.inputs['From Min'].default_value = .84 if not bare else .95; f.inputs['From Max'].default_value = 1. if not bare else 1.1
    # fresh snow lies on more of them, down the boughs' slopes and in a larch's twigs
    if A.tsnow: f.inputs['From Min'].default_value -= .22; f.inputs['From Max'].default_value -= .12
    # each tree its own green: younger lighter, some with the winter's bronze
    tint = new(nt, 'ShaderNodeHueSaturation'); tint.inputs['Color'].default_value = (*needles, 1)
    link(nt, math_node(nt, 'ADD', .47, math_node(nt, 'MULTIPLY', oi.outputs['Random'], .06)), tint.inputs['Hue'])
    link(nt, math_node(nt, 'ADD', .75, math_node(nt, 'MULTIPLY', oi.outputs['Random'], .5)), tint.inputs['Value'])
    nb = new(nt, 'ShaderNodeBsdfPrincipled'); link(nt, tint.outputs['Color'], nb.inputs['Base Color']); nb.inputs['Roughness'].default_value = .8
    # light through the needles, faint
    nb.inputs['Transmission Weight'].default_value = 0. if bare else .05
    mix = new(nt, 'ShaderNodeMixShader'); link(nt, f.outputs['Result'], mix.inputs[0])
    link(nt, nb.outputs[0], mix.inputs[1]); link(nt, snow_bsdf(nt).outputs[0], mix.inputs[2])
    air(nt, mix.outputs[0])
    return mat

def tree_kinds():
    """one metre tall trees, six spruces, three stone pines and three larches of their own shapes,
    in a hidden collection for the forest to pick from (t00..t11, in that order), and after them the
    three scanned firs for the near"""
    import bmesh
    col = bpy.data.collections.new('tree-kinds')
    spruce_m = tree_material('spruce', (.013, .031, .024))
    pine_m = tree_material('pine', (.015, .033, .023))
    larch_m = tree_material('larch', (.16, .125, .1), bare=True)
    def bough(bm, rng, z, a, L, droop, up, width, fringe):
        """a bough from the trunk: a strip ridged along its middle, its edges ragged, drooping and
        its tip turned up; under it the hanging twigs"""
        d = np.array([math.cos(a), math.sin(a), 0.]); side = np.array([-d[1], d[0], 0.])
        ts = (0., .35, .7, 1.)
        rows = []
        for t in ts:
            c = d * L * t + np.array([0, 0, z + L * (up * t - droop * t * t)])
            w = L * width * max(.12, (4 * t * (1 - t)) ** .6) * rng.uniform(.7, 1.2)
            ridge = c + np.array([0, 0, w * .18])
            rows.append([bm.verts.new(c - side * w + np.array([0, 0, -w * .1])), bm.verts.new(ridge),
                         bm.verts.new(c + side * w + np.array([0, 0, -w * .1]))])
            if fringe: rows[-1].append(bm.verts.new(c - np.array([0, 0, w * fringe])))
        for r0, r1 in zip(rows, rows[1:]):
            bm.faces.new((r0[0], r1[0], r1[1], r0[1])); bm.faces.new((r0[1], r1[1], r1[2], r0[2]))
            if fringe: bm.faces.new((r0[1], r0[3], r1[3], r1[1]))
    def finish(name, bm, mat):
        # the trunk ends in the crown, not over it
        trunk = bmesh.ops.create_cone(bm, segments=6, radius1=.02, radius2=.006, depth=.94)
        bmesh.ops.translate(bm, verts=trunk['verts'], vec=(0, 0, .47))
        me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free(); me.materials.append(mat)
        ob = bpy.data.objects.new(name, me); col.objects.link(ob)
    k = 0
    for v in range(6):
        # a Norway spruce: a narrow spire, its boughs in whorls a hand or two apart, drooping more
        # down the tree, and a dark core the light hardly gets into
        rng = np.random.default_rng(100 + v); bm = bmesh.new()
        R = rng.uniform(.15, .21); whorls = int(rng.integers(20, 27)); bare_foot = rng.uniform(.03, .15)
        for i in range(whorls):
            t = i / (whorls - 1); z = bare_foot + (.97 - bare_foot) * t
            # the top's boughs short but there: by the crown's line alone they came to nothing and
            # the top stood up as a needle
            L = R * (1 - t) ** .8 + .035 * (1 - t) + .012
            for j in range(int(rng.integers(5, 8))):
                bough(bm, rng, z, rng.uniform(0, 2 * math.pi), L * rng.uniform(.7, 1.15),
                      droop=.35 + .3 * (1 - t), up=.05, width=.42, fringe=.35)
        core = bmesh.ops.create_cone(bm, segments=8, radius1=R * .45, radius2=.005, depth=.92 - bare_foot, cap_ends=False)
        bmesh.ops.translate(bm, verts=core['verts'], vec=(0, 0, bare_foot + (.92 - bare_foot) / 2))
        finish(f't{k:02d}', bm, spruce_m); k += 1
    for v in range(3):
        # a stone pine of the tree line: a dense crown, widest low down and closing to a blunt top, its boughs
        # rising. Round ones as wide as a third of their height stood over the far wood like beads
        rng = np.random.default_rng(200 + v); bm = bmesh.new()
        R = rng.uniform(.13, .17); whorls = 18
        for i in range(whorls):
            t = i / (whorls - 1); z = .15 + .8 * t
            L = R * min(1., .5 + 2. * t) * max(0., 1 - t ** 2.2) ** .8 + .02
            for j in range(int(rng.integers(6, 9))):
                bough(bm, rng, z, rng.uniform(0, 2 * math.pi), L * rng.uniform(.75, 1.1),
                      droop=.1, up=.3, width=.5, fringe=.15)
        core = bmesh.ops.create_icosphere(bm, subdivisions=2, radius=R * .6)
        bmesh.ops.scale(bm, vec=(1, 1, 3.2), verts=core['verts']); bmesh.ops.translate(bm, verts=core['verts'], vec=(0, 0, .46))
        finish(f't{k:02d}', bm, pine_m); k += 1
    for v in range(3):
        # a larch in winter: bare, its boughs level and turned up at the tips, so many thin twigs that
        # from afar it is a brown haze about its trunk, not a pole
        rng = np.random.default_rng(300 + v); bm = bmesh.new()
        R = rng.uniform(.18, .25); foot = rng.uniform(.06, .16)
        def twig(a, b, w):
            """two crossed slivers from a to b, w wide at the root and a point at the tip"""
            d = b - a; q = np.cross(d, [0, 0, 1.]); q /= max(np.linalg.norm(q), 1e-9); q2 = np.cross(q, d); q2 /= max(np.linalg.norm(q2), 1e-9)
            for e in (q, q2): bm.faces.new([bm.verts.new(c) for c in (a - e * w / 2, a + e * w / 2, b)])
        for _ in range(150):
            t = rng.random() ** 1.15; z = foot + (.97 - foot) * t; a = rng.uniform(0, 2 * math.pi)
            L = (R * (1 - t) ** .75 + .012) * rng.uniform(.6, 1.2); d = np.array([math.cos(a), math.sin(a), 0.]); side = np.array([-d[1], d[0], 0.])
            root = np.array([0, 0, z]); mid = root + d * L * .55 + np.array([0, 0, -.06 * L]); tip = root + d * L + np.array([0, 0, .1 * L])
            twig(root, mid, .006); twig(mid - (mid - root) * .15, tip, .005)
            for f in np.linspace(.15, .95, 8):
                c = root + (mid - root) * f / .55 if f < .55 else mid + (tip - mid) * (f - .55) / .45
                for sg in (-1, 1): twig(c, c + (d * .6 + side * sg * rng.uniform(.5, 1.) + np.array([0, 0, rng.uniform(-.5, .25)])) * L * .38 * rng.uniform(.6, 1.3) * (1.1 - f * .5), .0042)
        finish(f't{k:02d}', bm, larch_m); k += 1
    firs(col)
    return col

def fir_material():
    """the scanned firs' twigs (blender/firs.py), and on those that lie level the snow in pads wider than the
    needles under it, clump by clump, the green showing between"""
    mat = bpy.data.materials.new('fir-twigs'); nt = nodes(mat)
    u = new(nt, 'ShaderNodeUVMap'); u.uv_map = 'twig'
    t, p = (new(nt, 'ShaderNodeTexImage') for _ in range(2))
    for x, n in ((t, 'fir_tree_01_twig.png'), (p, 'fir_tree_01_pad.png')): x.image = image(os.path.join(A.tex, 'ph', n), x is t); link(nt, u.outputs[0], x.inputs['Vector'])
    geo = new(nt, 'ShaderNodeNewGeometry'); oi = new(nt, 'ShaderNodeObjectInfo')
    up = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, geo.outputs['True Normal'], up.inputs[0])
    noise = new(nt, 'ShaderNodeTexNoise'); noise.inputs['Scale'].default_value = 1.6; noise.inputs['Detail'].default_value = 3.; link(nt, geo.outputs['Position'], noise.inputs['Vector'])
    s = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP')
    link(nt, math_node(nt, 'ADD', math_node(nt, 'ABSOLUTE', up.outputs[2]), math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', noise.outputs['Factor'], .5), 1.6)), s.inputs['Value'])
    lo = .42 - (.18 if A.tsnow else 0.); s.inputs['From Min'].default_value = lo; s.inputs['From Max'].default_value = lo + .16
    snow = math_node(nt, 'MULTIPLY', s.outputs['Result'], p.outputs['Color'])
    tint = new(nt, 'ShaderNodeHueSaturation'); link(nt, t.outputs['Color'], tint.inputs['Color']); link(nt, math_node(nt, 'ADD', .5, math_node(nt, 'MULTIPLY', oi.outputs['Random'], .35)), tint.inputs['Value'])
    nb = new(nt, 'ShaderNodeBsdfPrincipled'); link(nt, tint.outputs['Color'], nb.inputs['Base Color']); nb.inputs['Roughness'].default_value = .75
    mix = new(nt, 'ShaderNodeMixShader'); link(nt, math_node(nt, 'GREATER_THAN', snow, .35), mix.inputs[0]); link(nt, nb.outputs[0], mix.inputs[1]); link(nt, snow_bsdf(nt).outputs[0], mix.inputs[2])
    out = air(nt, mix.outputs[0])
    # cut out after the air: what is not there takes none of its light either
    cut = new(nt, 'ShaderNodeMixShader', name='cut'); link(nt, math_node(nt, 'GREATER_THAN', math_node(nt, 'MAXIMUM', t.outputs['Alpha'], snow), .35), cut.inputs[0])
    link(nt, new(nt, 'ShaderNodeBsdfTransparent').outputs[0], cut.inputs[1]); link(nt, out.inputs['Surface'].links[0].from_socket, cut.inputs[2]); link(nt, cut.outputs[0], out.inputs['Surface'])
    return mat

def firs(col):
    """the three scanned firs, after the other kinds in their collection"""
    F = np.load(os.path.join(A.tex, 'ph', 'fir_tree_01.npz')); bark = bpy.data.materials.new('fir-bark'); nt = nodes(bark)
    b = new(nt, 'ShaderNodeBsdfPrincipled'); b.inputs['Base Color'].default_value = (.045, .032, .024, 1); b.inputs['Roughness'].default_value = .9; air(nt, b.outputs[0])
    twigs = fir_material()
    for k in 'abc':
        t = F[k + 't']; ob = mesh('u-fir-' + k, F[k + 'v'].astype(np.float32), t.ravel(), np.full(len(t), 3)); me = ob.data
        me.uv_layers.new(name='twig').data.foreach_set('uv', F[k + 'u'][t.ravel()].ravel())
        me.materials.append(bark); me.materials.append(twigs); me.polygons.foreach_set('material_index', F[k + 'm'].astype(np.int32))
        bpy.context.scene.collection.objects.unlink(ob); col.objects.link(ob)

def leaf_material(name, colour, through=.35):
    """leaves and reeds: a shade apart from one plant to the next, the sun coming through them"""
    mat = bpy.data.materials.new(name); nt = nodes(mat); oi = new(nt, 'ShaderNodeObjectInfo')
    tint = new(nt, 'ShaderNodeHueSaturation'); tint.inputs['Color'].default_value = (*colour, 1)
    link(nt, math_node(nt, 'ADD', .48, math_node(nt, 'MULTIPLY', oi.outputs['Random'], .035)), tint.inputs['Hue'])
    link(nt, math_node(nt, 'ADD', .7, math_node(nt, 'MULTIPLY', oi.outputs['Random'], .6)), tint.inputs['Value'])
    d = new(nt, 'ShaderNodeBsdfPrincipled'); link(nt, tint.outputs['Color'], d.inputs['Base Color']); d.inputs['Roughness'].default_value = .55
    t = new(nt, 'ShaderNodeBsdfTranslucent'); link(nt, tint.outputs['Color'], t.inputs['Color'])
    mix = new(nt, 'ShaderNodeMixShader'); mix.inputs[0].default_value = through
    link(nt, d.outputs[0], mix.inputs[1]); link(nt, t.outputs[0], mix.inputs[2]); air(nt, mix.outputs[0])
    return mat

STRANDS = 3   # the parts a clump's stems are told into, to sway each on its own, for each half of the stand by distance

def told(nt, shader, now):
    """shader, but to the camera and the mirror clear on every strand but the one now says (0: none is); it still
    shades the rest"""
    at = new(nt, 'ShaderNodeAttribute'); at.attribute_name = 'strand'; lp = new(nt, 'ShaderNodeLightPath')
    want = new(nt, 'ShaderNodeValue'); want.name = 'now'; want.outputs[0].default_value = now
    seen = math_node(nt, 'MAXIMUM', lp.outputs['Is Camera Ray'], lp.outputs['Is Glossy Ray'])
    # what has no strand, the water, is always there
    other = math_node(nt, 'MULTIPLY', math_node(nt, 'GREATER_THAN', at.outputs['Fac'], .5), math_node(nt, 'GREATER_THAN', math_node(nt, 'ABSOLUTE', math_node(nt, 'SUBTRACT', at.outputs['Fac'], want.outputs[0])), .5))
    mix = new(nt, 'ShaderNodeMixShader'); clear = new(nt, 'ShaderNodeBsdfTransparent')
    link(nt, math_node(nt, 'MULTIPLY', seen, other), mix.inputs[0]); link(nt, shader, mix.inputs[1]); link(nt, clear.outputs[0], mix.inputs[2]); return mix.outputs[0]

def quads(name, col, parts):
    """an object of flat four-cornered leaves: parts of (N, 4, 3) corners and their material"""
    v = np.concatenate([p for p, _ in parts]).reshape(-1, 3); n = len(v) // 4
    ob = mesh(name, v, np.arange(4 * n), np.full(n, 4))
    bpy.context.scene.collection.objects.unlink(ob); col.objects.link(ob)
    for _, m in parts: ob.data.materials.append(m)
    ob.data.polygons.foreach_set('material_index', np.concatenate([np.full(len(p), k) for k, (p, _) in enumerate(parts)]).astype(np.int32))

def plain_kinds():
    """a plain's trees a metre tall: four poplars, narrow columns, and four broad crowns, willows and
    apricots, each of a few thousand leaf sprays in lumps with the sky between them"""
    col = bpy.data.collections.new('plain-kinds'); bark = tree_material('bark', (.09, .07, .05), bare=True)
    greens = leaf_material('poplar', (.085, .15, .04)), leaf_material('willow', (.11, .17, .05))
    for v in range(8):
        rng = np.random.default_rng(400 + v); broad = v >= 4
        lumps = 34 if broad else 30; t = rng.random(lumps)
        z = .3 + .62 * t if broad else .12 + .8 * t
        R = (.36 * np.sqrt(np.clip(1 - ((z - .58) / .42) ** 2, .02, 1)) if broad else .1 * np.sqrt(np.clip(1 - ((z - .45) / .56) ** 2, .02, 1)))
        a = rng.uniform(0, 2 * math.pi, lumps); q = R * np.sqrt(rng.random(lumps)) * (.85 if broad else .5)
        c = np.stack([q * np.cos(a), q * np.sin(a), z], 1); size = (.1 if broad else .06) * rng.uniform(.7, 1.2, lumps)
        n = 4200; k = rng.integers(0, lumps, n); d = rng.normal(size=(n, 3)); d /= np.linalg.norm(d, axis=1)[:, None]
        p = c[k] + d * (size[k] * rng.random(n) ** .35)[:, None] * ((1, 1, .85) if broad else (1, 1, 1.7))
        # a spray looks outwards, more or less
        nrm = d + rng.normal(0, .5, (n, 3)); nrm /= np.linalg.norm(nrm, axis=1)[:, None]
        u = np.cross(nrm, rng.normal(size=(n, 3))); u /= np.linalg.norm(u, axis=1)[:, None]; w = np.cross(nrm, u)
        s = (.016 if broad else .012) * rng.uniform(.6, 1.3, n)[:, None]
        leaves = np.stack([p - u * s, p - w * s * .6, p + u * s, p + w * s * .6], 1)
        h = .55 if broad else .85; b = []
        for e in range(5):
            f, g = 2 * math.pi * e / 5, 2 * math.pi * (e + 1) / 5; r0, r1 = .022, .006
            b.append([(r0 * math.cos(f), r0 * math.sin(f), 0), (r0 * math.cos(g), r0 * math.sin(g), 0), (r1 * math.cos(g), r1 * math.sin(g), h), (r1 * math.cos(f), r1 * math.sin(f), h)])
        quads(f'p{v:02d}', col, [(leaves, greens[broad]), (np.array(b), bark)])
    return col

def reed_kinds():
    """clumps of reeds a metre tall and half that across, five green, five dry and five of a few dry stems far
    apart: stems, broad leaves bending over with the wind and, on one in three, last year's plume"""
    col = bpy.data.collections.new('reed-kinds')
    green, dry, plume = leaf_material('reed', (.17, .25, .05), .45), leaf_material('reed-dry', (.55, .42, .23), .3), leaf_material('plume', (.44, .25, .1), .4)
    for v in range(15):
        last = v >= 5; few = v >= 10   # last year's: bare straw, the leaves gone
        rng = np.random.default_rng(500 + v); parts = {0: [], 1: [], 2: []}; strand = {0: [], 1: [], 2: []}; now = 1
        def blade(root, to, bend, w, m, n=5, stem=False):
            """a strip from root along to, its tip pulled over by bend, w to either side at its foot. A stem is two
            crossed: one strip seen edge on was thinner than a pixel, and the depth map lost it in places"""
            t = np.linspace(0, 1, n + 1)[:, None]; c = root + to * t + bend * t ** 2.2
            side = np.cross(to, rng.normal(size=3)); side /= np.linalg.norm(side)
            for s in (side, np.cross(to, side) / np.linalg.norm(to)) if stem else (side,):
                q = s * w * (1 - t ** 2 * (.4 if stem else .9))
                for i in range(n): parts[m].append([c[i] - q[i], c[i] + q[i], c[i + 1] + q[i + 1], c[i + 1] - q[i + 1]]); strand[m].append(now)
        for k in range(18 if few else 26):
            now = 1 + k % STRANDS
            a, q = rng.uniform(0, 2 * math.pi), .24 * (4. if few else 1.) * math.sqrt(rng.random()); root = np.array([q * math.cos(a), q * math.sin(a), 0.])
            H = rng.uniform(.25 if few else .65, 1.); lean = np.array([rng.normal(.02 if last else .14, .13 if few else .05), rng.normal(0, .13 if few else .05), H]); old = last or rng.random() < .24
            blade(root, lean, np.array([.02 if last else .12, 0, 0]), .0055 if few else .003, int(old), stem=True)
            for t in np.arange(.2, .97, .13) if not last else (.4, .7):
                f = rng.uniform(0, 2 * math.pi); L = rng.uniform(.2, .38) if not last else .08
                blade(root + lean * t, np.array([L * .5 * math.cos(f) + (.02 if last else .13), L * .6 * math.sin(f), L * .8]), np.array([.14, 0, -L * .6]), .0115 if not last else .006, int(old or rng.random() < .08), 4)
            if rng.random() < (.12 if last else .3):
                top = root + lean + np.array([.02 if last else .12, 0, 0])
                # a brush hanging to the side the wind blows
                for q in rng.random(26): blade(top + (.01 * q, 0, -.13 * q), np.array([rng.normal(.022, .014), rng.normal(0, .014), .075 - .03 * q]), np.array([.035, 0, -.035]), .0042, 2, 2)
        quads(f'r{v:02d}', col, [(np.array(parts[m]), mm) for m, mm in enumerate((green, dry, plume)) if parts[m]])
        col.objects[f'r{v:02d}'].data.attributes.new('strand', 'FLOAT', 'FACE').data.foreach_set('value', np.array(sum((strand[m] for m in range(3)), []), np.float32))
    return col

def tree_kind(T, i, sunny):
    """the kind of each tree: on the slopes that face the sun nearly all larches, bare in the winter, a spruce
    here and there; on the shaded ones some 28 in a hundred. Stone pines for up to one in four
    from 1800 m up to 2200, the rest spruce, the near ones scanned firs. I: the trees' numbers"""
    k = (np.sin(i * 12.9898 + 4.1) * 43758.5453) % 1; s = (np.sin(i * 78.233 + 1.3) * 24634.6345) % 1
    alt = T[:, 1]; x, z = T[:, 0], T[:, 2]
    larch = .28 + .65 * np.clip(1.5 * sunny, 0, 1)
    pine = k > 1 - .25 * np.clip((alt - 1800) / 400, 0, 1) * (1 - sunny)
    near = np.hypot(x - EYE[0], z - EYE[2]) < 900
    return np.where(k < larch, 9, np.where(near, 12, np.where(pine, 6, 0))) + (s * np.where((k >= larch) & ~near & ~pine, 6, 3)).astype(int)

def lie(T, cell=40.):
    """how steep the ground is under each tree, metres a metre, and how far it faces the winter's sun, 0..1:
    from the trees' own feet, averaged over cells of so many metres"""
    j, i = ((T[:, k] - T[:, k].min()) // cell for k in (2, 0)); j, i = j.astype(int) + 1, i.astype(int) + 1
    n = np.zeros((j.max() + 2, i.max() + 2)); y = n.copy(); np.add.at(n, (j, i), 1); np.add.at(y, (j, i), T[:, 1])
    y = np.where(n > 0, y / np.maximum(n, 1), np.nan)
    def across(a, b):
        d = np.stack([(a - b) / (2 * cell), (a - y) / cell, (y - b) / cell]); d[1:][:, ~np.isnan(d[0])] = np.nan
        ok = ~np.isnan(d); return np.where(ok, d, 0).sum(0) / np.maximum(ok.sum(0), 1)
    gx = across(np.roll(y, -1, 1), np.roll(y, 1, 1))[j, i]; gz = across(np.roll(y, -1, 0), np.roll(y, 1, 0))[j, i]
    # downhill to the south (z grows southwards) and the east
    steep = np.hypot(gx, gz); return steep, np.clip(.5 - 1.6 * (gz * .7 + gx * .7), 0, 1)

# ---- the scene

def clear():
    for c in (bpy.data.objects, bpy.data.meshes, bpy.data.materials, bpy.data.cameras, bpy.data.lights):
        for x in list(c): c.remove(x)

def smooth(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1); return t * t * (3 - 2 * t)

def horizon(k=1):
    """how high the ground seen so far stands along each ray of the view's grid, at each of its rings,
    as a slope: from the camera, and from its image under the lake, which sees what the lake mirrors.
    What stands lower is out of sight"""
    r, y = P['fine_r'][::k].astype(np.float64)[:, None], P['fine_y'][::k, ::k].astype(np.float64)
    g = np.where(np.isnan(y), -np.inf, (y - EYE[1]) / r)
    out = [(EYE[1], np.maximum.accumulate(g, 0))]
    if 'fine_sheet' in P and not np.isnan(P['fine_sheet']).all():
        sheet, above = P['fine_sheet'][::k, ::k], P['fine_above'][::k, ::k]
        L = float(np.nanmedian(sheet[np.nonzero(~np.isnan(sheet).all(1))[0][0]]))
        # the camera's own shore and the lake's bed hide nothing from the mirror
        wet = ~np.isnan(sheet) & (above < 0); past = np.maximum.accumulate(wet, 0) & ~wet
        g = np.where(np.isnan(y) | ~past, -np.inf, (y - (2 * L - EYE[1])) / r)
        out.append((2 * L - EYE[1], np.maximum.accumulate(g, 0)))
    return out

SIGHT = 2 * math.radians(float(P['fov'])) / float(P['h'])   # two pixels of slack, as a slope

def in_sight(k):
    """which points of the view's grid the camera or the lake's mirror sees"""
    r, y = P['fine_r'][::k].astype(np.float64)[:, None], P['fine_y'][::k, ::k].astype(np.float64)
    s = np.zeros(y.shape, bool)
    for eye, top in horizon(k): s |= np.isfinite(top) & ((y - eye) / r >= top - SIGHT)
    return s

def widen(m, down, across):
    """the mask m grown by so many cells each way (Blender's own Python has no scipy)"""
    for ax, n in ((0, down), (1, across)):
        c = np.cumsum(np.pad(m.astype(np.int32), [(n + 1, n) if i == ax else (0, 0) for i in (0, 1)]), ax)
        m = np.take(c, range(2 * n + 1, c.shape[ax]), ax) > np.take(c, range(c.shape[ax] - 2 * n - 1), ax)
    return m

def ground():
    make = glacier_material if A.ice else ground_material
    mat = make()
    k = A.thin
    r, a, y = P['fine_r'][::k].astype(np.float64), P['fine_a'][::k].astype(np.float64), P['fine_y'][::k, ::k]
    # how level the ground lies, 1 flat to 0 a wall
    lie = lambda r, a, y: 1 / np.sqrt(1 + np.gradient(y, r, axis=0) ** 2 + (np.gradient(y, a, axis=1) / r[:, None]) ** 2)
    above = P['fine_above'][::k, ::k] if 'fine_above' in P else np.full(y.shape, 99., np.float32)
    # wet a hand or two over the water, darker there than the stones seen down through it; bare of snow at the very edge
    attrs = dict(wet=smooth(.35, .03, above) * (1 - smooth(-.02, -.3, above) if A.flour else 1.), bare=smooth(.12, .02, above), sunk=smooth(-.03, -.2, above))
    if A.ice: attrs['lie'] = np.nan_to_num(lie(r, a, y), nan=1.)
    if 'fine_dip' in P: attrs['dip'] = P['fine_dip'][::k, ::k]
    # near: diced to the pixel and displaced by the scanned relief; one row shared with the rest
    n = min(int(np.searchsorted(r, NEAR_R)), len(r) - 1)
    # from the first ring the camera sees: the ground just under it is out of the frame but so near
    # that each of its cells came out at the most the dicing gives, gigabytes of it
    t = np.asarray(P['target'], np.float64) - EYE
    pitch = math.atan2(t[1], math.hypot(t[0], t[2]))
    vfov = 2 * math.atan(math.tan(math.radians(float(P['fov'])) / 2) * float(P['h']) / float(P['w']))
    low = pitch - vfov / 2 - math.radians(1.)
    seen = np.nanmax(np.arctan2(y - EYE[1], r[:, None]), 1) > low
    n0 = min(int(np.argmax(seen[:n])) if seen[:n].any() else n, n)
    if n0 > 0:
        ob = ring_grid('under', r[:n0 + 1], a, y[:n0 + 1], {key: v[:n0 + 1] for key, v in attrs.items()}); ob.data.materials.append(mat)
    # and not the lake's bed a little under the water, out of sight through it, nor what lies behind a
    # rise, but for the metre by its edge that the displaced relief may lift into sight
    s = in_sight(k)
    ab = above[n0:n + 1]; far_down = -1.6 if A.flour else -.4
    deep = (ab[:-1, :-1] < far_down) & (ab[1:, :-1] < far_down) & (ab[:-1, 1:] < far_down) & (ab[1:, 1:] < far_down)
    out = max(2, int(1. / np.median(np.diff(r[n0:n + 1])))); lit = widen(s[n0:n + 1], out, 4)
    deep |= ~(lit[:-1, :-1] | lit[1:, :-1] | lit[:-1, 1:] | lit[1:, 1:])
    sub_attrs = {key: v[n0:n + 1] for key, v in attrs.items()}
    if deep.any():
        ob = ring_grid('bed', r[n0:n + 1], a, y[n0:n + 1], sub_attrs, faces=deep); ob.data.materials.append(mat)
    near = ring_grid('near', r[n0:n + 1], a, y[n0:n + 1], sub_attrs, faces=~deep)
    print('near ground', round(float((~deep).mean()), 3), 'diced; from', round(float(r[n0]), 1), 'm to', round(float(r[n]), 1), 'm')
    near.data.materials.append(make(near=True))
    sub = near.modifiers.new('dice', 'SUBSURF'); sub.subdivision_type = 'SIMPLE'; sub.use_adaptive_subdivision = True
    sub.adaptive_pixel_size = A.dice
    # farther off nine tenths of the ground are behind some ridge, and filled the card: there it only
    # casts its shadow, and has every fourth ray and ring
    if A.ice:
        # diced to the pixel too: every third ray and ring are as close as the survey's own texels, and a
        # ninth of the memory
        r, a, y, s = r[n::3], a[::3], y[n::3, ::3], s[n::3, ::3]; attrs = {key: v[n::3, ::3] for key, v in attrs.items()}; n = 0
    b = 4; R, C = ((m - 1) // b for m in y[n:].shape)
    s = s[n:]; keep = np.zeros((R, C), bool)
    for i in range(b + 1):
        for j in range(b + 1): keep |= s[i:i + R * b:b, j:j + C * b:b][:R, :C]
    keep = widen(keep, 2, 2)
    faces = np.ones((len(r) - n - 1, len(a) - 1), bool); faces[:R * b, :C * b] = keep.repeat(b, 0).repeat(b, 1)
    ob = ring_grid('fine', r[n:], a, y[n:], {key: v[n:] for key, v in attrs.items()}, faces=faces); ob.data.materials.append(mat)
    if A.ice:
        sub = ob.modifiers.new('dice', 'SUBSURF'); sub.subdivision_type = 'SIMPLE'; sub.use_adaptive_subdivision = True; sub.adaptive_pixel_size = A.dice
    cut = (slice(n, n + R * b + 1, b), slice(0, C * b + 1, b))
    ob = ring_grid('hidden', r[cut[0]], a[cut[1]], y[cut], {key: v[cut] for key, v in attrs.items()}, faces=~keep); ob.data.materials.append(mat)
    print('ground in sight', round(float(keep.mean()), 3))
    ob = ring_grid('wide', P['wide_r'].astype(np.float64), P['wide_a'].astype(np.float64), P['wide_y'], dict(lie=np.nan_to_num(lie(P['wide_r'], P['wide_a'], P['wide_y']), nan=1.)) if A.ice else {}); ob.data.materials.append(mat)
    water(); boulders()

def boulder_material(tex, dry=False):
    """a scanned rock's own colour (tex) taken to the grey of the gneiss round the lake, the snow that
    stays on its top, and its foot dark and glossy where the lake wets it (the object's 'water_z':
    the water's level)"""
    mat = bpy.data.materials.new('boulder'); nt = nodes(mat)
    geo = new(nt, 'ShaderNodeNewGeometry'); pos = geo.outputs['Position']
    t = new(nt, 'ShaderNodeTexImage'); t.image = image(tex)
    uv = new(nt, 'ShaderNodeUVMap'); uv.uv_map = 'uv'; link(nt, uv.outputs[0], t.inputs['Vector'])
    oi = new(nt, 'ShaderNodeObjectInfo')
    hs = new(nt, 'ShaderNodeHueSaturation'); hs.inputs['Saturation'].default_value = .3; link(nt, t.outputs['Color'], hs.inputs['Color'])
    link(nt, math_node(nt, 'ADD', .8 if A.ice else .4 if dry else .55, math_node(nt, 'MULTIPLY', oi.outputs['Random'], .5)), hs.inputs['Value'])
    rc = hs.outputs['Color']
    if A.ice:
        # a moraine's stones come from every wall the ice has passed: grey granite, sandy, a few rusty or near black
        own = math_node(nt, 'FRACT', math_node(nt, 'MULTIPLY', oi.outputs['Random'], 37.3))
        kinds = new(nt, 'ShaderNodeValToRGB'); kinds.color_ramp.interpolation = 'CONSTANT'; link(nt, own, kinds.inputs[0]); e = kinds.color_ramp.elements
        e[0].position, e[0].color = 0., (1.08, 1.04, .97, 1); e[1].position, e[1].color = .4, (.86, .88, .9, 1)
        for at, c in ((.64, (1.2, 1.02, .8, 1)), (.82, (.68, .66, .63, 1)), (.92, (1.1, .74, .5, 1)), (.96, (.48, .46, .44, 1))): e.new(at).color = c
        tint = new(nt, 'ShaderNodeMix', data_type='RGBA', blend_type='MULTIPLY'); tint.inputs['Factor'].default_value = 1.; link(nt, rc, tint.inputs['A']); link(nt, kinds.outputs[0], tint.inputs['B']); rc = tint.outputs['Result']
    rock = new(nt, 'ShaderNodeBsdfPrincipled')
    # wet up a hand or so over the water, if there is any (dry: none)
    oa = new(nt, 'ShaderNodeAttribute'); oa.attribute_type = 'OBJECT'; oa.attribute_name = 'water_z'
    sp = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, pos, sp.inputs[0])
    low = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, math_node(nt, 'SUBTRACT', sp.outputs[2], oa.outputs['Fac']), low.inputs['Value'])
    low.inputs['From Min'].default_value = .22; low.inputs['From Max'].default_value = .06
    wet = low.outputs['Result'] if not dry else 0.
    if A.flour:
        # and paler again down in the clear water, where nothing glistens
        sunk = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, math_node(nt, 'SUBTRACT', sp.outputs[2], oa.outputs['Fac']), sunk.inputs['Value'])
        for f, v in (('From Min', -.3), ('From Max', -.02), ('To Min', 0.), ('To Max', 1.)): sunk.inputs[f].default_value = v
        wet = math_node(nt, 'MULTIPLY', wet, sunk.outputs['Result'])
    link(nt, math_node(nt, 'SUBTRACT', .85, math_node(nt, 'MULTIPLY', wet, .35)), rock.inputs['Roughness'])
    dm = new(nt, 'ShaderNodeMix', data_type='RGBA', blend_type='MULTIPLY'); link(nt, math_node(nt, 'MULTIPLY', wet, .65), dm.inputs['Factor'])
    link(nt, rc, dm.inputs['A']); dm.inputs['B'].default_value = (.3, .3, .32, 1); link(nt, dm.outputs['Result'], rock.inputs['Base Color'])
    # snow on what faces up, its edge ragged, more on one rock than on another, none on the wet foot
    n = new(nt, 'ShaderNodeTexNoise'); n.inputs['Scale'].default_value = 3.; link(nt, pos, n.inputs['Vector'])
    sn = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, geo.outputs['Normal'], sn.inputs[0])
    up = math_node(nt, 'ADD', sn.outputs[2], math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', n.outputs['Factor'], .5), .6))
    up = math_node(nt, 'ADD', up, math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', oi.outputs['Random'], .5), .3))
    cap = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, up, cap.inputs['Value'])
    cap.inputs['From Min'].default_value = .42; cap.inputs['From Max'].default_value = .6
    hold = math_node(nt, 'MULTIPLY', cap.outputs['Result'], math_node(nt, 'SUBTRACT', 1., wet))
    if A.ice: air(nt, rock.outputs[0]); return mat   # a summer's: no snow on them
    mix = new(nt, 'ShaderNodeMixShader'); link(nt, hold, mix.inputs[0])
    link(nt, rock.outputs[0], mix.inputs[1]); link(nt, snow_bsdf(nt).outputs[0], mix.inputs[2])
    air(nt, mix.outputs[0])
    return mat

def rocks(dry=False):
    """the scanned rocks (blender/tex/rocks), a metre across, each in its own material"""
    kinds = []
    for f in sorted(glob.glob(os.path.join(A.tex, 'rocks', '*.npz'))):
        if A.ice and os.path.basename(f) == 'boulder_01.npz': continue   # ragged as lava: the ice has rounded its own
        d = np.load(f); t = d['t'].astype(np.int32)
        ob = mesh(os.path.basename(f)[:-4], d['v'].astype(np.float32), t.ravel(), np.full(len(t), 3)); me = ob.data
        bpy.data.objects.remove(ob)
        me.uv_layers.new(name='uv').data.foreach_set('uv', d['uv'].astype(np.float32).ravel())
        me.shade_smooth(); me.materials.append(boulder_material(f[:-4] + '.jpg', dry)); kinds.append(me)
    return kinds

def boulders():
    """the boulders and stones near the camera (blender/prep.py): scanned rocks (blender/tex/rocks), each
    placed many times turned and stretched, its foot sunk in the ground and the snow"""
    if 'boulders' not in P or not len(P['boulders']): return
    rng = np.random.default_rng(3); kinds = rocks()
    B = P['boulders']
    for x, y, z, size, above, scan, turn in B:
        ob = bpy.data.objects.new('boulder', kinds[int(scan) if scan >= 0 else rng.integers(len(kinds))]); bpy.context.scene.collection.objects.link(ob)
        ob.location = Vector(local(np.float64(x), np.float64(y) - .12 * size, np.float64(z)).tolist())
        ob.rotation_euler = (rng.normal(0, .25), rng.normal(0, .25), rng.uniform(0, 2 * math.pi))
        ob.scale = (size * rng.uniform(.8, 1.2), size * rng.uniform(.8, 1.2), size * rng.uniform(.8, 1.3))
        if scan >= 0:
            # one set by hand stands as it was scanned
            ob.rotation_euler = (0., 0., math.radians(turn)); ob.scale = (size,) * 3; ob.location.z += .12 * size
        if A.dusted and scan < 0:
            # the slabs the ice has left lie flat and broad, and few of them are round
            ob.scale = (ob.scale[0] * rng.uniform(1., 2.2), ob.scale[1] * rng.uniform(1., 1.5), ob.scale[2] * rng.uniform(.5, .9))
        ob['water_z'] = float(y - above - EYE[1]) if above < 90 else -1e4
    print('boulders', len(B))

# a little more of a mirror than water is (1.33): a photographer brings the reflection up to the scene over
# it with a graduated filter. Much more, and it drowned the water's own colour
WATER_IOR = 1.5
# how much of its colour a thing loses to the eye by the moon, and the grey it sees instead
MOON_GREY, MOON_TINT = .7, (.72, .95, 1.45)

def water_material():
    """a still lake: the mirror, and under it the water's own colour (--water), cloudier in some places than
    in others, and the bed's stones as far out from the shore as the water is clear"""
    *own, clear = (float(c) for c in A.water.split(','))
    mat = bpy.data.materials.new('water'); nt = nodes(mat)
    geo = new(nt, 'ShaderNodeNewGeometry'); pos = geo.outputs['Position']
    sa = new(nt, 'ShaderNodeAttribute'); sa.attribute_name = 'shore'; shore = sa.outputs['Fac']
    # a perfect mirror: the ripples are the phone's, live, and would come twice
    b = new(nt, 'ShaderNodeBsdfPrincipled'); b.inputs['Roughness'].default_value = 0.
    b.inputs['IOR'].default_value = WATER_IOR
    n = new(nt, 'ShaderNodeTexNoise'); n.inputs['Scale'].default_value = .02; n.inputs['Detail'].default_value = 5.; link(nt, pos, n.inputs['Vector'])
    cloud = new(nt, 'ShaderNodeMapRange'); link(nt, n.outputs['Factor'], cloud.inputs['Value'])
    for f, c in (('From Min', .35), ('From Max', .65), ('To Min', .75), ('To Max', 1.25)): cloud.inputs[f].default_value = c
    # wet stones; the water takes the red out of their light first
    bed = new(nt, 'ShaderNodeMix', data_type='RGBA', blend_type='MULTIPLY'); bed.inputs['Factor'].default_value = 1.
    link(nt, scanned(nt, pos, 'river_small_rocks_diff_2k.jpg', 2.9), bed.inputs['A'])
    left = new(nt, 'ShaderNodeCombineColor')
    for k, by in enumerate((1.1, 1., 1.3) if A.dusted else (2.2, 1., 1.1)): link(nt, math_node(nt, 'EXPONENT', math_node(nt, 'MULTIPLY', shore, -by / clear)), left.inputs[k])
    link(nt, left.outputs[0], bed.inputs['B'])
    body = vmath(nt, 'MULTIPLY', tuple(own), cloud.outputs['Result'])
    colour = vmath(nt, 'ADD', body, bed.outputs['Result'])
    if A.dusted:
        # the lake is a metre or two deep where one stands by it: looked down into, its bed of slabs and brown
        # silt shows, less and less the flatter the look
        seen = math_node(nt, 'EXPONENT', math_node(nt, 'DIVIDE', vmath(nt, 'LENGTH', pos), -7.))
        slabs = vmath(nt, 'MULTIPLY', scanned(nt, pos, 'gray_rocks_diff_2k.jpg', 3.4, proj='FLAT'), (.72, .56, .36))
        pn = new(nt, 'ShaderNodeTexNoise'); pn.inputs['Scale'].default_value = .25; pn.inputs['Detail'].default_value = 5.; link(nt, pos, pn.inputs['Vector'])
        part = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, pn.outputs['Factor'], part.inputs['Value'])
        part.inputs['From Min'].default_value = .34; part.inputs['From Max'].default_value = .54
        silt = new(nt, 'ShaderNodeMix', data_type='RGBA'); link(nt, part.outputs['Result'], silt.inputs['Factor'])
        silt.inputs['B'].default_value = (.11, .083, .047, 1); link(nt, slabs, silt.inputs['A'])
        sn = vmath(nt, 'SCALE', silt.outputs['Result']); link(nt, seen, sn.node.inputs['Scale']); colour = vmath(nt, 'ADD', colour, sn)
    if A.sunel < -6 and not (A.snowline or A.ice):
        # a summer's whole frame is by_moon's (tone); of a winter's only the water has a colour to lose
        grey = new(nt, 'ShaderNodeRGBToBW'); link(nt, colour, grey.inputs[0])
        eye = new(nt, 'ShaderNodeMix', data_type='RGBA'); eye.inputs['Factor'].default_value = MOON_GREY
        link(nt, colour, eye.inputs['A']); link(nt, vmath(nt, 'MULTIPLY', grey.outputs[0], MOON_TINT), eye.inputs['B']); colour = eye.outputs['Result']
    link(nt, colour, b.inputs['Base Color'])
    air(nt, b.outputs[0])
    return mat

def flour_material():
    """a glacier's lake: blue green from the rock ground fine in it, milkier where a stream or the wind
    brings that up, clear to its stones at the very shore; and no mirror, for the wind is hardly ever
    still there. The wavelets too small to see draw the reflection down in streaks, more in the gusts'
    patches and less in the slicks between, and let the water's own colour through"""
    mat = bpy.data.materials.new('water'); nt = nodes(mat)
    geo = new(nt, 'ShaderNodeNewGeometry'); pos = geo.outputs['Position']
    sa = new(nt, 'ShaderNodeAttribute'); sa.attribute_name = 'shore'; shore = sa.outputs['Fac']
    def noise(scale, detail, stretch=(1., 1., 1.), turn=0., rough=.55):
        mp = new(nt, 'ShaderNodeMapping'); mp.inputs['Scale'].default_value = stretch; mp.inputs['Rotation'].default_value[2] = turn; link(nt, pos, mp.inputs['Vector'])
        n = new(nt, 'ShaderNodeTexNoise'); n.inputs['Scale'].default_value = scale; n.inputs['Detail'].default_value = detail
        n.inputs['Roughness'].default_value = rough; link(nt, mp.outputs[0], n.inputs['Vector']); return n.outputs['Factor']
    def step(v, a, b, lo=0., hi=1.):
        r = new(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); link(nt, v, r.inputs['Value'])
        for f, c in (('From Min', a), ('From Max', b), ('To Min', lo), ('To Max', hi)): r.inputs[f].default_value = c
        return r.outputs['Result']
    def mix(f, a, b, how='MIX'):
        n = new(nt, 'ShaderNodeMix', data_type='RGBA', blend_type=how)
        for v, i in ((f, 'Factor'), (a, 'A'), (b, 'B')):
            if hasattr(v, 'node'): link(nt, v, n.inputs[i])
            else: n.inputs[i].default_value = v if i == 'Factor' else (*v, 1)
        return n.outputs['Result']
    mul = lambda a, b: math_node(nt, 'MULTIPLY', a, b)
    add = lambda a, b: math_node(nt, 'ADD', a, b)
    fade = lambda by: math_node(nt, 'EXPONENT', mul(shore, -by))
    # with the sun low the lake lies in shade under a bright sky, and its own colour, which the eye still
    # finds there, drowned in the mirror: brought up, and the mirror down
    # but by the moon there is next to no colour to find
    dusk = max(0., 1. - max(A.sunel, 0.) / 8.); moon = min(1., max(0., (-3. - A.sunel) / 9.)); dusk *= 1. - moon; r, g, b_ = (float(c) * (1 + 1.2 * dusk) for c in A.flour.split(','))
    # deep and blue in the middle, greener and paler to the shore, milky in long plumes off the glacier's end
    body = mix(step(noise(.009, 5., rough=.6), .36, .64), (r * .4, g * .6, b_ * .78), (r * .9, g * 1.1, b_ * 1.08))
    body = mix(mul(step(noise(.022, 7., (1., .3, 1.), .5, .62), .5, .7), .5), body, (r * 3., g * 1.6, b_ * 1.4))
    body = mix(fade(.11), body, (r * 3.2, g * 1.25, b_ * .85))
    b = new(nt, 'ShaderNodeBsdfPrincipled'); b.inputs['IOR'].default_value = 1.42 - .12 * dusk; link(nt, body, b.inputs['Base Color'])
    # the gusts' patches, lying along the shore across the wind, and slicks; calm close in under the bank
    gust = mul(step(noise(.02, 6., (1., .35, 1.), 1.2, .62), .38, .64), step(shore, 0., 14., .25, 1.))
    link(nt, add(.08, mul(gust, .13 if not A.waves else .02)), b.inputs['Roughness'])
    if A.waves:
        # wind waves: short crests, a hand to a few feet from one to the next, bent and broken
        h = 0.
        for size, high, turn in ((1.9, .16, 1.15), (.75, .085, 1.42), (.3, .034, .95)):
            h = add(h, mul(noise(1 / size, 2., (1., .33, 1.), turn, .5), high))
        bump = new(nt, 'ShaderNodeBump'); bump.inputs['Strength'].default_value = 1.; bump.inputs['Distance'].default_value = 1.
        link(nt, mul(mul(h, add(.3, mul(gust, .7))), 2.6 * A.waves), bump.inputs['Height']); link(nt, bump.outputs['Normal'], b.inputs['Normal'])
    # far off the lake is seen edge on, all mirror were it flat; but what shows of waves are the sides
    # turned to the eye, and through those its own colour
    own = new(nt, 'ShaderNodeBsdfDiffuse'); link(nt, body, own.inputs['Color'])
    ms = new(nt, 'ShaderNodeMixShader'); link(nt, step(vmath(nt, 'LENGTH', pos), 25., 160., .16 - .16 * moon, .5 - .44 * moon), ms.inputs[0]); link(nt, b.outputs[0], ms.inputs[1]); link(nt, own.outputs[0], ms.inputs[2])
    # by the shore it is clear down to the stones of the bed, which lie there as they do on the beach: the red
    # goes from them first, then the green. The photographer has turned some of the mirror away there
    left = new(nt, 'ShaderNodeCombineColor')
    for k, by in enumerate((.1, .035, .04)): link(nt, mul(fade(by), (.9, 1., .97)[k]), left.inputs[k])
    down = new(nt, 'ShaderNodeBsdfTransparent'); link(nt, left.outputs[0], down.inputs['Color'])
    top = new(nt, 'ShaderNodeBsdfGlossy'); link(nt, b.inputs['Roughness'].links[0].from_socket, top.inputs['Roughness'])
    fr = new(nt, 'ShaderNodeFresnel'); fr.inputs['IOR'].default_value = 1.16
    if A.waves:
        for n in (top, fr): link(nt, bump.outputs['Normal'], n.inputs['Normal'])
    thin = new(nt, 'ShaderNodeMixShader'); link(nt, fr.outputs[0], thin.inputs[0]); link(nt, down.outputs[0], thin.inputs[1]); link(nt, top.outputs[0], thin.inputs[2])
    seen = new(nt, 'ShaderNodeMixShader'); link(nt, step(fade(.1), .12, .85, 0., .76), seen.inputs[0]); link(nt, ms.outputs[0], seen.inputs[1]); link(nt, thin.outputs[0], seen.inputs[2])
    air(nt, seen.outputs[0])
    return mat

def water():
    """the lakes, as still water at their levels (blender/prep.py): a sheet a little past each, under
    its shore, so the water's edge is where the shore rises out of it"""
    if 'fine_sheet' not in P or np.isnan(P['fine_sheet']).all(): return
    k = A.thin
    ob = ring_grid('water', P['fine_r'][::k].astype(np.float64), P['fine_a'][::k].astype(np.float64), P['fine_sheet'][::k, ::k],
                   dict(shore=P['fine_shore'][::k, ::k]))
    ob.data.materials.append(flour_material() if A.flour else water_material()); ob['water'] = 1.

def straighten(pw, along, bw, bend=4.):
    """one direction for all the triangles of a house that face one way to within a few degrees: each had its
    own, off by the survey's noise, and one wall fell into several, each with its own ends and its own row of
    windows, cut where they met"""
    ang = np.degrees(np.arctan2(along[:, 1], along[:, 0])) % 360; out = along.copy()
    e = pw - np.roll(pw, 1, 1); area = np.linalg.norm(np.cross(e[:, 0], e[:, 1]), axis=1) + 1e-6
    order = np.lexsort((ang, bw))
    for f in np.split(order, np.nonzero(np.diff(bw[order]))[0] + 1):
        a = ang[f]; gap = np.diff(np.append(a, a[0] + 360)); cut = np.nonzero(gap > bend)[0]
        if not len(cut): continue                                  # a round tower: no walls to tell apart
        for g in np.split(np.roll(f, -(cut[-1] + 1)), np.cumsum(np.diff(np.append(cut[-1] - len(f), cut)))[:-1]):
            if (np.ptp((ang[g] - ang[g[0]] + 180) % 360) > 3 * bend): continue
            d = (along[g] * area[g][:, None]).sum(0); out[g] = d / np.linalg.norm(d)
    return out

def wall_planes(pw, along, bw):
    """each wall triangle's wall: same house, same facing, and in line, the offsets clustered with
    a gap of 40 cm between walls; rounded to a grid instead, the survey's few centimetres of noise
    split one wall in two along the grid's lines"""
    nx = np.round(along[:, 1] * 20).astype(np.int64); ny = np.round(-along[:, 0] * 20).astype(np.int64)
    off = (pw[:, :, :2].mean(1) * np.stack([along[:, 1], -along[:, 0]], 1)).sum(1)
    _, face = np.unique(np.stack([bw, nx, ny], 1), axis=0, return_inverse=True); face = face.ravel()
    order = np.lexsort((off, face))
    new = np.ones(len(order), bool)
    new[1:] = (face[order][1:] != face[order][:-1]) | (np.diff(off[order]) > .4)
    plane = np.empty(len(order), np.int64); plane[order] = np.cumsum(new) - 1
    return plane

def wall_profiles(pw, along, plane):
    """each wall plane's top, half a metre at a time along it: (start, tops) per plane. The top of
    every triangle across each half metre, from its edges: the corners alone left dips where a bin
    held only low ones of the survey's slivers"""
    al = (pw[:, :, :2] * along[:, None, :]).sum(2)
    z = pw[:, :, 2]
    b0 = np.ceil(al.min(1) / .5 - 1e-6).astype(np.int64); b1 = np.floor(al.max(1) / .5 + 1e-6).astype(np.int64)
    # a sliver between two bins still counts, at its nearer one
    thin = b1 < b0; b0[thin] = b1[thin] = np.round(al[thin].mean(1) / .5).astype(np.int64)
    n = b1 - b0 + 1
    ti = np.repeat(np.arange(len(pw)), n)
    bins = np.repeat(b0, n) + (np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n))
    x = np.clip(bins * .5, al[ti].min(1), al[ti].max(1))
    top = np.full(len(ti), -1e9)
    for e in range(3):
        a0, a1 = al[ti, e], al[ti, (e + 1) % 3]; z0, z1 = z[ti, e], z[ti, (e + 1) % 3]
        lo, hi = np.minimum(a0, a1), np.maximum(a0, a1)
        on = (x >= lo - 1e-6) & (x <= hi + 1e-6)
        w = np.where(hi - lo > 1e-6, (x - a0) / np.where(np.abs(a1 - a0) > 1e-6, a1 - a0, 1.), 0.)
        top = np.where(on, np.maximum(top, np.where(hi - lo > 1e-6, z0 + (z1 - z0) * w, np.maximum(z0, z1))), top)
    pl = plane[ti]
    prof = {}
    order = np.lexsort((bins, pl)); pl, bins, top = pl[order], bins[order], top[order]
    cut = np.nonzero(np.diff(pl))[0] + 1
    for p_, bb, tt in zip(np.split(pl, cut), np.split(bins, cut), np.split(top, cut)):
        lo = bb.min(); t = np.full(bb.max() - lo + 1, -1e9); np.maximum.at(t, bb - lo, tt)
        ok = t > -1e8; t = np.interp(np.arange(len(t)), np.nonzero(ok)[0], t[ok])
        prof[p_[0]] = (lo, t)
    return al, prof

def split_at(pw, along, bw, plane, al, cuts):
    """each wall triangle cut upright at its plane's cuts (places along it)"""
    out_p, out_a, out_b = [], [], []
    for i in range(len(pw)):
        tris = [pw[i]]
        c = cuts.get(plane[i])
        if c is not None and len(c):
            a = al[i]
            for cv in c[(c > a.min() + .05) & (c < a.max() - .05)]:
                nxt = []
                for T in tris:
                    s = (T[:, :2] * along[i]).sum(1) - cv
                    if (s > 0).all() or (s < 0).all(): nxt.append(T); continue
                    nxt += clip_tri(T, s)
                tris = nxt
        for T in tris:
            out_p.append(T); out_a.append(along[i]); out_b.append(bw[i])
    return np.array(out_p), np.array(out_a), np.array(out_b)

def window_bays(pw, along, bw, foot, pitch, tint):
    """which storeys of each bay get a window, settled here for the bay as a whole: the window and its
    shutters inside the wall's ends and wholly under its top. Asked point by point in the shader, the
    answer changed partway across a window under a gable or at a lower roof's end, and half a window
    was left. Walls whose top is not level are cut at their bays' edges, so each triangle lies in one
    bay; each gets a bit per storey (mask), and its wall's ends (amin, amax) for the shader's own
    test, which is the same all across a bay"""
    plane = wall_planes(pw, along, bw)
    al, prof = wall_profiles(pw, along, plane)
    first = {}
    for i, k in enumerate(plane): first.setdefault(k, i)
    cuts = {}
    for k, (lo, top) in prof.items():
        if np.ptp(top) < .3: continue
        b = bw[first[k]]; off = -17. * tint[b]
        a0, a1 = lo * .5, (lo + len(top) - 1) * .5
        cuts[k] = off + pitch[b] * np.arange(np.floor((a0 - off) / pitch[b]), np.ceil((a1 - off) / pitch[b]) + 1)
    pw, along, bw = split_at(pw, along, bw, plane, al, cuts)
    plane = wall_planes(pw, along, bw)
    al, prof = wall_profiles(pw, along, plane)
    mask = np.zeros(len(pw)); amin = np.zeros(len(pw)); amax = np.zeros(len(pw))
    order = np.argsort(plane, kind='stable'); bounds = np.searchsorted(plane[order], np.arange(plane.max() + 2))
    heads = np.arange(16) * 2.9 + 1. + .67 * 2.9
    for k, (lo, top) in prof.items():
        f = order[bounds[k]:bounds[k + 1]]
        xs = (lo + np.arange(len(top))) * .5
        amin[f] = xs[0]; amax[f] = xs[-1]
        for i in f:
            b = bw[i]; off = -17. * tint[b]
            bay = np.floor((al[i].mean() - off) / pitch[b])
            cu = (bay + .5) * pitch[b] + off
            span = 1.9 * (.45 + .3 * ((tint[b] * 5.) % 1.))
            sel = (xs >= cu - span) & (xs <= cu + span)
            lowest = (top[sel].min() if sel.any() else np.interp(cu, xs, top)) - foot[b]
            mask[i] = sum(1 << n for n, h in enumerate(heads) if lowest - h > .45)
    return pw, along, bw, mask, amin, amax

def clip_tri(T, s):
    """a triangle cut by the line where s (its corners' signed distances) is nought, into three"""
    pos = [T[j] for j in range(3) if s[j] >= 0]; neg = [T[j] for j in range(3) if s[j] < 0]
    sp = [s[j] for j in range(3) if s[j] >= 0]; sn_ = [s[j] for j in range(3) if s[j] < 0]
    if len(pos) == 1: (a,), (sa,), bs, ss = pos, sp, neg, sn_
    else: (a,), (sa,), bs, ss = neg, sn_, pos, sp
    p1 = a + (bs[0] - a) * (sa / (sa - ss[0])); p2 = a + (bs[1] - a) * (sa / (sa - ss[1]))
    return [np.array([a, p1, p2]), np.array([p1, bs[0], bs[1]]), np.array([p2, p1, bs[1]])]

def buildings():
    if not A.buildings: return
    B = np.load(A.buildings)
    v = local(B['v'][:, 0].astype(np.float64), B['v'][:, 1].astype(np.float64), B['v'][:, 2].astype(np.float64))
    t, roof, bid = B['t'], B['roof'], B['bid']
    # only what the view can reach: the far sheets' houses are a pixel or none
    near = np.linalg.norm(v[:, :2], axis=1) < 6000
    # and inside the view, with room for the camera's turns: from the lake Zermatt is behind a ridge
    # and out of the frame, and its houses filled the card for nothing
    tg = local(*[np.float64(c) for c in P['target']])
    off = (np.arctan2(v[:, 0], v[:, 1]) - math.atan2(tg[0], tg[1]) + math.pi) % (2 * math.pi) - math.pi
    near &= np.abs(off) < math.radians(float(P['fov']) / 2 + 15)
    keep = near[t].all(1)
    if not keep.any(): return
    t, roof, bid = t[keep], roof[keep], bid[keep]
    # each wall's corners on its own: u along it, v up from the house's foot
    walls = ~roof
    tw = t[walls]; pw = v[tw]                                   # (n, 3, 3)
    nrm = np.cross(pw[:, 1] - pw[:, 0], pw[:, 2] - pw[:, 0])
    along = np.stack([-nrm[:, 1], nrm[:, 0]], 1); along /= np.maximum(np.linalg.norm(along, axis=1, keepdims=True), 1e-9)
    # the survey winds a wall's triangles either way: each turned to face out of its house, or the
    # boards ran backwards on every other triangle of one wall, a seam along each of their edges
    bw_ = bid[walls]; nb_ = bid.max() + 1
    centre = np.zeros((nb_, 2)); cnt = np.zeros(nb_)
    np.add.at(centre, bw_, pw[:, :, :2].mean(1)); np.add.at(cnt, bw_, 1); centre /= np.maximum(cnt, 1)[:, None]
    outn = np.stack([along[:, 1], -along[:, 0]], 1)
    along[((pw[:, :, :2].mean(1) - centre[bw_]) * outn).sum(1) < 0] *= -1
    foot = np.full(bid.max() + 1, 1e9); np.minimum.at(foot, bid[walls], pw[:, :, 2].min(1))
    # each house's look by a hash of its number: its kind, mostly old logs and boards as in Zermatt
    # and render on the tall ones, its shade, its windows' spacing
    nb = bid.max() + 1; ids = np.arange(nb)
    eave = np.full(nb, 1e9); np.minimum.at(eave, bid[roof], v[t[roof]][:, :, 2].min(1)); eave -= foot
    eave = np.where(eave > 1e8, 6., eave)
    h1 = (np.sin(ids * 12.9898) * 43758.5453) % 1; h2 = (np.sin(ids * 39.3468) * 24634.6345) % 1
    h3 = (np.sin(ids * 93.9898) * 47453.5453) % 1
    tall = eave > 11
    pitch = np.where(tall, 2.6 + h2 * .8, 2.4 + h2 * 1.6)
    along = straighten(pw, along, bw_)
    pw, along, bw0, mask, amin, amax = window_bays(pw, along, bid[walls], foot, pitch, h2)
    uv = np.stack([(pw[:, :, :2] * along[:, None, :]).sum(2), pw[:, :, 2] - foot[bw0][:, None]], 2)
    me = mesh('walls', pw.reshape(-1, 3), np.arange(len(pw) * 3), np.full(len(pw), 3))
    lay = me.data.uv_layers.new(name='wall'); lay.data.foreach_set('uv', uv.reshape(-1).astype(np.float32))
    # 0 an old chalet of dark logs, 1 a new one of honey boards, 2 a big rendered house, with boards of its own
    kind = np.where(tall, np.select([h1 < .7, h1 < .8], [2, 1], 0),
                    np.where(h1 < .66, 0, 1))
    plinth = ((h3 < .85) | (kind == 2)).astype(float)                    # whitewashed, else dry laid stone
    wfrom = np.where(kind == 2, eave - 2.8, np.where(tall & (h3 % .1 > .04), 5.8, 2.9) + .3 * h2)
    dark = ((kind == 0) | ((kind == 2) & ((h2 * 19) % 1 > .5))).astype(float)
    # each wall's own top over the foot: by the lowest roof of the house, a big one with a low annex
    # had windows in its two lowest storeys and blank wall above
    bw = bw0
    plane = wall_planes(pw, along, bw)
    ptop = np.full(plane.max() + 1, -1e9); np.maximum.at(ptop, plane, pw[:, :, 2].max(1))
    wtop = ptop[plane] - foot[bw]
    # and its eave, the lowest point of its top edge: a gable's balconies went up to the ridge, through
    # the roof
    weave = wtop.copy()
    al, prof = wall_profiles(pw, along, plane)
    order = np.argsort(plane, kind='stable'); bounds = np.searchsorted(plane[order], np.arange(plane.max() + 2))
    for k, (lo, top) in prof.items():
        f = order[bounds[k]:bounds[k + 1]]
        e = top.min() - foot[bw[f[0]]]
        if len(f) > 1 and e > 2.5: weave[f] = min(e, wtop[f[0]])
    # one house, one line between its render and its boards, all round it: wall by wall it stepped,
    # a white wedge cut into the wood where the survey split a wall in two. A hotel's wooden top floor
    # under its main eave
    main = np.zeros(nb); np.maximum.at(main, bw, np.where(weave < wtop + 1e-6, weave, 0.))
    wfrom = np.where(kind == 2, np.maximum(main - 2.8, 2.9), wfrom)
    # the low ones, barns and small chalets, are boards nearly down to the ground
    wfrom = np.where((kind < 2) & (main < 7.5), 1., wfrom)
    # and that line between two storeys, never across a window
    wfrom = 1. + 2.9 * np.round((wfrom - 1.) / 2.9)
    wfrom_f = wfrom[bw]
    # most of the big houses are blocks of flats of the sixties on: the gable all boards and balconies over
    # its ground floor, the sides rendered from foot to eave; others rendered all over, boards in the gable at
    # most; the rest with a wooden top floor all round
    gable = wtop - weave > 1.2; look = (h3 * 37) % 1
    flats = (kind == 2) & (look < .6); plain = (kind == 2) & (look > .8)
    # half of them are rendered behind the balconies too, up to the gable
    wfrom_f = np.where(flats[bw], np.where(gable, np.where(look[bw] < .33, wfrom_f + 2.9, 3.9), 99.), np.where(plain[bw], wfrom_f + 2.9, wfrom_f))
    # and a balcony all along the gable on every floor
    rows = []
    for k, (lo, top) in prof.items():
        f = order[bounds[k]]; b = bw[f]
        if not (flats[b] and gable[f] and len(top) > 14): continue
        d = along[f]; at = lambda x: pw[f, 0, :2] + d * (x - pw[f, 0, :2] @ d)
        for z in np.arange(3.9, wtop[f] - 2.6, 2.9):
            # under the slopes of the roof it is as long as there is wall behind it
            on = np.nonzero(top - foot[b] > z + 2.3)[0]
            if len(on) > 8: rows.append((at((lo + on[0]) * .5 + .4), at((lo + on[-1]) * .5 - .4), np.array([d[1], -d[0]]), foot[b] + z, dark[b]))
    for name, val in (('kind', kind[bw]), ('tint', h2[bw]), ('pitch', pitch[bw]), ('plinth', plinth[bw]), ('wfrom', wfrom_f), ('amin', amin), ('amax', amax), ('mask', mask)):
        at = me.data.attributes.new(name, 'FLOAT', 'FACE'); at.data.foreach_set('value', val.astype(np.float32))
    me.data.materials.append(wall_material())
    from mathutils.bvhtree import BVHTree
    balconies(pw, bw, kind, foot, weave, np.where((plain | flats)[bw], 99., wfrom_f), dark, rows,
              BVHTree.FromPolygons([tuple(p) for p in v.astype(float)], [tuple(f) for f in t[roof].tolist()]))
    timbers(pw, along, bw, plane, prof, foot, wfrom_f, pitch, h2, dark)
    stacks = chimneys(v, t, roof, bid, kind)
    # none of a roof that runs on under another: inside the house no one sees it, but its edge stood out of
    # the wall under the gable as a bare plank
    tr = t[roof]; upper = BVHTree.FromPolygons([tuple(p) for p in v.astype(float)], [tuple(f) for f in tr.tolist()])
    c = v[tr].astype(float); inside = np.array([all(upper.ray_cast(Vector(q) + Vector((0, 0, .3)), Vector((0, 0, 1)), 6.)[0] is not None
                                                    for q in (*(k * .8 + k.mean(0) * .2), k.mean(0))) for k in c])
    tr = tr[~inside]; print(int(inside.sum()), 'hidden roof faces')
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
    # fine enough to lie unevenly: no edge longer than a metre and a half, half a metre on the near roofs
    for _ in range(6):
        long = [e for e in bm.edges if e.calc_length() > max(.5, min(1.5, e.verts[0].co.length / 400))]
        if not long: break
        bmesh.ops.subdivide_edges(bm, edges=long, cuts=1, use_grid_fill=True)
        # into triangles each time, and of the fairest shape: cut again and again they came to slivers
        bmesh.ops.triangulate(bm, faces=bm.faces, ngon_method='BEAUTY')
        bmesh.ops.beautify_fill(bm, faces=bm.faces, edges=[e for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle(1.) < .02])
        bmesh.ops.dissolve_degenerate(bm, dist=.02, edges=bm.edges)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    # none under another roof: where a wing's roof runs in under its neighbour's the survey has both,
    # and a slab on the hidden one pushed up through the other
    from mathutils.bvhtree import BVHTree
    roofs = BVHTree.FromPolygons([tuple(p) for p in v.astype(float)], [tuple(f) for f in tr.tolist()])
    up = Vector((0, 0, 1))
    def covered(p, reach=8.):
        hit = roofs.ray_cast(p + up * .15, up, reach)
        return hit[0] is not None
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if covered(f.calc_center_median())], context='FACES')
    # over the eaves the snow creeps out past the roof and curls down, a cornice a hand to a forearm
    # long, longest where the roof is steep enough to push it; along a gable only a lip
    from mathutils import noise
    bm.verts.ensure_lookup_table()
    edge_out = {}
    for e in [e for e in bm.edges if e.is_boundary]:
        f = e.link_faces[0]; a, b = e.verts
        mid = (a.co + b.co) / 2; out = mid - f.calc_center_median(); out.z = 0
        if out.length < 1e-6: continue
        out.normalize()
        down = Vector((f.normal.x, f.normal.y, 0.))
        eave = max(0., down.dot(out) / max(down.length, 1e-6)) if down.length > .05 else 0.
        for v in (a, b):
            o, k = edge_out.get(v, (Vector((0, 0, 0)), 0.)); edge_out[v] = (o + out, max(k, eave))
    # under it the board along the roof's edge and the gutter on it: the survey's roofs are sheets
    bv, bf = [], []
    for e in bm.edges:
        if not e.is_boundary or e.verts[0].co.length > 900: continue
        a, b = (Vector(x.co) for x in e.verts); o = sum((edge_out[x][0] for x in e.verts if x in edge_out), Vector((0, 0, 0)))
        if o.length < 1e-6: continue
        o = o.normalized() * .09; q = (a + b) / 2 + o * 5
        if covered(q, 4.) or roofs.ray_cast(q + up * 1.5, -up, 3.)[0] is not None: continue
        k = len(bv); z = Vector((0, 0, .26)); bv += [a + o, b + o, b + o - z, a + o - z, a - o, b - o, b - o - z, a - o - z]
        bf += [[k + i for i in f] for f in ((0, 1, 2, 3), (7, 6, 5, 4), (3, 2, 6, 7), (4, 5, 1, 0))]
    if bv:
        ob = mesh('eaves', np.array([tuple(x) for x in bv]), np.array(bf).ravel(), np.full(len(bf), 4)); ob.data.materials.append(roof_material())
    rim = {}
    for v, (o, k) in edge_out.items():
        if o.length < 1e-6: continue
        o.normalize()
        # an edge only where the roof ends in the open: not where it meets a neighbour's roof or runs
        # in under it, where a cornice hung down through the other wing
        q = v.co + o * .5
        if covered(q, 4.) or roofs.ray_cast(q + up * 1.5, -up, 3.)[0] is not None: k = 0.; o = o * 0.
        if o.length < 1e-6: continue
        # ragged: here a lip hangs far out, there a piece has broken off and slid down
        n = min(1., max(0., .5 + .5 * noise.noise(v.co * .35) + .45 * noise.noise(v.co * 1.4)))
        gone = min(1., max(0., (noise.noise(v.co * .5 + Vector((31, 5, 9))) - .1) / .35)); n *= 1 - gone; k *= 1 - .7 * gone
        reach = .12 + k * (.25 + .45 * n)
        v1 = bm.verts.new(v.co + o * reach * .6 + Vector((0, 0, .1)))
        v2 = bm.verts.new(v.co + o * reach - Vector((0, 0, .1 + k * (.2 + .35 * n))))
        rim[v] = (v1, v2)
    for e in [e for e in bm.edges if e.is_boundary]:
        a, b = e.verts
        if a in rim and b in rim:
            try:
                bm.faces.new((a, b, rim[b][0], rim[a][0])); bm.faces.new((rim[a][0], rim[b][0], rim[b][1], rim[a][1]))
            except ValueError: pass
    # pillows and hollows: the slab half as deep in one place as in the next, a few metres apart,
    # thinner on the cornice, and round a warm chimney melted down to the slates. It grows straight up, as
    # snow falls: along the normals of the survey's thin triangles it was dented in a web of pits
    from mathutils.kdtree import KDTree
    tree = KDTree(max(1, len(stacks)))
    for i, q in enumerate(stacks): tree.insert(Vector(q[:3]), i)
    tree.balance()
    def deep(c):
        w = .55 + .45 * (.5 + .5 * noise.noise(c * .28)) * (.75 + .25 * (.5 + .5 * noise.noise(c * .6 + Vector((7, 3, 1)))))
        w = max(.12, w + .28 * noise.noise(c * .11 + Vector((3, 17, 5))))
        if stacks:
            _, i, d = tree.find(c)
            w *= .1 + .9 * min(1., max(0., (d - stacks[i][3] * .6) / 1.5)) ** 1.5
        return .95 * min(1., w)
    top = [e for e in bmesh.ops.extrude_face_region(bm, geom=bm.faces[:], use_keep_orig=True)['geom'] if isinstance(e, bmesh.types.BMVert)]
    for v in top: v.co.z += deep(v.co)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(sn.data); bm.free()
    sm = sn.modifiers.new('soft', 'SMOOTH'); sm.factor = .5; sm.iterations = 2
    sn.data.shade_smooth()
    sn.data.materials.append(snow_material())

def chimney_material():
    """rendered stacks, whitewashed or grey, sooty up top, a slate cap and the snow on it"""
    mat = bpy.data.materials.new('chimneys'); nt = nodes(mat)
    geo = new(nt, 'ShaderNodeNewGeometry'); sep = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, geo.outputs['Normal'], sep.inputs[0])
    oi = new(nt, 'ShaderNodeObjectInfo'); sh = new(nt, 'ShaderNodeAttribute'); sh.attribute_name = 'shade'
    soot = new(nt, 'ShaderNodeAttribute'); soot.attribute_name = 'soot'
    c = new(nt, 'ShaderNodeMix', data_type='RGBA'); link(nt, sh.outputs['Fac'], c.inputs['Factor'])
    c.inputs['A'].default_value = (.72, .7, .66, 1); c.inputs['B'].default_value = (.38, .37, .36, 1)
    d = new(nt, 'ShaderNodeMix', data_type='RGBA'); link(nt, soot.outputs['Fac'], d.inputs['Factor'])
    link(nt, c.outputs['Result'], d.inputs['A']); d.inputs['B'].default_value = (.06, .055, .05, 1)
    b = new(nt, 'ShaderNodeBsdfPrincipled'); link(nt, d.outputs['Result'], b.inputs['Base Color']); b.inputs['Roughness'].default_value = .9
    up = new(nt, 'ShaderNodeMapRange'); link(nt, sep.outputs[2], up.inputs['Value'])
    up.inputs['From Min'].default_value = .7; up.inputs['From Max'].default_value = .9
    mix = new(nt, 'ShaderNodeMixShader'); link(nt, up.outputs['Result'], mix.inputs[0])
    link(nt, b.outputs[0], mix.inputs[1]); link(nt, snow_bsdf(nt).outputs[0], mix.inputs[2])
    air(nt, mix.outputs[0])
    return mat

def chimneys(v, t, roof, bid, kind):
    """the survey has none: a stack or two near the ridge of every pitched roof, a hotel's three,
    rising a metre or so out of the snow, square to the house, each with its cap. Returns where they stand and
    how wide: (x, y, z, width) of each"""
    tr = t[roof]; br = bid[roof]; P = v[tr]
    cen = P.mean(1)
    e1 = P[:, 1] - P[:, 0]; e2 = P[:, 2] - P[:, 0]; n = np.cross(e1, e2)
    area = np.abs(n[:, 2]) / 2; nz = np.abs(n[:, 2]) / np.maximum(np.linalg.norm(n, axis=1), 1e-9)
    order = np.argsort(br, kind='stable'); bounds = np.searchsorted(br[order], np.arange(br.max() + 2))
    verts, faces, shade, soot, stacks = [], [], [], [], []
    def box(c, ax, w, z0, z1, k):
        ay = np.array([-ax[1], ax[0], 0.]); ax3 = np.array([ax[0], ax[1], 0.])
        base = len(verts) * 8
        q = [c + sx * ax3[:2] * w / 2 + sy * ay[:2] * w / 2 for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        verts.append(np.array([[p[0], p[1], z0] for p in q] + [[p[0], p[1], z1] for p in q]))
        for f in ((0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7), (4, 5, 6, 7), (3, 2, 1, 0)):
            faces.append([base + i for i in f]); shade.append(k[0]); soot.append(k[1] if f != (3, 2, 1, 0) else 0.)
    for b in range(br.max() + 1):
        f = order[bounds[b]:bounds[b + 1]]
        if not len(f): continue
        zt = P[f][:, :, 2].max(); zl = P[f][:, :, 2].min()
        if area[f].sum() < 35 or zt - zl < 1.: continue
        rng = np.random.default_rng(b)
        near = f[(cen[f, 2] > zt - 2.) & (nz[f] > .3)]
        if not len(near): continue
        for _ in range(3 if kind[b] == 2 else 1 + (area[f].sum() > 250)):
            k = rng.choice(near, p=area[near] / area[near].sum())
            a, c2 = rng.random(2); a, c2 = (a, c2) if a + c2 <= 1 else (1 - a, 1 - c2)
            p = P[k, 0] + a * e1[k] + c2 * e2[k]
            dn = -n[k, :2] / max(np.linalg.norm(n[k, :2]), 1e-9)
            w = .55 + .3 * rng.random()
            top = max(p[2] + 1. + .5 * rng.random(), zt + .35)
            sh, so = float(rng.random() < .35), .4 + .4 * rng.random()
            stacks.append((*p, w)); box(p[:2], dn, w, p[2] - 1., top, (sh, 0.))
            box(p[:2], dn, w + .14, top, top + .09, (1., so))
    if not verts: return stacks
    vv = np.concatenate(verts); fc = np.array(faces)
    ob = mesh('chimneys', vv, fc.ravel(), np.full(len(fc), 4))
    for name, val in (('shade', shade), ('soot', soot)):
        at = ob.data.attributes.new(name, 'FLOAT', 'FACE'); at.data.foreach_set('value', np.array(val, np.float32))
    ob.data.materials.append(chimney_material())
    print(len(fc) // 12, 'chimneys')
    return stacks

def trees():
    T = P['trees']
    if not len(T): return
    # not the ones wholly behind a ridge or out of the frame, but for the near, whose shadows fall into it
    k = A.thin; r, a = P['fine_r'][::k].astype(np.float64), P['fine_a'][::k].astype(np.float64)
    dx, dz = T[:, 0] - EYE[0], EYE[2] - T[:, 2]; d = np.hypot(dx, dz); t = np.arctan2(dx, dz)
    t = a[0] + (t - a[0]) % (2 * math.pi)
    i = np.clip(np.searchsorted(r, d) - 1, 0, len(r) - 1); j = np.clip(np.searchsorted(a, t), 1, len(a) - 1)
    seen = np.zeros(len(T), bool)
    for eye, top in horizon(k):
        lim = np.minimum(top[i, j], top[i, j - 1]); seen |= np.isfinite(lim) & ((T[:, 1] + 1.2 * T[:, 3] - eye) / d >= lim - SIGHT)
    # a tree's kind, girth and turn go by its number among them all: numbered after the cull, the whole forest
    # was another one, and no longer the one in the frames baked before
    i = np.nonzero((seen & (t <= a[-1])) | (d < 1500))[0]; T = T[i]
    print('trees in sight', len(T), 'of', len(P['trees']))
    if not len(T): return
    wide = .85 + .3 * ((np.sin(i * 45.164) * 31758.5453) % 1)
    if T.shape[1] == 4:
        # on a cliff the survey's canopy is mostly the overhang of the rock: what grows there is small
        steep, sunny = lie(P['trees']); steep, sunny = steep[i], sunny[i]
        T = T.copy(); T[:, 3] = np.minimum(T[:, 3], 24 - 15 * np.clip((steep - .65) / .5, 0, 1))
        # and between the trees of a sunny wood the snow shows: up to half of them left out deep in it, none at its edge
        keep = (np.sin(i * 57.31 + .7) * 31415.9265) % 1 > .5 * sunny * np.clip((crowd(P['trees'], T) - 5) / 6, 0, 1)
        T, i, wide, sunny = T[keep], i[keep], wide[keep], sunny[keep]
        U, uw, us = undergrowth(T, sunny); n = len(U)
        T = np.concatenate([T, U]); i = np.concatenate([i, len(P['trees']) + np.arange(n)]); wide = np.concatenate([wide, uw]); sunny = np.concatenate([sunny, us])
    if T.shape[1] == 4: scrub(T, sunny)
    if T.shape[1] > 4: scatter('trees', T, i, wide, 4 * T[:, 4].astype(int) + i % 4, plain_kinds())
    else: scatter('trees', T, i, wide, tree_kind(T, i, sunny), tree_kinds())

def cells(x, z, size):
    """a number for the square of so many metres that each point lies in"""
    return np.floor(x / size).astype(np.int64) * 1000003 + np.floor(z / size).astype(np.int64)

def crowd(all_, T, size=16.):
    """how many trees stand in the same square of the survey as each of T"""
    k, n = np.unique(cells(all_[:, 0], all_[:, 2], size), return_counts=True)
    return n[np.searchsorted(k, cells(T[:, 0], T[:, 2], size))]

def afoot(x, z):
    """the ground's height at each place, as the view's own grid gives it: nan out of it and by a house"""
    r, a, y = P['fine_r'].astype(np.float64), P['fine_a'].astype(np.float64), P['fine_y']
    d = np.hypot(x - EYE[0], z - EYE[2]); t = a[0] + (np.arctan2(x - EYE[0], EYE[2] - z) - a[0]) % (2 * math.pi)
    j, k = np.clip(np.searchsorted(r, d) - 1, 0, len(r) - 2), np.clip(np.searchsorted(a, t) - 1, 0, len(a) - 2)
    u, v = (d - r[j]) / (r[j + 1] - r[j]), (t - a[k]) / (a[k + 1] - a[k])
    h = (y[j, k] * (1 - u) + y[j + 1, k] * u) * (1 - v) + (y[j, k + 1] * (1 - u) + y[j + 1, k + 1] * u) * v
    h[(t >= a[-1]) | (d >= r[-2])] = np.nan
    if A.buildings:
        B = np.load(A.buildings)['v']; built = np.unique(np.concatenate([cells(B[:, 0] + p, B[:, 2] + q, 12.) for p in (-9, 0, 9) for q in (-9, 0, 9)]))
        h[np.isin(cells(x, z, 12.), built)] = np.nan
    return h

def undergrowth(T, sunny):
    """the young trees about the woods: the survey counts nothing lower than three metres (canopy.py), and
    without them each wood ended at a line, on bare snow. On a sunny slope one to a tree; on a shaded one two to
    five trees, as the lidar has it on the slope under the Schwarzsee, where the woods stand in ribs between the
    avalanches' ways and those ways, wholly bare, looked ruled. None by a house. Returns them as the trees are,
    how wide each is for its height, and how sunny it stands"""
    rng = np.random.default_rng(17); far = np.hypot(T[:, 0] - EYE[0], T[:, 2] - EYE[2])
    reach = (far > 700) & (far < 5000); lit, dim = T[reach & (sunny > .35)], T[reach & (sunny <= .35)]
    dim = dim[rng.random(len(dim)) < .4]; of = np.concatenate([lit, dim])
    out = np.where(np.arange(len(of)) < len(lit), 9., 16.); us = (np.arange(len(of)) < len(lit)).astype(float)
    x, z = (of[:, c] + rng.normal(0, 1, len(of)) * out for c in (0, 2)); h = afoot(x, z)
    ok = np.isfinite(h); x, z, h, us = x[ok], z[ok], h[ok], us[ok]; tall = 1.4 + 4. * rng.random(len(x)) ** 1.6
    print('undergrowth', len(x))
    return np.stack([x, h - .2, z, tall], 1).astype(T.dtype), rng.uniform(.9, 1.4, len(x)), us

def scrub(T, sunny):
    """the open ground between the woods of a sunny slope: bushes and blocks of rock that stand out of the snow
    in patches, most where it is steep and the snow slides off, few on the meadows"""
    rng = np.random.default_rng(23); far = np.hypot(T[:, 0] - EYE[0], T[:, 2] - EYE[2])
    of = T[(sunny > .35) & (far > 700) & (far < 4000)]
    if not len(of): return
    x, z = (np.concatenate([of[:, c], of[:, c]]) + rng.normal(0, 40, 2 * len(of)) for c in (0, 2))
    steep = np.hypot(afoot(x + 6, z) - afoot(x - 6, z), afoot(x, z + 6) - afoot(x, z - 6)) / 12
    # whole fields of snow stay clean between them
    field = np.clip(.45 + .9 * np.sin(x / 47. + 2. * np.sin(z / 71.)) * np.sin(z / 39. + 2. * np.sin(x / 83.)), 0, 1)
    ok = rng.random(len(x)) < np.clip((steep - .4) / .6, .03, .7) * field; x, z = x[ok], z[ok]
    n = 3 + (12 * rng.random(len(x)) ** 2).astype(int); wide = np.repeat(rng.uniform(2., 6., len(x)), n)
    x, z = (np.repeat(c, n) + rng.normal(0, 1, n.sum()) * wide for c in (x, z)); h = afoot(x, z)
    ok = np.isfinite(h); x, z, h = x[ok], z[ok], h[ok]; n = len(x); rock = rng.random(n) < .5
    size = np.where(rock, .8 + 3.2 * rng.random(n) ** 3, rng.uniform(.8, 2.2, n))
    print('scrub', n)
    kind = np.where(rock, 3 + rng.integers(0, 5, n), rng.integers(0, 3, n))
    scatter('scrub', np.stack([x, h - .2 * size, z, size], 1), np.arange(n), np.where(rock, rng.uniform(1., 1.7, n), rng.uniform(1.3, 2.4, n)), kind, scrub_kinds())

def scrub_kinds():
    """three bare bushes a metre high, then the scanned rocks"""
    col = bpy.data.collections.new('scrub-kinds'); mat = tree_material('scrub', (.085, .066, .052), bare=True)
    for v in range(3):
        rng = np.random.default_rng(400 + v); n = 46
        # stems from one foot fanning out into a dome, each forking on its way
        a, lean = rng.uniform(0, 2 * math.pi, n), rng.random(n) ** .7
        tip = np.stack([np.cos(a) * lean * .5, np.sin(a) * lean * .5, np.sqrt(1 - .8 * lean ** 2) * rng.uniform(.7, 1., n)], 1)
        foot = tip * (.12, .12, 0.); w = [np.full(n, .02)]; A0, B0 = [foot], [tip]
        for f in (.3, .45, .6, .75, .9):
            c = foot + (tip - foot) * f
            for _ in range(2): A0.append(c); B0.append(c + (tip - foot) * .2 + rng.normal(0, .11, (n, 3))); w.append(np.full(n, .014))
        a, b, w = np.concatenate(A0), np.concatenate(B0), np.concatenate(w)[:, None]; d = b - a
        q = np.cross(d, (0, 0, 1.)); q /= np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-9); q2 = np.cross(q, d); q2 /= np.maximum(np.linalg.norm(q2, axis=1, keepdims=True), 1e-9)
        v3 = np.stack([p for e in (q, q2) for p in (a - e * w / 2, a + e * w / 2, b)], 1).reshape(-1, 3)
        ob = mesh(f's{v:02d}-bush', v3.astype(np.float32), np.arange(len(v3)), np.full(len(v3) // 3, 3)); ob.data.materials.append(mat)
        bpy.context.scene.collection.objects.unlink(ob); col.objects.link(ob)
    for k, me in enumerate(rocks(dry=True)[1:]): col.objects.link(bpy.data.objects.new(f's{3 + k:02d}-rock', me))
    return col

def scatter(name, T, i, wide, kind, kinds, turn=6.2832):
    """one of the collection's shapes at each foot in T (x, y, z, height), i their numbers, turned at random up to turn"""
    p = local(T[:, 0].astype(np.float64), T[:, 1].astype(np.float64), T[:, 2].astype(np.float64))
    me = bpy.data.meshes.new(name + '-feet'); me.vertices.add(len(p)); me.vertices.foreach_set('co', p.astype(np.float32).ravel())
    me.attributes.new('id', 'INT', 'POINT').data.foreach_set('value', i.astype(np.int32))
    scale = np.stack([T[:, 3] * wide, T[:, 3] * wide, T[:, 3]], 1).astype(np.float32)
    sc = me.attributes.new('scale', 'FLOAT_VECTOR', 'POINT'); sc.data.foreach_set('vector', scale.ravel())
    kd = me.attributes.new('kind', 'INT', 'POINT'); kd.data.foreach_set('value', kind.astype(np.int32))
    ob = bpy.data.objects.new(name, me); bpy.context.scene.collection.objects.link(ob)
    gn = bpy.data.node_groups.new(name, 'GeometryNodeTree')
    gn.interface.new_socket('Geometry', in_out='INPUT', socket_type='NodeSocketGeometry')
    gn.interface.new_socket('Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')
    gi = gn.nodes.new('NodeGroupInput'); go = gn.nodes.new('NodeGroupOutput')
    m2p = gn.nodes.new('GeometryNodeMeshToPoints')
    inst = gn.nodes.new('GeometryNodeInstanceOnPoints'); inst.inputs['Pick Instance'].default_value = True
    ci = gn.nodes.new('GeometryNodeCollectionInfo'); ci.inputs['Collection'].default_value = kinds
    ci.inputs['Separate Children'].default_value = True; ci.inputs['Reset Children'].default_value = True
    na = gn.nodes.new('GeometryNodeInputNamedAttribute'); na.data_type = 'FLOAT_VECTOR'; na.inputs['Name'].default_value = 'scale'
    nk = gn.nodes.new('GeometryNodeInputNamedAttribute'); nk.data_type = 'INT'; nk.inputs['Name'].default_value = 'kind'
    rnd = gn.nodes.new('FunctionNodeRandomValue'); rnd.data_type = 'FLOAT'; rnd.inputs['Max'].default_value = turn
    gn.links.new(gi.outputs[0], m2p.inputs['Mesh']); gn.links.new(m2p.outputs[0], inst.inputs['Points'])
    gn.links.new(ci.outputs[0], inst.inputs['Instance']); gn.links.new(na.outputs['Attribute'], inst.inputs['Scale'])
    gn.links.new(nk.outputs['Attribute'], inst.inputs['Instance Index'])
    ce = gn.nodes.new('ShaderNodeCombineXYZ'); gn.links.new(rnd.outputs['Value'], ce.inputs['Z'])
    gn.links.new(ce.outputs[0], inst.inputs['Rotation'])
    gn.links.new(inst.outputs[0], go.inputs[0])
    mod = ob.modifiers.new(name, 'NODES'); mod.node_group = gn

def night_map():
    """the stars and the Milky Way that stand behind the view (--stars; by default over the Alps on a
    December evening, about nine by the clock): the catalogue's stars (stars.py) in their places, brightness and colours, each a spot of a
    pixel or two. Returns the picture, of azimuth across and height up, and its window: the middle's
    azimuth, its width, its lowest height and how high it goes, in radians"""
    D = np.load(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'stars', 'sky.npz'))
    lat, sidereal = map(float, A.stars.split(',')); lat = math.radians(lat); sidereal *= 15.
    to = local(*[np.array([c]) for c in P['target']])[0]
    mid = math.atan2(to[0], to[1]); wide = math.radians(float(P['fov']) + 16.); low, high = math.radians(-1.), math.radians(50.)
    px = math.radians(float(P['fov'])) / float(P['w']) * 100. / A.scale; W, H = int(wide / px), int((high - low) / px)
    ra, dec, mag, bv = D['star'].astype(np.float64).T
    h = np.radians(sidereal - ra); dec = np.radians(dec)
    up = np.sin(lat) * np.sin(dec) + np.cos(lat) * np.cos(dec) * np.cos(h)
    e = -np.cos(dec) * np.sin(h); n = np.cos(lat) * np.sin(dec) - np.sin(lat) * np.cos(dec) * np.cos(h)
    el = np.arcsin(up); x = ((np.arctan2(e, n) - mid + np.pi) % (2 * np.pi) - np.pi + wide / 2) / px - .5; y = (el - low) / px - .5
    ok = (x > 3) & (x < W - 4) & (y > 3) & (y < H - 4) & (el > 0)
    x, y, el, mag, bv = x[ok], y[ok], el[ok], mag[ok], bv[ok]
    # the air low down dims and reddens; the eye and the film hold a wider range than a screen: the
    # range between bright and faint is drawn in a little
    air = 1 / (np.sin(el) + .05)
    flux = 5. * 10 ** (-.4 * .7 * (mag + .2 * air - 2.))
    t = 4600 * (1 / (.92 * bv + 1.7) + 1 / (.92 * bv + .62))
    r = np.interp(t, [3000, 4500, 6500, 10000, 20000], [1.5, 1.2, 1., .85, .72]); b = np.interp(t, [3000, 4500, 6500, 10000, 20000], [.45, .75, 1., 1.25, 1.45])
    col = np.stack([r, np.ones_like(r), b], 1) * flux[:, None]
    sky = np.zeros((H, W, 3), np.float32)
    # half as wide again for the brightest, as a lens spreads them
    s = .55 * (1.5 if A.scale > 60 else 1.) * np.clip(flux, .3, 3.) ** .25
    xi, yi = np.round(x).astype(int), np.round(y).astype(int)
    for dy in range(-3, 4):
        for dx in range(-3, 4):
            g = np.exp(-((xi + dx - x) ** 2 + (yi + dy - y) ** 2) / (2 * s * s))
            np.add.at(sky, (yi + dy, xi + dx), (col * g[:, None]).astype(np.float32))
    # the Milky Way under them, its outlines softened (stars.py) and broken up by a finer mottle
    az = mid - wide / 2 + (np.arange(W) + .5) * px; ey = low + (np.arange(H) + .5) * px
    rng = np.random.default_rng(5); way = np.zeros((H, W), np.float32)
    for j0 in range(0, H, 256):
        E = ey[j0:j0 + 256, None]; X, Y, Z = np.cos(E) * np.sin(az), np.cos(E) * np.cos(az), np.sin(E) * np.ones(W)
        de = np.arcsin(np.sin(lat) * Z + np.cos(lat) * Y); ha = np.arctan2(-X, np.cos(lat) * Z - np.sin(lat) * Y)
        m = D['way']; v = np.clip((90 - np.degrees(de)) / 180 * m.shape[0] - .5, 0, m.shape[0] - 1.01); u = ((sidereal - np.degrees(ha)) % 360) / 360 * m.shape[1] - .5
        i, j = np.floor(u).astype(int), np.floor(v).astype(int); fu, fv = u - i, v - j; i0, i1 = i % m.shape[1], (i + 1) % m.shape[1]
        a = ((m[j, i0] * (1 - fu) + m[j, i1] * fu) * (1 - fv) + (m[j + 1, i0] * (1 - fu) + m[j + 1, i1] * fu) * fv) / 255.
        way[j0:j0 + 256] = a * np.clip(E / .25, .2, 1.)
    # clouds of stars within clouds of them, down to a few pixels, and dark lanes of dust between: with a
    # few large soft cells alone it was a smear of cloud
    def mottle(cells):
        mot = np.zeros((H, W), np.float32)
        for size, w in cells:
            c = size * A.scale / 100 * 2; g = rng.normal(size=(int(H / c) + 3, int(W / c) + 3)).astype(np.float32)
            yy, xx = np.arange(H) / c, np.arange(W) / c; j, i = yy.astype(int), xx.astype(int); fy, fx = yy - j, xx - i
            fy = (fy * fy * (3 - 2 * fy))[:, None]; fx = fx * fx * (3 - 2 * fx)
            mot += w * ((g[j][:, i] * (1 - fx) + g[j][:, i + 1] * fx) * (1 - fy) + (g[j + 1][:, i] * (1 - fx) + g[j + 1][:, i + 1] * fx) * fy)
        return mot
    lanes = mottle(((100, .6), (48, .42), (23, .3), (11, .2), (5, .13))); lanes = np.clip((lanes - .05) / .75, 0, 1) * np.clip(way * 2.2 - .5, 0, 1)
    glow = 1.5 * way ** 1.7 * np.exp(.5 * mottle(((70, .5), (32, .42), (15, .35), (7, .28), (3, .2)))) * (1 - .72 * lanes)
    # its heart is a warm yellow, its thin parts blue
    warm = np.clip(way * 1.6 - .6, 0, 1)[..., None]
    sky += glow[..., None] * (np.array([.08, .092, .125], np.float32) * (1 - warm) + np.array([.115, .098, .088], np.float32) * warm)
    # and the stars too faint for the catalogue that make it up, a dust of them where it is bright
    k = (100. / A.scale) ** 2
    dust = np.where(rng.random((H, W)) < .06 * k * (glow + .04), .5 * rng.random((H, W)) ** 4 + .05, 0.).astype(np.float32)
    dust = dust * .6 + .1 * (np.roll(dust, 1, 0) + np.roll(dust, -1, 0) + np.roll(dust, 1, 1) + np.roll(dust, -1, 1))
    sky += dust[..., None] * np.array([.95, .97, 1.08], np.float32)
    im = bpy.data.images.new('night', W, H, float_buffer=True); im.colorspace_settings.name = 'Non-Color'
    im.pixels.foreach_set(np.concatenate([sky, np.ones((H, W, 1), np.float32)], 2).ravel()); im.pack()
    return im, (mid, wide, low, high - low)

def sky():
    w = bpy.data.worlds.new('sky'); bpy.context.scene.world = w; nt = nodes(w)
    tc = new(nt, 'ShaderNodeTexCoord'); c = sky_colour(nt, tc.outputs['Generated']); bg = new(nt, 'ShaderNodeBackground', Strength=A.dim); out = new(nt, 'ShaderNodeOutputWorld')
    link(nt, c, bg.inputs['Color']); link(nt, bg.outputs[0], out.inputs['Surface'])
    if A.overcast:
        # what is seen, in the frame and in the lake, is the clear sky; what falls on the land, the deck's light
        lp = new(nt, 'ShaderNodeLightPath'); seen = math_node(nt, 'MAXIMUM', lp.outputs['Is Camera Ray'], lp.outputs['Is Glossy Ray'])
        m = new(nt, 'ShaderNodeMix', data_type='RGBA'); link(nt, seen, m.inputs['Factor'])
        link(nt, under_deck(nt, tc.outputs['Generated']), m.inputs['A']); link(nt, c, m.inputs['B']); link(nt, m.outputs['Result'], bg.inputs['Color'])
    if A.sunel < -3:
        # the sky's own light once the sun's has gone: airglow and the towns' far glow low down, deep blue
        # overhead, and the stars, a few bright and many faint; the sky texture has none of them
        sep = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, tc.outputs['Generated'], sep.inputs[0])
        up = math_node(nt, 'MAXIMUM', sep.outputs[2], 0.)
        k = min(1., (-3 - A.sunel) / 9.)
        glow = new(nt, 'ShaderNodeMix', data_type='RGBA'); link(nt, math_node(nt, 'POWER', up, .5), glow.inputs['Factor'])
        glow.inputs['A'].default_value = (.02 * k, .03 * k, .055 * k, 1); glow.inputs['B'].default_value = (.004 * k, .009 * k, .026 * k, 1)
        im, box = night_map()
        n = vmath(nt, 'NORMALIZE', tc.outputs['Generated']); q = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, n, q.inputs[0])
        el = math_node(nt, 'ARCSINE', q.outputs[2])
        # from the view's middle, so the window never meets the turn of the circle
        ca, sa = math.cos(box[0]), math.sin(box[0])
        ahead = math_node(nt, 'ADD', math_node(nt, 'MULTIPLY', q.outputs[0], sa), math_node(nt, 'MULTIPLY', q.outputs[1], ca))
        right = math_node(nt, 'SUBTRACT', math_node(nt, 'MULTIPLY', q.outputs[0], ca), math_node(nt, 'MULTIPLY', q.outputs[1], sa))
        u = math_node(nt, 'ADD', math_node(nt, 'DIVIDE', math_node(nt, 'ARCTAN2', right, ahead), box[1]), .5)
        v = math_node(nt, 'DIVIDE', math_node(nt, 'SUBTRACT', el, box[2]), box[3])
        stars = tex_at(nt, im, u, v)
        glint = vmath(nt, 'SCALE', stars.outputs['Color']); glint.node.inputs['Scale'].default_value = k
        add = new(nt, 'ShaderNodeMix', data_type='RGBA', blend_type='ADD'); add.inputs['Factor'].default_value = 1.
        link(nt, glow.outputs['Result'], add.inputs['A']); link(nt, glint, add.inputs['B'])
        add2 = new(nt, 'ShaderNodeMix', data_type='RGBA', blend_type='ADD'); add2.inputs['Factor'].default_value = 1.
        link(nt, c, add2.inputs['A']); link(nt, add.outputs['Result'], add2.inputs['B'])
        link(nt, add2.outputs['Result'], bg.inputs['Color'])
    if -12 < A.sunel < 0 and not A.overcast:
        # the blue hour: the whole sky still bright with the light the sun sends over the horizon,
        # the snow on the mountains lit blue-white by it. The sky model's twilight was a fraction of
        # it, the mountains near black against a lit village
        w = max(0., 1. - abs(A.sunel + 5.) / 7.)
        dome = bpy.data.lights.new('blue-hour', 'SUN'); dome.energy = 1.5 * w
        dome.angle = math.radians(180.); dome.color = (.36, .5, 1.)
        ob = bpy.data.objects.new('blue-hour', dome); bpy.context.scene.collection.objects.link(ob)
        ob.visible_glossy = False   # a light, not a thing: the lake showed it as a white disc
    if -4.5 < A.sunel < 2. and not A.overcast:
        # the belt of Venus: round sunset the sky opposite the sun is lit pink, low, and the faces that
        # look at it glow, the alpenglow on the Matterhorn's east face from Zermatt. The sky model's own
        # was too faint to show on them; a broad pink light from there, strongest with the sun at the
        # horizon
        az = math.radians(A.sunaz)
        d = Vector((-math.sin(az), -math.cos(az), math.tan(math.radians(6.)))).normalized()
        w = max(0., 1. - abs(A.sunel + 1.) / 3.5)
        lamp = bpy.data.lights.new('belt', 'SUN'); lamp.energy = (7. if A.ice else 22.) * w   # the southern air is clean: a fainter belt
        lamp.angle = math.radians(25.); lamp.color = (1., .42, .36)
        ob = bpy.data.objects.new('belt', lamp); bpy.context.scene.collection.objects.link(ob)
        ob.visible_glossy = False
        ob.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()
    if A.sunel < -6 and A.moon > 0:
        # the moon high opposite the sun, as the renderer has it; its strength a share of the sun's
        az = math.radians(A.sunaz)
        d = Vector((-math.sin(az), -math.cos(az), .8)).normalized()   # towards the moon, in Blender's axes (y north)
        lamp = bpy.data.lights.new('moon', 'SUN'); lamp.energy = 2. * A.moon / .0025
        lamp.angle = math.radians(.5); lamp.color = (.66, .8, 1.)
        ob = bpy.data.objects.new('moon', lamp); bpy.context.scene.collection.objects.link(ob)
        ob.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()

def reeds():
    if 'reeds' not in P or not len(P['reeds']): return
    T = P['reeds']; i = np.arange(len(T)); near = np.hypot(T[:, 0] - EYE[0], T[:, 2] - EYE[2]) < 60; kinds = reed_kinds()
    # all bent the wind's way. The nearest are drawn apart (stand), the farther half of them and the nearer
    far = np.hypot(T[:, 0] - EYE[0], T[:, 2] - EYE[2]); far = near & (far > np.median(far[near])) if near.any() else near
    few = T[:, 4] > 1.5
    for name, k in (('reeds', ~near & ~few), ('sparse', few), ('stand0', far), ('stand1', near & ~far)):
        if k.any(): scatter(name, T[k], i[k], np.ones(k.sum()), i[k] % 5 + 5 * T[k, 4].astype(int), kinds, turn=.9)
    if near.any():
        for ob in standing(): ob.hide_render = True

def standing(): return [bpy.data.objects[n] for n in ('stand0', 'stand1') if n in bpy.data.objects]

def far_ridge():
    """the mountains towards a low sun, past the survey's edge (--ridge): a wall that only casts its
    shadow, so the first light finds the summit and the last leaves it"""
    H, D = [float(c) for c in A.ridge.split(',')]
    if D <= 0: return
    az = math.radians(A.sunaz); to = np.array([math.sin(az), math.cos(az)]); along = np.array([to[1], -to[0]])
    c = local(*[np.array([v], np.float64) for v in P['target']])[0][:2] + to * D
    top = H - EYE[1] - float(c @ c) / (2 * 6371000.) * .87
    a, b = c - along * 60000., c + along * 60000.
    ob = mesh('far-ridge', np.array([[*a, -4000.], [*b, -4000.], [*b, top], [*a, top]]), np.arange(4), np.array([4]))
    ob.visible_camera = ob.visible_glossy = ob.visible_diffuse = ob.visible_transmission = False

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
            gpus = [d for d in pr.devices if d.type == kind]
            if gpus:
                for d in pr.devices: d.use = d.type == kind
                sc.cycles.device = 'GPU'; print('device', kind, [d.name for d in gpus]); return kind
    except Exception as e: print('no GPU:', e)
    sc.cycles.device = 'CPU'; print('device CPU'); return 'CPU'

def lamps():
    """the village lit as in the photographs of it at dusk: a warm lamp over each street (NAME-lamps.npz,
    blender/lamps.py), its pool of light on the snow and up the walls, its head a bright point the
    lens spreads; the churches floodlit"""
    path = A.lamps or os.path.join(A.data, A.dem + '-lamps.npz')
    if A.lights <= 0 or not os.path.exists(path): return
    L = np.load(path); p = local(*(L['lamps'][:, i].astype(np.float64) for i in range(3)))
    near = np.linalg.norm(p[:, :2], axis=1) < 6000
    p = p[near]
    rng = np.random.default_rng(7)
    # mostly the old sodium's orange and warm LEDs, a few cooler ones
    pal = np.array([(1., .55, .22), (1., .62, .3), (1., .72, .45), (1., .82, .62)])
    sc = bpy.context.scene.collection
    datas = [bpy.data.lights.new(f'lamp{i}', 'POINT') for i in range(len(pal))]
    for d, c in zip(datas, pal):
        d.color = tuple(c); d.energy = 10000. * A.lights; d.shadow_soft_size = .25
    for i, q in enumerate(p):
        ob = bpy.data.objects.new('lamp', datas[rng.choice(len(pal), p=[.35, .3, .25, .1])])
        ob.location = tuple(q); sc.objects.link(ob)
    # the heads: small glowing globes, seen as points that bloom
    import bmesh
    bm = bmesh.new()
    for q in p:
        bmesh.ops.create_icosphere(bm, subdivisions=1, radius=.22, matrix=Matrix.Translation(Vector(q)))
    me = bpy.data.meshes.new('lamp-heads'); bm.to_mesh(me); bm.free()
    ob = bpy.data.objects.new('lamp-heads', me); sc.objects.link(ob)
    mat = bpy.data.materials.new('lamp-heads'); nt = nodes(mat, True)
    em = new(nt, 'ShaderNodeEmission'); em.inputs['Color'].default_value = (1., .7, .4, 1); em.inputs['Strength'].default_value = 400. * A.lights
    air(nt, em.outputs[0])
    me.materials.append(mat)
    # the church in warm floodlight from three sides
    for c in L['church']:
        foot = local(np.array([c[0]], np.float64), np.array([c[1]], np.float64), np.array([c[2]], np.float64))[0]
        aim = Vector(foot) + Vector((0, 0, float(c[3]) * .55))
        for k in range(3):
            a = 2 * math.pi * k / 3 + .4
            spot = bpy.data.lights.new('flood', 'SPOT'); spot.energy = 40000. * A.lights; spot.spot_size = math.radians(40)
            spot.spot_blend = .6; spot.color = (1., .75, .5)
            ob = bpy.data.objects.new('flood', spot); sc.objects.link(ob)
            ob.location = Vector(foot) + Vector((14 * math.cos(a), 14 * math.sin(a), 1.))
            ob.rotation_euler = (aim - ob.location).to_track_quat('-Z', 'Y').to_euler()
    print(len(p), 'lamps')

def render():
    sc = bpy.context.scene; kind = device()
    sc.cycles.samples = A.samples; sc.cycles.use_denoising = True
    sc.cycles.denoiser = 'OPTIX' if kind == 'OPTIX' else 'OPENIMAGEDENOISE'
    sc.cycles.max_bounces = 6; sc.cycles.diffuse_bounces = 3; sc.cycles.glossy_bounces = 2; sc.cycles.transmission_bounces = 2; sc.cycles.transparent_max_bounces = 32
    sc.render.film_transparent = True
    # each pixel's own square, as the depth pass sees it: a wider filter blended the mountain a pixel
    # and more into what the depth map calls sky, where nothing on the phone takes it apart again
    sc.cycles.pixel_filter_type = 'BOX'; sc.cycles.filter_width = 1.
    sc.view_settings.view_transform = 'Standard' if 'Standard' in [e.identifier for e in sc.view_settings.bl_rna.properties['view_transform'].enum_items] else sc.view_settings.view_transform
    exr = os.path.splitext(A.out)[0] + '.exr'
    sc.render.image_settings.file_format = 'OPEN_EXR'; sc.render.image_settings.color_depth = '32'
    sc.render.filepath = os.path.abspath(exr)
    bpy.ops.render.render(write_still=True)
    shown = [ob for ob in sc.objects if not ob.hide_render]
    gain = tone(exr, A.out, bare_sky())
    if standing(): stand(shown, gain)

def picture(path):
    im = bpy.data.images.load(os.path.abspath(path)); w, h = im.size
    px = np.empty(w * h * 4, np.float32); im.pixels.foreach_get(px); return px.reshape(h, w, 4)

def stand(shown, gain):
    """the nearest reeds and their image in the water, alone: the phone lays them over the frame and
    sways them, with the water whole behind them. In the frame they left holes where they moved, and a
    leaf thinner than a pixel came apart. And each strand of them alone, the farther first: swayed as one
    picture they moved as one cloth. The others still shade it. Strand K's colours go to OUT.standK.png,
    how much of each pixel it covers to OUT.standK.cover.png"""
    sc = bpy.context.scene; halves = standing(); base = os.path.splitext(A.out)[0]; sc.render.film_transparent = True
    for ob in shown:
        ob.hide_render = False   # the bare sky's picture hid them
        # all the rest is there for its light and shade only, and the water for its mirror
        if ob.type == 'MESH' and ob.name != 'water': ob.visible_camera = ob.visible_glossy = False
    for ob in halves: ob.hide_render = False
    wants = []
    for name in ('reed', 'reed-dry', 'plume'):
        nt = bpy.data.materials[name].node_tree; end = next(n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL').inputs['Surface']
        link(nt, told(nt, end.links[0].from_socket, 0.), end); wants.append(nt.nodes['now'])
    sc.cycles.transparent_max_bounces = 128
    # only their rows of the frame
    r = sc.render; r.use_border = True; r.use_crop_to_border = False; r.border_min_x, r.border_max_x, r.border_min_y, r.border_max_y = 0., 1., .1, .5
    def shot(half, strand, samples, clean):
        """what one strand of one half shows, or, of none, what is behind"""
        for k, ob in enumerate(halves): ob.visible_camera = ob.visible_glossy = k == half
        for n in wants: n.outputs[0].default_value = strand
        sc.cycles.samples = samples; sc.cycles.use_denoising = clean
        r.filepath = os.path.abspath(base + '.stand.exr'); bpy.ops.render.render(write_still=True); return picture(base + '.stand.exr')[..., :3]
    each = [(h, 1. + s) for h in range(len(halves)) for s in range(STRANDS)]
    bare = shot(-1, 0., 32, True); colours = [shot(h, s, A.samples, True) for h, s in each]
    # how much they cover: white reeds under a black sky, in the mirror too
    m = bpy.data.materials.new('counted'); nt = nodes(m); lp = new(nt, 'ShaderNodeLightPath'); oa = new(nt, 'ShaderNodeAttribute')
    oa.attribute_type = 'OBJECT'; oa.attribute_name = 'water'; em = new(nt, 'ShaderNodeEmission'); em.inputs['Color'].default_value = (1, 1, 1, 1)
    mirror = new(nt, 'ShaderNodeBsdfGlossy'); mirror.inputs['Roughness'].default_value = 0.; mirror.inputs['Color'].default_value = (1, 1, 1, 1)
    mix = new(nt, 'ShaderNodeMixShader'); out = new(nt, 'ShaderNodeOutputMaterial')
    link(nt, math_node(nt, 'MULTIPLY', oa.outputs['Fac'], lp.outputs['Is Camera Ray']), mix.inputs[0])
    link(nt, em.outputs[0], mix.inputs[1]); link(nt, mirror.outputs[0], mix.inputs[2]); link(nt, told(nt, mix.outputs[0], 0.), out.inputs['Surface'])
    sc.view_layers[0].material_override = m; wants.append(nt.nodes['now'])
    sc.world.node_tree.nodes.clear()
    for ob in sc.objects:
        if ob.type == 'LIGHT': ob.hide_render = True
    for k, ((h, s), c) in enumerate(zip(each, colours)):
        a = np.clip(shot(h, s, 128, False)[..., :1], 0, 1)
        # its own colour, the water's taken out of the pixels they share
        own = (c - bare * (1 - a)) / np.maximum(a, 1e-3)
        save(f'{base}.stand{k}.png', curve(by_moon(np.clip(own, 0, None) * gain))); save(f'{base}.stand{k}.cover.png', np.repeat(a, 3, 2))
        print('stand', k, float((a > .5).mean()))

def bare_sky():
    """the sky alone, behind the land: its own quick frame, laid under by the land's alpha (tone), so
    that a skyline's pixel is a known share of the one and of the other, as matte.py takes it apart"""
    sc = bpy.context.scene
    for ob in sc.objects:
        if ob.type != 'CAMERA': ob.hide_render = True
    sc.render.film_transparent = False; sc.cycles.samples = 32; sc.cycles.use_denoising = False
    exr = os.path.splitext(A.out)[0] + '.sky.exr'; sc.render.filepath = os.path.abspath(exr)
    bpy.ops.render.render(write_still=True)
    return picture(exr)[..., :3]

# the curve on a surface's own colour, not on its colour times its coverage: the curve is not a
# straight line, and an edge pixel's colour divided back out after it came out up to white, a
# pale rim along every skyline that the phone's moves showed as a halo. The sky is laid under after it
def curve(c):
    c = c * (1 + c / 4.) / (1 + c)                  # Reinhard, white at 2
    return np.clip(np.where(c <= .0031308, c * 12.92, 1.055 * np.power(np.clip(c, 0, None), 1 / 2.4) - .055), 0, 1)

def save(path, rgb):
    h, w = rgb.shape[:2]; out = bpy.data.images.new('frame', w, h, alpha=False)
    out.pixels.foreach_set(np.concatenate([rgb, np.ones((h, w, 1))], 2).astype(np.float32).ravel())
    out.filepath_raw = os.path.abspath(path); out.file_format = 'PNG'; out.save()

def blur(a, r):
    """a soft spread of r pixels: three box passes each way, near enough a Gaussian"""
    for axis in (0, 1):
        for _ in range(3):
            c = np.cumsum(np.pad(a, [(r + 1, r) if k == axis else (0, 0) for k in range(a.ndim)], mode='edge'), axis)
            a = (np.take(c, range(2 * r + 1, c.shape[axis]), axis) - np.take(c, range(0, c.shape[axis] - 2 * r - 1), axis)) / (2 * r + 1)
    return a

def by_moon(c):
    """by the moon the eye sees next to no colour, and that blue: a summer's green stood out of the night"""
    if not (A.snowline or A.ice) or A.sunel >= -6: return c
    l = (c @ np.array([.2126, .7152, .0722], np.float32))[..., None]
    k = MOON_GREY * np.clip(1 - (l - .3) / .5, 0, 1); return c * (1 - k) + l * np.array(MOON_TINT, np.float32) * k

SUN_WHITE = np.array([.95, 1., 1.11], np.float32)   # the light of Zermatt's day, to white
DAWN_WHITE = np.array([1.13, 1., .87], np.float32)
SNOW_TOP = 1.4   # how bright a sunny day's brightest snow may be before the curve, whose white is 2

def tone(exr, png, back):
    """linear light to the frame: an exposure set by the scene's own brightness, the glow a lens
    puts round lit windows and lamps, and a filmic shoulder so sunlit snow keeps its shape. Returns
    the exposure"""
    px = picture(exr); h, w = px.shape[:2]
    alpha = px[..., 3:4]
    px = px[..., :3]
    lum = px @ np.array([.2126, .7152, .0722], np.float32)
    seen = alpha[..., 0] > .95
    # metered as a photographer would, on the scene and not its lights: the lamps, lit windows and
    # their pools on the snow left out, or a lit village set the dusk mountains near black
    l = lum[seen]; l = l[l < 4 * np.median(l)]
    key = np.exp(np.mean(np.log(np.clip(l, 1e-4, None))))
    gain = A.key / key * 2 ** A.exposure
    # and in the sun not past its snow: metered on dark stones and a lake alone, a first snow burnt out to
    # a white without a shape. The brightest thirtieth of the scene is held under the shoulder's end
    if A.sunel > 5 and not A.overcast: gain = min(gain, SNOW_TOP / np.percentile(lum[seen], 97))
    # by day the camera is set for the sun, as anyone's is: snow in it is white, and not the cream the
    # low winter sun really is. At its rise the village lies in the blue of the sky alone, and is warmed a little
    if not (A.overcast or A.snowline or A.ice or A.dusted):
        white = SUN_WHITE if A.sunel > 5 else DAWN_WHITE if A.sunel > 0 else None
        if white is not None: px = px * white; back = back * white
        # over a white valley full of lamps the night sky is not black, and the dusk's outshines the snow
        if A.sunel < -3: back = back * 2.4
    c = by_moon(px * gain)
    # the glow: what is far brighter than its scene, spread wide and faint, and close and stronger;
    # only over the land, whose light it is (the sky's own glow is the sky's frame's)
    hot = np.clip(c - 1.5 * alpha, 0, None)
    s = max(1, round(w / 1440 * 3))
    c = c + (.08 * blur(hot, s) + .05 * blur(hot, 4 * s) + .03 * blur(hot, 14 * s)) * (alpha > .999)
    land = curve(c / np.maximum(alpha, 1e-3)); sky = curve(back * gain)
    save(png, land * alpha + sky * (1 - alpha))
    # how much of each pixel the land covers, for matte.py
    save(os.path.splitext(png)[0] + '.cover.png', np.repeat(alpha, 3, 2))
    print('key', key, 'gain', gain, 'of', A.key / key * 2 ** A.exposure)
    return gain

if A.clouds:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import clouds
    clear(); sky(); device(); _deck = [float(v) for v in A.deck.split(',')]
    if A.sheet:
        clouds.overcast(A.clouds, float(EYE[1]), local(*[np.array([c]) for c in P['target']])[0], *map(int, A.plan.split('x')), A.samples // 4, 24, base=_deck[0], rows=_deck[1:], summer=bool(A.snowline))
        sys.stdout.flush(); os._exit(0)
    clouds.deck(A.clouds, float(EYE[1]), local(*[np.array([c]) for c in P['target']])[0], float(P['fov']), *map(int, A.plan.split('x')), A.samples, A.cover, A.bounces, A.crop,
                base=_deck[0], rows=_deck[1:], band=A.band and [float(v) for v in A.band.split(',')], summer=bool(A.snowline), mask=A.mask)
    sys.stdout.flush(); os._exit(0)
clear(); ground(); buildings(); trees(); reeds(); sky(); far_ridge(); lamps(); camera()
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

def distance_shader(nt, out, L):
    """how far the camera's ray has come, as the material's light; L is the water's level"""
    cam = new(nt, 'ShaderNodeCameraData'); em = new(nt, 'ShaderNodeEmission')
    lp = new(nt, 'ShaderNodeLightPath'); glossy = lp.outputs['Is Glossy Ray']
    # seen in the mirror: the path's length is the camera's distance to the point mirrored in the
    # water's plane (the nearest lake's level; the camera is at the origin)
    geo = new(nt, 'ShaderNodeNewGeometry'); sp = new(nt, 'ShaderNodeSeparateXYZ'); link(nt, geo.outputs['Position'], sp.inputs[0])
    mz = new(nt, 'ShaderNodeCombineXYZ'); link(nt, sp.outputs[0], mz.inputs[0]); link(nt, sp.outputs[1], mz.inputs[1])
    link(nt, math_node(nt, 'SUBTRACT', 2 * L, sp.outputs[2]), mz.inputs[2])
    dist = new(nt, 'ShaderNodeMix'); link(nt, glossy, dist.inputs['Factor'])
    link(nt, cam.outputs['View Distance'], dist.inputs['A']); link(nt, vmath(nt, 'LENGTH', mz.outputs[0]), dist.inputs['B'])
    rg = new(nt, 'ShaderNodeCombineXYZ'); link(nt, dist.outputs['Result'], rg.inputs[0]); link(nt, glossy, rg.inputs[1]); link(nt, glossy, rg.inputs[2])
    link(nt, rg.outputs[0], em.inputs['Color'])
    mirror = new(nt, 'ShaderNodeBsdfGlossy'); mirror.inputs['Roughness'].default_value = 0.; mirror.inputs['Color'].default_value = (1, 1, 1, 1)
    oa = new(nt, 'ShaderNodeAttribute'); oa.attribute_type = 'OBJECT'; oa.attribute_name = 'water'
    sh = new(nt, 'ShaderNodeMixShader'); link(nt, math_node(nt, 'MULTIPLY', oa.outputs['Fac'], lp.outputs['Is Camera Ray']), sh.inputs[0])
    link(nt, em.outputs[0], sh.inputs[1]); link(nt, mirror.outputs[0], sh.inputs[2])
    link(nt, sh.outputs[0], out.inputs['Surface'])
    # between a fir's needles the ray goes on
    cut = nt.nodes.get('cut')
    if cut: link(nt, sh.outputs[0], cut.inputs[2]); link(nt, cut.outputs[0], out.inputs['Surface'])

def depth():
    """the app's depth map: disparity, 1 at 10 m and 0 for the sky, 16 bits over red and green. Drawn
    as the length of the camera's ray to the first thing it meets, one ray through each pixel's
    middle, as the renderer's depth pass: an edge pixel is the one or the other, never a blend. Still
    water is a mirror, as in the renderer: its pixel is as far as the reflected ray goes, and marked
    blue for the phone's live ripples: 128 where all of it shows the sky, up to 255 all land"""
    sc = bpy.context.scene; device()
    # a stem far narrower than a pixel is the water's: by the one ray through each middle half of its pixels
    # were near and half far, and a fog left it as pepper on the lake
    if 'sparse' in bpy.data.objects: bpy.data.objects['sparse'].hide_render = True
    lv = P['fine_sheet'] if 'fine_sheet' in P else np.full((1, 1), np.nan)
    rows = np.nonzero(~np.isnan(lv).all(1))[0]
    L = float(np.nanmedian(lv[rows[0]]) - EYE[1]) if len(rows) else 0.
    # in each material's own tree and not as the view layer's override, which drops the displacement with the
    # rest: the crags' ribs and teeth stood in the picture and were sky on the map
    plain = bpy.data.materials.new('distance'); plain.use_nodes = True
    for ob in sc.objects:
        if ob.type != 'MESH': continue
        if not ob.data.materials: ob.data.materials.append(plain)
        for k in range(len(ob.data.materials)):
            if ob.data.materials[k] is None: ob.data.materials[k] = plain
    for m in bpy.data.materials:
        if not m.node_tree: continue
        out = m.node_tree.get_output_node('CYCLES')
        if not out: continue
        for l in [*out.inputs['Surface'].links, *out.inputs['Volume'].links]: m.node_tree.links.remove(l)
        distance_shader(m.node_tree, out, L); m.cycles.emission_sampling = 'NONE'
    w = sc.world; w.node_tree.nodes.clear(); o = w.node_tree.nodes.new('ShaderNodeOutputWorld')
    # the sky in the mirror: no distance, but still the water
    wl = w.node_tree.nodes.new('ShaderNodeLightPath'); we = w.node_tree.nodes.new('ShaderNodeEmission')
    wc = w.node_tree.nodes.new('ShaderNodeCombineXYZ'); w.node_tree.links.new(wl.outputs['Is Glossy Ray'], wc.inputs[1])
    w.node_tree.links.new(wc.outputs[0], we.inputs['Color']); w.node_tree.links.new(we.outputs[0], o.inputs['Surface'])
    w.cycles.sampling_method = 'NONE'
    for ob in sc.objects:
        if ob.type == 'LIGHT': ob.hide_render = True
    sc.cycles.samples = 1; sc.cycles.use_denoising = False; sc.cycles.max_bounces = 1; sc.cycles.glossy_bounces = 1
    sc.cycles.diffuse_bounces = 0; sc.cycles.transmission_bounces = 0; sc.cycles.transparent_max_bounces = 64
    sc.cycles.pixel_filter_type = 'BOX'; sc.cycles.filter_width = .01; sc.cycles.seed = 0
    sc.view_settings.view_transform = 'Standard'
    sc.render.image_settings.file_format = 'OPEN_EXR'; sc.render.image_settings.color_depth = '32'
    def shot(name):
        exr = os.path.splitext(A.depth)[0] + name + '.exr'; sc.render.filepath = os.path.abspath(exr)
        bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(os.path.abspath(exr)); W, H = im.size
        px = np.empty(W * H * 4, np.float32); im.pixels.foreach_get(px); return px.reshape(H, W, 4)
    px = shot(''); H, W = px.shape[:2]; t = px[..., 0]; wet = px[..., 1] > .5
    # how much of a pixel of the water shows land and not sky: the frame's alpha is the water's own
    # there, and a reed's image a third of a pixel wide had to be the one or the other
    sc.cycles.samples = 64; sc.cycles.filter_width = 1.
    px = shot('.mirror'); shown = np.clip(px[..., 2] / np.maximum(px[..., 1], 1e-3), 0, 1)
    v = np.where(t > 0, 10. / np.maximum(t, 10.), 0.)
    q = np.floor(v * 65535. + .5)
    rgb = np.stack([np.floor(q / 256.), q % 256., np.where(wet, 128. + np.round(127. * shown), 0.)], -1) / 255.
    img = bpy.data.images.new('depth', W, H, alpha=False); img.colorspace_settings.name = 'Non-Color'
    img.pixels.foreach_set(np.concatenate([rgb, np.ones((H, W, 1))], 2).astype(np.float32).ravel())
    img.filepath_raw = os.path.abspath(A.depth); img.file_format = 'PNG'; img.save()
    print('sky share', float(((t <= 0) & ~wet).mean()), 'water share', float(wet.mean()))

if A.blend: bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(A.blend))
if A.probe: probe()
elif A.depth: depth()
else: render()
