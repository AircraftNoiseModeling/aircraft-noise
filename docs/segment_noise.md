# Segment noise

How [`FlightSegment.noise_results`][aircraft_noise.flight_segment.FlightSegment.noise_results]
computes the SEL and the LAmax of one segment at a receiver. Section and equation numbers
are those of ECAC Doc 29, 5th edition, Volume 2.

## Geometry

The segment runs from S1 to S2, in the direction of flight. Sp is the projection of the
receiver O on the segment line, and C its projection on the ground track.

![Plan view of a segment and three receivers: behind, alongside and ahead](diagrams/segment_plan_view.svg)

Plan view. A receiver is alongside the segment, behind it or ahead of it, according to q.

![Cross-section through the receiver, perpendicular to the segment](diagrams/segment_cross_section.svg)

Cross-section perpendicular to the segment, through a receiver alongside it.

| symbol | quantity | field of [`GeometrySituation`][aircraft_noise.flight_segment.GeometrySituation] |
|---|---|---|
| λ | segment length | `segment_length` |
| q | distance from S1 to Sp along the segment, negative behind the segment | `relative_position_q` |
| d1, d2 | distances from the receiver to S1 and to S2 | `distance_to_start_d1`, `distance_to_end_d2` |
| dp | distance from the receiver to Sp | `distance_to_Sp_dp` |
| ds | shortest distance to the segment: dp alongside, d1 behind, d2 ahead | `shortest_distance_ds` |
| ℓ | lateral distance from the receiver to the ground track | `lateral_displacement_l_sel`, `lateral_displacement_l_lmax` |
| β | elevation angle of the aircraft seen from the receiver | `elevation_angle_beta_sel`, `elevation_angle_beta_lmax` |
| γ | climb angle of the segment | `climb_angle_gamma` |
| ε | bank angle, positive for a left turn (§4.5.2) | `bank_angle_epsilon` |
| φ | depression angle between the wing plane and the propagation path, φ = β ± ε (§4.5.2) | `depression_angle_phi` |

Behind or ahead of the segment, the maximum level takes the geometry of the nearest end:
d1 or d2, with its ℓ and β. The exposure level keeps the distance dp to the extended
segment line (§4.5.5).

## Levels

```mermaid
flowchart LR
    G["Geometry<br>§4.4.1"] --> P["Power at the<br>closest point<br>eq. 4-12"]
    P --> N["NPD levels<br>eq. 4-3 to 4-5b"]
    N --> C["Corrections<br>§4.5"]
    C --> L["Segment SEL<br>and LAmax"]
```

The segment levels are the NPD levels plus the correction terms (§4.3.1, eq. 4-8a and 4-8b):

    SEL   = L_E∞(P, dp) + ΔV + ΔI(φ) − Λ(β, ℓ) + ΔF + ΔSOR + Δimp
    LAmax = L_max(P, ds)     + ΔI(φ) − Λ(β, ℓ)      + ΔSOR + Δimp

| term | in | Doc 29 | code |
|---|---|---|---|
| P, power at the closest point of approach | both | §4.4.2, eq. 4-12 | [`get_segment_power_setting`][aircraft_noise.npd.get_segment_power_setting] |
| L_E∞, L_max: NPD levels | both | §4.2, eq. 4-3 to 4-5b | [`npd_levels`][aircraft_noise.npd.npd_levels] |
| ΔV, duration correction | SEL | §4.5.1, eq. 4-14 | [`duration_correction_for_SEL`][aircraft_noise.corrections.duration_correction_for_SEL] |
| ΔI, engine installation | both | §4.5.3, eq. 4-15, 4-16 | [`lateral_directivity_correction`][aircraft_noise.corrections.lateral_directivity_correction] |
| Λ, lateral attenuation | both | §4.5.4, §4.5.5 | [`lateral_attenuation`][aircraft_noise.corrections.lateral_attenuation] |
| ΔF, finite segment correction | SEL | §4.5.6, eq. 4-20 | [`compute_noise_fractions`][aircraft_noise.corrections.compute_noise_fractions] |
| ΔSOR, start-of-roll directivity | both, behind a take-off ground-roll segment | §4.5.7, eq. 4-22 to 4-25 | [`start_of_roll_correction`][aircraft_noise.corrections.start_of_roll_correction] |
| Δimp, impedance adjustment | both | §4.2.1, eq. 4-6, 4-7 | [`resolve_impedance_adjustment`][aircraft_noise.corrections.resolve_impedance_adjustment] |

The line-of-sight blockage term of eq. 4-8 is not implemented. A flight resolved from an
ICAO type also adds the EASA substitution correction of its ANP proxy to both levels.

**Ground roll.** For a receiver behind a take-off ground-roll segment, or ahead of a
landing ground-roll segment, the exposure level takes the geometry of the maximum level
(ds, with its β and ℓ) and the reduced finite segment correction of eq. 4-21a and 4-21b.

**Event levels.** The SEL of a movement is the energy sum of its segment SELs, and its
LAmax the highest segment LAmax (§4.3.2):
[`Scene.event_levels`][aircraft_noise.scene.Scene.event_levels].
