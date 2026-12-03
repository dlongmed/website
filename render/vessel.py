"""Photoreal drug-coated balloon loop for the DLong MedTech homepage hero.

Builds a cut-open artery with an eccentric plaque, a guidewire and a drug-coated balloon
catheter, then renders the loop frame by frame with Cycles. The loop is seamless: at the first
and last frame the balloon is out of view, the wall is at rest and no drug is left on it.

The look: the wall yields to the inflated balloon and recoils, the coating comes off the
balloon in patches and stays on the wall as a film with crystals, blood cells stop while the
balloon blocks the lumen and are motion blurred, platelets drift as out-of-focus specks, light
falls off along the vessel and shines through the tissue, and the focus is pulled between the
wall and the balloon.

Run (Blender 5.x):
  blender -b --factory-startup -P render/vessel.py -- --out DIR \
      [--frames 0-239 | a,b,c] [--res 1920x1080] [--samples 128]
"""
import bpy
import math
import os
import random
import sys
import time

import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Quaternion, Vector, noise

ARGS = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []


def arg(name, default):
    return ARGS[ARGS.index(name) + 1] if name in ARGS else default


def farg(name, default):
    return float(arg(name, default))


def parse_frames(spec):
    frames = []
    for part in spec.split(','):
        if '-' in part:
            a, b = part.split('-')
            frames += list(range(int(a), int(b) + 1))
        else:
            frames.append(int(part))
    return frames


OUT = arg('--out', '/tmp/vessel')
RES = [int(v) for v in arg('--res', '1920x1080').split('x')]
SAMPLES = int(arg('--samples', '128'))
FRAMES = parse_frames(arg('--frames', '0'))
FPS = 24
DUR = 10.0

# Vessel geometry (scene units; outer radius of the healthy artery = 1).
X0, X1 = -15.0, 15.0
X_LES = 1.0          # lesion centre along the vessel
SIG = 0.95           # lesion half-width
A_PL = 0.34          # plaque thickness at the lesion's back wall
R_IN, R_OUT = 0.78, 1.0
TH_C = math.radians(70)          # direction of the cut opening (towards the camera)
CUT_HALF = math.radians(78)
TH_BACK = TH_C + math.pi

# Balloon catheter.
LW, CONE, NECK = 2.3, 0.8, 0.14
R_NECK, R_FOLD = 0.068, 0.15
R_INF = farg('--rinf', '0.72')   # inflated radius: close to the healthy lumen, so the wall has to yield
RECENTER = 0.6                   # how far the inflated balloon pulls its axis back to the vessel centre
SKIN = 0.004                     # gap kept between balloon and wall
SOFT = 0.012                     # softness of the contact onset
BULGE = 0.55                     # share of the inward push that shows on the outer wall
L_HALF = LW / 2 + CONE + NECK
TIP = 0.34

# Blood.
R_RBC = farg('--rbc', '0.05')    # red cell radius (enlarged, as in medical illustration)
N_RBC = int(arg('--cells', '420'))
N_PLT = int(arg('--platelets', '150'))
FLOW = int(arg('--flow', '1'))   # whole passes of the slow wall lanes per loop
ZL, ZW = LW / 2 + CONE, 2.6      # cells are pushed out of ZL around the balloon into the next ZW

# Camera. The picture is framed for the home page: the text column is on the left, so the lens is
# shifted until the coated balloon body starts 57% in from the left edge and ends inside the right edge.
DIST = farg('--dist', '11.2')
AZ0 = farg('--az', '36')
EL0 = farg('--el', '30')
LENS = farg('--lens', '50')
SHIFT_X = farg('--shift', '-0.243')
FSTOP = farg('--fstop', '0.112')
EXPOSURE = farg('--exposure', '0.0')
SSS = farg('--sss', '0.09')      # scattering depth of the tissue, in scene units
UP = Vector((0, 0, 1))

STATE = {'off': 1.0}             # 1 = catheter pushed off-centre by the plaque, lower = re-centred


def smooth(t):
    return t * t * (3 - 2 * t)


def seg(t, a, b):
    if t <= a:
        return 0.0
    if t >= b:
        return 1.0
    return smooth((t - a) / (b - a))


def center(x):
    return Vector((x, 0.35 * math.sin(0.21 * x + 0.4), 0.22 * math.sin(0.14 * x - 0.3)))


def pframe(pathf, x):
    h = 1e-3
    T = (pathf(x + h) - pathf(x - h)).normalized()
    N = (UP - UP.dot(T) * T).normalized()
    return T, N, T.cross(N)


def dvec(N, B, th):
    return math.cos(th) * N + math.sin(th) * B


def g(x):
    return math.exp(-((x - X_LES) / SIG) ** 2)


def plaque(x, th):
    base = A_PL * g(x) * (1 + math.cos(th - TH_BACK)) / 2
    if base < 1e-5:
        return 0.0
    n = noise.noise(Vector((x * 2.2, math.cos(th) * 1.6, math.sin(th) * 1.6)))
    return base * (1 + 0.1 * n)


def r_inner(x, th):
    folds = noise.noise(Vector((x * 0.55, math.cos(th) * 2.6, math.sin(th) * 2.6 + 3.0)))
    return R_IN - plaque(x, th) + 0.014 * folds


def r_outer(x, th):
    bulge = 0.05 * g(x) * (1 + math.cos(th - TH_BACK)) / 2
    n = noise.noise(Vector((x * 0.9, math.cos(th) * 1.3, math.sin(th) * 1.3 + 7.0)))
    n2 = noise.noise(Vector((x * 2.6, math.cos(th) * 3.4, math.sin(th) * 3.4 + 11.0)))
    return R_OUT + bulge + 0.028 * n + 0.012 * n2


def cut_range(x):
    wob = 0.045 * noise.noise(Vector((x * 0.8, 3.1, 0.0))) + 0.02 * noise.noise(Vector((x * 2.7, 5.3, 0.0)))
    return TH_C + CUT_HALF + wob, TH_C - CUT_HALF + 2 * math.pi - wob


def cpath(x):
    """Catheter axis: follows the lumen, pushed towards the open side by the plaque."""
    T, N, B = pframe(center, x)
    return center(x) + (A_PL / 2) * g(x) * STATE['off'] * dvec(N, B, TH_C)


# ---------------------------------------------------------------- materials

def setin(node, names, val):
    for name in ([names] if isinstance(names, str) else names):
        if name in node.inputs:
            sock = node.inputs[name]
            if isinstance(val, tuple) and hasattr(sock.default_value, '__len__') \
                    and len(sock.default_value) == 4 and len(val) == 3:
                val = val + (1.0,)
            sock.default_value = val
            return sock
    print('missing input', names, 'on', node.bl_idname)
    return None


PNAMES = {
    'base': 'Base Color', 'rough': 'Roughness', 'metal': 'Metallic',
    'sss': ['Subsurface Weight', 'Subsurface'], 'sss_r': 'Subsurface Radius',
    'sss_s': 'Subsurface Scale', 'coat': ['Coat Weight', 'Coat'],
    'coat_r': 'Coat Roughness', 'trans': ['Transmission Weight', 'Transmission'],
    'ior': 'IOR', 'em': ['Emission Color', 'Emission'], 'em_s': 'Emission Strength',
    'spec': ['Specular IOR Level', 'Specular'],
}


def new_mat(name):
    m = bpy.data.materials.new(name)
    try:
        m.use_nodes = True
    except Exception:
        pass
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    return m, nt, out


def principled(nt, **kw):
    p = nt.nodes.new('ShaderNodeBsdfPrincipled')
    try:
        p.subsurface_method = 'RANDOM_WALK'
    except Exception:
        pass
    for k, v in kw.items():
        setin(p, PNAMES[k], v)
    return p


def coords(nt, src):
    """Texture coordinates that stay glued to the surface: 'rest' and 'bco' are mesh attributes."""
    if src == 'object':
        return nt.nodes.new('ShaderNodeTexCoord').outputs['Object']
    a = nt.nodes.new('ShaderNodeAttribute')
    a.attribute_name = src
    return a.outputs['Vector']


def tex_noise(nt, vec, scale, detail=6.0, rough=0.55):
    nz = nt.nodes.new('ShaderNodeTexNoise')
    nz.inputs['Scale'].default_value = scale
    nz.inputs['Detail'].default_value = detail
    nz.inputs['Roughness'].default_value = rough
    nt.links.new(vec, nz.inputs['Vector'])
    return nz.outputs['Fac']


def obj_noise(nt, scale, detail=6.0, rough=0.55, src='rest'):
    return tex_noise(nt, coords(nt, src), scale, detail, rough)


def stretched_noise(nt, scale, stretch, detail=6.0, rough=0.55, src='rest'):
    """Noise stretched along the vessel axis (x), for longitudinal folds and fibres."""
    mp = nt.nodes.new('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (stretch, 1.0, 1.0)
    nt.links.new(coords(nt, src), mp.inputs['Vector'])
    return tex_noise(nt, mp.outputs['Vector'], scale, detail, rough)


def math_node(nt, op, a, b=None, clamp=False):
    n = nt.nodes.new('ShaderNodeMath')
    n.operation = op
    n.use_clamp = clamp
    for k, v in enumerate((a, b)):
        if v is None:
            continue
        if isinstance(v, (int, float)):
            n.inputs[k].default_value = v
        else:
            nt.links.new(v, n.inputs[k])
    return n.outputs[0]


def map_range(nt, src, a, b, smoothstep=False):
    m = nt.nodes.new('ShaderNodeMapRange')
    if smoothstep:
        m.interpolation_type = 'SMOOTHSTEP'
    for name, v in (('From Min', a), ('From Max', b)):
        if isinstance(v, (int, float)):
            m.inputs[name].default_value = v
        else:
            nt.links.new(v, m.inputs[name])
    nt.links.new(src, m.inputs['Value'])
    return m.outputs['Result']


def ramp2(nt, fac, c0, c1):
    r = nt.nodes.new('ShaderNodeValToRGB')
    r.color_ramp.elements[0].color = c0 + (1,)
    r.color_ramp.elements[1].color = c1 + (1,)
    nt.links.new(fac, r.inputs['Fac'])
    return r.outputs['Color']


def vein_shade(nt, colour, scale, width, depth):
    """Darken a colour along thin wandering lines (contours of a noise field)."""
    nz = obj_noise(nt, scale, 4, 0.5)
    ab = math_node(nt, 'ABSOLUTE', math_node(nt, 'SUBTRACT', nz, 0.5))
    mr = nt.nodes.new('ShaderNodeMapRange')
    mr.inputs['From Min'].default_value = 0.0
    mr.inputs['From Max'].default_value = width
    mr.inputs['To Min'].default_value = 1.0 - depth
    mr.inputs['To Max'].default_value = 1.0
    nt.links.new(ab, mr.inputs['Value'])
    sc = nt.nodes.new('ShaderNodeVectorMath')
    sc.operation = 'SCALE'
    nt.links.new(colour, sc.inputs[0])
    nt.links.new(mr.outputs['Result'], sc.inputs['Scale'])
    return sc.outputs['Vector']


def bump(nt, height, strength, distance, normal=None):
    b = nt.nodes.new('ShaderNodeBump')
    b.inputs['Strength'].default_value = strength
    b.inputs['Distance'].default_value = distance
    nt.links.new(height, b.inputs['Height'])
    if normal is not None:
        nt.links.new(normal, b.inputs['Normal'])
    return b.outputs['Normal']


def attr(nt, name):
    a = nt.nodes.new('ShaderNodeAttribute')
    a.attribute_name = name
    return a.outputs['Fac']


def value_node(nt, name, v):
    n = nt.nodes.new('ShaderNodeValue')
    n.name = name
    n.outputs[0].default_value = v
    return n.outputs[0]


def mix_shader(nt, fac, a, b):
    mix = nt.nodes.new('ShaderNodeMixShader')
    nt.links.new(fac, mix.inputs['Fac'])
    nt.links.new(a, mix.inputs[1])
    nt.links.new(b, mix.inputs[2])
    return mix.outputs[0]


def wet(nt, p, relief, micro, micro_strength, micro_dist):
    """Tissue under a fluid film: the film follows the coarse relief only, so highlights stay crisp."""
    nt.links.new(bump(nt, micro, micro_strength, micro_dist, relief), p.inputs['Normal'])
    nt.links.new(relief, p.inputs['Coat Normal'])


def mat_outer():
    m, nt, out = new_mat('adventitia')
    p = principled(nt, rough=0.46, sss=1.0, sss_r=(1.0, 0.22, 0.12), sss_s=SSS * 0.8, coat=0.55, coat_r=0.14)
    col = ramp2(nt, obj_noise(nt, 2.2, 8, 0.6), (0.26, 0.03, 0.03), (0.54, 0.14, 0.11))
    veins = vein_shade(nt, vein_shade(nt, col, 3.2, 0.016, 0.7), 7.5, 0.01, 0.45)
    nt.links.new(veins, p.inputs['Base Color'])
    wet(nt, p, bump(nt, obj_noise(nt, 5, 4, 0.5), 0.5, 0.06), obj_noise(nt, 30, 10, 0.65), 0.3, 0.012)
    nt.links.new(p.outputs[0], out.inputs['Surface'])
    return m


def mat_inner():
    """Lumen surface: wet intima, lipid-rich plaque, and the drug film the balloon leaves behind."""
    m, nt, out = new_mat('intima')
    intima = principled(nt, rough=0.3, sss=1.0, sss_r=(1.0, 0.2, 0.1), sss_s=SSS, coat=1.0, coat_r=0.035)
    plq = principled(nt, rough=0.36, sss=1.0, sss_r=(1.0, 0.62, 0.3), sss_s=SSS * 0.55, coat=0.9, coat_r=0.06)
    film = principled(nt, base=(0.78, 0.8, 0.83), rough=0.6, sss=0.5, sss_r=(1.0, 0.9, 0.8), sss_s=0.03)

    nt.links.new(ramp2(nt, obj_noise(nt, 3.5, 6, 0.6), (0.6, 0.37, 0.14), (0.93, 0.77, 0.5)), plq.inputs['Base Color'])
    icol = ramp2(nt, obj_noise(nt, 3.0, 6, 0.6), (0.4, 0.04, 0.045), (0.7, 0.15, 0.13))
    nt.links.new(vein_shade(nt, icol, 5.0, 0.008, 0.35), intima.inputs['Base Color'])

    pebble = obj_noise(nt, 55, 6, 0.6)
    wet(nt, intima, bump(nt, stretched_noise(nt, 6, 0.12, 3, 0.5), 0.4, 0.035), pebble, 0.25, 0.006)
    wet(nt, plq, bump(nt, obj_noise(nt, 7, 3, 0.5), 0.6, 0.05), pebble, 0.35, 0.008)

    ragged = math_node(nt, 'ADD', attr(nt, 'plq'),
                       math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', obj_noise(nt, 9, 4, 0.55), 0.5), 0.3))
    tissue = mix_shader(nt, map_range(nt, ragged, 0.12, 0.5), intima.outputs[0], plq.outputs[0])

    # Patches of coating appear where the balloon pressed as FILM rises, and thin out as it falls.
    amount = value_node(nt, 'FILM', 0.0)
    patch = math_node(nt, 'ADD', math_node(nt, 'MULTIPLY', obj_noise(nt, 11, 6, 0.65), 0.7),
                      math_node(nt, 'MULTIPLY', obj_noise(nt, 70, 4, 0.6), 0.3))
    thr = math_node(nt, 'SUBTRACT', 0.74, math_node(nt, 'MULTIPLY', amount, 0.25))
    cover = map_range(nt, patch, thr, math_node(nt, 'ADD', thr, 0.06), True)
    gate = math_node(nt, 'MULTIPLY', amount, 8.0, clamp=True)
    mask = math_node(nt, 'MULTIPLY', math_node(nt, 'MULTIPLY', cover, attr(nt, 'drug')),
                     math_node(nt, 'MULTIPLY', gate, 0.62))
    nt.links.new(bump(nt, obj_noise(nt, 120, 4, 0.6), 0.5, 0.004), film.inputs['Normal'])
    nt.links.new(mix_shader(nt, mask, tissue, film.outputs[0]), out.inputs['Surface'])
    return m


def mat_cut():
    m, nt, out = new_mat('cut')
    p = principled(nt, rough=0.4, sss=1.0, sss_r=(1.0, 0.3, 0.16), sss_s=SSS * 0.7, coat=0.85, coat_r=0.07)
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    stops = [(0.0, (0.66, 0.46, 0.2)), (0.6, (0.82, 0.64, 0.38)), (0.636, (0.72, 0.4, 0.32)),
             (0.67, (0.58, 0.17, 0.15)), (0.71, (0.46, 0.075, 0.07)), (0.84, (0.44, 0.07, 0.065)),
             (0.9, (0.56, 0.2, 0.16)), (1.0, (0.52, 0.2, 0.15))]
    els = ramp.color_ramp.elements
    els[0].position, els[0].color = stops[0][0], stops[0][1] + (1,)
    els[1].position, els[1].color = stops[-1][0], stops[-1][1] + (1,)
    for pos, col in stops[1:-1]:
        e = els.new(pos)
        e.color = col + (1,)
    # Layer borders wander a little, as in real tissue.
    depth = math_node(nt, 'ADD', attr(nt, 'depth'),
                      math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', obj_noise(nt, 7, 5, 0.6), 0.5), 0.05))
    nt.links.new(map_range(nt, depth, -0.42, 0.24), ramp.inputs['Fac'])
    mottle = map_range(nt, obj_noise(nt, 22, 6, 0.6), 0.25, 0.75)
    sc = nt.nodes.new('ShaderNodeVectorMath')
    sc.operation = 'SCALE'
    nt.links.new(ramp.outputs['Color'], sc.inputs[0])
    nt.links.new(math_node(nt, 'ADD', math_node(nt, 'MULTIPLY', mottle, 0.3), 0.82), sc.inputs['Scale'])
    nt.links.new(sc.outputs['Vector'], p.inputs['Base Color'])
    wet(nt, p, bump(nt, stretched_noise(nt, 26, 0.25, 4, 0.6), 0.45, 0.012), obj_noise(nt, 70, 6, 0.6), 0.25, 0.004)
    nt.links.new(p.outputs[0], out.inputs['Surface'])
    return m


def mat_balloon():
    """Clear polymer balloon; the drug coating is a white translucent layer on the working length.

    'wl' is 1 on the coated working length of the outer skin and 0 elsewhere. COAT drops after
    inflation: the coating leaves in patches, not as an even fade. Textures use 'bco', film
    coordinates that travel with the balloon.
    """
    m, nt, out = new_mat('balloon')
    co = coords(nt, 'bco')
    coated = principled(nt, base=(0.93, 0.94, 0.955), rough=farg('--crough', '0.55'), trans=farg('--ctrans', '0.2'), ior=1.45)
    bare = principled(nt, base=(0.97, 0.985, 1.0), rough=0.045, trans=1.0, ior=1.47)

    # Faint lengthwise pleat memory in the film.
    sep = nt.nodes.new('ShaderNodeSeparateXYZ')
    nt.links.new(co, sep.inputs[0])
    ang = math_node(nt, 'ARCTAN2', sep.outputs['Z'], sep.outputs['Y'])
    cmb = nt.nodes.new('ShaderNodeCombineXYZ')
    nt.links.new(math_node(nt, 'MULTIPLY', ang, 1.6), cmb.inputs['X'])
    nt.links.new(math_node(nt, 'MULTIPLY', sep.outputs['X'], 0.12), cmb.inputs['Y'])
    pleat = tex_noise(nt, cmb.outputs['Vector'], 3.0, 3, 0.5)
    # The three wings leave creases that wind slowly around the balloon.
    phi = math_node(nt, 'FRACT', math_node(nt, 'ADD', math_node(nt, 'MULTIPLY', ang, 3 / (2 * math.pi)),
                                           math_node(nt, 'MULTIPLY', sep.outputs['X'], 0.12)))
    near = math_node(nt, 'MINIMUM', phi, math_node(nt, 'SUBTRACT', 1.0, phi))
    half = math_node(nt, 'ABSOLUTE', math_node(nt, 'SUBTRACT', phi, 0.5))
    crease = math_node(nt, 'MAXIMUM',
                       math_node(nt, 'SUBTRACT', 1.0, map_range(nt, near, 0.0, 0.03, True)),
                       math_node(nt, 'MULTIPLY', math_node(nt, 'SUBTRACT', 1.0, map_range(nt, half, 0.0, 0.02, True)), 0.6))
    relief = math_node(nt, 'SUBTRACT', math_node(nt, 'MULTIPLY', pleat, 0.5), math_node(nt, 'MULTIPLY', crease, 0.5))
    film_n = bump(nt, relief, 0.3, 0.006)
    nt.links.new(film_n, bare.inputs['Normal'])

    frost = math_node(nt, 'ADD', math_node(nt, 'MULTIPLY', tex_noise(nt, co, 26, 5, 0.6), 0.7),
                      math_node(nt, 'MULTIPLY', tex_noise(nt, co, 150, 4, 0.6), 0.3))
    thr = math_node(nt, 'SUBTRACT', 0.7, math_node(nt, 'MULTIPLY', value_node(nt, 'COAT', 1.0), 0.52))
    cover = map_range(nt, frost, thr, math_node(nt, 'ADD', thr, 0.05), True)
    # The coat is a veil, not paint: uneven in thickness, thinner along the old folds, and the
    # film shows through it.
    cloud = map_range(nt, tex_noise(nt, co, 5, 5, 0.65), 0.28, 0.72)
    veil = math_node(nt, 'MULTIPLY',
                     math_node(nt, 'ADD', math_node(nt, 'MULTIPLY', cloud, 0.7), 0.65),
                     math_node(nt, 'ADD', math_node(nt, 'MULTIPLY', map_range(nt, pleat, 0.3, 0.7), 0.3), 0.85))
    veil = math_node(nt, 'MULTIPLY', veil, math_node(nt, 'SUBTRACT', 1.0, math_node(nt, 'MULTIPLY', crease, 0.55)))
    veil = math_node(nt, 'MULTIPLY', veil, farg('--cmix', '0.52'), clamp=True)
    mask = math_node(nt, 'MULTIPLY', math_node(nt, 'MULTIPLY', cover, attr(nt, 'wl')), veil)
    grit = bump(nt, tex_noise(nt, co, 260, 3, 0.6), 0.3, 0.002, bump(nt, cover, 0.3, 0.003, film_n))
    nt.links.new(grit, coated.inputs['Normal'])
    thin = nt.nodes.new('ShaderNodeBsdfTranslucent')
    thin.inputs['Color'].default_value = (0.93, 0.94, 0.955, 1)
    nt.links.new(grit, thin.inputs['Normal'])
    layer = nt.nodes.new('ShaderNodeMixShader')
    layer.inputs['Fac'].default_value = farg('--cthin', '0.35')
    nt.links.new(coated.outputs[0], layer.inputs[1])
    nt.links.new(thin.outputs[0], layer.inputs[2])
    nt.links.new(mix_shader(nt, mask, bare.outputs[0], layer.outputs[0]), out.inputs['Surface'])
    return m


def mat_simple(name, **kw):
    m, nt, out = new_mat(name)
    p = principled(nt, **kw)
    nt.links.new(p.outputs[0], out.inputs['Surface'])
    return m


def mat_crystal():
    m, nt, out = new_mat('drug')
    p = principled(nt, base=(0.95, 0.97, 1.0), rough=0.12, trans=0.35, ior=1.55, em=(0.75, 0.9, 1.0), em_s=0.0)
    nt.links.new(value_node(nt, 'GLOW', 0.0), p.inputs['Emission Strength'])
    seed = attr(nt, 'seed')
    shown = math_node(nt, 'MULTIPLY', math_node(nt, 'LESS_THAN', seed, value_node(nt, 'REVEAL', 0.0)),
                      math_node(nt, 'GREATER_THAN', seed, value_node(nt, 'FADE', 0.0)))
    tr = nt.nodes.new('ShaderNodeBsdfTransparent')
    nt.links.new(mix_shader(nt, shown, tr.outputs[0], p.outputs[0]), out.inputs['Surface'])
    return m


def mat_rbc():
    m, nt, out = new_mat('rbc')
    p = principled(nt, rough=0.3, sss=1.0, sss_r=(1.0, 0.1, 0.05), sss_s=0.035, coat=0.35, coat_r=0.1)
    nt.links.new(ramp2(nt, attr(nt, 'tint'), (0.2, 0.004, 0.007), (0.42, 0.016, 0.015)), p.inputs['Base Color'])
    nt.links.new(p.outputs[0], out.inputs['Surface'])
    return m


def mat_platelet():
    m, nt, out = new_mat('platelet')
    p = principled(nt, rough=0.4, sss=0.7, sss_r=(1.0, 0.8, 0.5), sss_s=0.02, trans=0.25)
    nt.links.new(ramp2(nt, attr(nt, 'tint'), (0.5, 0.4, 0.26), (0.8, 0.72, 0.55)), p.inputs['Base Color'])
    nt.links.new(p.outputs[0], out.inputs['Surface'])
    return m


# ---------------------------------------------------------------- geometry

def make_mesh(name, verts, faces, attrs=None, smooth_shade=True):
    me = bpy.data.meshes.new(name)
    if isinstance(verts, np.ndarray):
        me.from_pydata(verts.tolist(), [], faces)
    else:
        me.from_pydata([tuple(v) for v in verts], [], faces)
    me.update()
    if smooth_shade:
        me.polygons.foreach_set('use_smooth', [True] * len(me.polygons))
    for an, vals in (attrs or {}).items():
        a = me.attributes.new(an, 'FLOAT', 'POINT')
        a.data.foreach_set('value', vals)
    return me


def vec_attr(me, name, arr):
    a = me.attributes.new(name, 'FLOAT_VECTOR', 'POINT')
    a.data.foreach_set('vector', np.asarray(arr, dtype=np.float32).ravel())


def add_obj(name, me, mats, moving=False):
    for m in mats:
        me.materials.append(m)
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    if moving:
        # A do-nothing deform modifier makes Cycles sample the vertices at every motion step,
        # so meshes moved from the frame handler get real motion blur.
        ob.modifiers.new('still', 'DISPLACE').strength = 0.0
    return ob


def set_coords(ob, co):
    """Move the vertices of a mesh whose topology never changes."""
    arr = co if isinstance(co, np.ndarray) else np.asarray([tuple(p) for p in co], dtype=np.float32)
    ob.data.vertices.foreach_set('co', arr.astype(np.float32).ravel())
    ob.data.update()


class Wall:
    """Vessel wall kept as arrays, so it can yield to the balloon every frame."""
    NX, M, K = 460, 120, 16

    def __init__(self, mats):
        NX, M, K = self.NX, self.M, self.K
        self.xs = np.linspace(X0, X1, NX)
        self.C = np.zeros((NX, 3))
        Nn, Bn = np.zeros((NX, 3)), np.zeros((NX, 3))
        TH = np.zeros((NX, M + 1))
        self.RO, self.RI = np.zeros((NX, M + 1)), np.zeros((NX, M + 1))
        PL = np.zeros((NX, M + 1))
        for i, x in enumerate(self.xs):
            T, N, B = pframe(center, x)
            self.C[i], Nn[i], Bn[i] = center(x), N, B
            ta, tb = cut_range(x)
            for j in range(M + 1):
                th = ta + (tb - ta) * j / M
                TH[i, j] = th
                self.RO[i, j], self.RI[i, j], PL[i, j] = r_outer(x, th), r_inner(x, th), plaque(x, th)
        self.TH = TH
        self.D = np.cos(TH)[..., None] * Nn[:, None, :] + np.sin(TH)[..., None] * Bn[:, None, :]
        self.COS, self.SIN2 = np.cos(TH - TH_C), np.sin(TH - TH_C) ** 2
        self.G = np.exp(-((self.xs - X_LES) / SIG) ** 2)
        self.kk = np.linspace(0.0, 1.0, K + 1)[None, :]

        nO, nE = NX * (M + 1), NX * (K + 1)
        O = lambda i, j: i * (M + 1) + j
        I = lambda i, j: nO + i * (M + 1) + j
        E0 = lambda i, k: 2 * nO + i * (K + 1) + k
        E1 = lambda i, k: 2 * nO + nE + i * (K + 1) + k
        faces, mat_idx = [], []
        for i in range(NX - 1):
            for j in range(M):
                faces.append((O(i, j), O(i, j + 1), O(i + 1, j + 1), O(i + 1, j)))
                mat_idx.append(0)
                faces.append((I(i, j), I(i + 1, j), I(i + 1, j + 1), I(i, j + 1)))
                mat_idx.append(1)
            for k in range(K):
                faces.append((E0(i, k), E0(i, k + 1), E0(i + 1, k + 1), E0(i + 1, k)))
                mat_idx.append(2)
                faces.append((E1(i, k), E1(i + 1, k), E1(i + 1, k + 1), E1(i, k + 1)))
                mat_idx.append(2)

        rest, _ = self.coords(X_LES, 0.0, 1.0)
        zero = np.zeros(nO)
        e_depth = [(self.RI[:, j, None] + (self.RO[:, j, None] - self.RI[:, j, None]) * self.kk - R_IN).ravel()
                   for j in (0, M)]
        depth = np.concatenate([(self.RO - R_IN).ravel(), (self.RI - R_IN).ravel()] + e_depth)
        plq = np.concatenate([zero, (PL / A_PL).ravel(), np.zeros(2 * nE)])
        # Where the fully inflated balloon presses: the drug stays there.
        _, push = self.coords(X_LES, R_INF, 1.0 - RECENTER)
        band = np.clip((0.86 * LW / 2 - np.abs(self.xs - X_LES)) / 0.22, 0.0, 1.0)
        band = band * band * (3 - 2 * band)
        drug = np.clip(push / 0.03, 0.0, 1.0) * band[:, None]
        drug = np.concatenate([zero, drug.ravel(), np.zeros(2 * nE)])
        me = make_mesh('wall', rest, faces, {'plq': plq, 'depth': depth, 'drug': drug})
        me.polygons.foreach_set('material_index', mat_idx)
        vec_attr(me, 'rest', rest)
        self.ob = add_obj('wall', me, mats, moving=True)

    def coords(self, xc, rho, offk):
        """Vertex positions with a balloon of radius rho centred at xc; returns (coords, push)."""
        u = np.abs(self.xs - xc)
        a = LW / 2 + 0.08
        env = np.clip(1.0 - (u - a) / 0.75, 0.0, 1.0)
        env = env * env * (3 - 2 * env)
        rr = rho * env
        off = (A_PL / 2) * self.G * offk
        inside = rr[:, None] ** 2 - (off[:, None] ** 2) * self.SIN2
        rc = off[:, None] * self.COS + np.sqrt(np.maximum(inside, 0.0))
        push = SOFT * np.logaddexp(0.0, (rc + SKIN - self.RI) / SOFT)
        push[push < 1e-5] = 0.0
        ri, ro = self.RI + push, self.RO + BULGE * push
        C = self.C[:, None, :]
        parts = [C + ro[..., None] * self.D, C + ri[..., None] * self.D]
        for j in (0, self.M):
            r = ri[:, j, None] + (ro[:, j, None] - ri[:, j, None]) * self.kk
            parts.append(C + r[..., None] * self.D[:, j, None, :])
        return np.concatenate([p.reshape(-1, 3) for p in parts]), push

    def update(self, xc, rho, offk):
        co, push = self.coords(xc, rho, offk)
        set_coords(self.ob, co)
        return push


def tube_coords(xa, xb, n, m, rfunc, cap_a=False, cap_b=False):
    co = []
    for i in range(n + 1):
        x = xa + (xb - xa) * i / n
        c = cpath(x)
        T, N, B = pframe(cpath, x)
        for j in range(m):
            th = 2 * math.pi * j / m
            co.append(c + rfunc(x, th) * dvec(N, B, th))
    if cap_a:
        co.append(cpath(xa))
    if cap_b:
        co.append(cpath(xb))
    return co


def tube_faces(n, m, cap_a=False, cap_b=False):
    faces = []
    for i in range(n):
        for j in range(m):
            j2 = (j + 1) % m
            faces.append((i * m + j, i * m + j2, (i + 1) * m + j2, (i + 1) * m + j))
    k = (n + 1) * m
    if cap_a:
        faces += [(k, (j + 1) % m, j) for j in range(m)]
        k += 1
    if cap_b:
        base = n * m
        faces += [(k, base + j, base + (j + 1) % m) for j in range(m)]
    return faces


def shell_coords(xa, xb, n, m, rfunc, wall=0.008):
    """Thin-walled closed tube: outer skin then inner skin."""
    co = []
    for skin in (0, 1):
        for i in range(n + 1):
            x = xa + (xb - xa) * i / n
            c = cpath(x)
            T, N, B = pframe(cpath, x)
            for j in range(m):
                th = 2 * math.pi * j / m
                co.append(c + (rfunc(x, th) - (wall if skin else 0.0)) * dvec(N, B, th))
    return co


def shell_faces(n, m):
    off = (n + 1) * m
    faces = []
    for i in range(n):
        for j in range(m):
            j2 = (j + 1) % m
            a, b, c2, d = i * m + j, i * m + j2, (i + 1) * m + j2, (i + 1) * m + j
            faces.append((a, b, c2, d))
            faces.append((off + a, off + d, off + c2, off + b))
    e = n * m
    for j in range(m):
        j2 = (j + 1) % m
        faces.append((j, off + j, off + j2, j2))
        faces.append((e + j, e + j2, off + e + j2, off + e + j))
    return faces


def disc_template(R, NR=8, NA=22, biconcave=True):
    """Red cell (biconcave, Evans-Fung profile) or platelet (lens) in the XY plane."""
    def hz(x):
        if biconcave:
            return 0.5 * math.sqrt(max(0.0, 1 - x * x)) * (0.2072 + 2.0026 * x * x - 1.1228 * x ** 4)
        return 0.42 * math.sqrt(max(0.0, 1 - x * x))
    xs = [math.sin(0.5 * math.pi * k / NR) for k in range(1, NR + 1)]
    verts = [(0.0, 0.0, hz(0.0) * R)]
    top = []
    for k, x in enumerate(xs):
        ring = []
        for j in range(NA):
            a = 2 * math.pi * j / NA
            ring.append(len(verts))
            verts.append((x * R * math.cos(a), x * R * math.sin(a), 0.0 if k == NR - 1 else hz(x) * R))
        top.append(ring)
    cb = len(verts)
    verts.append((0.0, 0.0, -hz(0.0) * R))
    bot = []
    for x in xs[:-1]:
        ring = []
        for j in range(NA):
            a = 2 * math.pi * j / NA
            ring.append(len(verts))
            verts.append((x * R * math.cos(a), x * R * math.sin(a), -hz(x) * R))
        bot.append(ring)
    bot.append(top[-1])
    faces = []
    for j in range(NA):
        j2 = (j + 1) % NA
        faces.append((0, top[0][j], top[0][j2]))
        faces.append((cb, bot[0][j2], bot[0][j]))
        for k in range(NR - 1):
            faces.append((top[k][j], top[k + 1][j], top[k + 1][j2], top[k][j2]))
            faces.append((bot[k][j], bot[k][j2], bot[k + 1][j2], bot[k + 1][j]))
    return np.array(verts, dtype=np.float64), faces


class Crystals:
    """Drug crystals on the lumen wall; they ride on the wall as it yields."""

    def __init__(self, mat, wall, count=2600):
        rnd = random.Random(11)
        verts, faces, seeds = [], [], []
        self.ii, self.jj, dirs = [], [], []
        tri = [(0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4), (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5)]
        dx = (X1 - X0) / (wall.NX - 1)
        for _ in range(count):
            x = X_LES + (rnd.random() * 2 - 1) * LW / 2 * 0.9
            i = int(round((x - X0) / dx))
            x = X0 + i * dx
            j = rnd.randrange(2, wall.M - 1)
            th = float(wall.TH[i, j])
            T, N, B = pframe(center, x)
            d = dvec(N, B, th)
            p = center(x) + (float(wall.RI[i, j]) - 0.003) * d
            p += T * (rnd.random() - 0.5) * dx + T.cross(d) * (rnd.random() - 0.5) * 0.03
            ang = rnd.random() * math.pi
            ax = (math.cos(ang) * T + math.sin(ang) * T.cross(d)).normalized()
            ay = d.cross(ax).normalized()
            L = 0.004 + 0.011 * rnd.random() ** 2
            W = L * (0.25 + 0.3 * rnd.random())
            base = len(verts)
            verts += [p + ax * L, p - ax * L, p + ay * W, p - ay * W, p + d * W, p - d * W]
            faces += [tuple(base + k for k in f) for f in tri]
            seeds += [rnd.random()] * 6
            self.ii += [i] * 6
            self.jj += [j] * 6
            dirs += [tuple(d)] * 6
        self.base = np.array([tuple(v) for v in verts])
        self.dirs = np.array(dirs)
        me = make_mesh('drug', self.base, faces, {'seed': seeds}, smooth_shade=False)
        self.ob = add_obj('drug', me, [mat], moving=True)

    def update(self, push):
        set_coords(self.ob, self.base + push[self.ii, self.jj][:, None] * self.dirs)


class Swarm:
    """Cells carried by the blood: each keeps a lane in the lumen and a span whose ends are off screen."""

    def __init__(self, name, template, count, mat, seed, xa, xb, size_var, clear):
        self.tv, tf = template
        self.nv = len(self.tv)
        self.clear = clear
        rnd = random.Random(seed)
        self.cells, tint = [], []
        for _ in range(count):
            span = (xb - xa) * (1.0 + 0.35 * rnd.random())
            r = math.sqrt(rnd.random()) * (R_IN - 0.1)
            self.cells.append({
                'span': span,
                'start': xa - (span - (xb - xa)) * rnd.random(),
                'off': rnd.random() * span,
                'th': TH_C + math.radians(50 + 260 * rnd.random()),
                'r': r,
                # Faster in the middle of the stream, as in laminar flow.
                'n': FLOW + (1 if r < 0.34 else 0),
                'wob': rnd.random() * 2 * math.pi,
                'axis': Vector((rnd.uniform(-1, 1), rnd.uniform(-1, 1), rnd.uniform(-1, 1))).normalized(),
                'q0': Vector((rnd.uniform(-1, 1), rnd.uniform(-1, 1), rnd.uniform(-1, 1))).normalized(),
                'a0': rnd.random() * 2 * math.pi,
                'k': rnd.choice((-1, 1)),
                'size': 1.0 + size_var * (2 * rnd.random() - 1),
            })
            tint += [rnd.random()] * self.nv
        faces = [tuple(i + c * self.nv for i in f) for c in range(count) for f in tf]
        me = make_mesh(name, np.zeros((count * self.nv, 3)), faces, {'tint': tint})
        self.ob = add_obj(name, me, [mat], moving=True)

    def update(self, pr, t, xc, squeeze, obstacle):
        nv, clear = self.nv, self.clear
        out = np.empty((len(self.cells) * nv, 3))
        tw = 2 * math.pi * t / DUR
        for i, c in enumerate(self.cells):
            s_along = (c['off'] + c['span'] * pr * c['n']) % c['span']
            x = c['start'] + s_along
            edge = min(s_along, c['span'] - s_along)
            scale = c['size'] * smooth(min(1.0, edge / 0.8))
            u = x - xc
            if squeeze > 0.0 and abs(u) < ZL + ZW:
                # The inflating balloon displaces the blood: cells bunch up beyond both ends.
                x = xc + math.copysign(squeeze * ZL + abs(u) * (ZL + ZW - squeeze * ZL) / (ZL + ZW), u)
            T, N, B = pframe(center, x)
            r = c['r'] + 0.03 * math.sin(2 * tw + c['wob'])
            p = center(x) + r * dvec(N, B, c['th'] + 0.15 * math.sin(tw + c['wob']))
            q = cpath(x)
            w = p - q
            w -= w.dot(T) * T
            need = obstacle(x) + clear
            if w.length < need:
                w = (w.normalized() if w.length > 1e-6 else dvec(N, B, c['th'])) * need
                p = q + w
            v = p - center(x)
            v -= v.dot(T) * T
            thp = math.atan2(v.dot(B), v.dot(N))
            rmax = r_inner(x, thp) - clear
            if v.length > rmax:
                p = center(x) + v.normalized() * max(rmax, 0.0)
            w = p - q
            w -= w.dot(T) * T
            deficit = need - w.length
            if deficit > 0:
                scale *= max(0.0, 1.0 - deficit / clear)
            turn = c['a0'] + 2 * math.pi * c['k'] * pr * c['n'] + 0.5 * math.sin(tw + c['wob'])
            R = np.array((Quaternion(c['axis'], turn) @ c['q0'].to_track_quat('Z', 'Y')).to_matrix())
            out[i * nv:(i + 1) * nv] = (self.tv @ R.T) * scale + np.array(p)
        set_coords(self.ob, out)


# ---------------------------------------------------------------- scene

def setup():
    sc = bpy.context.scene
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    sc.render.engine = 'CYCLES'
    try:
        cp = bpy.context.preferences.addons['cycles'].preferences
        cp.compute_device_type = 'METAL'
        if hasattr(cp, 'refresh_devices'):
            cp.refresh_devices()
        else:
            cp.get_devices()
        for d in cp.devices:
            d.use = d.type == 'METAL'
        sc.cycles.device = 'GPU'
        print('devices', [(d.name, d.type, d.use) for d in cp.devices])
    except Exception as e:
        print('GPU setup failed', e)
    sc.cycles.samples = SAMPLES
    sc.cycles.use_adaptive_sampling = True
    sc.cycles.adaptive_threshold = farg('--noise', '0.015')
    sc.cycles.use_denoising = True
    try:
        sc.cycles.denoiser = 'OPENIMAGEDENOISE'
    except Exception:
        pass
    sc.cycles.seed = 7
    sc.cycles.max_bounces = 10
    sc.cycles.transmission_bounces = 10
    sc.cycles.glossy_bounces = 4
    sc.cycles.diffuse_bounces = 3
    sc.cycles.filter_width = 1.8
    sc.render.use_persistent_data = True
    sc.render.resolution_x, sc.render.resolution_y = RES
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = 'PNG'
    sc.render.image_settings.color_mode = 'RGB'
    sc.render.image_settings.color_depth = '16'
    sc.render.fps = FPS
    sc.view_settings.view_transform = 'AgX'
    sc.view_settings.exposure = EXPOSURE
    for look in ('AgX - ' + arg('--look', 'Medium High Contrast'), arg('--look', 'Medium High Contrast')):
        try:
            sc.view_settings.look = look
            break
        except Exception:
            pass

    world = bpy.data.worlds.new('dark')
    sc.world = world
    try:
        world.use_nodes = True
    except Exception:
        pass
    bg = next((n for n in world.node_tree.nodes if n.type == 'BACKGROUND'), None)
    if bg is None:
        bg = world.node_tree.nodes.new('ShaderNodeBackground')
        wo = world.node_tree.nodes.new('ShaderNodeOutputWorld')
        world.node_tree.links.new(bg.outputs[0], wo.inputs['Surface'])
    bg.inputs['Color'].default_value = tuple(float(v) for v in arg('--bg', '0.0042,0.0085,0.0235').split(',')) + (1,)
    bg.inputs['Strength'].default_value = 1.0
    return sc


def add_area(name, loc, target, size, energy, color, spread=180.0):
    ld = bpy.data.lights.new(name, 'AREA')
    ld.shape = 'DISK'
    ld.size = size
    ld.energy = energy
    ld.color = color
    ld.spread = math.radians(spread)
    ob = bpy.data.objects.new(name, ld)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = loc
    ob.rotation_euler = (target - loc).to_track_quat('-Z', 'Y').to_euler()
    ob.visible_camera = False      # the lamps light the scene and show in reflections, never as discs in the picture
    return ob


def main():
    t0 = time.time()
    sc = setup()
    tgt = cpath(X_LES)

    m_balloon = mat_balloon()
    m_shaft = mat_simple('shaft', base=(0.012, 0.05, 0.19), rough=0.25, coat=0.8, coat_r=0.05, sss=0.2,
                         sss_r=(0.3, 0.5, 1.0), sss_s=0.02)
    m_inner_shaft = mat_simple('inner_shaft', base=(0.2, 0.26, 0.36), rough=0.3, trans=0.2, coat=0.5)
    m_marker = mat_simple('marker', base=(0.83, 0.68, 0.36), metal=1.0, rough=0.22)
    m_wire = mat_simple('wire', base=(0.62, 0.64, 0.68), metal=1.0, rough=0.2)
    m_drug = mat_crystal()

    wall = Wall([mat_outer(), mat_inner(), mat_cut()])
    crystals = Crystals(m_drug, wall)
    print('wall built in %.1fs' % (time.time() - t0))

    cam_data = bpy.data.cameras.new('cam')
    cam_data.lens = LENS
    cam_data.shift_x = SHIFT_X
    cam_data.shift_y = farg('--shifty', '0.03')
    cam_data.dof.use_dof = True
    cam_data.dof.aperture_fstop = FSTOP
    cam_data.dof.aperture_blades = 0
    cam = bpy.data.objects.new('cam', cam_data)
    sc.collection.objects.link(cam)
    sc.camera = cam
    print('fstop', cam_data.dof.aperture_fstop)

    # Small lights close to the lesion: crisp wet highlights, and the vessel falls into the dark
    # towards both ends. The back light shines through the wall.
    ld = farg('--ld', '0.72')
    sp = farg('--spread', '95')
    add_area('key', tgt + ld * Vector((-1.8, -3.0, 3.6)), tgt, 0.7, farg('--key', '105'), (1.0, 0.95, 0.9), sp)
    add_area('back', tgt + ld * Vector((0.6, 4.6, 1.6)), tgt, 1.4, farg('--back', '210'), (1.0, 0.82, 0.66), sp + 15)
    add_area('rim', tgt + ld * Vector((4.6, 2.6, 4.8)), tgt, 0.9, farg('--rim', '105'), (0.78, 0.9, 1.0), sp)
    add_area('fill', tgt + Vector((3.0, -8.0, -0.5)), tgt, 8.0, farg('--fill', '85'), (0.7, 0.82, 1.0))

    haze = farg('--haze', '0')
    if haze > 0:
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=tgt)
        box = bpy.context.active_object
        box.scale = (40.0, 14.0, 12.0)
        hm, nt, out = new_mat('plasma')
        vol = nt.nodes.new('ShaderNodeVolumePrincipled')
        vol.inputs['Color'].default_value = (0.85, 0.9, 1.0, 1)
        vol.inputs['Density'].default_value = haze
        vol.inputs['Anisotropy'].default_value = 0.55
        nt.links.new(vol.outputs[0], out.inputs['Volume'])
        box.data.materials.append(hm)
        sc.cycles.volume_bounces = 0

    T0, N0, B0 = pframe(center, X_LES)
    e_cut = dvec(N0, B0, TH_C)
    f_wall, f_balloon = farg('--fwall', '-0.4'), farg('--fball', '0.42')

    def place_camera(t):
        ph = 2 * math.pi * t / DUR
        az = math.radians(AZ0 + 2.2 * math.sin(ph))
        el = math.radians(EL0 + 0.8 * math.sin(ph + 1.1))
        dist = DIST * (1.0 - 0.03 * math.sin(ph - 0.9))
        off = Vector((math.cos(el) * math.sin(az), -math.cos(el) * math.cos(az), math.sin(el))) * dist
        cam.location = tgt + off
        cam.rotation_euler = (-off).to_track_quat('-Z', 'Y').to_euler()
        # Focus pull: on the wall while the vessel is empty, on the balloon while it works.
        w = seg(t, 1.9, 3.1) - seg(t, 6.0, 7.4)
        focus_pt = tgt + (f_wall + (f_balloon - f_wall) * w) * e_cut
        cam_data.dof.focus_distance = (focus_pt - cam.location).dot(-off.normalized())

    # Frame edges along the vessel over the whole loop: the balloon starts and ends outside the
    # left edge, and blood cells are born and removed outside both edges.
    def edge_x(t, side):
        place_camera(t)
        bpy.context.view_layer.update()
        x = X_LES
        while X0 + 1 < x < X1 - 1:
            u = world_to_camera_view(sc, cam, cpath(x)).x
            if (side < 0 and u < -0.04) or (side > 0 and u > 1.04):
                break
            x += 0.05 * side
        return x
    probe = (0.0, 2.5, 5.0, 7.5, 8.6, 9.3, 9.99)
    left = min(edge_x(t, -1) for t in probe)
    right = max(edge_x(t, 1) for t in probe)
    x_start = left - L_HALF - TIP - 0.4
    print('frame edges x', round(left, 2), round(right, 2), 'balloon start x', round(x_start, 2))
    # Where the inflated balloon sits in the frame (0..1 from the left and from the bottom): its two
    # ends and the ends of the coated working length. Used to fit the picture to the page layout.
    place_camera(4.6)
    bpy.context.view_layer.update()
    STATE['off'] = 1.0 - RECENTER
    marks = (X_LES - LW / 2 - CONE, X_LES - LW / 2, X_LES, X_LES + LW / 2, X_LES + LW / 2 + CONE)
    print('balloon in frame at 4.6 s (u,v):',
          '  '.join('%.3f,%.3f' % tuple(world_to_camera_view(sc, cam, cpath(x))[:2]) for x in marks))
    STATE['off'] = 1.0

    def infl_at(t):
        return seg(t, 2.6, 3.6) - seg(t, 5.6, 6.4)

    def state(t):
        xc = x_start + (X_LES - x_start) * (seg(t, 0.0, 2.6) - seg(t, 6.4, 8.6))
        given = seg(t, 3.7, 5.3)                       # coating handed over to the wall
        gone = seg(t, 7.9, 9.9)                        # drug taken up by the tissue
        coat = 1.0 - 0.75 * given if t < 8.8 else 1.0  # the next loop starts with a fresh balloon
        return xc, infl_at(t), given, gone, coat

    # Blood stops while the balloon blocks the lumen; progress over one loop is normalised so
    # every cell returns to its starting place at the seam.
    ts = np.linspace(0.0, DUR, 4001)
    rate = np.array([max(0.0, 1.0 - 1.15 * infl_at(t)) for t in ts])
    prog = np.concatenate([[0.0], np.cumsum((rate[1:] + rate[:-1]) * 0.5 * np.diff(ts))])
    p_total = prog[-1]

    def progress(t):
        k = math.floor(t / DUR)
        return (float(np.interp(t - k * DUR, ts, prog)) + k * p_total) / p_total

    xa, xb = left - 1.2, right + 1.2
    rbc = Swarm('rbc', disc_template(R_RBC), N_RBC, mat_rbc(), 5, xa, xb, 0.18, 0.05)
    plt = Swarm('platelet', disc_template(R_RBC * 0.3, 4, 10, False), N_PLT, mat_platelet(), 9, xa, xb, 0.4, 0.02)

    # Catheter parts: fixed topology, vertices moved every (sub)frame.
    NB, MB = 150, 72
    N_SHAFT, N_WIRE = 300, 520
    parts = {}

    def part(name, mat, faces, nverts):
        parts[name] = add_obj(name, make_mesh(name, np.zeros((nverts, 3)), faces), [mat], moving=True)
    part('balloon', m_balloon, shell_faces(NB, MB), 2 * (NB + 1) * MB)
    part('inner_shaft', m_inner_shaft, tube_faces(60, 20), 61 * 20)
    part('marker_a', m_marker, tube_faces(4, 24, True, True), 5 * 24 + 2)
    part('marker_b', m_marker, tube_faces(4, 24, True, True), 5 * 24 + 2)
    part('tip', m_inner_shaft, tube_faces(12, 24, False, True), 13 * 24 + 1)
    part('shaft', m_shaft, tube_faces(N_SHAFT, 36, False, True), (N_SHAFT + 1) * 36 + 1)
    part('wire', m_wire, tube_faces(N_WIRE, 14), (N_WIRE + 1) * 14)

    # Film coordinates and the coated band never change: store them on the balloon once.
    bco, wl = [], []
    for skin in (0, 1):
        for i in range(NB + 1):
            u = -L_HALF + 2 * L_HALF * i / NB
            edge = abs(u) - LW / 2
            band = 1.0 if edge <= 0 else max(0.0, 1.0 - smooth(min(1.0, edge / (0.4 * CONE))))
            for j in range(MB):
                th = 2 * math.pi * j / MB
                bco.append((u, math.cos(th) * R_INF, math.sin(th) * R_INF))
                wl.append(0.0 if skin else band)
    bme = parts['balloon'].data
    vec_attr(bme, 'bco', bco)
    bme.attributes.new('wl', 'FLOAT', 'POINT').data.foreach_set('value', wl)

    last = {'wire': None}

    def update(t):
        xc, infl, given, gone, coat = state(t)
        STATE['off'] = 1.0 - RECENTER * infl
        before = t < 5.6
        # Before inflation the balloon is wrapped in three wings; after deflation the wings hang loose.
        wrap = (1.0 - infl) if before else 0.0
        loose = 0.0 if before else (1.0 - infl)
        r_min = R_FOLD if before else R_FOLD * 1.2
        rho = r_min + (R_INF - r_min) * infl

        def profile(x):
            u = abs(x - xc)
            if u <= LW / 2:
                return rho
            if u <= LW / 2 + CONE:
                return rho + (R_NECK - rho) * smooth((u - LW / 2) / CONE)
            return R_NECK

        def r_balloon(x, th):
            phi = (3 * th / (2 * math.pi) + 0.12 * (x - xc)) % 1.0
            return profile(x) * (1 + 0.32 * wrap * (phi ** 1.6 - 0.42) + 0.3 * loose * math.cos(3 * th + 0.6))

        set_coords(parts['balloon'], shell_coords(xc - L_HALF, xc + L_HALF, NB, MB, r_balloon))
        set_coords(parts['inner_shaft'], tube_coords(xc - L_HALF, xc + L_HALF, 60, 20, lambda x, th: 0.052))
        for name, xm in (('marker_a', xc - LW / 2 + 0.05), ('marker_b', xc + LW / 2 - 0.05)):
            set_coords(parts[name], tube_coords(xm - 0.04, xm + 0.04, 4, 24, lambda x, th: 0.062, True, True))
        set_coords(parts['tip'], tube_coords(
            xc + L_HALF - 0.02, xc + L_HALF + TIP, 12, 24,
            lambda x, th: R_NECK + (0.03 - R_NECK) * smooth((x - xc - L_HALF + 0.02) / (TIP + 0.02)), False, True))
        shaft_end = max(X0 + 0.2, xc - L_HALF + 0.03)
        set_coords(parts['shaft'], tube_coords(X0, shaft_end, N_SHAFT, 36, lambda x, th: 0.1, False, True))
        key = round(STATE['off'], 5)
        if last['wire'] != key:
            set_coords(parts['wire'], tube_coords(X0, X1, N_WIRE, 14, lambda x, th: 0.022))
            last['wire'] = key

        push = wall.update(xc, rho * (1 + 0.3 * loose + 0.19 * wrap), STATE['off'])
        crystals.update(push)

        def obstacle(x):
            if x < xc - L_HALF:
                return 0.1
            if x <= xc + L_HALF:
                return profile(x) * (1 + 0.2 * wrap + 0.3 * loose)
            if x <= xc + L_HALF + TIP:
                return R_NECK
            return 0.022

        pr = progress(t)
        squeeze = seg(infl, 0.3, 0.9)
        rbc.update(pr, t, xc, squeeze, obstacle)
        plt.update(pr, t, xc, squeeze, obstacle)

        m_balloon.node_tree.nodes['COAT'].outputs[0].default_value = coat
        dn = m_drug.node_tree.nodes
        dn['REVEAL'].outputs[0].default_value = given * 1.001
        dn['FADE'].outputs[0].default_value = gone * 1.001
        dn['GLOW'].outputs[0].default_value = farg('--glow', '0.06')
        wall.ob.data.materials[1].node_tree.nodes['FILM'].outputs[0].default_value = given * (1.0 - gone)
        place_camera(t)

    def on_frame(scene, depsgraph=None):
        update((scene.frame_current + scene.frame_subframe) / FPS)

    bpy.app.handlers.frame_change_pre.append(on_frame)
    sc.render.use_motion_blur = arg('--blur', '1') == '1'
    sc.render.motion_blur_shutter = farg('--shutter', '0.5')

    os.makedirs(OUT, exist_ok=True)
    print('scene built in %.1fs' % (time.time() - t0))
    resume = arg('--resume', '0') == '1'      # skip frames already on disk (every frame depends on its time only)
    for f in FRAMES:
        t1 = time.time()
        sc.render.filepath = os.path.join(OUT, 'f_%04d.png' % f)
        if resume and os.path.exists(sc.render.filepath):
            continue
        sc.frame_set(f)
        bpy.ops.render.render(write_still=True)
        print('frame %d rendered in %.1fs' % (f, time.time() - t1), flush=True)
    save = arg('--save', '')
    if save:
        bpy.ops.wm.save_as_mainfile(filepath=save)


main()
