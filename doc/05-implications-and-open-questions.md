# What the context implies, and what we still don't know

Explanation. This is a reading of the facts in documents 01 to 04, written to set up the trading strategy. Nothing here is a decision yet. Every revenue figure is our own arithmetic from the published spec and has not been observed in the live game.

## The baseline to beat is doing nothing

An untouched company is worth $4.16M and, 23 minutes into the match, was tied for first. All eight companies that had reached orbit were worth less than that, by $150K to $2.1M.

The reason is in the NEV formula. Cash counts at face value. Propellant burned and test-stand fees count for nothing. Hardware counts only as an appraisal, and Earth-side hardware barely at all. So a launch converts cash into less than its cost unless what it carries earns money afterwards. Reaching orbit is worth nothing in itself beyond the larger credit line.

For the trading plan this means every launch should be judged as an investment: what it costs to put up, what it earns per tick, and how many ticks are left.

## Time is the scarce input

Revenue from power and compute accrues every tick, and there are 10,080 ticks. At the snapshot 9,500 remained. An asset that starts earning at tick 1,500 earns for 8,500 ticks; the same asset at tick 5,000 earns for 5,000. Whatever we choose, the first earning asset matters more than the best one.

It also matters which tick is scored. The server says "match end", which would be tick 10,080 at about 17:59. Floor judging is at 15:00 (tick 5,770) and the finals at 16:30 (tick 7,930). We don't know which reading counts.

## The four server-paid markets, sized

Using `P = P_base / (1 + 0.65 Q / Q_cap)` and the snapshot caps:

| Sector | Revenue per tick if the room supplies exactly Q_cap | Hard ceiling per tick |
|---|---|---|
| Beamed energy | about $34K | about $87K |
| Orbital compute | about $35K | about $88K |
| Zero-g manufacturing | about $7.5M | about $19M |
| Rare metals | about $9.6M | about $24M |

Two things follow.

First, the two goods markets are several hundred times larger than power and compute, and both were completely empty. They are also far harder: they need extraction or refining, microgravity manufacturing, and a successful reentry to Earth.

Second, power and compute are small in total but simple. Per unit, from the module specs:

| Asset | Output per tick | Revenue per tick at current price | Module list price | Needs |
|---|---|---|---|---|
| `compute_cluster` | 4.5 PFLOP | about $2,600 | $72,000 | 180 kWe continuous, 176 kW of heat rejected, a ground-station pass for downlink |
| `solar_power_transmitter` in GEO | about 3.5 MWh (420 kW x 8.64 h x coupling x sunlight) | about $1,700 | $68,000 | GEO for full coupling; 68 kW of heat rejected |

If those figures hold, either unit repays its list price within about 40 ticks, under two real minutes, and the cost that matters is the launch. Twenty compute clusters across the whole room would fill that market to its cap.

We have not seen this confirmed. World compute supply was 7 to 12 PFLOP from tick 377 onward, which at the posted price should have paid someone several thousand dollars per tick, yet no company's NEV had risen above the baseline by tick 557. Either the revenue went to a team that lost more elsewhere, or the payout works differently from our reading. This is the first thing to verify.

## Price gaps that could be traded

| Gap | Size | What it would take |
|---|---|---|
| Propellant, Earth to LEO | LOX is $140/t on Earth and listed at $1,823/t at the LEO hubs; LH2 $616 against $5,940 | Lifting it. A depot with a public tariff sells to every team that needs fuel in orbit |
| Export goods, orbit to Earth | Zero-g goods and PGMs are worth 15 to 19 times more on Earth than in orbit | A reentry vehicle |
| Zero-g goods from Earth feedstock | One semiconductor batch uses 0.35 t refined rare and 0.9 t silicon and yields 0.55 t worth about $76K on Earth | An orbital shipyard core in microgravity, and the answer to whether Earth-sourced feedstock keeps "space-origin" status |
| RFP ceilings against spot | The semiconductor RFP pays $920K for 6 t ($153K/t) against a $137.7K/t spot price; the rare-sample RFP paid $85K/t against $58.5K/t | Winning the bid and delivering before the deadline |

## Contracts were almost uncontested

Of six RFPs, four closed with no bids and one was won by its only bidder at 97% of the ceiling. A bid costs a 10% bond that still counts toward NEV while escrowed, and delivery deadlines are thousands of ticks away. Two were open at the snapshot; two more templates are named in the catalog but not released.

The risk is the unknown penalty for missing a deadline, and that reliability appears to make later bids less competitive.

## Team-to-team trade had not started

No orders, no listings, no tariffs, no messages. The organizers said they want to see this, and it is the only income not subject to the shared demand curves. It also needs counterparties who are in orbit and solvent, and at the snapshot few were.

## Sustainability: what erodes value

| Risk | Evidence |
|---|---|
| Debris | `leo_return`, where the quickstart sends everyone, and `sso_polar` both showed 100% collision risk with collisions every few ticks. `leo_freeflyer` showed 0.5% |
| Heat | Assemblies above 395 K lose 28% health per tick; a compute cluster makes 176 kW of heat |
| Cold and dark | Lunar surface nights last 14 days (about 39 ticks); batteries derate below 238 K, damage below 218 K |
| Boil-off | LH2 loses 0.22% per tick, so half of an untended stock is gone in about 315 ticks |
| Wear | 0.0055% per tick baseline, multiplied 4.5 times when overheating |
| Debt | 0.015% per tick, which is 142% over the rest of the match |
| Wrecks | Counted at 5% of value |
| Stock in the wrong place | Surface stock counts at 8% of hub price; hub stock at 85% |
| Lost data | Receipts and fills expire after 16 ticks |

## Open questions, most urgent first

1. **Which tick is scored?** Tick 10,080, 15:00 or the 16:30 finals. Ask the organizers.
2. **How is macro revenue paid?** Answered by observation: into the seller's worth every tick. Between ticks 1181 and 1463 Banjo Aeronautics gained about $35,400 per tick while Earth paid about $58,000 to $60,000 per tick for compute and $7,000 to $15,500 for power. Still unknown: which team holds which share.
3. **What does `collision_risk_pct` mean** (per tick, per pass, cumulative) and does it apply to team craft in `leo_return`? This affects where the flight team should park.
4. **Do zero-g goods made from Earth-bought feedstock count as exports** at full price, or do they need space-origin inputs?
5. **What is the unit of `process_rate` and `fab_rate`?** One batch per tick would make manufacturing very large.
6. **What happens to an RFP bond on default,** and how does `reliability_score` move?
7. **Which Earth commodities can be bought?** The spot table lists all 18, including the export goods.
8. **What does it actually cost to launch the starter lifter once,** in propellant and wear? Our flight team will have this number first.
9. **What is our home spaceport?** Its propellant and manufacturing multipliers range from 0.80 to 1.25 across the 50 sites.
