# Limitations

Section numbers are those of Doc 29, 5th edition, Volume 2. [Doc 29 in the code](doc29.md)
lists what is implemented.

## Noise model

- A-weighted SEL and LAmax only.
- No terrain model: topography (§3.3.4) is taken into account through the receiver heights
  only, which must then include the ground elevation relative to the airport. No
  line-of-sight blockage (§4.5.8).
- No lateral dispersion of ground tracks (§3.4.2).
- No contour tracing or grid refinement (chapter 6): levels are computed at the receivers
  given.
- No cumulative maximum level metrics (§5.3, §5.4).
- The NPD data are used as tabulated, with the impedance adjustment (§4.2.1). Their
  conditions of application are not checked: air temperature below 30 °C, product of air
  temperature (°C) and relative humidity (%) above 500, wind speed below 8 m/s (§2.5).
  Their recalculation for other conditions (Appendix D) is not implemented.
- A power extrapolated more than 5 dB beyond the NPD envelope raises a warning, as §4.2
  advises caution; the level is still computed.
- The performance equations are those of the International Standard Atmosphere, validated
  for aerodromes up to 6 000 ft and air temperatures up to 43 °C (Appendix B4.4); this is
  not checked.

## Doc 29 profiles (`segmentation`)

- The profiles are the ANP fixed-point profiles. Profiles from procedural steps (§B6, §B7)
  are not computed.
- The ground track is a polyline: turns have no arc and no bank angle (§B5).

## Flight paths from radar tracks (`flight`)

- The thrust is estimated: ANP default weights unless one is given, and a flap setting
  chosen from the height and the CAS. Negative thrust, on decelerating segments, is reset
  to 1 lb per engine (§3.6.1 footnote 13).
- A node is a radar point: what happens between two points is spread over the segment,
  and the sub-segmentations of §3.6 are not applied.
- The weather is that of the airport, the same for the whole flight.
- The last 5 s of a track never come out of the smoother.
- A departure starts at the first point on the runway above 5 kt: a line-up or a backtrack
  is part of the path.
- A touch-and-go, or a go-around below 10 m over the runway, stays on the ground until it
  is above 30 m. A go-around that climbs long enough becomes a departure.
- A loss of ADS-B coverage longer than `max_gap_s` splits a movement in two.

## Aircraft

- The EASA substitution corrections are added to the segment levels: they are EASA data,
  not a rule of Doc 29.
- Helicopters, gliders, microlights and military types are not modelled, nor aircraft whose
  NPD power parameter is an engine speed, nor ANP aircraft without jet or propeller
  coefficients.

## Instantaneous levels

`Scene.instantaneous_levels` is not a Doc 29 quantity: each aircraft is a single source at
its position, with no duration or finite-segment term and no sound travel time.
