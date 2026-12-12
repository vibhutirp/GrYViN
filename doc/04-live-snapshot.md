# Live snapshot: tick 557

Reference. State of the shared world from the public endpoints of space-race.durableintel.com on 2026-12-12 at 11:22 PST (tick 557 of 10,080), plus two earlier readings at ticks 340 and 377. This goes stale within minutes; it is here to show what the early game looked like.

## Standings

44 companies enrolled. An untouched company is worth $4,159,271.

| Group | Count | NEV |
|---|---|---|
| Untouched | 13 | $4,159,271, tied for first |
| Spent a little, not in orbit (including GrYViN at $4,158,444) | 22 | $4.07M to $4.16M |
| Spent heavily, not in orbit (Hyperion) | 1 | $3.70M |
| Reached Earth orbit | 8 | $2.08M to $4.01M, all below the untouched baseline |

Every company that had reached orbit, with the public (redacted) fields:

| Rank | Company | NEV | Off-Earth assets | Boosters recovered | Other |
|---|---|---|---|---|---|
| 36 | Durable Dudes | $4,008,911 | $142,541 | 0 | orbit |
| 37 | Team Kevin #1 | $3,973,678 | $266,883 | 0 | orbit |
| 38 | SZX | $3,826,557 | $2,071 | 0 | orbit |
| 39 | Banjo Aeronautics | $3,822,540 | $154,600 | 0 | orbit |
| 41 | Bluehats | $3,349,013 | $368,986 | 3 | orbit, vacuum shipyard deployed, $5,400 utility revenue |
| 42 | Kevin Swarm | $3,167,743 | $12,428 | 0 | orbit |
| 43 | Ad Astra | $2,484,412 | $16,570 | 0 | orbit |
| 44 | thecompany | $2,082,468 | $140,913 | 9 | orbit |

`thecompany` over time:

| Tick | NEV | Off-Earth assets | Boosters recovered | Rank |
|---|---|---|---|---|
| about 340 | $4.65M | $276K | 1 | 1 |
| 377 | $4.37M | $490K | 2 | 1 |
| 557 | $2.08M | $141K | 9 | 44 |

Other teams' cash, debt and revenue are redacted on the public leaderboard, so the cause of that fall is not visible. No company reported a vehicle loss (`rud_count` 0 for all).

## RFPs

Six released so far, at ticks 180, 200, 240, 360, 420 and 480. Bidding windows ran 130 to 160 ticks (about 6 minutes).

| RFP | Kind | Ceiling | Requirement | Bid by | Deliver by | Winners allowed | Bids | Status at 557 |
|---|---|---|---|---|---|---|---|---|
| `leo_constellation_telemetry_sla` | comms coverage | $225,000 | 120 bandwidth at `leo_return` for 180 ticks | 310 | 5,780 | 2 | 1 | Awarded to `co-36899` at $218,000 |
| `crater_night_power_sla` | sustained power | $285,000 | 65 kW at `shackleton_crater` for 180 ticks | 340 | 6,200 | 1 | 0 | Closed, no bids |
| `earth_reentry_rare_sample` | commodity delivery | $680,000 | 8 t `refined_rare` to Earth | 380 | 7,440 | 2 | 0 | Closed, no bids |
| `farside_comms_sla` | comms coverage | $260,000 | 100 bandwidth at `farside_relay` for 240 ticks | 510 | 6,760 | 1 | 0 | Closed, no bids |
| `hera_apophis_nea_survey` | body survey | $380,000 | Survey 3 nodes | 580 | 8,020 | 2 | 0 | Open |
| `zero_g_semiconductor_return` | commodity delivery | $920,000 | 6 t `zero_g_semiconductors` to Earth | 640 | 8,880 | 2 | 0 | Open |

RFP templates named in the catalog but not yet released: `mars_jezero_comms_sla`, `psyche_pgm_return`.

No consortiums and no public utility tariffs existed.

## Markets

| Market | State |
|---|---|
| Player orderbook | Empty: no resting orders, no trades in the last 16 ticks |
| Service listings | None |
| Public comms channel | No messages in the last 16 ticks |

Earth export demand:

| Sector | Price at 377 | World supply at 377 | Price at 557 | World supply at 557 | Base |
|---|---|---|---|---|---|
| `beamed_energy` | $480 | 0 | $477 | 1.1 MWh | $480 |
| `orbital_compute` | $570 | 12.4 PFLOP | $585 to $589 | 7.5 to 8.4 PFLOP | $620 |
| `rare_metals` | $105,000 | 0 | $105,000 | 0 | $105,000 |
| `zero_g_manufacturing` | $175,000 | 0 | $175,000 | 0 | $175,000 |

## Hazards

| Node | Debris | Collision risk | Recent events |
|---|---|---|---|
| `leo_return` (the quickstart's target orbit) | 60.3 t | 100% | "Kessler orbital collision" at ticks 543, 544, 545, each adding 8.7 to 9.3 t of debris; more through tick 626 |
| `sso_polar` | 58.5 t | 100% | Collisions and debris strikes at ticks 326 to 336 |
| `leo_equatorial` | 5.4 t | 16.6% | |
| `geo_ring` | 6.7 t | 10.7% | |
| `meo_ring` | 2.6 t | 4.5% | |
| `llo_depot` | 1.8 t | 4.5% | |
| `lunar_gateway` | 1.4 t | 1.5% | |
| `leo_freeflyer` | 0.2 t | 0.5% | Catalog note: protected by active debris tugs |

The collision records list no affected company or assembly, so the craft destroyed so far do not appear to belong to teams. Whether team craft parked in those shells face the same risk is an open question.

## Update at tick 894 (11:36 PST)

| Item | Tick 557 | Tick 894 |
|---|---|---|
| Companies that reached orbit | 8 | 14 |
| Leader | 13 untouched companies at $4,159,271 | Banjo Aeronautics $4,243,969 ($1.67M off-Earth assets); Bluehats $4,236,912 ($0.99M) |
| Lowest | thecompany $2,082,468 | Hyperion $64,325 |
| `leo_return` debris and risk | 60.3 t, 100% | 15.0 t, 54.1% |
| `sso_polar` | 58.5 t, 100% | 124.1 t, 100% |
| `leo_equatorial` | 5.4 t, 16.6% | 22.7 t, 73.7% |
| `leo_freeflyer` | 0.2 t, 0.5% | 15.0 t, 46.9% (collision at tick 882) |

## Update at tick 1463 (12:00 PST)

Measured by `tracker/watch.py` from tick 1181.

| Item | Value |
|---|---|
| Companies | 52 registered, 19 reached orbit, 0 vehicles lost (`rud_count`) |
| Leader | Banjo Aeronautics $19.7M, gaining about $35,400 per tick |
| Other steady earners | deepkang about $4,300 per tick, Bluehats $2,800, Team Kevin #1 $2,000 |
| Compute market | $211 per PFLOP-tick, 284 supplied against a capacity of 96, Earth pays about $60,000 per tick |
| Power market | $397 per MWh, 39 supplied against a capacity of 122, Earth pays about $15,500 per tick |
| Zero-g goods, rare metals | no supply yet |
| Collision risk | `leo_return` 58%, `leo_equatorial` 39%, `leo_freeflyer` 34%, `geo_ring` 7%, `meo_ring` 2%, `sso_polar` 100% |
| Where Bluehats operates | 3 public sites at `leo_return`, 6 at `leo_freeflyer` (compute, power beamers, shipyards) |
| Team-to-team listings | 20: ascent and site-autonomy code licenses ($8,000 to $150,000), pad and dish sharing, orbital power at $0.35/kWh, a rival's SQL history of all teams at $150 per query |
| Contracts | 9 posted, 2 awarded to their only bidder, none open |

## Update at tick 1809 (12:15 PST): losses in low Earth orbit

Collision risk reached 100% at `leo_return` by tick 1507 and at `leo_freeflyer` and `leo_equatorial` by tick 1631. `geo_ring` stayed at 6% and `meo_ring` at 1%.

| Team | Off-Earth assets before | At tick 1809 | Known location |
|---|---|---|---|
| Bluehats | $3.49M at tick 1739 | $0 | 9 public sites at `leo_return` and `leo_freeflyer` |
| Team Kevin #1 | $2.65M at tick 1619 | $0.46M | sells code for "LEO compute sats" |
| deepkang | $1.86M at tick 1539 | $0.62M | unknown |
| Banjo Aeronautics | $5.90M at tick 1619 | $5.79M | unknown |

No company's `rud_count` rose and no impact record names a company, so the link to debris rests on timing. World compute supply fell from about 260 to about 180 PFLOP per tick over the same period, and the price rose from $221 to $279.

## What the live dashboard exposes

Checked on 2026-12-12 by opening every tab and toolbar panel in a browser and by reading the page's code. Without a token the page calls only `/v1/gate/status`, `/v1/event` and `/v1/map/public`. Everything it draws comes from that map feed plus labels built into the page.

| Panel | Source | In the public feed |
|---|---|---|
| Fleet standings, team detail box | `leaderboard` | Worth and off-Earth assets. "Cash" is worth minus off-Earth assets; the other six money lines read $0 for rivals |
| "Assigned to" spaceport per team | A hash of the company id when no flight is known | Decoration, not the team's real home spaceport |
| Inspector (Overview, Systems, Market, Flights) | `nodes`, `spot_prices`, `recent_impacts`, `recent_flights` | Node physics, impacts; flights empty |
| Space Directory, Ground Sites | Labels in the page code, `spaceports`, `space_catalog` | Saved as `tracker/reference/dashboard_hints.json` |
| Value Curve | `nev_history` | Empty; the tracker's `/history` replaces it |
| Flight Replays, Live Swarm Activity | `recent_flights`, `swarm_pulses`, `recent_events` | Empty except impacts |
| Recon / GeoScan, deposits | `true_deposits`, team scans | Empty; needs our own survey and token |
| Console | `/v1/company/telemetry`, `/v1/company/events` | Needs the team token and is billed beyond the free allowance |
| Admin | `/v1/admin/*` | Organizer token only |

## Raw data

The full responses and text copies of all 17 docs pages are in `spacerace-docs/snapshot-tick557/`. That folder is git-ignored, so it exists only on the machine that pulled it. To refresh:

```bash
curl -fsSL https://space-race.durableintel.com/v1/catalog -o catalog.json
```
