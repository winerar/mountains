"""The firs beside the houses: three of Poly Haven's scanned trees (fir_tree_01, CC0), as light as a wallpaper
needs them, for blender/scene.py.

Usage: python -I blender/firs.py FIR.blend blender/tex/ph
  FIR.blend  fir_tree_01's 1k .blend with its textures beside it, from polyhaven.com
Writes fir_tree_01.npz: for each tree K of a, b and c the corners (Kv), their maps (Ku), the triangles (Kt) and each one's
material (Km: 0 wood, 1 twigs); one metre tall, the foot at the origin. And fir_tree_01_twig.png: the twigs'
colour and alpha; fir_tree_01_pad.png: where on a twig snow lies, a soft patch over its needles."""
import os, sys
import bpy, numpy as np
from PIL import Image, ImageFilter

def main(src, out):
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(src)); got = {}
    for k in 'abc':
        n = f'fir_tree_01_{k}_LOD1'; me = bpy.data.objects[n].data; me.calc_loop_triangles()
        T = me.loop_triangles; m = len(T)
        lo = np.empty(m * 3, np.int64); T.foreach_get('loops', lo)
        vi = np.empty(m * 3, np.int64); T.foreach_get('vertices', vi)
        mi = np.empty(m, np.int32); T.foreach_get('material_index', mi)
        co = np.empty(len(me.vertices) * 3, np.float32); me.vertices.foreach_get('co', co); co = co.reshape(-1, 3)
        uv = np.empty(len(me.loops) * 3, np.float32); me.attributes['UVMap'].data.foreach_get('vector', uv); uv = uv.reshape(-1, 3)[:, :2]
        z0, h = co[:, 2].min(), np.ptp(co[:, 2]); foot = co[co[:, 2] < z0 + .02 * h, :2].mean(0)
        # grown in a wood they are bare a long way up: beside a house a tree has its boughs down to the snow,
        # so the bare trunk is sunk in the ground
        twig = np.array(['twig' in x.name for x in me.materials]); zt = np.quantile(co[vi[np.repeat(twig[mi], 3)], 2], .01) - .5
        co = (co - [*foot, zt]) / (z0 + h - zt)
        # and as the mountains' spruces are, a narrow spire: drawn in or let out, height by height
        R = np.hypot(co[:, 0], co[:, 1]); lv = np.linspace(0, 1, 26); own = np.array([np.quantile(R[np.abs(co[:, 2] - z) < .04], .97) for z in lv])
        co[:, :2] *= np.interp(co[:, 2], lv, np.clip((.2 * (1 - lv) ** .85 + .012) / own, .3, 1.8))[:, None]
        # a corner for each place on the map: a twig's cards share points and not their maps
        key, ix = np.unique(np.concatenate([co[vi], uv[lo]], 1).astype(np.float32), axis=0, return_inverse=True)
        twig = np.array(['twig' in x.name or 'dead' in x.name for x in me.materials])
        got |= {k + 'v': key[:, :3].astype(np.float16), k + 'u': key[:, 3:], k + 't': ix.reshape(-1, 3).astype(np.int32), k + 'm': twig[mi].astype(np.uint8)}
        # twice over, turned: a spruce hides its trunk
        a = 2.4; c, z = np.cos(a), np.sin(a); b = got[k + 'v'].astype(np.float64) @ np.array([[c, z, 0], [-z, c, 0], [0, 0, 1]])
        got[k + 't'] = np.concatenate([got[k + 't'], got[k + 't'] + len(b)]); got[k + 'v'] = np.concatenate([got[k + 'v'], b.astype(np.float16)])
        got[k + 'u'] = np.tile(got[k + 'u'], (2, 1)); got[k + 'm'] = np.tile(got[k + 'm'], 2)
        print(n, m, 'triangles', [x.name for x in me.materials])
    np.savez_compressed(os.path.join(out, 'fir_tree_01.npz'), **got)
    tx = os.path.join(os.path.dirname(os.path.abspath(src)), 'textures', 'fir_tree_01_twig_')
    a = Image.open(tx + 'alpha_1k.png').convert('L'); c = Image.open(tx + 'diff_1k.png').convert('RGB'); c.putalpha(a); c.save(os.path.join(out, 'fir_tree_01_twig.png'))
    a.filter(ImageFilter.GaussianBlur(13)).point(lambda v: min(255, int(v * 2))).save(os.path.join(out, 'fir_tree_01_pad.png'))

main(*sys.argv[1:3])
