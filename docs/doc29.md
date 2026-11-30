# Doc 29 in the code

Where each part of ECAC.CEAC Doc 29, 5th edition, Volume 2, is implemented. Section,
equation and footnote numbers are those of Volume 2; Table B-2 is that of Volume 3 Part 1.
The last section lists what is not implemented.

## Chapter 2: summary and applicability

| Doc 29 | subject | code |
|---|---|---|
| §2.5 | reference conditions of the NPD data (not checked) | [`Airport`][aircraft_noise.airport.Airport] |
| §2.5 | reference aerodynamic and engine conditions: default weights | [`resolve_operating_weight`][aircraft_noise.inference.weight.resolve_operating_weight] |
| §2.5 | receiver height | [`DEFAULT_RECEIVER_HEIGHT`][aircraft_noise.scene.DEFAULT_RECEIVER_HEIGHT] |

## Chapter 3: flight paths

| Doc 29 | subject | code |
|---|---|---|
| §3.3.2 | ground track coordinate, from the start of roll or the landing threshold | [`create_from_routes`][aircraft_noise.segmentation.ground_track.create_from_routes] |
| §3.3.4 | topography: aircraft height above the receiver (receiver elevations given by the user, no terrain model) | [`FlightSegment.get_geometry_situation`][aircraft_noise.flight_segment.FlightSegment.get_geometry_situation] |
| §3.4 | arrival profile put relative to the landing threshold | [`create_profile_from_fixpoints`][aircraft_noise.segmentation.profile.create_profile_from_fixpoints] |
| §3.5 | minimum height of a noise source, 1 m | [`create_profile_from_fixpoints`][aircraft_noise.segmentation.profile.create_profile_from_fixpoints], [`GROUND_NODE_HEIGHT`][aircraft_noise.flight.stages.GROUND_NODE_HEIGHT] |
| §3.6.1, eq. 3-2b, 3-2d | interpolation of speed and power along a segment | [`create_profile_from_fixpoints`][aircraft_noise.segmentation.profile.create_profile_from_fixpoints] |
| §3.6.1 footnote 13 | power below 1 lb reset to 1 lb | [`to_power_parameter`][aircraft_noise.inference.thrust_estimation.to_power_parameter] |
| §3.6.2, eq. 3-3a to 3-3i | take-off ground roll in speed steps | [`create_profile_from_fixpoints`][aircraft_noise.segmentation.profile.create_profile_from_fixpoints] |
| §3.6.2 | take-off roll thrust from a radar track | [`takeoff_roll_cnt`][aircraft_noise.inference.thrust_estimation.takeoff_roll_cnt] |
| §3.6.3 | landing roll; taxi noise disregarded | [`landing_roll_cnt_schedule`][aircraft_noise.inference.thrust_estimation.landing_roll_cnt_schedule], [`GroundRollConfig`][aircraft_noise.flight.config.GroundRollConfig] |
| §3.6.4, eq. 3-4 | initial climb and final approach at fixed heights | [`create_profile_from_fixpoints`][aircraft_noise.segmentation.profile.create_profile_from_fixpoints] |
| §3.6.5, eq. 3-5 | airborne segments with a large speed change | [`create_profile_from_fixpoints`][aircraft_noise.segmentation.profile.create_profile_from_fixpoints] |
| §3.6.7 | segmentation adjustments (adapted to radar points) | [`merge_profile_with_track`][aircraft_noise.segmentation.merge.merge_profile_with_track], [`Resample`][aircraft_noise.flight.stages.Resample] |

## Chapter 4: event levels

| Doc 29 | subject | code |
|---|---|---|
| §4.2, eq. 4-3 to 4-5b | NPD interpolation and extrapolation in power and distance | [`npd_levels`][aircraft_noise.npd.npd_levels] |
| §4.2.1, eq. 4-6, 4-7 | impedance adjustment | [`resolve_impedance_adjustment`][aircraft_noise.corrections.resolve_impedance_adjustment] |
| §4.3.1, eq. 4-8 | segment event levels, sum of the correction terms | [`FlightSegment.noise_results`][aircraft_noise.flight_segment.FlightSegment.noise_results] |
| §4.3.2 | event level of a movement: energy sum of the SELs, highest LAmax | [`Scene.event_levels`][aircraft_noise.scene.Scene.event_levels] |
| §4.4.1 | segment geometry seen from a receiver | [`FlightSegment.get_geometry_situation`][aircraft_noise.flight_segment.FlightSegment.get_geometry_situation] |
| §4.4.2, eq. 4-12 | segment power at the closest point of approach | [`get_segment_power_setting`][aircraft_noise.npd.get_segment_power_setting] |
| §4.5.1, eq. 4-13a, 4-13b | segment speed | [`FlightSegment.interpolate_speed`][aircraft_noise.flight_segment.FlightSegment.interpolate_speed] |
| §4.5.1, eq. 4-14 | duration correction | [`duration_correction_for_SEL`][aircraft_noise.corrections.duration_correction_for_SEL] |
| §4.5.2 | bank angle and depression angle, φ = β ± ε | [`FlightSegment.get_geometry_situation`][aircraft_noise.flight_segment.FlightSegment.get_geometry_situation] |
| §4.5.3, eq. 4-15, 4-16 | engine installation correction | [`lateral_directivity_correction`][aircraft_noise.corrections.lateral_directivity_correction] |
| §4.5.4, eq. 4-18, 4-19a to 4-19d | lateral attenuation | [`lateral_attenuation`][aircraft_noise.corrections.lateral_attenuation] |
| §4.5.5 | finite segment lateral attenuation: β and ℓ behind and ahead of a segment | [`FlightSegment.get_geometry_situation`][aircraft_noise.flight_segment.FlightSegment.get_geometry_situation], [`FlightSegment.noise_results`][aircraft_noise.flight_segment.FlightSegment.noise_results] |
| §4.5.6, eq. 4-20 | finite segment correction and scaled distance | [`compute_noise_fractions`][aircraft_noise.corrections.compute_noise_fractions], [`compute_scaled_distance`][aircraft_noise.corrections.compute_scaled_distance] |
| §4.5.7, eq. 4-22 to 4-25 | start-of-roll directivity | [`start_of_roll_correction`][aircraft_noise.corrections.start_of_roll_correction] |

## Chapter 5: cumulative levels

| Doc 29 | subject | code |
|---|---|---|
| §5.1, eq. 5-1a | weighted equivalent level, with C = 0 and a time-of-day weight gᵢ per flight | [`SceneLevels.leq`][aircraft_noise.scene.SceneLevels.leq] |

## Appendix B: flight performance

| Doc 29 | subject | code |
|---|---|---|
| §B1 | flight path analysis: thrust from the observed motion (one force balance) | [`cnt_force_balance`][aircraft_noise.inference.thrust_estimation.cnt_force_balance], [`Thrust`][aircraft_noise.flight.stages.Thrust] |
| §B2.1, §B2.2 | constants and conversion factors | [`units`][aircraft_noise.units] |
| §B3, eq. B-2 to B-8 | atmosphere, pressure altitude, TAS and CAS | [`atmospheric`][aircraft_noise.inference.atmospheric] |
| §B4.1, eq. B-9 to B-11 | jet thrust, high-temperature and flat-rating rules | [`rated_jet_cnt`][aircraft_noise.inference.thrust_estimation.rated_jet_cnt] |
| §B4.2, eq. B-12 | propeller thrust | [`calculate_propeller_thrust`][aircraft_noise.inference.thrust_estimation.calculate_propeller_thrust] |
| eq. B-14 | bank angle in a turn | [`bank_angle_from_turn_rate`][aircraft_noise.inference.bank.bank_angle_from_turn_rate] |
| eq. B-15 | initial climb speed (propeller take-off roll floor) | [`takeoff_roll_cnt`][aircraft_noise.inference.thrust_estimation.takeoff_roll_cnt] |
| Appendix B, procedural steps | flap setting from the ANP procedural steps | [`build_flap_schedule`][aircraft_noise.inference.flaps.build_flap_schedule] |
| eq. B-79, B-81 | thrust of the Land and Decelerate steps | [`landing_roll_cnt_schedule`][aircraft_noise.inference.thrust_estimation.landing_roll_cnt_schedule] |

## Not implemented

| Doc 29 | subject |
|---|---|
| §3.4.2 | lateral dispersion of ground tracks |
| §4.5.8 | line-of-sight blockage |
| §5.2 | weighted number of operations: every flight is computed individually |
| §5.3, §5.4 | cumulative maximum level metrics |
| Chapter 6 | grid refinement and contour tracing |
| §B5 | effect of turns in the `segmentation` profiles: no arc, no bank angle |
| §B6, §B7 | profiles from procedural steps: the profiles are the ANP fixed-point profiles, the radar paths use the force balance |
| Appendix D | recalculation of NPD data for non-reference conditions |
| — | metrics other than the A-weighted SEL and LAmax |
