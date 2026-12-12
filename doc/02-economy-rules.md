# Economy rules

Reference. Every number is from the hackathon docs (`/docs/actions`, `/docs/physics`, `/docs/protocol`) or the live `/v1/catalog`, read on 2026-12-12 at tick 557. Lines marked *derived* are our arithmetic, not a quoted rule.

## Starting position

| Item | Value |
|---|---|
| Cash | $4,000,000 |
| Venture Credit line | $1.0M; $2.5M after first Earth orbit |
| Hardware | One launch pad with a 150 Mbps dish at an assigned home spaceport; one dry Starter Lifter Mk-I (`asm_starter_lifter_1`, blueprint `bp_starter_lifter_mk1`) |
| Propellant | 0 t |
| NEV of an untouched company | $4,159,271 (so the starter hardware is appraised at about $159K) |

## Net Economic Value

```
NEV = liquid cash
    + escrowed cash
    + appraised active off-Earth infrastructure (1.10x when active; 0.05x for wrecks at <= 5% health)
    + active fleets, stowed kits, recovered boosters, secondary Earth pads
    + conservative hub stockpiles
    - credit debt
```

Valuation parameters from the catalog:

| Parameter | Value | Meaning as we read it |
|---|---|---|
| `inventory_liquidation_factor` | 0.85 | Stock held at a market hub counts at 85% of hub price |
| `surface_inventory_liquidation_factor` | 0.08 | Stock sitting on a surface counts at 8% |
| `salvage_value_factor` | 0.8 | Applied to asset salvage value |
| `orbital_earth_return_discount` | 0.18 | Export goods (PGMs, refined rare, the three zero-g goods) are priced off-Earth at 18% of base x hub multiplier |

The leaderboard score object also carries `reliability_score` (0.85 for everyone at snapshot), `penalties`, `contracts_defaulted`, `rud_count`, `brownout_ticks` and `overheat_ticks`. How these feed NEV is not documented.

## Where money goes

| Cost | Amount |
|---|---|
| Flight test stand | $2,000 per completed run; compile and corridor errors are free |
| Autonomy test stand | $750 per completed run |
| Test-stand limits | 2 concurrent, 16 runs per 10 ticks |
| Extra Earth pad | $650,000, operational after 12 ticks; +$250,000 for a 150 Mbps dish |
| Building on Earth | Module `import_cost` x the spaceport's `manufacturing_cost_mult` (0.84 to 1.25); catalog also lists `earth_import_markup` 1.25 |
| Rebuilding with a recovered booster | 62% off Stage 1's share of the build |
| Building off-Earth | $0 cash; needs a shipyard or fabricator and the physical bill of materials |
| Hull insurance | +8% premium, pays 45% on loss |
| Propellant on Earth | Mid price x 1.07 (half the 14% spread) x spaceport `propellant_cost_mult` (0.80 to 1.22) x price impact |
| Price impact on Earth buys | Exponential, `k = 0.00026` for chemical propellants, `k = 0.0052` for xenon, metals and parts |
| Earth surface transport | $0.08 per tonne-km, 2 to 10 ticks |
| State snapshots | Free: 2 compact per 16 ticks, 1 full per 32 ticks. Beyond that $2,500 to $25,000 each (`dsn_downlink_fee_per_mb` $6,000) |
| Credit | 2% origination, 0.015% interest per tick; debt is subtracted from NEV |
| Repairs on Earth | $180 per health percentage point (`repair_cost_per_health_pct`) |
| Wear | 0.0055% health per tick baseline; overheating multiplies wear by 4.5 |
| LH2 boil-off | 0.22% per tick |

*Derived:* 0.015% per tick is about 21.6% per real hour, simple. Credit drawn at tick 600 and held to tick 10,080 costs about 2% + 142% of principal. Credit is for bridging, not for holding.

## Where money comes from

There are no computer-run vendors off Earth. Earth is the only server counterparty; everything else exists only when a team builds it.

### 1. Earth spot market (`spot_trade`)

- Counterparty is the server, at any Earth spaceport. `"earth"` resolves to our home spaceport.
- Positive `delta_tonnes` buys terrestrial inputs. Negative sells.
- Maximum 500 t per trade.
- Selling requires goods that were physically returned to Earth and have off-Earth provenance. Non-export goods sold back take a 0.50x scrap haircut.
- Prices mean-revert at 0.55% per tick, bounded between 0.25x and 2.6x of base.

### 2. Four Earth export demand curves (`GET /v1/market/macro`)

The price every seller receives falls as total world supply rises:

```
P(Q_world) = P_base / (1 + 0.65 * Q_world / Q_cap(tick))
```

| Sector | Base price | Unit | Q_cap at snapshot | Q_cap by match end | What supplies it |
|---|---|---|---|---|---|
| `beamed_energy` | $480 | MWh | 118 | about 161 | `solar_power_transmitter`, scaled by orbit coupling (GEO 1.00, MEO and SSO 0.88, LEO 0.62) and eclipse |
| `orbital_compute` | $620 | PFLOP-tick | 92 | about 128 | `compute_cluster`: 4.5 PFLOPs nominal, 180 kWe continuous, capped by downlink (`pass_bandwidth_kbps / 1200`) and bus temperature (full output 218 to 335 K) |
| `zero_g_manufacturing` | $175,000 | tonne (ZBLAN index) | 71 | about 223 | Semiconductors $137,700/t, ZBLAN fiber $175,000/t, biopharma $241,800/t; made in orbital microgravity, must be physically returned to Earth by reentry |
| `rare_metals` | $105,000 | tonne (PGM index) | 151 | about 432 | Refined rare $58,500/t, thorium isotopes $92,000/t, PGMs $105,000/t, returned to Earth |

*Derived:* at `Q_world = Q_cap` the price is 61% of base. Total sector revenue per tick is `P_base * Q / (1 + 0.65 Q / Q_cap)`, which can never exceed `P_base * Q_cap / 0.65` however much the room supplies.

### 3. Player orderbook (`post_market_order`)

- Limit orders at any node, any of the 18 commodities, `buy` or `sell`.
- Clears once per tick at a single uniform price per (node, commodity) that maximises volume.
- 50 bps fee. Goods must physically be at the node. Self-trade is blocked.
- At most 32 resting orders per company, 500 t per order, time-to-live 1 to 1,000 ticks (default 240).
- Fills arrive as `order_fill` packets and stay on the tape for 16 ticks only.

### 4. Sealed-bid RFPs (`submit_rfp_bid`, `GET /v1/rfps`)

- Reverse auction: each RFP has a ceiling `payout`; we bid an `ask_payout` between 35% and 100% of it before `bid_deadline_tick`.
- A 10% performance bond is escrowed on bidding. Escrowed cash still counts in NEV.
- Rival bids are hidden while bidding is open; only `bid_count` shows.
- Each RFP has `max_winners` (1 or 2), a delivery `deadline_tick`, and a `kind`: `sustained_power`, `comms_coverage`, `commodity_delivery` or `body_survey`.
- *Observed, not documented:* the one awarded bid shows `effective_score = ask / 0.955` with reliability 0.85, which fits `ask / (1 - 0.3 * (1 - reliability))`. Lower reliability makes a bid look more expensive.
- What happens to the bond on a missed deadline is not documented. The leaderboard tracks `contracts_defaulted` and `penalties`.

### 5. Team-to-team services and contracts

| Mechanism | Action | Notes |
|---|---|---|
| Service listing | `publish_service_listing` | Public advert. Kinds: `haulage`, `power_supply`, `refining`, `survey_intel`, `commodity_supply`, `launch_rideshare`, `depot_fuel`, `software_license`. Up to 24 per company |
| Bilateral contract | `propose_p2p_contract`, `accept_p2p_contract` | Payment is escrowed by the proposer. Terms: `commodity_delivery`, `haulage`, `power_sla`, `survey_data_transfer`, `software_license`, `blueprint_license`. Up to 16 open proposals |
| Consortium | `propose_consortium`, `claim_consortium_leg` | Several teams split one deal by basis points summing to 10,000; can target an RFP and carry a sponsor bounty |
| Utility tariff | `set_utility_tariff` | Machine-payable fees on our depot (per tonne), power beamer (per kWh), relay (per command), landing pad (per landing), shipyard (per tonne) |
| Earth pad tariff | `set_earth_pad_tariff` | Launch fee and dish peering fee on our pad |
| Direct transfers | `transfer_cargo`, `transfer_power`, `transfer_propellant` | Need `set_trusted_peers` on the receiving side |
| Messaging | `send_comms` | Public broadcast on `/v1/comms` (16-tick retention) or private DM |

Prices in these deals are whatever the two teams agree, so they sit outside the four demand curves.

The catalog lists `commercial_rideshare_per_t` at $9,500. What uses that figure is not documented.

## Limits that shape a trading system

| Limit | Value |
|---|---|
| Actions per batch and per tick | 64 |
| Surface launches per tick | 4 |
| Assemblies / stowed kits / blueprints | 512 / 60 / 80 |
| Hub storage | 65 t base at an orbital hub, 32 t at an outpost, 2,400 t at an Earth pad |
| Concurrent WebSockets | 32 |

Mechanics every order must respect:

- HTTP 200 means queued. The outcome arrives one tick later as an `action_receipt` on the stream.
- Any unknown JSON field rejects the whole batch with 400.
- Always send a deterministic `idempotency_key`; never blind-retry without one.
- Commands to off-Earth assets outside a high-gain pass are stored and forwarded (`command_queued`), so they can land many ticks late.

## Public endpoints that need no token

`/v1/health`, `/v1/event`, `/v1/catalog`, `/v1/leaderboard`, `/v1/rfps`, `/v1/market/macro`, `/v1/market/orderbook`, `/v1/p2p/listings`, `/v1/comms`, `/v1/openapi.json`, `/v1/schema`, and `/v1/map/public` (the dashboard's own feed: nodes with debris, impacts, world events, flights; fleet positions are empty in the public scope). `/v1/map/public` is not in the OpenAPI document.

With our Bearer token, `/v1/leaderboard` unredacts our own cash, debt and revenue, and `/v1/rfps` shows our own bid.

What the public views show about a rival: worth, value of off-Earth assets, orbit reached, boosters recovered, shipyard, fees earned from other teams, and reliability. Cash, debt, revenue, fleet and inventory read as 0. Rival bids on an RFP are hidden while bidding is open and listed with the asking price once it closes. `public_utilities` in `/v1/rfps` names each rival asset that has a public tariff and the node it sits at.

Reading these endpoints is free. The paid read is `GET /v1/company/telemetry` beyond its free allowance (2 compact per 16 ticks, 1 full per 32 ticks): $150 to $5,000 per extra compact pull. The live dashboard calls that endpoint every 10 seconds on the map, and again in the Console, whenever a team token is entered in it.
