# Repeat-flight fixture

Two identical reconstructions of the same 14 s of Path5 (Zenodo 17990832, CC BY 4.0, Yeom, Seokwon 2025), Balanced with a DSM and DTM,
NodeODM 3.6.2, run on posEye commit a50d15c. Only a 60 m square of dry ground is kept, as 1 m squares, from each run's surface heights.

The engine is not repeatable: over the whole 53,420 m² overlap of this pair, 59% of cells differ by more than 14 cm and the 5th to 95th
percentile is -1.8 m to +2.5 m. On this square at 14 cm about 13% would paint as change; at 2 m almost none does. That is the evidence
for the 2 m default in `history.THRESHOLD_M`.

Made by a one-off script from the repeat pair, not part of the app. The regression test is `test_dry_ground_of_a_repeat_flight_is_not_shown_as_changed`.
