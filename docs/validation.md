# Validation

## Doc 29 reference cases

Doc 29, 5th edition, Volume 3 Part 1 gives reference results for three aircraft (JETF,
JETW, PROP) on four routes: arrival and departure, each straight and curved. The
`segmentation` profiles and the segment noise model reproduce them:

| reference results | compared | largest deviation |
|---|---|---|
| Table B-1, SEL at the receptors | 99 receptor results | 0.009 dB |
| Table B-2, segment results | 3 516 segment SELs | 0.055 dB |
| Table B-3, SEL on the grid | 37 458 grid points | 0.028 dB |

Per case, computed on 23 November 2026:

| case | segments | B-1 | B-2 segment SEL | B-3 grid SEL, largest | B-3 grid SEL, mean |
|---|---|---|---|---|---|
| JETF arrival, curved | 43 | 0.008 | 0.009 | 0.005 | 0.002 |
| JETF arrival, straight | 33 | 0.005 | 0.009 | 0.005 | 0.002 |
| JETF departure, curved | 39 | 0.009 | 0.047 | 0.028 | 0.003 |
| JETF departure, straight | 29 | 0.006 | 0.047 | 0.028 | 0.003 |
| JETW arrival, curved | 43 | 0.006 | 0.009 | 0.006 | 0.003 |
| JETW arrival, straight | 33 | 0.005 | 0.009 | 0.006 | 0.003 |
| JETW departure, curved | 39 | 0.004 | 0.047 | 0.026 | 0.003 |
| JETW departure, straight | 29 | 0.006 | 0.047 | 0.027 | 0.003 |
| PROP arrival, curved | 32 | 0.005 | 0.055 | 0.006 | 0.002 |
| PROP arrival, straight | 22 | 0.005 | 0.021 | 0.006 | 0.002 |
| PROP departure, curved | 37 | 0.004 | 0.025 | 0.027 | 0.003 |
| PROP departure, straight | 27 | 0.004 | 0.007 | 0.027 | 0.003 |

Deviations are absolute values, in dB. The tests (`tests/test_ecac_vol_3.py`) check, for
every segment of Table B-2, the segment SEL and the NPD level of the finite-segment
correction within 0.06 dB (every other term of the table is printed when a check fails),
every receptor of Table B-1 and every grid point of Table B-3 within 0.03 dB.

Notes:

- Volume 3 gives no reference LAmax. The corrections of the segment LAmax are those of the
  segment SEL, which is checked; the NPD LAmax at the shortest distance is not checked
  against a reference.
- The tests scale the route coordinates by 6076 / 6076.115 to match the segment
  coordinates of Table B-2, which appear to convert nautical miles with 6076 ft. The
  difference is 1.9 × 10⁻⁵ of the coordinates.
- The arrival ground tracks stop at the landing threshold: the reference segments end at
  touchdown, and the waypoint of the landing roll is left out.
- The reference workbook is not distributed with the package.

## Flight paths from radar tracks

Doc 29 has no reference results for flight paths built from radar data. The tests check
each rule of the movement processor on synthetic tracks, and the whole chain on a recorded
flight (Transavia TRA051, Boeing 737-800, Amsterdam Schiphol, 30 May 2018):

- the force balance at a node reduces to the Appendix B step equations, and a node's thrust
  is the balance of its own rates;
- the rated take-off thrust, the landing-roll schedule and the power parameter;
- the flap schedule from the procedural steps and from the fixed-point profile;
- the ground roll, the taxi, stale ground speeds and the operation type, point by point;
- the live stream gives the same nodes and the same levels as the batch computation;
- the EASA substitution corrections reach the segment levels.

The estimated thrust is a model of the observed motion, not a measurement: its accuracy
depends on the weight, the flap setting and the quality of the track.
