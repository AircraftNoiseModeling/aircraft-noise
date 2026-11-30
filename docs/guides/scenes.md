# Noise maps with a scene

A `Scene` gathers an airport, the flights modelled around it and the receivers where their
noise is evaluated. It computes the single-event SEL and LAmax of every flight at every
receiver (Doc 29 5th ed. Vol 2 chapter 4) and their aggregates (chapter 5).

## Receivers

```python
from aircraft_noise import Distance, Receiver, Scene

scene = Scene(eham, flights=[flight])
scene.add_receiver(Receiver(52.33, 4.70, name="Zwanenburg"))   # latitude, longitude
scene.add_receiver_xy(-3000.0, 8000.0, height=Distance(1.2))   # east, north (m) from the reference point
grid = scene.add_receiver_grid(Distance(10_000.0), Distance(500.0))
```

A receiver is 4 m above the ground unless told otherwise. Heights are counted from the
airport level: where the ground is higher or lower than the airport, add its elevation
relative to the airport to the receiver height (§3.3.4). The grid covers ±10 km around the
reference point, 500 m apart: 41 × 41 receivers, in rows from south to north, east varying
fastest.

## Event levels

```python
levels = scene.compute()
levels.sel, levels.lamax                  # (n_flights, n_receivers), dB(A)
levels.sel_total, levels.lamax_total      # all flights: energy sum of the SELs, highest LAmax
table = levels.to_dataframe()             # one row per receiver
```

A level is `-inf` where no segment reaches the receiver. The SEL of a flight is the energy
sum of its segment SELs and its LAmax the highest segment LAmax (§4.3.2).

The grid comes back as a map with a reshape:

```python
n = round(2 * 10_000.0 / 500.0) + 1
x, y = scene.receiver_xy()
sel_map = levels.sel_total[-n * n:].reshape(n, n)   # the grid receivers were added last
x_map, y_map = x[-n * n:].reshape(n, n), y[-n * n:].reshape(n, n)
```

## Equivalent levels

```python
leq_day = levels.leq(16 * 3600.0)                   # one weight per flight, 1 by default
lden_like = levels.leq(24 * 3600.0, weights=[10.0])  # e.g. a night flight counted ten times
```

`leq` is eq. 5-1a with the constant C = 0: 10·lg(Σ gᵢ·10^(L_E,i/10)) − 10·lg(T / 1 s).

## Large grids

Two cut-offs skip the segments that cannot contribute at the scale of a large grid: a
segment is skipped at the receivers farther than `segment_reach` from its closest point,
and everywhere when it is entirely above `max_segment_height`. Both are approximations;
without them every segment counts.

```python
from aircraft_noise import SceneParameters

parameters = SceneParameters(segment_reach=Distance(25_000.0), max_segment_height=Distance(4_000.0))
scene = Scene(eham, flights=[flight], parameters=parameters)
```

## A live feed

A scene can follow a feed of ADS-B points of many aircraft. It creates their flights, and
a segment contributes once, when it is built: nothing is recomputed.

```python
scene = Scene(eham, parameters=parameters, anp=anp)
scene.add_receiver_grid(Distance(25_000.0), Distance(1_000.0))
for icao24, typecode, point in feed:
    scene.add_point(point, icao24, icao_type=typecode)
levels = scene.update()          # the levels of the points fed so far
scene.unmodelled                 # aircraft whose type cannot be modelled, with the reason
```

A new flight starts with the first point of an aircraft and with the first point more than
`max_gap_s` (600 s) after its last node: a turnaround separates an arrival from the next
departure. `end_flight(icao24)` ends a flight at once. The levels trail the feed by the
smoothing half window and equal a batch computation of the same flights.

`instantaneous_levels(t_s)` gives the A-weighted level at one instant, each aircraft being
a single source at its position. It is not a Doc 29 quantity: no duration or
finite-segment term, and no sound travel time.

```python
now = scene.instantaneous_levels()   # at the latest settled instant
now.la_total                         # energy sum of the flights, dB(A)
```
