"""Monte Carlo sweep. Nothing goes near a $2,000 HITL run until this is 100%."""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
from run_ascent import fly

def sweep(n=50, wind=6.22):
    fails, rows = [], []
    for seed in range(1, n + 1):
        r = fly(seed=seed, wind=wind)
        rows.append(r)
        if not r["ok"]:
            fails.append((seed, r["dead"], round(r["peri_km"], 1),
                          round(r["apo_km"], 1), round(r["ecc"], 3)))
    ok = len(rows) - len(fails)
    print(f"{ok}/{len(rows)} reached orbit  (wind {wind} m/s)")
    print("  peri_km  min %.1f  max %.1f" % (min(r["peri_km"] for r in rows),
                                             max(r["peri_km"] for r in rows)))
    print("  apo_km   min %.1f  max %.1f" % (min(r["apo_km"] for r in rows),
                                             max(r["apo_km"] for r in rows)))
    print("  max_q    max %.1f kPa   max_g  max %.2f" %
          (max(r["max_q_kpa"] for r in rows), max(r["max_g"] for r in rows)))
    print("  prop_left_t min %.1f" % min(r["prop_left_t"] for r in rows))
    for f in fails[:10]:
        print("  FAIL seed=%s %s peri=%s apo=%s e=%s" % f)
    return len(fails) == 0

if __name__ == "__main__":
    allok = sweep(50)
    # Wind is the thing we do not control on the day: sweep it too.
    for w in (0.0, 15.0, 26.0):
        allok = sweep(20, wind=w) and allok
    print("\nALL PASS" if allok else "\nNOT READY FOR HITL")
