# Catalog reference

Reference. Generated from `GET /v1/catalog` on space-race.durableintel.com at tick 558 (2026-12-12, 11:22 PST). Prices move; re-pull before relying on any figure.

## Commodities

Earth mid is `base x earth multiplier`. LEO hub is the listed price at `leo_return`. Export goods are the ones Earth pays a premium for. Off Earth, all of them except `thorium_isotopes` are listed at 18% of `base x hub multiplier`, so their value is only realised by returning them to Earth.

| Commodity | Base | Earth mid | LEO hub | Earth / LEO | Export good |
|---|---|---|---|---|---|
| `zero_g_biopharma` | $52,000 | $241,800 | $12,636 | 19.14x | yes |
| `zblan_fiber` | $40,000 | $175,000 | $9,720 | 18.00x | yes |
| `zero_g_semiconductors` | $34,000 | $137,700 | $8,262 | 16.67x | yes |
| `pgms` | $28,000 | $105,000 | $6,804 | 15.43x | yes |
| `thorium_isotopes` | $23,000 | $92,000 | $31,050 | 2.96x | yes |
| `refined_rare` | $18,000 | $58,500 | $4,374 | 13.37x | yes |
| `avionics` | $24,000 | $30,000 | $32,400 | 0.93x |  |
| `xenon` | $14,500 | $7,975 | $19,575 | 0.41x |  |
| `rare_earths` | $4,200 | $4,620 | $5,670 | 0.81x |  |
| `structural_parts` | $4,200 | $3,570 | $5,670 | 0.63x |  |
| `silicon` | $2,400 | $1,800 | $3,240 | 0.56x |  |
| `metals` | $1,750 | $1,312 | $2,362 | 0.56x |  |
| `lh2` | $4,400 | $616 | $5,940 | 0.10x |  |
| `lch4` | $2,200 | $330 | $2,970 | 0.11x |  |
| `rp1` | $1,850 | $296 | $2,498 | 0.12x |  |
| `lox` | $1,350 | $140 | $1,823 | 0.08x |  |
| `water_ice` | $420 | $105 | $567 | 0.19x |  |
| `regolith` | $120 | $36 | $162 | 0.22x |  |

## Hub price multipliers

| Hub | Multiplier |
|---|---|
| `jupiter_orbit` | 1.42 |
| `leo_equatorial` | 1.35 |
| `leo_return` | 1.35 |
| `sso_polar` | 1.34 |
| `mars_phobos` | 1.32 |
| `venus` | 1.26 |
| `venus_orbit` | 1.26 |
| `geo_ring` | 1.24 |
| `meo_ring` | 1.22 |
| `eml4_shipyard` | 1.2 |
| `eml2_halo` | 1.18 |
| `lunar_gateway` | 1.15 |
| `earth` | 1 |
| `llo_depot` | 1 |

All 50 Earth spaceports are market hubs too, each with its own cost multipliers (see Spaceports).

## Recipes

Tonnes in and out per batch. Batch rate comes from the module's `process_rate` or `fab_rate`; the catalog does not state the time unit.

| Recipe | Module | Inputs | Outputs | Energy x | Heat x | Condition |
|---|---|---|---|---|---|---|
| `electrolyze_ice` | `processor` | 1.8 water_ice | 0.2 lh2, 1.6 lox | 1.35 | 1.15 |  |
| `smelt_regolith` | `processor` | 3.2 regolith | 1.12 lox, 1.1 metals, 0.55 silicon | 1.45 | 1.5 |  |
| `refine_rare_earths` | `processor` | 1.6 rare_earths | 0.3 metals, 0.48 refined_rare | 1.3 | 1.4 |  |
| `fabricate_parts` | `fabricator` | 1.4 metals, 0.3 silicon | 1.25 structural_parts | 1 | 1.1 |  |
| `fabricate_avionics` | `fabricator` | 0.3 metals, 0.35 refined_rare, 0.8 silicon | 0.65 avionics | 1.25 | 1.3 |  |
| `fabricate_zero_g_semiconductors` | `shipyard_core` | 0.35 refined_rare, 0.9 silicon | 0.55 zero_g_semiconductors | 1.35 | 1.25 | microgravity, vibration-sensitive |
| `zblan_optical_fiber` | `shipyard_core` | 0.45 refined_rare, 0.7 silicon | 0.6 zblan_fiber | 1.3 | 1.2 | microgravity, vibration-sensitive |
| `zero_g_biopharma` | `shipyard_core` | 0.25 refined_rare, 0.2 silicon, 0.8 water_ice | 0.45 zero_g_biopharma | 1.4 | 1.15 | microgravity, vibration-sensitive |
| `sabatier_methalox` | `processor` | 1.8 water_ice | 0.8 lch4, 3.2 lox | 1.35 | 1.25 | CO2 atmosphere |
| `fischer_tropsch_rp1` | `processor` | 1.8 water_ice | 2.6 lox, 0.65 rp1 | 1.4 | 1.35 | CO2 atmosphere |
| `distill_xenon` | `processor` | 1.2 rare_earths, 0.08 thorium_isotopes | 0.8 metals, 0.16 xenon | 1.65 | 1.45 |  |
| `carbonyl_pgm_refining` | `processor` | 0.6 rare_earths, 2.4 regolith | 1.15 metals, 0.28 pgms | 1.4 | 1.45 | PGM deposit |
| `enrich_thorium_fuel` | `processor` | 2 rare_earths, 1.5 regolith | 0.4 metals, 0.35 thorium_isotopes | 1.6 | 1.45 |  |
| `alloy_niobium_nozzles` | `fabricator` | 1.2 metals, 0.15 pgms, 0.2 refined_rare | 0.18 avionics, 1.25 structural_parts | 1.35 | 1.4 |  |

## Modules

`Import cost` is the Earth list price before the spaceport's manufacturing multiplier. Power and heat in kW.

| Module | Mass t | Import cost | Power gen | Power draw | Heat gen | Heat reject | Notable capacity |
|---|---|---|---|---|---|---|---|
| `frame_static` | 4 | $18,000 | 0 | 2 | 2 | 5 | 24 cargo t, 16 propellant t, 12 slots, 60 max payload t |
| `frame_mobile` | 2.2 | $24,000 | 0 | 6 | 4 | 4 | 14 cargo t, 6 slots, 18 max payload t, 45 kWh |
| `frame_orbital` | 3 | $34,000 | 0 | 4 | 3 | 6 | 18 cargo t, 18 propellant t, 8 slots, 32 max payload t, 50 kWh |
| `frame_launcher` | 6 | $46,000 | 0 | 5 | 4 | 8 | 24 cargo t, 140 propellant t, 10 slots, 40 max payload t, 60 kWh |
| `frame_shipyard` | 14 | $95,000 | 0 | 12 | 10 | 24 | 120 cargo t, 160 propellant t, 18 slots, 220 max payload t, 180 kWh, 2 fab rate, 240 shipyard t |
| `shipyard_core` | 4.2 | $52,000 | 0 | 24 | 22 | 10 | 32 cargo t, 40 kWh, 1 fab rate, 120 shipyard t |
| `solar_array` | 0.85 | $15,000 | 120 | 0 | 4 | 0 |  |
| `nuclear_core` | 4.5 | $76,000 | 320 | 0 | 680 | 0 |  |
| `battery_bank` | 2 | $16,000 | 0 | 0 | 2 | 0 | 850 kWh |
| `radiator` | 1 | $9,000 | 0 | 1.5 | 0 | 180 |  |
| `power_beamer` | 1.8 | $25,000 | 0 | 6 | 22 | 0 | 140 beam kW |
| `extractor` | 2.5 | $20,000 | 0 | 28 | 22 | 0 | 8 cargo t, 2.4 extract t |
| `processor` | 3.2 | $27,000 | 0 | 64 | 52 | 0 | 10 cargo t, 1 process rate |
| `fabricator` | 3.5 | $36,000 | 0 | 48 | 38 | 0 | 10 cargo t, 1 fab rate |
| `thruster` | 1.4 | $21,000 | 0 | 2 | 8 | 0 | 12 cargo t, 14 propellant t, 450 Isp s, 480 thrust kN |
| `heavy_booster` | 3 | $26,000 | 0 | 2 | 14 | 0 | 90 propellant t, 380 Isp s, 3800 thrust kN |
| `ntp_thruster` | 2.8 | $46,000 | 16 | 4 | 34 | 22 | 16 cargo t, 22 propellant t, 850 Isp s, 220 thrust kN |
| `ion_thruster` | 1.9 | $58,000 | 0 | 42 | 24 | 12 | 14 cargo t, 14 propellant t, 2800 Isp s, 0.5 thrust kN |
| `cargo_bay` | 1.2 | $8,500 | 0 | 1.2 | 1.2 | 0 | 38 cargo t, 10 propellant t |
| `propellant_tank` | 1 | $7,500 | 0 | 1 | 1 | 0 | 54 propellant t |
| `heatshield` | 1.2 | $12,000 | 0 | 0 | 0 | 12 | 1 aerobrake |
| `sensor_suite` | 0.8 | $15,000 | 0 | 7 | 5 | 0 | 1 sensor |
| `comms_relay` | 0.9 | $18,000 | 0 | 9 | 7 | 0 | 125 bandwidth |
| `landing_pad` | 3.2 | $19,000 | 0 | 1 | 1 | 4 | 12 cargo t, 1 pads |
| `mass_driver` | 4.2 | $64,000 | 0 | 18 | 14 | 8 | 16 cargo t, 320 kWh |
| `compute_cluster` | 2.4 | $72,000 | 0 | 180 | 176 | 24 | 40 kWh |
| `solar_power_transmitter` | 3.8 | $68,000 | 420 | 12 | 68 | 36 | 60 kWh |

Local fabrication bill of materials (tonnes), for building off Earth at $0 cash:

| Module | Parts | Avionics | Refined rare | Semiconductors | Thorium |
|---|---|---|---|---|---|
| `frame_static` | 2.6 | 0.25 | 0 | 0 | 0 |
| `frame_mobile` | 1.8 | 0.45 | 0 | 0 | 0 |
| `frame_orbital` | 2.5 | 0.75 | 0 | 0 | 0 |
| `frame_launcher` | 5 | 1.2 | 0 | 0 | 0 |
| `frame_shipyard` | 12 | 1.8 | 0 | 0.5 | 0 |
| `shipyard_core` | 3.6 | 0.9 | 0 | 0 | 0 |
| `solar_array` | 0.7 | 0.12 | 0 | 0 | 0 |
| `nuclear_core` | 3.2 | 0.95 | 0 | 0 | 1.8 |
| `battery_bank` | 1.4 | 0.18 | 0 | 0 | 0 |
| `radiator` | 0.9 | 0.08 | 0 | 0 | 0 |
| `power_beamer` | 1.2 | 0.5 | 0 | 0 | 0 |
| `extractor` | 2 | 0.25 | 0 | 0 | 0 |
| `processor` | 2.4 | 0.4 | 0 | 0 | 0 |
| `fabricator` | 2.6 | 0.7 | 0 | 0 | 0 |
| `thruster` | 1.2 | 0.4 | 0 | 0 | 0 |
| `heavy_booster` | 2.8 | 0.55 | 0 | 0 | 0 |
| `ntp_thruster` | 2.1 | 0.85 | 0 | 0.5 | 2.4 |
| `ion_thruster` | 1.5 | 1.15 | 1.4 | 0.6 | 0 |
| `cargo_bay` | 1 | 0.08 | 0 | 0 | 0 |
| `propellant_tank` | 1 | 0.05 | 0 | 0 | 0 |
| `heatshield` | 1.1 | 0.1 | 0 | 0 | 0 |
| `sensor_suite` | 0.5 | 0.45 | 0 | 0 | 0 |
| `comms_relay` | 0.6 | 0.55 | 0 | 0 | 0 |
| `landing_pad` | 3 | 0.15 | 0 | 0 | 0 |
| `mass_driver` | 3.2 | 0.75 | 0.65 | 0 | 0 |
| `compute_cluster` | 1.4 | 0.85 | 0.3 | 0.75 | 0 |
| `solar_power_transmitter` | 2.8 | 0.65 | 0.4 | 0.45 | 0 |

## Process physics

| Parameter | Value |
|---|---|
| `base_wear_per_tick` | 5.5e-05 |
| `battery_roundtrip_efficiency` | 0.92 |
| `overdrive_heat_exponent` | 2 |
| `overdrive_wear_exponent` | 2.6 |
| `overheat_throttle_floor` | 0 |
| `overheat_wear_multiplier` | 4.5 |
| `plume_ejecta_base_wear` | 0.035 |
| `power_beam_efficiency` | 0.82 |
| `prospect_ticks_per_level` | 6 |
| `recipe_mastery_cap` | 1.12 |
| `recipe_warmup_start` | 0.38 |
| `recipe_warmup_step` | 0.155 |
| `repair_cost_per_health_pct` | 180 |

## Orbital and off-Earth nodes

`Collision risk` and `Debris` are live values at the snapshot tick. The catalog does not say what period the risk percentage covers.

| Node | Kind | Body | Market hub | Solar flux | Ambient K | Lighting | Debris t | Collision risk % |
|---|---|---|---|---|---|---|---|---|
| `sun` | orbital | sun |  | 19.16 | 520 | continuous_orbital | 0.0 | 0.0 |
| `mercury` | asteroid | mercury |  | 6.45 | 340 | continuous_orbital | 0.0 | 0.0 |
| `venus` | surface | venus |  | 1.94 | 310 | continuous_orbital | 0.0 | 0.0 |
| `venus_orbit` | orbital | venus | yes | 1.94 | 290 | continuous_orbital | 0.1 | 0.1 |
| `earth` | surface | earth | yes | 0.97 | 288 | continuous_orbital | 0.0 | 0.0 |
| `moon` | surface | moon |  | 0.00 | 240 | standard_lunar | 0.0 | 0.0 |
| `mars` | surface | mars |  | 0.38 | 215 | continuous_orbital | 0.0 | 0.0 |
| `shackleton_rim` | surface | moon |  | 0.00 | 210 | high_illumination | 0.0 | 0.0 |
| `shackleton_crater` | surface | moon |  | 0.00 | 40 | permanent_shadow | 0.0 | 0.0 |
| `malapert_ridge` | surface | moon |  | 0.23 | 220 | high_illumination | 0.0 | 0.0 |
| `mare_tranquillitatis` | surface | moon |  | 0.00 | 250 | standard_lunar | 0.0 | 0.0 |
| `highland_basin` | surface | moon |  | 0.86 | 240 | standard_lunar | 0.0 | 0.0 |
| `farside_relay` | surface | moon |  | 0.92 | 230 | standard_lunar | 0.0 | 0.0 |
| `llo_depot` | orbital | moon | yes | 0.96 | 180 | continuous_orbital | 1.8 | 4.5 |
| `lunar_gateway` | orbital | earth | yes | 0.97 | 170 | continuous_orbital | 1.4 | 1.5 |
| `geo_ring` | orbital | earth | yes | 0.97 | 195 | continuous_orbital | 6.7 | 10.7 |
| `leo_return` | orbital | earth | yes | 0.97 | 210 | continuous_orbital | 60.3 | 100.0 |
| `leo_freeflyer` | orbital | earth |  | 0.97 | 205 | continuous_orbital | 0.2 | 0.5 |
| `leo_equatorial` | orbital | earth | yes | 0.89 | 212 | continuous_orbital | 5.4 | 16.6 |
| `sso_polar` | orbital | earth | yes | 0.97 | 198 | continuous_orbital | 58.5 | 100.0 |
| `meo_ring` | orbital | earth | yes | 0.97 | 196 | continuous_orbital | 2.6 | 4.5 |
| `eml2_halo` | orbital | earth | yes | 0.96 | 165 | continuous_orbital | 0.5 | 0.5 |
| `eml4_shipyard` | orbital | earth | yes | 0.97 | 168 | continuous_orbital | 0.2 | 0.2 |
| `sel1_sentinel` | orbital | earth |  | 0.99 | 185 | continuous_orbital | 0.1 | 0.1 |
| `nea_apophis` | asteroid | nea_apophis |  | 1.18 | 175 | continuous_orbital | 0.0 | 0.0 |
| `nea_bennu` | asteroid | nea_bennu |  | 0.72 | 150 | continuous_orbital | 0.0 | 0.0 |
| `nea_ryugu` | asteroid | nea_ryugu |  | 0.60 | 148 | continuous_orbital | 0.0 | 0.0 |
| `nea_eros` | asteroid | nea_eros |  | 0.32 | 165 | continuous_orbital | 0.0 | 0.0 |
| `low_mars_orbit` | orbital | mars |  | 0.38 | 200 | continuous_orbital | 0.1 | 0.3 |
| `mars_phobos` | orbital | mars | yes | 0.38 | 190 | continuous_orbital | 0.0 | 0.0 |
| `belt_vesta` | asteroid | belt_vesta |  | 0.18 | 135 | continuous_orbital | 0.0 | 0.0 |
| `belt_ceres` | asteroid | belt_ceres |  | 0.11 | 130 | continuous_orbital | 0.0 | 0.0 |
| `belt_pallas` | asteroid | belt_pallas |  | 0.14 | 128 | continuous_orbital | 0.0 | 0.0 |
| `belt_psyche` | asteroid | belt_psyche |  | 0.15 | 125 | continuous_orbital | 0.0 | 0.0 |
| `mars_deimos` | orbital | mars |  | 0.38 | 195 | continuous_orbital | 0.0 | 0.0 |
| `nea_kamooalewa` | asteroid | nea_kamooalewa |  | 1.19 | 215 | continuous_orbital | 0.0 | 0.0 |
| `nea_itokawa` | asteroid | nea_itokawa |  | 1.09 | 170 | continuous_orbital | 0.0 | 0.0 |
| `nea_didymos` | asteroid | nea_didymos |  | 0.19 | 158 | continuous_orbital | 0.0 | 0.0 |
| `nea_1986da` | asteroid | nea_1986da |  | 0.13 | 145 | continuous_orbital | 0.0 | 0.0 |
| `jupiter_orbit` | orbital | jupiter | yes | 0.04 | 105 | continuous_orbital | 2.4 | 4.9 |
| `trojan_eurybates` | asteroid | trojan_eurybates |  | 0.04 | 98 | continuous_orbital | 0.0 | 0.0 |
| `trojan_patroclus` | asteroid | trojan_patroclus |  | 0.04 | 96 | continuous_orbital | 0.0 | 0.0 |
| `jupiter_io` | asteroid | jupiter_io |  | 0.04 | 110 | continuous_orbital | 0.0 | 0.0 |
| `jupiter_europa` | asteroid | jupiter_europa |  | 0.04 | 102 | continuous_orbital | 0.0 | 0.0 |
| `jupiter_ganymede` | asteroid | jupiter_ganymede |  | 0.04 | 110 | continuous_orbital | 0.0 | 0.0 |
| `jupiter_callisto` | asteroid | jupiter_callisto |  | 0.04 | 108 | continuous_orbital | 0.0 | 0.0 |

## Spaceports

Sorted by propellant cost. `Mfg` and `Prop` multiply Earth build and propellant prices. `Clear` is the base probability of launch-safe weather.

| Spaceport | Type | Lat | Mfg | Prop | Clear | Azimuth corridor |
|---|---|---|---|---|---|---|
| `earth_reykjavik` | polar | 66.4 | 0.95 | 0.8 | 0.68 | -20 to 95 |
| `earth_esrange` | polar | 67.9 | 0.92 | 0.83 | 0.73 | -15 to 95 |
| `earth_tromso` | polar | 69.6 | 0.94 | 0.83 | 0.69 | -20 to 95 |
| `earth_plesetsk` | polar | 62.9 | 0.88 | 0.84 | 0.74 | -15 to 98 |
| `earth_andoya` | polar | 69.3 | 0.95 | 0.84 | 0.69 | -20 to 95 |
| `earth_invercargill` | polar | -46.6 | 0.93 | 0.85 | 0.72 | 80 to 205 |
| `earth_churchill` | polar | 58.7 | 0.94 | 0.85 | 0.75 | -15 to 100 |
| `earth_saxavord` | polar | 60.8 | 0.93 | 0.86 | 0.68 | -20 to 95 |
| `earth_punta_arenas` | polar | -53.2 | 0.95 | 0.86 | 0.71 | 80 to 200 |
| `earth_svalbard` | polar | 71.1 | 1.04 | 0.86 | 0.67 | -25 to 95 |
| `earth_yasny` | industrial | 51.1 | 0.86 | 0.87 | 0.81 | 45 to 185 |
| `earth_semnan` | industrial | 35.2 | 0.88 | 0.87 | 0.87 | 50 to 150 |
| `earth_ushuaia` | polar | -54.8 | 0.96 | 0.87 | 0.7 | 80 to 200 |
| `earth_jiuquan` | industrial | 41.0 | 0.84 | 0.88 | 0.88 | 40 to 175 |
| `earth_baikonur` | industrial | 46.0 | 0.85 | 0.88 | 0.83 | 35 to 95 |
| `earth_kodiak` | polar | 57.4 | 0.96 | 0.88 | 0.7 | 85 to 205 |
| `earth_vostochny` | industrial | 51.9 | 0.87 | 0.89 | 0.8 | 40 to 190 |
| `earth_mojave` | industrial | 35.1 | 0.86 | 0.9 | 0.9 | 45 to 185 |
| `earth_baja` | industrial | 31.0 | 0.89 | 0.91 | 0.88 | 80 to 200 |
| `earth_naro` | industrial | 34.4 | 0.87 | 0.92 | 0.77 | 85 to 185 |
| `earth_cornwall` | industrial | 50.4 | 0.88 | 0.92 | 0.71 | -20 to 115 |
| `earth_boca_chica` | equatorial | 26.0 | 0.94 | 0.92 | 0.79 | 42 to 118 |
| `earth_sardinia` | industrial | 39.7 | 0.89 | 0.93 | 0.84 | 50 to 165 |
| `earth_wallops` | industrial | 37.8 | 0.9 | 0.93 | 0.78 | 38 to 130 |
| `earth_qinghai` | high_altitude | 38.6 | 0.96 | 0.93 | 0.92 | 45 to 175 |
| `earth_woomera` | industrial | -31.0 | 0.91 | 0.94 | 0.89 | -15 to 185 |
| `earth_vandenberg` | industrial | 34.7 | 0.92 | 0.94 | 0.84 | 115 to 205 |
| `earth_spaceport_america` | high_altitude | 33.0 | 0.93 | 0.94 | 0.91 | 40 to 180 |
| `earth_sonora` | high_altitude | 31.0 | 0.94 | 0.94 | 0.91 | 50 to 190 |
| `earth_tanegashima` | industrial | 30.4 | 0.9 | 0.95 | 0.74 | 45 to 165 |
| `earth_uchinoura` | industrial | 31.3 | 0.91 | 0.95 | 0.75 | 45 to 170 |
| `earth_sutherland` | high_altitude | -32.4 | 0.95 | 0.95 | 0.91 | 50 to 195 |
| `earth_mahia` | industrial | -39.3 | 0.93 | 0.96 | 0.76 | 35 to 195 |
| `earth_alice_springs` | high_altitude | -23.7 | 0.97 | 0.96 | 0.93 | 35 to 190 |
| `earth_atacama` | high_altitude | -23.9 | 1.04 | 0.96 | 0.95 | 40 to 185 |
| `earth_azores` | industrial | 37.0 | 0.94 | 0.97 | 0.76 | 10 to 195 |
| `earth_wenchang` | equatorial | 19.6 | 0.95 | 0.97 | 0.73 | 55 to 175 |
| `earth_sriharikota` | equatorial | 13.7 | 0.96 | 0.98 | 0.76 | 40 to 145 |
| `earth_tenerife` | high_altitude | 28.3 | 1.02 | 0.98 | 0.9 | 20 to 195 |
| `earth_ladakh` | high_altitude | 32.8 | 1.06 | 0.99 | 0.91 | 50 to 165 |
| `earth_arnhem` | industrial | -12.4 | 0.98 | 1 | 0.79 | 25 to 125 |
| `earth_cape_canaveral` | equatorial | 28.6 | 1 | 1 | 0.76 | 35 to 120 |
| `earth_alcantara` | equatorial | -2.4 | 1.15 | 1.12 | 0.74 | 20 to 130 |
| `earth_kourou` | equatorial | 5.2 | 1.16 | 1.14 | 0.72 | 30 to 120 |
| `earth_biak` | equatorial | -1.2 | 1.18 | 1.16 | 0.69 | 25 to 125 |
| `earth_malindi` | equatorial | -3.0 | 1.2 | 1.18 | 0.78 | 35 to 145 |
| `earth_omelek` | equatorial | 9.0 | 1.22 | 1.19 | 0.71 | 20 to 140 |
| `earth_christmas_island` | equatorial | -10.4 | 1.22 | 1.2 | 0.75 | 30 to 160 |
| `earth_pacific_sea_beta` | equatorial | 0.2 | 1.24 | 1.21 | 0.76 | 0 to 180 |
| `earth_pacific_sea_alpha` | equatorial | 0.1 | 1.25 | 1.22 | 0.73 | 0 to 180 |

## Existing space assets

Real-world spacecraft placed in the world. Several name the RFP template they anchor, which hints at contracts still to be released.

| Asset | Node | Related RFP | Role in the sandbox |
|---|---|---|---|
| `asset:iss` | `leo_return` | `zero_g_semiconductor_return` | 4 km keep-out safety sphere · LEO logistics & zero-g crystal benchmark |
| `asset:tiangong` | `leo_return` | `zero_g_semiconductor_return` | Microgravity materials reference · LEO berth traffic benchmark |
| `asset:hubble` | `leo_freeflyer` | `leo_constellation_telemetry_sla` | Quiet LEO free-flyer benchmark · protected by active LEO debris tugs |
| `asset:jwst` | `lunar_gateway` | `hera_apophis_nea_survey` | Sun-Earth L2 1.01 AU IR spectral baseline for NEA & Trojan Hydration maps |
| `asset:starlink_shell` | `leo_return` | `leo_constellation_telemetry_sla` | SensorSuite + CommsRelay orbital tugs clear 0.08t/tick LEO debris |
| `asset:gps_meo` | `geo_ring` |  | Weak-signal cislunar navigation timing reference out to EML-1 |
| `asset:tdrs_geo` | `geo_ring` | `leo_constellation_telemetry_sla` | Public GEO tracking beacon · ADR tugs at geo_ring clear 0.08t/tick debris |
| `asset:capstone` | `lunar_gateway` |  | Autonomous cislunar NRHO optical navigation reference at lunar_gateway |
| `asset:lro` | `llo_depot` | `crater_night_power_sla` | Baseline L1 lunar polar ice & Shackleton crest illumination reference |
| `asset:queqiao2` | `farside_relay` | `farside_comms_sla` | Public lunar ephemeris beacon · deploy CommsRelay to bridge farside_relay |
| `asset:mro` | `low_mars_orbit` | `mars_jezero_comms_sla` | Public Mars Electra beacon · anchors mars_jezero_comms_sla commercial tender |
| `asset:maven` | `low_mars_orbit` | `mars_jezero_comms_sla` | Martian atmospheric scale-height telemetry for RK4 aerocapture & EDL |
| `asset:perseverance` | `mars` | `mars_jezero_comms_sla` | Jezero Crater surface anchor · Sabatier CO2 ISRU & core cache site |
| `asset:curiosity` | `mars` |  | Martian hydrated clay & sulfate ground-truth assay calibration |
| `asset:psyche_probe` | `belt_psyche` | `psyche_pgm_return` | DSOC deep-space optical comms benchmark · scouts 16 Psyche PGM core |
| `asset:lucy_probe` | `trojan_eurybates` | `hera_apophis_nea_survey` | Outer-solar array benchmark at 5.2 AU · scouts L4/L5 Trojan volatiles |
| `asset:osiris_apex` | `nea_apophis` | `hera_apophis_nea_survey` | Microgravity TAG & proximity assay precursor for 99942 Apophis |
| `asset:hera_probe` | `nea_didymos` | `hera_apophis_nea_survey` | 2026 Didymos-Dimorphos crater & rubble-pile geophysics calibration |
| `asset:parker_solar` | `sun` |  | Inner-heliosphere CME sentinel reference · SensorSuite < 0.78 AU unlocks alerts |
| `asset:europa_clipper` | `jupiter_orbit` |  | Galilean 5.20 AU staging pioneer · benchmarks jupiter_orbit 1.42x hub |
