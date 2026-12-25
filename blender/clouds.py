"""The deck of clouds for the phone, by the path tracer: cumulus modelled as heaps on heaps of
round billows, set about the sky over the view and lit by the same sky and sun as the frames. Drawn as
the plan the phone's shader reads (Parallax.kt; plan.py makes it out of this light): across, one repeat of the deck, every column seen
straight on; up, the deck's height over the eye per metre ahead. Called by scene.py (--clouds)."""
import math, os, sys
import numpy as np
import bpy
from mathutils import Vector

SPAN = 16000.                     # as in Places.kt
BASE, Q0, Q1 = 5200., .015, .5    # the deck's base, metres over the sea, and the plan's rows: a place's own by deck()
BAND = None                       # from, to: the metres ahead a belt of clouds before a mountain keeps to
HIGH = 8500.                      # and the wisps of ice over it
RE = 6371000.
# the deck in three sheets by distance: from, to, metres a voxel. One volume for
# all the clouds of a sheet: Cycles takes seconds to prepare each object's. A repeat of the deck is a
# whole number of voxels, or a cloud on its edge would not meet itself
SHEETS = ((3000., 16000., 8.), (16000., 45000., 25.), (45000., 100000., 50.))
SKIN = 48.                        # metres in from a cloud's edge, and out, that the grid tells apart
BILLOWS = ((95., 46.), (42., 24.), (19., 11.))   # the edge's own, too fine for the grid: size and height, metres
COARSE = 100.                     # metres a voxel of the grid that tells whose turn it is
OPAQUE = .06                      # extinction a metre in the thick of it: opaque within some fifty metres

def smooth(a, b, x):
    x = np.clip((x - a) / (b - a), 0, 1); return x * x * (3 - 2 * x)

def noise(rng, shape, cell):
    """smooth noise, -1 to 1, on a grid: a coarse lattice of random numbers drawn out axis by axis"""
    n = rng.uniform(-1, 1, [int(s / cell) + 2 for s in shape]).astype(np.float32)
    for ax, s in enumerate(shape):
        x = np.arange(s) / cell; i = x.astype(int); f = (x - i).astype(np.float32); f = f * f * (3 - 2 * f)
        f = f.reshape([-1 if k == ax else 1 for k in range(3)])
        n = np.take(n, i, ax) * (1 - f) + np.take(n, i + 1, ax) * f
    return n

def heap(rng, width, height, ragged, vox):
    """one cumulus, its density on a grid (x, y, up): rising bubbles, each with smaller ones breaking out
    over its upper side, and so on down to the grid, over a base cut flat where the damp air condenses"""
    # room for the farthest bubbles: a cloud cut off by its box shows a straight edge
    pad = 160. + vox
    # and a bubble by its own: what is torn off below may as well billow out, this far at most
    out = min(.55 * 196 * 1.25 * ragged, 190.)
    shape = [int((width * 2.1 + 2 * pad) / vox)] * 2 + [int((height * 1.6 + pad) / vox)]
    field = np.full(shape, -200., np.float32)
    mid = np.array([shape[0] / 2, shape[1] / 2, 0.]) * vox
    def bubble(c, r):
        lo = np.maximum(((c - r - out) / vox).astype(int), 0); hi = np.minimum(((c + r + out) / vox).astype(int) + 1, shape)
        if (lo >= hi).any(): return
        g = [((np.arange(a, b) * vox - o) ** 2).astype(np.float32) for a, b, o in zip(lo, hi, c)]
        d = r - np.sqrt(g[0][:, None, None] + g[1][None, :, None] + g[2][None, None, :])
        s = field[lo[0]:hi[0], lo[1]:hi[1], lo[2]:hi[2]]; np.maximum(s, d, out=s)
    def grow(c, r, level):
        bubble(c, r)
        if level == 0 or r < 2.2 * vox: return
        for _ in range(11 if level > 1 else 9):
            d = rng.normal(size=3); d[2] = d[2] * .8 + .35; d /= np.linalg.norm(d)
            k = rng.uniform(.28, .5); q = c + d * r * rng.uniform(.78, .98)
            if q[2] > -.2 * r * k: grow(q, r * k, level - 1)
    # the towers: a wide low body, and on it a few that rise, the highest near the middle
    n = max(5, int(width / 210))
    for i in range(n):
        u = math.sqrt((i + .5) / n); a = i * 2.4 + rng.uniform(-.5, .5)
        p = np.array([math.cos(a), math.sin(a) * .75]) * u * width * .42
        top = height * (1 - .7 * u ** 1.6) * rng.uniform(.6, 1.1)
        r = min(max(top * .6, width * .1), width * .2) * rng.uniform(.85, 1.15)
        z = r * .25
        while True:   # bubbles one over another up to the tower's top, narrower as they rise
            grow(mid + np.array([p[0], p[1], z]), r, 3)
            if z + r > top: break
            z += r * .75; r *= rng.uniform(.75, .92); p = p + rng.normal(size=2) * r * .3
            if r < 60: break
    # only what the bubbles reach is worth the noise
    on = [np.nonzero((field > -out).any(tuple(k for k in range(3) if k != ax)))[0] for ax in range(3)]
    if not len(on[0]): return None
    at = [int(o[0]) for o in on]; field = field[tuple(slice(o[0], o[-1] + 1) for o in on)]; shape = list(field.shape); mid = mid - np.array(at) * vox
    # air torn in at the edges, finer and finer: round heads between sharp creases, as the bubbles
    # themselves are, and more of it low down and on a small cloud, which is drying out
    up = (np.arange(shape[2]) * vox / height).astype(np.float32)[None, None, :]; torn = ragged * (1.25 - .5 * np.clip(up, 0, 1))
    for cell, amp in ((420, 60), (180, 46), (85, 46), (42, 30), (21, 14)):
        if cell > 1.6 * vox: field += (.55 - 1.6 * np.abs(noise(rng, shape, cell / vox))) * amp * torn
    z = (np.arange(shape[2]) * vox).astype(np.float32)[None, None, :]
    floor = 70. + 26. * noise(rng, shape[:2] + [1], 300 / vox)
    # how deep within the cloud, in metres about its edge: how dense is the material's to say
    dens = np.clip(.5 + np.minimum(field, z - floor) / (2 * SKIN), 0, 1)
    dens[dens < .004] = 0.
    on = [np.nonzero(dens.any(tuple(k for k in range(3) if k != ax)))[0] for ax in range(3)]
    if not len(on[0]): return None
    a, b = [int(o[0]) for o in on], [int(o[-1]) + 1 for o in on]
    return dens[a[0]:b[0], a[1]:b[1], a[2]:b[2]], np.array(a) * vox - mid

def droplets(nt, skin, billows, soft, opaque):
    """how dense a cloud is and its scattering: within the grid's edge, which small billows break up, each size
    with smaller ones on it, down to a few metres: in the grid they would take a hundred times the memory"""
    new = nt.nodes.new; link = nt.links.new
    def calc(op, a, b, clamp=False):
        n = new('ShaderNodeMath'); n.operation = op; n.use_clamp = clamp
        for s, v in zip(n.inputs, (a, b)):
            if isinstance(v, (int, float)): s.default_value = v
            else: link(v, s)
        return n.outputs[0]
    at = new('ShaderNodeAttribute'); at.attribute_name = 'density'; geo = new('ShaderNodeNewGeometry')
    deep = calc('MULTIPLY', calc('SUBTRACT', at.outputs['Fac'], .5), 2 * skin)
    for size, much in billows:
        v = new('ShaderNodeTexVoronoi'); v.inputs['Scale'].default_value = 1. / size; link(geo.outputs['Position'], v.inputs['Vector'])
        # more torn out than put on: what is put on past the cloud's edge hangs there as a ball
        deep = calc('ADD', deep, calc('MULTIPLY', calc('SUBTRACT', .25, v.outputs['Distance']), much))
    dens = calc('MULTIPLY', calc('DIVIDE', deep, soft, True), opaque)
    sc = new('ShaderNodeVolumeScatter'); sc.inputs['Color'].default_value = (1, 1, 1, 1); link(dens, sc.inputs['Density'])
    # droplets throw the light forward: the bright rims round a cloud before the sun. Milder than the
    # real .85, which only takes more bounces to come out as soft
    sc.inputs['Anisotropy'].default_value = .55
    return dens, sc

def unlit(nt, dens, hue):
    """a cloud that glows in hue, a socket or a colour, as much as it hides: its opacity as a colour"""
    new = nt.nodes.new; link = nt.links.new
    dark = new('ShaderNodeVolumeAbsorption'); dark.inputs['Color'].default_value = (0, 0, 0, 1); link(dens, dark.inputs['Density'])
    glow = new('ShaderNodeEmission'); link(dens, glow.inputs['Strength'])
    if isinstance(hue, tuple): glow.inputs['Color'].default_value = hue
    else: link(hue, glow.inputs['Color'])
    flat = new('ShaderNodeAddShader'); link(dark.outputs[0], flat.inputs[0]); link(glow.outputs[0], flat.inputs[1])
    return flat

def material():
    """the clouds as they are lit; and the same ones unlit, glowing by their turn in the order (turns): red so
    much, green all of it"""
    m = bpy.data.materials.new('cloud'); m.use_nodes = True; nt = m.node_tree; nt.nodes.clear()
    new = nt.nodes.new; link = nt.links.new
    dens, sc = droplets(nt, SKIN, BILLOWS, 18., OPAQUE)
    turn = new('ShaderNodeAttribute'); turn.attribute_name = 'turn'; hue = new('ShaderNodeCombineColor'); hue.inputs[1].default_value = 1.; link(turn.outputs['Fac'], hue.inputs[0])
    flat = unlit(nt, dens, hue.outputs[0])
    out = new('ShaderNodeOutputMaterial'); link(sc.outputs[0], out.inputs['Volume'])
    return m, lambda: link(flat.outputs[0], out.inputs['Volume'])

def camera(ahead, wide):
    cam = bpy.data.cameras.new('plan'); ob = bpy.data.objects.new('plan', cam); sc = bpy.context.scene
    sc.collection.objects.link(ob); sc.camera = ob
    ob.rotation_euler = Vector((ahead[0], ahead[1], 0)).to_track_quat('-Z', 'Y').to_euler()
    cam.type = 'CUSTOM'; cam.clip_start = 1.; cam.clip_end = 400000.
    t = bpy.data.texts.new('plan.osl')
    t.write(f"""shader plan(output point position = 0, output vector direction = 0, output color throughput = 1) {{
  point p = camera_shader_raster_position();
  position = point((p[0] - .5) * {SPAN * wide}, 0, 0);
  direction = normalize(vector(0, {Q0} + ({Q1} - {Q0}) * p[1], 1));
}}
""")
    cam.custom_mode = 'INTERNAL'; cam.custom_shader = t
    return ob

def volume(vdb, name, dens, vox, turn, mat):
    grids = [vdb.FloatGrid()]; g = grids[0]; step = 128
    for i in range(0, dens.shape[1], step): g.copyFromArray(dens[:, i:i + step].astype(np.float32) / 255, ijk=(0, i, 0), tolerance=.004)
    g.name = 'density'; g.gridClass = vdb.GridClass.FOG_VOLUME
    g.transform = vdb.createLinearTransform(voxelSize=vox)
    if turn is not None:
        t = vdb.FloatGrid(); t.copyFromArray(np.repeat(turn[..., None], int(dens.shape[2] * vox / COARSE) + 2, 2).astype(np.float32)); t.name = 'turn'; t.gridClass = vdb.GridClass.FOG_VOLUME
        t.transform = vdb.createLinearTransform(voxelSize=COARSE); grids.append(t)
    path = os.path.join(bpy.app.tempdir, name + '.vdb'); vdb.write(path, grids=grids)
    v = bpy.data.volumes.new(name); v.filepath = path; v.materials.append(mat)
    return v

def spots(rng, up, cover):
    """where the clouds stand: across, ahead, width, height, how torn, and how much the plan draws them out"""
    # width, height, how torn, how often
    if BAND: return belt(rng, up)
    kinds = np.array([(700, 200, 1.3, .2), (1000, 330, 1.15, .22), (1400, 520, 1.05, .2), (1900, 740, 1., .12), (2400, 950, .95, .05), (1500, 800, 1., .08), (500, 130, 1.5, .13)])
    z0, z1 = SHEETS[0][0], SHEETS[-1][1]; got, area, want = [], 0., cover * SPAN * (z1 - z0)
    for _ in range(6000):
        if area > want: break
        x, z = rng.uniform(-SPAN / 2, SPAN / 2), z0 + (z1 - z0) * rng.uniform() ** 1.5
        # far off they stand one behind another: as many there would close into a wall along the horizon
        if rng.uniform() > (min(1., 14000. / z)) ** .8: continue
        # patches of a few km with more, and clearer lanes between them
        lane = math.sin(2 * math.pi * x / SPAN + z / 5200.) + math.sin(4 * math.pi * x / SPAN - z / 3100. + 2.)
        if lane < rng.uniform(-2., 1.): continue
        w, h, torn, _ = kinds[rng.choice(len(kinds), p=kinds[:, 3])]; w *= rng.uniform(.8, 1.2); h *= rng.uniform(.8, 1.15)
        # the phone draws the plan in or out across by the distance (Parallax.kt, squash): the clouds are
        # drawn out as much, so they come out as they are
        wide = math.sqrt(4 * up / z); r = w / 2 * max(1., wide)
        if any(math.hypot((x - a + SPAN / 2) % SPAN - SPAN / 2, (z - b) * .8) < r + c for a, b, c, *_ in got): continue
        got.append((x, z, r, w, h, torn, wide)); area += math.pi * r * r * .7
    return got

def belt(rng, up):
    """a belt round a mountain, as the day's warmth leaves it on one that stands alone in a plain: a layer
    of low flat heaps along its slopes, thick in places and torn in others, a taller one here and there"""
    z0, z1 = BAND; got = []; phase = rng.uniform(0, 2 * math.pi, 2)
    for _ in range(260):
        x, z = rng.uniform(-SPAN / 2, SPAN / 2), rng.uniform(z0, z1); u = 2 * math.pi * x / SPAN
        thick = .5 + .3 * math.sin(u + phase[0]) + .3 * math.sin(3 * u + phase[1])
        if rng.uniform() > thick: continue
        w = rng.uniform(500, 1500); h = w * rng.uniform(.16, .34) * (1.7 if rng.uniform() < .1 else 1.)
        if any(math.hypot((x - a + SPAN / 2) % SPAN - SPAN / 2, z - b) < (w + c) * .3 for a, b, _, c, *_ in got): continue
        got.append((x, z, w / 2, w, h, 1.35, math.sqrt(4 * up / z)))
    return got

def turns(got, up):
    """each cloud's turn to come as the sky fills, 1 the first and toward 0 the last: every next one far
    from those there. One behind another, as seen, comes after it, or the other gone would leave a bite in
    it; those grown together come as one"""
    n = len(got); x, z, w, h, wide = np.array([(c[0], c[1], c[3], c[4], c[6]) for c in got]).T
    dx = abs((x[:, None] - x + SPAN / 2) % SPAN - SPAN / 2); half = w * wide / 2
    one = np.hypot(dx / np.sqrt(wide[:, None] * wide), z[:, None] - z) < (w[:, None] + w) * .45
    for _ in range(n): one = one | (one @ one)
    group = one.argmax(1); low, high = up / z, (up + 1.3 * h) / z
    over = (dx < half[:, None] + half) & (low[:, None] < high) & (low < high[:, None])
    before = np.array([[bool((over[np.ix_(group == a, group == b)] & (z[group == b] < z[group == a][:, None])).any()) and a != b for b in range(n)] for a in range(n)])
    apart = np.hypot(dx / 2500, 3 * (np.log(z)[:, None] - np.log(z))); left = sorted(set(group)); there = []; out = np.zeros(n)
    while left:
        free = [g for g in left if not before[g, left].any()] or [min(left, key=lambda g: z[group == g].min())]
        g = max(free, key=lambda g: apart[np.ix_(group == g, there)].min() if there else -abs(math.log(z[g] / z.min()) - .4))
        out[group == g] = 1 - .95 * len(there) / n; there += list(np.nonzero(group == g)[0]); left.remove(g)
    return out

def empty(got):
    """how bare the barest stretch of sky gets as the deck drifts by, against the whole: 0 as full, 1 bare"""
    near = [(x, w * h * wide / z ** 2) for x, z, _, w, h, _, wide in got if BAND or SHEETS[0][0] + 1500 < z < 18000]
    seen = [sum(a * max(0., 1 - abs((x - c + SPAN / 2) % SPAN - SPAN / 2) / 2500.) for x, a in near) for c in np.arange(64) / 64 * SPAN]
    return 1 - min(seen) / max(np.mean(seen), 1e-9)

def lay(ob, ahead, a, b, side, up):
    """the grid from a to b metres ahead over the view, up metres over the eye there where it is level"""
    drop = lambda d: d * d / (2 * RE)   # the earth curves away beneath
    tilt = math.atan2(drop(b) - drop(a), b - a)   # each sheet a tilted plane along the curve's chord
    x, z = -SPAN / 2 - side, a - side
    # the tilt first and then the turn: the other way round the deck leaned to a side, and its edges met askew
    ob.rotation_mode = 'XYZ'; ob.rotation_euler = (-tilt, 0, math.atan2(-ahead[0], ahead[1]))
    ob.location = (ahead[1] * x + ahead[0] * z, -ahead[0] * x + ahead[1] * z, up - drop(a) + side * math.tan(tilt))

def place(eye, ahead, cover, seed):
    """the clouds about the sky: near ones apart, as the view shows them one by one. Those at an edge of
    the deck stand a repeat over too, past the other edge, for light and shade"""
    import openvdb as vdb
    rng = np.random.default_rng(seed); up = BASE - eye; side = 1500.
    mat, dim = material()
    # bytes: the fine sheet is nearly a billion voxels
    grids = [np.zeros((int((SPAN + 2 * side) / v), int((b - a + 2 * side) / v), int(1900. / v)), np.uint8) for a, b, v in SHEETS]
    # of many skies the one that never goes bare for long
    sky = min((spots(np.random.default_rng([seed, k]), up, cover) for k in range(60)), key=empty)
    order = turns(sky, up); cx, cz, cr = np.array([(c[0], c[1], c[2]) for c in sky]).T
    for x, z, _, w, h, torn, wide in sky:
        n = [a <= z < b for a, b, _ in SHEETS].index(True); a, _, vox = SHEETS[n]
        got = heap(rng, w, h, torn, vox)
        if got is None: continue
        dens, off = got; off[0] *= wide
        at = np.arange(int(dens.shape[0] * wide)) / wide; i = np.minimum(at.astype(int), dens.shape[0] - 1); j = np.minimum(i + 1, dens.shape[0] - 1)
        t = (at - i).astype(np.float32)[:, None, None]; dens = dens[i] * (1 - t) + dens[j] * t
        dens = (dens * 255 + .5).astype(np.uint8); G = grids[n]
        for k in (-1, 0, 1):
            at = np.round(np.array([x + k * SPAN + off[0] + SPAN / 2 + side, z + off[1] - a + side, off[2]]) / vox).astype(int)
            lo, hi = np.maximum(at, 0), np.minimum(at + dens.shape, G.shape)
            if (lo >= hi).any(): continue
            g = G[lo[0]:hi[0], lo[1]:hi[1], lo[2]:hi[2]]; np.maximum(g, dens[tuple(slice(l - t, u - t) for l, u, t in zip(lo, hi, at))], out=g)
    for n, ((a, b, vox), G) in enumerate(zip(SHEETS, grids)):
        # the turn of the cloud that is the nearest, all the way up
        gx, gz = np.meshgrid(np.arange(int((SPAN + 2 * side) / COARSE) + 2) * COARSE - SPAN / 2 - side, np.arange(int((b - a + 2 * side) / COARSE) + 2) * COARSE + a - side, indexing='ij')
        far = np.stack([np.hypot((gx - i + SPAN / 2) % SPAN - SPAN / 2, gz - j) / r for i, j, r in zip(cx, cz, cr)])
        ob = bpy.data.objects.new(f'clouds{n}', volume(vdb, f'clouds{n}', G, vox, order[far.argmin(0)], mat)); bpy.context.scene.collection.objects.link(ob)
        lay(ob, ahead, a, b, side, up - 70.)
    print('clouds', len(sky), 'near', sum(c[1] < SHEETS[0][1] for c in sky), 'empty', round(empty(sky), 2))
    return dim

def ground(eye, summer):
    """the snow far below, or a dry summer's plain, which lights the clouds' undersides"""
    me = bpy.data.meshes.new('snow'); r = 250000.
    me.from_pydata([(-r, -r, 0), (r, -r, 0), (r, r, 0), (-r, r, 0)], [], [(0, 1, 2, 3)])
    ob = bpy.data.objects.new('snow', me); ob.location = (0, 0, min(1800. - eye, -100.)); bpy.context.scene.collection.objects.link(ob)
    m = bpy.data.materials.new('snow'); m.use_nodes = True
    b = m.node_tree.nodes['Principled BSDF']; b.inputs['Base Color'].default_value = (.2, .18, .13, 1) if summer else (.5, .52, .56, 1); b.inputs['Roughness'].default_value = 1.
    me.materials.append(m)

def shoot(path, samples, w, h, bounces, denoise=True, clear=True):
    sc = bpy.context.scene; c = sc.cycles
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = w, h, 100
    c.samples = samples; c.use_denoising = denoise; c.max_bounces = c.volume_bounces = bounces; c.use_light_tree = False; c.transparent_max_bounces = 64
    c.use_adaptive_sampling = True; c.adaptive_threshold = .02
    sc.render.film_transparent = clear; c.pixel_filter_type = 'BOX'; c.filter_width = 1.
    sc.render.image_settings.file_format = 'OPEN_EXR'; sc.render.image_settings.color_depth = '32'
    sc.render.filepath = os.path.abspath(path); bpy.ops.render.render(write_still=True)
    im = bpy.data.images.load(sc.render.filepath); px = np.empty(im.size[0] * im.size[1] * 4, np.float32); im.pixels.foreach_get(px)
    return px.reshape(im.size[1], im.size[0], 4)

def joined(px, m):
    """a plan rendered m columns wider each way, its two edges faded into each other: each was lit and
    denoised without what lies past it, and a cloud across them showed a seam"""
    w = px.shape[1] - 2 * m; own = px[:, m:m + w].copy(); k = (np.arange(m, dtype=np.float32) + .5)[None, :, None] / m / 2
    own[:, :m] = own[:, :m] * (.5 + k) + px[:, m + w:] * (.5 - k)
    own[:, w - m:] = own[:, w - m:] * (1 - k) + px[:, :m] * k
    return own

def wisps(out, eye):
    """the light of thin high ice by the height in the view: a layer of it so thin that the low sun gets
    through, a crystal's glint at a time, averaged across"""
    r, thick, tau = 240000., 300., .004
    me = bpy.data.meshes.new('ice'); z0, z1 = HIGH - eye, HIGH - eye + thick
    me.from_pydata([(x, y, z) for z in (z0, z1) for x, y in ((-r, -r), (r, -r), (r, r), (-r, r))], [],
                   [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])
    ob = bpy.data.objects.new('ice', me); bpy.context.scene.collection.objects.link(ob)
    m = bpy.data.materials.new('ice'); m.use_nodes = True; nt = m.node_tree; nt.nodes.clear()
    sc = nt.nodes.new('ShaderNodeVolumeScatter'); sc.inputs['Color'].default_value = (1, 1, 1, 1); sc.inputs['Density'].default_value = tau / thick
    sc.inputs['Anisotropy'].default_value = .75   # ice throws the light forward more than drops do
    o = nt.nodes.new('ShaderNodeOutputMaterial'); nt.links.new(sc.outputs[0], o.inputs['Volume']); me.materials.append(m)
    px = shoot(out + '.ice.exr', 512, 128, 128, 1, False)
    # over a dozen rows: the light changes slowly up the sky, and few rays met a crystal
    soft = lambda v: np.stack([np.convolve(np.pad(c, 6, mode='edge'), np.ones(13) / 13, 'valid') for c in v.T], 1)
    ob.hide_render = True
    return soft(px[..., :3].sum(1)) / np.maximum(soft(px[..., 3:].sum(1)), 1e-6)

def rolls(rng, x, z, y, cell):
    """smooth noise on a grid, -1 to 1, that repeats across after SPAN"""
    n = round(SPAN / cell); L = rng.uniform(-1, 1, (n, int(np.ptp(z) / cell) + 3, int(np.ptp(y) / cell) + 3)).astype(np.float32)
    for ax, v in enumerate((x / SPAN * n, (z - z[0]) / cell, (y - y[0]) / cell)):
        i = np.floor(v).astype(int); f = (v - i).astype(np.float32); f = f * f * (3 - 2 * f); f = f.reshape([-1 if k == ax else 1 for k in range(3)])
        L = np.take(L, i, ax, mode='wrap') * (1 - f) + np.take(L, i + 1, ax, mode='wrap') * f
    return L

def overcast(out, eye, target, w, h, samples, bounces, seed=5, base=None, rows=None, summer=False):
    """OUT.npz: the light under a closed deck, bottom row first: a layer of cloud over all the view, lumpy
    below, thick here and thin there, through which the day comes down"""
    import openvdb as vdb, lattice
    global BASE, Q0, Q1
    BASE = base or BASE; Q0, Q1 = rows or (Q0, Q1); up = BASE - eye; side = 1500.; skin = 300.
    ahead = np.array(target[:2]) / math.hypot(*target[:2]); m = w // 64; camera(ahead, 1 + 2 * m / w); ground(eye, summer)
    mat = bpy.data.materials.new('overcast'); mat.use_nodes = True; nt = mat.node_tree; nt.nodes.clear()
    # thinner than a cumulus: as dense, it let no light through that could tell thick from thin
    _, sc = droplets(nt, skin, ((130., 80.), (60., 38.), (28., 16.)), 60., .02)
    nt.links.new(sc.outputs[0], nt.nodes.new('ShaderNodeOutputMaterial').inputs['Volume'])
    for n, (a, b, vox) in enumerate(((3000., 16000., 40.), (16000., 45000., 100.), (45000., 100000., 200.))):
        x = np.arange(int((SPAN + 2 * side) / vox)) * vox - side; z = np.arange(int((b - a + 2 * side) / vox)) * vox + a - side; y = np.arange(int(2900. / vox)) * vox
        X, Z = x[:, None], z[None, :]; vn = lattice.vnoise
        low = 60 + 620 * lattice.base_at(X, Z)
        wide = .6 * vn(X / 8000, 3., Z / 7000, 2) + .4 * vn(X / 3200, 5., Z / 3000, 5); fine = .6 * vn(X / (SPAN / 18), 7., Z / 900, 18) + .4 * vn(X / (SPAN / 40), 9., Z / 420, 40)
        high = low + 1300 * np.clip(1.25 - .75 * wide - .9 * fine, .12, 1)
        f = np.minimum(y - low[..., None], high[..., None] - y).astype(np.float32)
        # over every sheet the same rolls where they meet
        for cell, much in ((640., 230.), (300., 150.), (150., 80.)):
            if cell > 1.6 * vox: f += (.45 - 1.5 * np.abs(rolls(np.random.default_rng([seed, int(cell)]), x, z, y, cell))) * much
        f = (np.clip(.5 + f / (2 * skin), 0, 1) * 255 + .5).astype(np.uint8)
        ob = bpy.data.objects.new(f'overcast{n}', volume(vdb, f'overcast{n}', f, vox, None, mat)); bpy.context.scene.collection.objects.link(ob); lay(ob, ahead, a, b, side, up - 200.)
    px = joined(shoot(out + '.exr', samples, w + 2 * m, h, bounces), m)
    np.savez_compressed(out, light=px[..., :3], alpha=px[..., 3])

def deck(out, eye, target, fov, w, h, samples, cover, bounces, crop=None, seed=5, base=None, rows=None, band=None, summer=False, mask=None):
    """OUT.npz: light (linear, times its opacity), the opacity its own rays met, the opacity drawn apart and
    the clouds' turns (as much), the clear sky behind and the high ice's light, bottom row first; and the
    view they are for"""
    global BASE, Q0, Q1, BAND, SHEETS
    BASE = base or BASE; Q0, Q1 = rows or (Q0, Q1)
    # as fine as a frame that looks at one belt through a long lens shows it
    if band: BAND = band; SHEETS = ((band[0] - 1500., band[1] + 1500., 12.5),)
    ahead = np.array(target[:2]) / math.hypot(*target[:2])
    samples = max(4, samples // 4)   # a cloud is soft all through: a quarter of a frame's rays, and the denoiser, do
    m = w // 64; camera(ahead, 1 + 2 * m / w); ground(eye, summer); r = bpy.context.scene.render
    if crop:   # a part of the plan, the rest left clear
        x, y, cw, ch = map(float, crop.split(',')); r.use_border = True
        r.border_min_x, r.border_max_x, r.border_min_y, r.border_max_y = (x + m) / (w + 2 * m), (x + m + cw) / (w + 2 * m), 1 - (y + ch) / h, 1 - y / h
    dim = place(eye, ahead, cover, seed)
    # the pink from opposite the sun lights the faces turned to it; when the view is that way it stands
    # behind the clouds, and as the one lamp it is drew a bright line round each
    bpy.context.view_layer.update()
    for ob in bpy.data.objects:
        if ob.name.startswith('belt') and (ob.matrix_world.to_3x3() @ Vector((0, 0, 1))).xy @ Vector(ahead) > 0: ob.hide_render = True
    a = joined(shoot(out + '.exr', samples, w + 2 * m, h, bounces), m)
    # how much they hide and whose turn it is, drawn as a glow: the renderer takes the grain out of a colour
    # but not out of its opacity, where it frayed every edge
    if mask and os.path.exists(mask): b = np.load(mask)['b']
    else:
        dim(); b = joined(shoot(out + '.turn.exr', 16, w + 2 * m, h, 0), m)
        if mask and not crop: np.savez_compressed(mask, b=b)
    r.use_border = False
    for ob in bpy.data.objects:
        if ob.type == 'VOLUME': ob.hide_render = True
    ice = wisps(out, eye)
    for ob in bpy.data.objects:
        if ob.type != 'CAMERA': ob.hide_render = True
    sky = np.median(shoot(out + '.sky.exr', 16, 32, 256, 0, False, False)[..., :3], 1)   # between the stars
    np.savez_compressed(out, light=a[..., :3], seen=a[..., 3], alpha=b[..., 1], turn=b[..., 0], sky=sky, ice=ice, q0=Q0, q1=Q1, band=bool(BAND), up=BASE - eye, high=HIGH - eye,
                        fov=fov, pitch=math.atan2(target[2], math.hypot(*target[:2])))
