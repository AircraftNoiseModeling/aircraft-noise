"""
Inference of flight parameters that radar / ADS-B data do not carry.

Sections and equations are those of Doc 29 5th ed. Vol 2 Appendix B.

* ``atmospheric``: ISA ratios and TAS/CAS conversion (§B3)
* ``thrust_estimation``: thrust from the observed motion (§B1 "Flight path analysis") and rated thrust (§B4)
* ``flaps``: drag-over-lift ratio from the ANP procedural steps or the fixed-point profile
* ``weight``: operating weight (reference conditions of Vol 2 §2.5)
* ``bank``: bank angle from the turn rate (eq. B-14)
"""
