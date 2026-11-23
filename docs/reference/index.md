# API reference

Generated from the docstrings. Section and equation numbers are those of ECAC Doc 29,
5th edition, Volume 2, unless another volume is named.

The most used names are also importable from the package itself:
`from aircraft_noise import Airport, Flight, Scene, Distance...`

| page | modules | what for |
|---|---|---|
| [Units and geometry](units.md) | `units`, `geometry`, `projection`, `meteo` | quantities with a unit, points and segments, the local frame |
| [Airport](airport.md) | `airport` | runways, weather, local frame of a study |
| [Flight](flight.md) | `flight` | a radar track turned into Doc 29 segments |
| [Scene](scene.md) | `scene` | flights and receivers, event levels and their aggregates |
| [Segment noise](acoustics.md) | `flight_segment`, `npd`, `corrections` | SEL and LAmax of one segment (chapter 4) |
| [ANP database](anp.md) | `anp` | aircraft data, ICAO type resolution |
| [Inference](inference.md) | `inference` | atmosphere, thrust, flaps, weight, bank (Appendix B) |
| [Doc 29 profiles](segmentation.md) | `segmentation` | ANP fixed-point profiles along a ground track (§3.6) |
