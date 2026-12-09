#!/usr/bin/env python3
"""A bifilar 1:1 current choke for a doublet, from six NanoVNA sweeps.

Reads the six Touchstone files behind the article "A 1:1 Current Choke for a
110 ft Doublet, Wound and Measured" and prints every table in it and draws
every figure. The six measurements:

    M1  SJ000066  common-mode impedance, series-through, S21
    M2  SJ000067  the pair as a two-wire line, far end open, S11
    M3  SJ000068  the same, far end shorted, S11
    M4  SJ000069  far end open again, swept 1 to 100 MHz, S11
    M5  SJ000070  differential through, both ports, S11 and S21
    M6  SJ000071  the same connection, S11 only (S21 not recorded)

The boxed balun, 2026-12-05, same calibration, port 1 now reaching the
SO-239 through a BNC-female to UHF-male adapter. Read when present:

    SJ000073  differential through, S11 and S21 (SJ000072 is a repeat)
    SJ000074  the same, S11 only (SJ000075 is a repeat)
    SJ000076  open at the binding posts, S11 from the SO-239
    SJ000077  shorted at the binding posts (a wire under the wing nuts)

Fixture references, from the 2026-11-14 sleeve-choke set on the same
fixture and calibration:

    SJ000046  long-wire short, subtracted from M1 as a lumped impedance
    SJ000045  open, the fixture's shunt capacitance and noise floor

Usage
-----
    python3 choke_bifilar.py DATA_DIR REF_DIR [--out FIGURE_DIR]

DATA_DIR holds SJ000066..71, REF_DIR holds SJ000045 and SJ000046. Without
--out it prints tables only. Needs numpy; matplotlib for figures.

Written for https://hatandspecs.github.io/hamradio/ , public domain.
"""

import argparse
import os

import numpy as np

Z0_PORT = 50.0

# Frequencies the tables are read at, MHz. These are the build guide's
# system-measurement frequencies plus 10 m, so every table lines up with the
# modeled antenna impedances.
BANDS = [3.6, 3.9, 7.15, 10.12, 14.2, 18.1, 21.2, 24.9, 28.4]

# US amateur allocations, for the shaded band strips in the figures.
BAND_EDGES = [(3.5, 4.0, '80'), (7.0, 7.3, '40'), (10.1, 10.15, '30'),
              (14.0, 14.35, '20'), (18.068, 18.168, '17'),
              (21.0, 21.45, '15'), (24.89, 24.99, '12'), (28.0, 29.7, '10')]

# NEC-2 shack-end impedances from the build guide's Appendix A, layout A
# (20 degree droop), 100 ft of 300 ohm TV twin lead, WITHOUT the choke.
# Modeled, not measured. The guide also models window line; this antenna
# uses TV twin lead, so only that case is carried.
MODEL_A = {
    'TV ribbon, VF 0.82': {
        3.60: 135 - 578j, 3.90: 65 - 202j, 7.15: 64 + 258j, 10.12: 37 + 58j,
        14.20: 128 - 168j, 18.10: 45 + 6j, 21.20: 75 - 37j},
}

# Series palette shared with choke_s2p.py: R orange, X green, |Z| blue.
C_MAG, C_R, C_X = '#2a78d6', '#eb6834', '#1baf7a'
INK, MUTED, GRID, BG = '#1a1a19', '#5c5b55', '#d8d7d2', '#fcfcfb'
BAND_FILL = '#ecebe6'


# --------------------------------------------------------------------------
# reading and basic conversions

def read_s2p(path):
    """(f_hz, s11, s21) from a NanoVNA Touchstone file in RI format."""
    rows = []
    with open(path) as fh:
        for line in fh:
            line = line.split('!', 1)[0].strip()
            if not line or line.startswith('#'):
                if line.startswith('#'):
                    assert 'RI' in line.upper(), 'expects RI format'
                continue
            rows.append([float(v) for v in line.split()])
    a = np.array(rows)
    return a[:, 0], a[:, 1] + 1j * a[:, 2], a[:, 3] + 1j * a[:, 4]


def z_from_s11(g):
    return Z0_PORT * (1 + g) / (1 - g)


def z_series(s21):
    """Series impedance between two 50 ohm ports."""
    return 2 * Z0_PORT * (1 - s21) / s21


def db(x):
    return 20 * np.log10(np.abs(x))


def at(f, y, mhz):
    """Value of y at the sweep point nearest mhz."""
    return y[np.argmin(np.abs(f - mhz * 1e6))]


def outliers(x, window=5, tol=0.25):
    """True where a complex sample departs from its local median by > tol.

    The NanoVNA occasionally returns one bad sample. This is the rule
    choke_s2p.py's outlier_mask uses, a five-point median with a 25 percent
    tolerance, applied here to the complex value so a phase jump counts too.
    """
    n, half = len(x), window // 2
    bad = np.zeros(n, bool)
    for i in range(n):
        nb = np.r_[x[max(0, i - half):i], x[i + 1:min(n, i + half + 1)]]
        med = np.median(nb.real) + 1j * np.median(nb.imag)
        bad[i] = abs(med) > 0 and abs(x[i] - med) / abs(med) > tol
    return bad


def median_fill(x, bad, window=5):
    """Replace flagged samples with the complex median of their neighbors."""
    y = x.copy()
    n, half = len(x), window // 2
    for i in np.where(bad)[0]:
        idx = [k for k in range(max(0, i - half), min(n, i + half + 1))
               if not bad[k]]
        nb = x[idx]
        y[i] = np.median(nb.real) + 1j * np.median(nb.imag)
    return y


REPLACED = {}


def load(path, use=('s11', 's21'), mask_from=None):
    """Read a sweep and median-fill bad samples in the columns in `use`.

    mask_from names the one column to detect on when the other is too small
    to judge against its own median, as with S11 of a through connection;
    the same sample is then replaced in both.
    """
    f, s11, s21 = read_s2p(path)
    cols = {'s11': s11, 's21': s21}
    if mask_from:
        bad = outliers(cols[mask_from])
        masks = {c: bad for c in use}
    else:
        masks = {c: outliers(cols[c]) for c in use}
    for c in use:
        cols[c] = median_fill(cols[c], masks[c])
    name = os.path.basename(path)
    REPLACED[name] = {c: list(np.round(f[masks[c]] / 1e6, 2)) for c in use}
    return f, cols['s11'], cols['s21']


def zero_crossings(f, y):
    """Linear-interpolated frequencies where y changes sign."""
    out = []
    for i in np.where(np.diff(np.sign(y)) != 0)[0]:
        f0, f1, y0, y1 = f[i], f[i + 1], y[i], y[i + 1]
        out.append((f0 - y0 * (f1 - f0) / (y1 - y0), 'up' if y1 > y0 else 'down'))
    return out


def rlc_stray(f, z, fmin):
    """Fit B = wC - 1/(wL) to the capacitive side; return C in farads."""
    y = 1 / z
    sel = f > fmin
    w = 2 * np.pi * f[sel]
    A = np.column_stack([w, -1 / w])
    (c, inv_l), *_ = np.linalg.lstsq(A, y[sel].imag, rcond=None)
    return c, 1 / inv_l


# --------------------------------------------------------------------------
# the analyses

def common_mode(data, ref):
    f, _, s21 = load(os.path.join(data, 'SJ000066.s2p'), use=('s21',))
    _, _, s21_ref = load(os.path.join(ref, 'SJ000046.s2p'), use=('s21',))
    # the open sweep is at the noise floor, so it is not despiked; it is
    # reduced to one number, its median shunt capacitance over 3 to 30 MHz
    _, _, s21_open = read_s2p(os.path.join(ref, 'SJ000045.s2p'))
    z_raw = z_series(s21)
    z_ref = z_series(s21_ref)
    z = z_raw - z_ref                       # lumped residual: subtract
    bad = np.zeros(len(z), bool)            # samples already median-filled
    z_open = z_series(s21_open)            # the fixture with nothing in it
    sel = f > 3e6
    c_open = np.median((1 / z_open[sel]).imag / (2 * np.pi * f[sel]))
    # fixture shunt removed as an admittance
    z_noshunt = 1 / (1 / z - 2j * np.pi * f * c_open)
    return dict(f=f, z=z, z_raw=z_raw, z_ref=z_ref, bad=bad,
                z_open=z_open, c_open=c_open, z_noshunt=z_noshunt)


def line_params(data):
    f, so, _ = load(os.path.join(data, 'SJ000067.s2p'), use=('s11',))
    _, ss, _ = load(os.path.join(data, 'SJ000068.s2p'), use=('s11',))
    zoc, zsc = z_from_s11(so), z_from_s11(ss)
    z0 = np.sqrt(zoc * zsc)
    th = np.sqrt(zsc / zoc)                 # tanh(gamma * l)
    gl = np.arctanh(th)
    delay = gl.imag / (2 * np.pi * f)
    att_db = gl.real * 20 / np.log(10)
    return dict(f=f, zoc=zoc, zsc=zsc, z0=z0, th=th, delay=delay,
                att_db=att_db, s11o=so, s11s=ss)


def wide_open(data):
    f, s, _ = load(os.path.join(data, 'SJ000069.s2p'), use=('s11',))
    z = z_from_s11(s)
    return dict(f=f, z=z, xings=zero_crossings(f, z.imag))


def through(data):
    f, s11, s21 = load(os.path.join(data, 'SJ000070.s2p'), mask_from='s21')
    _, s11b, s21b = load(os.path.join(data, 'SJ000071.s2p'), use=('s11',))
    mism = -10 * np.log10(1 - np.abs(s11) ** 2)
    diss = -10 * np.log10(np.abs(s21) ** 2 / (1 - np.abs(s11) ** 2))
    return dict(f=f, s11=s11, s21=s21, s11b=s11b, s21b=s21b,
                mism=mism, diss=diss)


def line_s(f, z0, tau):
    """S11, S21 of a lossless line of impedance z0 and delay tau, 50 ohm ports."""
    g = (z0 - Z0_PORT) / (z0 + Z0_PORT)
    e = np.exp(-2j * np.pi * f * tau)
    den = 1 - g ** 2 * e ** 2
    return g * (1 - e ** 2) / den, (1 - g ** 2) * e / den


def fit_through(t, fmin=3e6):
    """Best lossless-line Z0 and delay for the complex through data."""
    sel = t['f'] > fmin
    best = None
    for z0 in np.arange(50.0, 90.0, 0.1):
        for tau in np.arange(3.0e-9, 7.0e-9, 0.01e-9):
            s11, s21 = line_s(t['f'][sel], z0, tau)
            err = np.sum(np.abs(s11 - t['s11'][sel]) ** 2
                         + np.abs(s21 - t['s21'][sel]) ** 2)
            if best is None or err < best[0]:
                best = (err, z0, tau)
    return best[1], best[2]


def transform(zl, z0, th):
    """Input impedance of a line given Z0 and tanh(gamma l)."""
    return z0 * (zl + z0 * th) / (z0 + zl * th)


def line_loss_db(zl, z0, th):
    """Power lost in the line, dB, from its measured Z0 and gamma l."""
    gl = np.arctanh(th)
    i_l = 1.0
    v_l = zl * i_l
    v_in = v_l * np.cosh(gl) + i_l * z0 * np.sinh(gl)
    i_in = v_l / z0 * np.sinh(gl) + i_l * np.cosh(gl)
    p_in = (v_in * np.conj(i_in)).real
    p_l = (v_l * np.conj(i_l)).real
    return 10 * np.log10(p_in / p_l)


def copper_line(f, z0, tau, wire_m=0.87, d_m=1.628e-3):
    """(Z0, tanh(gamma l)) for the wound pair with copper loss only.

    Two #14 conductors of wire_m each, skin effect, no proximity effect, so
    this is a floor on the series loss rather than an estimate of it.

    The loss is all series resistance, so Z0 takes its small imaginary part,
    Z0 * sqrt(1 - j R/(w L)). Leaving Z0 real with the same attenuation
    describes a line with half its loss in shunt conductance, and at an SWR
    of 40 or more that shunt half dominates: it overstated the loss into a
    263 - j772 ohm load fourfold, 0.53 dB against 0.13 dB from a
    segment-by-segment model of the same series resistance.
    """
    sigma, mu0 = 5.8e7, 4e-7 * np.pi
    delta = 1 / np.sqrt(np.pi * f * mu0 * sigma)
    r_total = 2 * wire_m / (sigma * np.pi * d_m * delta)
    beta_l = 2 * np.pi * f * tau
    x_total = z0 * beta_l                   # w L' l = Z0 * beta l
    b_total = beta_l / z0                   # w C' l = beta l / Z0
    z0c = np.sqrt((r_total + 1j * x_total) / (1j * b_total))
    gl = np.sqrt((r_total + 1j * x_total) * (1j * b_total))
    return z0c, np.tanh(gl)


def swr(z, z0=Z0_PORT):
    g = abs((z - z0) / (z + z0))
    return (1 + g) / (1 - g) if g < 1 else float('inf')


def boxed(data):
    """The 2026-12-05 sweeps of the boxed balun, or None if absent."""
    if not os.path.exists(os.path.join(data, 'SJ000077.s2p')):
        return None
    f, so, _ = load(os.path.join(data, 'SJ000076.s2p'), use=('s11',))
    _, ss, _ = load(os.path.join(data, 'SJ000077.s2p'), use=('s11',))
    zoc, zsc = z_from_s11(so), z_from_s11(ss)
    th = np.sqrt(zsc / zoc)
    gl = np.arctanh(th)
    f2, s11, s21 = load(os.path.join(data, 'SJ000073.s2p'), mask_from='s21')
    _, s11r, s21r = load(os.path.join(data, 'SJ000072.s2p'), mask_from='s21')
    _, s11c, _ = load(os.path.join(data, 'SJ000074.s2p'), use=('s11',))
    _, s11d, _ = load(os.path.join(data, 'SJ000075.s2p'), use=('s11',))
    t = dict(f=f2, s11=s11, s21=s21, s11r=s11r, s21r=s21r, s11c=s11c,
             s11d=s11d,
             mism=-10 * np.log10(1 - np.abs(s11) ** 2),
             diss=-10 * np.log10(np.abs(s21) ** 2 / (1 - np.abs(s11) ** 2)))
    return dict(f=f, zoc=zoc, zsc=zsc, z0=np.sqrt(zoc * zsc), th=th,
                delay=gl.imag / (2 * np.pi * f),
                att_db=gl.real * 20 / np.log(10), s11o=so, s11s=ss,
                t=t, fit=fit_through(t))


# --------------------------------------------------------------------------
# printing

def print_tables(cm, lp, wo, t, fit):
    f, z = cm['f'], cm['z']
    print('Samples median-filled (5-point local median, 25% tolerance):')
    for k, v in REPLACED.items():
        print(f'  {k}: ' + '; '.join(f'{c} at {m} MHz' if m else f'{c} none'
                                     for c, m in v.items()))
    print()
    print('M1  common-mode impedance, SJ000046 subtracted (ohm)')
    print(f"{'MHz':>6} {'R':>6} {'X':>7} {'|Z|':>6} {'R/|Z|':>6} {'Rp':>6}"
          f" {'raw R':>6} {'raw X':>7} {'R, shunt off':>13}")
    for b in BANDS:
        zz, zr, zn = at(f, z, b), at(f, cm['z_raw'], b), at(f, cm['z_noshunt'], b)
        rp = abs(zz) ** 2 / zz.real
        print(f'{b:6.2f} {zz.real:6.0f} {zz.imag:+7.0f} {abs(zz):6.0f}'
              f' {zz.real / abs(zz):6.2f} {rp:6.0f} {zr.real:6.0f}'
              f' {zr.imag:+7.0f} {zn.real:13.0f}')
    good = ~cm['bad']
    xs = [x for x, d in zero_crossings(f[good], z.imag[good]) if d == 'down']
    k = np.argmax(np.abs(z[good]))
    print(f'  self-resonance (X falls through 0): {xs[0] / 1e6:.2f} MHz')
    print(f'  peak |Z| {abs(z[good][k]):.0f} ohm at {f[good][k] / 1e6:.2f} MHz')
    c, _ = rlc_stray(f[good], z[good], 6.5e6)
    print(f'  stray C from R-L-C fit above 6.5 MHz: {c * 1e12:.2f} pF')
    dom = f[good][(z.real / np.abs(z))[good] >= 0.707]
    print(f'  R >= |X| from {dom.min() / 1e6:.2f} to {dom.max() / 1e6:.2f} MHz')
    for thr in (2000, 3000, 4000):
        ok = f[good][z.real[good] >= thr]
        print(f'  R >= {thr}: {ok.min() / 1e6:.2f} to {ok.max() / 1e6:.2f} MHz')
    c = cm['c_open']
    print(f'  open fixture SJ000045: median {c * 1e12:.3f} pF over 3 to 30 MHz')
    for b in (3.6, 14.2, 28.4):
        xc = 1 / (2 * np.pi * b * 1e6 * c)
        print(f'    at {b} MHz that is {xc / 1e3:.0f} kohm;'
              f' the choke is {abs(at(f, z, b)) / xc * 100:.1f}% of it')

    print('\nM2 + M3  the pair as a line')
    print(f"{'MHz':>6} {'Zoc':>16} {'Zsc':>14} {'Z0':>14} {'ns':>6} {'dB':>6}"
          f" {'|S11| open':>10}")
    for b in BANDS:
        g = lambda k: at(lp['f'], lp[k], b)
        print(f'{b:6.2f} {g("zoc").real:7.2f}{g("zoc").imag:+8.1f}j'
              f' {g("zsc").real:6.3f}{g("zsc").imag:+7.2f}j'
              f' {g("z0").real:6.1f}{g("z0").imag:+6.1f}j'
              f' {g("delay") * 1e9:6.2f} {g("att_db"):6.3f}'
              f' {abs(g("s11o")):10.4f}')
    hi = np.abs(lp['s11o']) > 1
    print(f'  |S11| > 1 on the open sweep at {hi.sum()} points, '
          f'{lp["f"][hi].min() / 1e6:.2f} to {lp["f"][hi].max() / 1e6:.2f} MHz'
          if hi.any() else '  open sweep passive throughout')
    hs = np.abs(lp['s11s']) > 1
    if hs.any():
        print(f'  |S11| > 1 on the short sweep at '
              f'{", ".join(f"{v:.2f}" for v in lp["f"][hs] / 1e6)} MHz')

    print('\nM4  open, 1 to 100 MHz: X zero crossings')
    for x, d in wo['xings']:
        print(f'  {x / 1e6:7.2f} MHz  X {"rising" if d == "up" else "falling"},'
              f' |Z| there {abs(at(wo["f"], wo["z"], x / 1e6)):.0f} ohm')

    print('\nM5 + M6  differential through')
    print(f"{'MHz':>6} {'S21 dB':>7} {'S11 dB':>7} {'M6 S11':>7}"
          f" {'mism dB':>8} {'diss dB':>8} {'|S11|2+|S21|2':>14}")
    for b in [1.0, 2.0] + BANDS:
        g = lambda k: at(t['f'], t[k], b)
        print(f'{b:6.2f} {db(g("s21")):7.3f} {db(g("s11")):7.2f}'
              f' {db(g("s11b")):7.2f} {g("mism"):8.3f} {g("diss"):8.3f}'
              f' {abs(g("s11")) ** 2 + abs(g("s21")) ** 2:14.4f}')
    sel = t['f'] > 3e6
    print(f'  M5 vs M6 S11 repeat, 3 to 30 MHz: max '
          f'{np.max(np.abs(db(t["s11"][sel]) - db(t["s11b"][sel]))):.2f} dB')
    print(f'  max S21 above 0 dB: {db(t["s21"]).max():+.3f} dB at '
          f'{t["f"][np.argmax(db(t["s21"]))] / 1e6:.2f} MHz')
    print(f'  lossless-line fit to the through data: Z0 {fit[0]:.1f} ohm,'
          f' delay {fit[1] * 1e9:.2f} ns')

    print('\nDoublet: modeled shack-end impedance through the measured line')
    for name, loads in MODEL_A.items():
        print(f'  {name}')
        print(f"  {'MHz':>6} {'without':>14} {'SWR':>6} {'with choke':>16}"
              f" {'SWR':>6} {'rot deg':>8} {'loss, cu':>9} {'loss, bound':>11}")
        for b, zl in loads.items():
            z0 = at(lp['f'], lp['z0'], b)
            th = at(lp['f'], lp['th'], b)
            tau = at(lp['f'], lp['delay'], b)
            zin = transform(zl, z0, th)
            z0_cu, th_cu = copper_line(b * 1e6, z0.real, tau)
            l_cu = line_loss_db(zl, z0_cu, th_cu)
            l_bd = line_loss_db(zl, z0, th)
            rot = 2 * 360 * b * 1e6 * tau
            print(f'  {b:6.2f} {zl.real:6.0f}{zl.imag:+7.0f}j {swr(zl):6.1f}'
                  f' {zin.real:7.0f}{zin.imag:+8.0f}j {swr(zin):6.1f}'
                  f' {rot:8.0f} {l_cu:9.3f} {l_bd:11.3f}')

    print('\n300 ohm transparency test: predicted S11 reading at the SO-239')
    for b in BANDS:
        zin = transform(300.0, at(lp['f'], lp['z0'], b), at(lp['f'], lp['th'], b))
        print(f'  {b:6.2f} MHz  {zin.real:5.0f} {zin.imag:+5.0f}j')


def print_boxed(bx, lp, t):
    print('\nBoxed balun, 2026-12-05')
    print('  line, open and short at the posts, against M2 + M3 bare')
    print(f"  {'MHz':>6} {'Z0 box':>8} {'bare':>6} {'ns box':>7} {'bare':>6}"
          f" {'dB box':>7} {'bare':>6} {'|S11| open box':>15} {'bare':>7}")
    for b in BANDS:
        g = lambda k: at(bx['f'], bx[k], b)
        h = lambda k: at(lp['f'], lp[k], b)
        print(f'  {b:6.2f} {g("z0").real:8.1f} {h("z0").real:6.1f}'
              f' {g("delay") * 1e9:7.2f} {h("delay") * 1e9:6.2f}'
              f' {g("att_db"):7.3f} {h("att_db"):6.3f}'
              f' {abs(g("s11o")):15.4f} {abs(h("s11o")):7.4f}')
    hi = np.abs(bx['s11o']) > 1
    if hi.any():
        print(f'  open sweep |S11| > 1 at {hi.sum()} points,'
              f' {bx["f"][hi].min() / 1e6:.2f} to {bx["f"][hi].max() / 1e6:.2f} MHz')
    bt = bx['t']
    print('  differential through, SJ000073, against M5 bare')
    print(f"  {'MHz':>6} {'S21 box':>8} {'repeat':>7} {'bare':>7} {'S11 box':>8}"
          f" {'bare':>7} {'mism box':>9} {'diss box':>9} {'bare':>7}")
    for b in [1.0, 1.5, 2.0] + BANDS:
        g = lambda k: at(bt['f'], bt[k], b)
        h = lambda k: at(t['f'], t[k], b)
        print(f'  {b:6.2f} {db(g("s21")):8.3f} {db(g("s21r")):7.3f}'
              f' {db(h("s21")):7.3f} {db(g("s11")):8.2f} {db(h("s11")):7.2f}'
              f' {g("mism"):9.3f} {g("diss"):9.3f} {h("diss"):7.3f}')
    sel = bt['f'] > 5e6
    spread = np.ptp(np.vstack([db(bt[k][sel]) for k in
                               ('s11', 's11r', 's11c', 's11d')]), axis=0)
    print(f'  four S11 sweeps above 5 MHz: spread median {np.median(spread):.3f} dB,'
          f' max {spread.max():.3f} dB')
    print(f'  S21 above 0 dB: max {db(bt["s21"]).max():+.3f} dB at'
          f' {bt["f"][np.argmax(db(bt["s21"]))] / 1e6:.2f} MHz')
    print(f'  lossless-line fit to the boxed through: Z0 {bx["fit"][0]:.1f} ohm,'
          f' delay {bx["fit"][1] * 1e9:.2f} ns')
    print('  300 ohm transparency test, predicted at the SO-239, boxed line')
    for b in BANDS:
        zin = transform(300.0, at(bx['f'], bx['z0'], b), at(bx['f'], bx['th'], b))
        print(f'    {b:6.2f} MHz  {zin.real:5.0f} {zin.imag:+5.0f}j')
    print('  modeled TV twin lead loads through the boxed line (with choke)')
    for b, zl in list(MODEL_A.values())[0].items():
        zb = transform(zl, at(bx['f'], bx['z0'], b), at(bx['f'], bx['th'], b))
        zo = transform(zl, at(lp['f'], lp['z0'], b), at(lp['f'], lp['th'], b))
        print(f'    {b:6.2f}  boxed {zb.real:6.0f}{zb.imag:+7.0f}j'
              f'   bare {zo.real:6.0f}{zo.imag:+7.0f}j')

# --------------------------------------------------------------------------
# figures

def style(ax):
    ax.set_facecolor(BG)
    ax.grid(axis='y', color=GRID, lw=0.7, alpha=0.7)
    for side in ('top', 'right'):
        ax.spines[side].set_visible(False)
    for side in ('left', 'bottom'):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=9)


def band_strips(ax, fmax=30, label_y=None):
    for lo, hi, name in BAND_EDGES:
        if lo > fmax:
            continue
        ax.axvspan(lo, hi, color=BAND_FILL, zorder=0, lw=0)
        if label_y is not None:
            ax.text((lo + hi) / 2, label_y, name, ha='center', va='bottom',
                    fontsize=7.5, color=MUTED,
                    transform=ax.get_xaxis_transform())


def title(fig, head, sub=None):
    fig.suptitle(head, fontsize=11.5, color=INK, x=0.012, ha='left')
    if sub:
        fig.text(0.012, 0.905, sub, fontsize=9, color=MUTED, ha='left')


def fig_common_mode(cm, out):
    import matplotlib.pyplot as plt
    f, z, good = cm['f'] / 1e6, cm['z'], ~cm['bad']
    f, z = f[good], z[good]
    fig, ax = plt.subplots(figsize=(7.6, 4.8), facecolor=BG)
    style(ax)
    band_strips(ax, label_y=1.005)
    ax.axhline(5000, color=MUTED, lw=1.0, ls=(0, (6, 4)), zorder=1)
    ax.text(29.8, 5060, 'earlier articles\' transmit grade, R 5 kohm', ha='right', va='bottom',
            fontsize=8.5, color=MUTED)
    ax.axhline(2000, color=MUTED, lw=1.0, ls=(0, (2, 3)), zorder=1)
    ax.text(29.8, 2060, 'build-guide target, |Z| 2 kohm', ha='right',
            va='bottom', fontsize=8.5, color=MUTED)
    ind = z.imag >= 0
    xa = np.abs(z.imag)
    ax.plot(f, np.where(ind, xa, np.nan), lw=1.8, ls='--', color=C_X,
            label='|X|, inductive')
    ax.plot(f, np.where(~ind, xa, np.nan), lw=1.8, ls=(0, (1, 1.6)),
            color=C_X, label='|X|, capacitive')
    ax.plot(f, np.abs(z), lw=1.4, color=C_MAG, label='|Z|')
    ax.plot(f, z.real, lw=2.8, color=C_R, label='R  resistance')
    xs = [x for x, d in zero_crossings(f, z.imag) if d == 'down'][0]
    ax.axvline(xs, color=MUTED, lw=1.0, ls=(0, (2, 3)), zorder=2)
    ax.text(xs + 0.3, 600, f'self-resonance\n{xs:.1f} MHz', fontsize=8.5,
            color=MUTED)
    ax.set_xlim(1, 30)
    ax.set_ylim(0, 6000)
    ax.set_xlabel('MHz', fontsize=9.5, color=MUTED)
    ax.set_ylabel('ohm', fontsize=9.5, color=MUTED)
    h, l = ax.get_legend_handles_labels()
    order = [3, 2, 0, 1]
    ax.legend([h[i] for i in order], [l[i] for i in order], loc='upper right',
              bbox_to_anchor=(1.0, 0.79), fontsize=9, frameon=True,
              facecolor=BG, edgecolor=GRID)
    title(fig, 'Common-mode impedance: R above |X| from 1.9 to 30 MHz, '
          'and under 5 kohm everywhere',
          'M1, SJ000066, series-through, 11 bifilar turns on one 20 mm FT240-31, '
          'fixture short SJ000046 subtracted')
    fig.subplots_adjust(top=0.84, left=0.09, right=0.98, bottom=0.11)
    fig.savefig(out, dpi=150, facecolor=BG)
    plt.close(fig)


def fig_line(lp, wo, out):
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 3, figsize=(12.4, 4.2), facecolor=BG)
    f = lp['f'] / 1e6
    ok = f >= 3.0
    a = axes[0]
    style(a)
    a.axhspan(35, 70, color=BAND_FILL, lw=0, zorder=0)
    a.text(29.5, 36.5, 'expected 35 to 70 ohm', ha='right', fontsize=8,
           color=MUTED)
    a.plot(f[ok], lp['z0'].real[ok], lw=2.2, color=C_MAG)
    a.set_ylim(30, 80)
    a.set_xlim(3, 30)
    a.set_title('Characteristic impedance, ohm', fontsize=10, color=INK,
                loc='left')
    a.set_xlabel('MHz', fontsize=9.5, color=MUTED)
    a = axes[1]
    style(a)
    a.plot(f[ok], lp['delay'][ok] * 1e9, lw=2.2, color=C_MAG)
    a.set_ylim(4.0, 5.0)
    a.set_xlim(3, 30)
    a.set_title('One-way delay, ns', fontsize=10, color=INK, loc='left')
    a.set_xlabel('MHz', fontsize=9.5, color=MUTED)
    a = axes[2]
    style(a)
    fw = wo['f'] / 1e6
    a.axvspan(30, 100, color=BAND_FILL, lw=0, zorder=0)
    a.text(31.5, 520, 'past the calibrated\nrange (C*)', fontsize=8,
           color=MUTED, va='top')
    a.axhline(0, color=GRID, lw=1.0)
    a.plot(fw, np.clip(wo['z'].imag, -600, 600), lw=2.0, color=C_X)
    qw = [x for x, d in wo['xings'] if d == 'up'][0] / 1e6
    a.plot([qw], [0], 'o', ms=7, color=C_X, mec=BG, mew=2)
    a.annotate(f'quarter wave\n{qw:.1f} MHz', (qw, 0), (qw - 3, -330),
               fontsize=8.5, color=INK, ha='right',
               arrowprops=dict(arrowstyle='-', color=MUTED, lw=0.8))
    a.set_ylim(-600, 600)
    a.set_xlim(1, 100)
    a.set_title('Open-end reactance to 100 MHz (M4), ohm', fontsize=10,
                color=INK, loc='left')
    a.set_xlabel('MHz', fontsize=9.5, color=MUTED)
    title(fig, 'The winding as a transmission line: about 61 ohm and 4.5 ns',
          'M2 + M3 (SJ000067, SJ000068), open and short from the coax end, '
          'shown from 3 MHz; M4 (SJ000069) open, 1 to 100 MHz')
    fig.subplots_adjust(top=0.78, left=0.04, right=0.99, bottom=0.13,
                        wspace=0.22)
    fig.savefig(out, dpi=150, facecolor=BG)
    plt.close(fig)


def fig_through(t, fit, out):
    import matplotlib.pyplot as plt
    f = t['f'] / 1e6
    m11, m21 = line_s(t['f'], fit[0], fit[1])
    fig, axes = plt.subplots(1, 2, figsize=(11.0, 4.3), facecolor=BG)
    a = axes[0]
    style(a)
    band_strips(a)
    a.axhspan(-0.07, 0.07, color=C_MAG, alpha=0.10, lw=0)
    a.axhline(0, color=GRID, lw=1.0)
    a.plot(f, db(m21), lw=1.4, ls='--', color=MUTED,
           label=f'lossless {fit[0]:.0f} ohm line, {fit[1] * 1e9:.1f} ns')
    a.plot(f, db(t['s21']), lw=2.0, color=C_MAG, label='S21, M5')
    a.text(29.5, 0.08, 'S21 above 0 dB is impossible;\n'
           'shaded: +/-0.07 dB, the error seen', ha='right', va='bottom',
           fontsize=8, color=MUTED)
    a.set_ylim(-0.4, 0.25)
    a.set_xlim(1, 30)
    a.set_title('Through loss, dB', fontsize=10, color=INK, loc='left')
    a.set_xlabel('MHz', fontsize=9.5, color=MUTED)
    a.legend(loc='lower left', fontsize=8.5, facecolor=BG, edgecolor=GRID)
    a = axes[1]
    style(a)
    band_strips(a)
    a.plot(f, db(m11), lw=1.4, ls='--', color=MUTED,
           label=f'lossless {fit[0]:.0f} ohm line, {fit[1] * 1e9:.1f} ns')
    a.plot(f, db(t['s11']), lw=2.0, color=C_MAG, label='S11, M5')
    a.plot(f, db(t['s11b']), lw=1.2, ls=(0, (1, 1.4)), color=C_R,
           label='S11, M6 (repeat)')
    a.set_ylim(-45, -10)
    a.set_xlim(1, 30)
    a.set_title('Through reflection, dB', fontsize=10, color=INK, loc='left')
    a.set_xlabel('MHz', fontsize=9.5, color=MUTED)
    a.legend(loc='lower right', fontsize=8.5, facecolor=BG, edgecolor=GRID)
    title(fig, 'Differential path between 50 ohm ports: loss below what '
          'the calibration resolves',
          'M5 (SJ000070, S11 and S21) and M6 (SJ000071, S11 only), '
          'A red to red, B black to black, no ground strap')
    fig.subplots_adjust(top=0.79, left=0.06, right=0.99, bottom=0.13,
                        wspace=0.18)
    fig.savefig(out, dpi=150, facecolor=BG)
    plt.close(fig)


def smith_grid(ax):
    th = np.linspace(0, 2 * np.pi, 400)
    ax.plot(np.cos(th), np.sin(th), color=MUTED, lw=1.0)
    for r in (0.2, 0.5, 1, 2, 5):
        c, rad = r / (1 + r), 1 / (1 + r)
        ax.plot(c + rad * np.cos(th), rad * np.sin(th), color=GRID, lw=0.7)
    for x in (0.2, 0.5, 1, 2, 5):
        for s in (1, -1):
            rad = 1 / x
            pts = (1 + 1j * s * rad) + rad * np.exp(1j * th)
            pts = pts[np.abs(pts) <= 1.0001]
            ax.plot(pts.real, pts.imag, '.', ms=0.6, color=GRID)
    ax.axhline(0, color=GRID, lw=0.7)
    for r in (0.2, 0.5, 1, 2, 5):
        g = (r - 1) / (r + 1)
        ax.text(g, 0.015, f'{r * 50:.0f}', fontsize=7, color=MUTED,
                ha='center', va='bottom')
    ax.set_aspect('equal')
    ax.set_xlim(-1.08, 1.12)
    ax.set_ylim(-1.08, 1.08)
    ax.axis('off')


def fig_doublet(lp, out):
    import matplotlib.pyplot as plt
    fig, ax0 = plt.subplots(figsize=(6.4, 6.6), facecolor=BG)
    axes = [ax0]
    for ax, (name, loads) in zip(axes, MODEL_A.items()):
        smith_grid(ax)
        for b, zl in loads.items():
            z0 = at(lp['f'], lp['z0'], b)
            th = at(lp['f'], lp['th'], b)
            g0 = (zl - 50) / (zl + 50)
            # path along the line, for the arrow
            path = []
            for k in np.linspace(0, 1, 40):
                thk = np.tanh(np.arctanh(th) * k)
                zk = transform(zl, z0, thk)
                path.append((zk - 50) / (zk + 50))
            path = np.array(path)
            ax.plot(path.real, path.imag, color=C_MAG, lw=1.2, alpha=0.8)
            ax.plot([g0.real], [g0.imag], 'o', ms=7, mfc=BG, mec=C_MAG,
                    mew=1.6)
            ax.plot([path[-1].real], [path[-1].imag], 'o', ms=7, color=C_MAG,
                    mec=BG, mew=1.2)
            ax.annotate(f'{b:g}', (g0.real, g0.imag), (5, 5),
                        textcoords='offset points', fontsize=8.5, color=INK)
    ax0.plot([], [], 'o', ms=7, mfc=BG, mec=C_MAG, mew=1.6,
             label='modeled, end of the twin lead')
    ax0.plot([], [], 'o', ms=7, color=C_MAG, label='after the measured winding')
    ax0.legend(loc='lower right', bbox_to_anchor=(1.02, -0.04),
               fontsize=8.5, facecolor=BG, edgecolor=GRID)
    title(fig, 'What the winding does to the impedance the tuner sees',
          'NEC-2, layout A, 100 ft of TV twin lead, through the measured\n'
          'Z0 and delay of M2 + M3. Labels in MHz; 50 ohm chart.')
    fig.subplots_adjust(top=0.84, left=0.01, right=0.99, bottom=0.03)
    fig.savefig(out, dpi=150, facecolor=BG)
    plt.close(fig)


def fig_boxed_line(bx, lp, out):
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 2, figsize=(11.0, 4.2), facecolor=BG)
    fb, fl = bx['f'] / 1e6, lp['f'] / 1e6
    sb, sl = fb >= 3.0, fl >= 3.0
    for ax, key, scale, ttl, lim in (
            (axes[0], 'z0', 1.0, 'Characteristic impedance, ohm', (50, 75)),
            (axes[1], 'delay', 1e9, 'One-way delay, ns', (4.0, 5.0))):
        style(ax)
        yl = lp[key].real if key == 'z0' else lp[key]
        yb = bx[key].real if key == 'z0' else bx[key]
        ax.plot(fl[sl], yl[sl] * scale, lw=1.6, ls='--', color=MUTED,
                label='bare, 2026-12-04 (M2 + M3)')
        ax.plot(fb[sb], yb[sb] * scale, lw=2.2, color=C_MAG,
                label='boxed, 2026-12-05')
        ax.set_xlim(3, 30)
        ax.set_ylim(*lim)
        ax.set_title(ttl, fontsize=10, color=INK, loc='left')
        ax.set_xlabel('MHz', fontsize=9.5, color=MUTED)
    axes[0].legend(loc='lower left', fontsize=8.5, facecolor=BG,
                   edgecolor=GRID)
    title(fig, 'Boxing raised the line impedance about 6 ohm and left its '
          'length alone',
          'Open and short at the binding posts, S11 from the SO-239 '
          '(SJ000076, SJ000077) against the bare winding; shown from 3 MHz')
    fig.subplots_adjust(top=0.78, left=0.06, right=0.99, bottom=0.13,
                        wspace=0.18)
    fig.savefig(out, dpi=150, facecolor=BG)
    plt.close(fig)


def fig_boxed_through(bx, t, out):
    import matplotlib.pyplot as plt
    bt = bx['t']
    fig, axes = plt.subplots(1, 2, figsize=(11.0, 4.3), facecolor=BG)
    a = axes[0]
    style(a)
    band_strips(a)
    a.axhline(0, color=GRID, lw=1.0)
    a.plot(t['f'] / 1e6, db(t['s21']), lw=1.6, ls='--', color=MUTED,
           label='bare, M5')
    a.plot(bt['f'] / 1e6, db(bt['s21']), lw=2.2, color=C_MAG,
           label='boxed, SJ000073')
    a.set_ylim(-0.4, 0.25)
    a.set_xlim(1, 30)
    a.set_title('Through S21, dB', fontsize=10, color=INK, loc='left')
    a.set_xlabel('MHz', fontsize=9.5, color=MUTED)
    a.text(29.5, 0.17, 'S21 above 0 dB below 3 MHz is calibration error,\n'
           '+0.07 dB bare, +0.15 dB boxed', ha='right', va='top',
           fontsize=8, color=MUTED)
    a.legend(loc='lower left', fontsize=8.5, facecolor=BG, edgecolor=GRID)
    a = axes[1]
    style(a)
    band_strips(a)
    a.plot(t['f'] / 1e6, db(t['s11']), lw=1.6, ls='--', color=MUTED,
           label='bare, M5')
    a.plot(bt['f'] / 1e6, db(bt['s11']), lw=2.2, color=C_MAG,
           label='boxed, SJ000073')
    a.set_ylim(-45, -10)
    a.set_xlim(1, 30)
    a.set_title('Through S11, dB', fontsize=10, color=INK, loc='left')
    a.set_xlabel('MHz', fontsize=9.5, color=MUTED)
    a.legend(loc='lower right', fontsize=8.5, facecolor=BG, edgecolor=GRID)
    title(fig, 'Through the box: about 2 dB more reflection, the same '
          'dissipated loss above 7 MHz',
          'Port 1 on the SO-239 through a BNC to UHF adapter, port 2 on the '
          'binding posts; bare winding on the banana-post fixture')
    fig.subplots_adjust(top=0.79, left=0.06, right=0.99, bottom=0.13,
                        wspace=0.18)
    fig.savefig(out, dpi=150, facecolor=BG)
    plt.close(fig)


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('data')
    p.add_argument('ref')
    p.add_argument('--out', help='directory for the PNG figures')
    a = p.parse_args()
    cm = common_mode(a.data, a.ref)
    lp = line_params(a.data)
    wo = wide_open(a.data)
    t = through(a.data)
    fit = fit_through(t)
    print_tables(cm, lp, wo, t, fit)
    bx = boxed(a.data)
    if bx:
        print_boxed(bx, lp, t)
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        fig_common_mode(cm, os.path.join(a.out, 'cm-impedance.png'))
        fig_line(lp, wo, os.path.join(a.out, 'winding-as-line.png'))
        fig_through(t, fit, os.path.join(a.out, 'through-loss.png'))
        fig_doublet(lp, os.path.join(a.out, 'doublet-smith.png'))
        if bx:
            fig_boxed_line(bx, lp, os.path.join(a.out, 'boxed-line.png'))
            fig_boxed_through(bx, t, os.path.join(a.out, 'boxed-through.png'))
        print(f'\nfigures written to {a.out}')


if __name__ == '__main__':
    main()
