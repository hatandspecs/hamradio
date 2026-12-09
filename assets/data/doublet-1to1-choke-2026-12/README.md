# 1:1 current choke for the 110 ft doublet, 2026-12-04

NanoVNA-F V2, OSLT calibrated at the test cable ends, 1 to 30 MHz, 301 points,
Touchstone real/imaginary, 50 ohm. Same calibration and BNC to binding-post
adapters as the sleeve-choke set in `../ferrite-sleeve-rg316-2026-11-14/`.

The choke: eleven passes of a side-by-side pair of #14 high-temperature enamel
wires through one 20 mm tall FT240-31 taped with 3M 69, W1JR crossover, 0.87 m
per conductor. Wire A and wire B are the two conductors of the pair.

| File | ID | Measurement | Connection |
|---|---|---|---|
| SJ000066 | M1 | Common-mode impedance, series-through, S21 | A and B held together under one alligator clip at each end, one end on each port's red post, bare bond wire between the black posts |
| SJ000067 | M2 | Pair as a line, far end open, S11 | Coax end on port 1, A red, B black |
| SJ000068 | M3 | Pair as a line, far end shorted, S11 | As M2, far tips held touching under one alligator clip |
| SJ000069 | M4 | As M2, **1 to 100 MHz** | Calibration interpolated (C*), extrapolated above 30 MHz |
| SJ000070 | M5 | Differential through, S11 and S21 | A red to red, B black to black, no bond wire |
| SJ000071 | M6 | As M5 | **S11 only**; S21 column is the noise floor |

S21 in M2, M3, M4 and M6 is the noise floor and carries no data.

## The boxed balun, 2026-12-05

Same calibration. Port 1 reaches the SO-239 through a BNC-female to UHF-male
adapter, outside the calibration plane; port 2 keeps its banana-post adapter,
on the two twin-lead studs.

| File | Measurement |
|---|---|
| SJ000072 | Differential through, SO-239 to studs, S11 and S21. One bad sample at 3.51 MHz (S21 +9 dB). |
| SJ000073 | The same, repeated. The primary sweep in the article. |
| SJ000074 | The same connection, S11 only |
| SJ000075 | The same, S11 only, repeated |
| SJ000076 | Open at the studs, S11 from the SO-239 |
| SJ000077 | Shorted at the studs by a wire under both wing nuts, S11 from the SO-239 |

S21 in SJ000074 to SJ000077 is the noise floor. None of these is a
common-mode sweep; M8 through the box is still to do.

The calibration error grew between sessions: through S21 reads +0.13 to
+0.15 dB from 1 to 2 MHz on 2026-12-05, against +0.07 dB on 2026-12-04.

## Fixture references

Not in this folder. From the 2026-11-14 set, same calibration:

| File | What |
|---|---|
| `../ferrite-sleeve-rg316-2026-11-14/SJ000046.s2p` | Short across a long wire, 453 nH. Subtracted from M1 as a lumped impedance. |
| `../ferrite-sleeve-rg316-2026-11-14/SJ000045.s2p` | Open, 0.032 pF median over 3 to 30 MHz. Taken at the sleeve-assembly clip spacing, not this winding's. |

## Bad samples

Median-filled by `choke_bifilar.py`: five-point local median, 25% tolerance on
the complex value. One sample per file at most: SJ000066 at 8.15 MHz,
SJ000067 at 3.32, SJ000068 at 1.00, SJ000069 at 72.61, SJ000070 at 13.66
(S21 read +5.2 dB), SJ000071 at 7.09, and SJ000046 at 25.26. Boxed set:
SJ000072 at 3.51, SJ000073 at 21.20, SJ000074 at 1.00, SJ000075 at 11.15,
SJ000076 at 8.54, SJ000077 at 1.00.

## Calibration limits

- The open sweep (M2) reads `|S11|` above 1 at 17 points from 1.00 to
  2.55 MHz, so line parameters below 3 MHz are not used.
- The through (M5) reads S21 of +0.07 dB at 1 to 2 MHz. Treat ±0.07 dB as
  the calibration error on anything derived from `|S11|` near 1 or `|S21|`
  near 1, which includes every dissipated-loss figure.

## Reproduce

```
python3 assets/code/choke_bifilar.py assets/data/doublet-1to1-choke-2026-12 \
    assets/data/ferrite-sleeve-rg316-2026-11-14 --out figures/
```

SJ000065, taken the same session, is not part of this set and is not
published here.
