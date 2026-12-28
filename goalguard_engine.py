#!/usr/bin/env python3
"""
Groww GoalGuard — Deterministic Allocation Engine (Proof-of-Work Sandbox)
PMx 2027 Round 1 Case Competition

Disclaimer:
  Hypothetical, pre-tax, pre-fee illustration based on PMx brief assumptions.
  NOT SEBI-registered investment advice or a guarantee of future returns.

Usage:
  python goalguard_engine.py
  (Edit the `GoalInput` parameters inside `main()` to test any user/scenario.)
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import csv
import json
import sys
from typing import Dict, List, Optional, Tuple


@dataclass
class GoalInput:
    user_name: str = "Aarav"
    goal_name: str = "Bike purchase"
    price_today: float = 120_000.0
    horizon_months: int = 24
    current_savings: float = 40_000.0
    monthly_sip: float = 3_000.0
    has_emergency_fund: bool = True
    income_stability: str = "moderate"  # "high" | "moderate" | "low"
    risk_capacity: str = "moderate"     # "conservative" | "moderate" | "aggressive"
    annual_inflation_yr1: float = 0.05
    annual_inflation_yr2: float = 0.05
    # Assumed effective annual rates (pre-tax, pre-fee)
    r_savings_annual: float = 0.03
    r_debt_annual: float = 0.07
    # Illustrative non-guaranteed equity path (for mechanics only)
    r_equity_annual_base: float = 0.10
    # Optional shock parameters
    eq_return_override_m1_12: Optional[float] = None  # e.g., 0.25 for +25% rally
    eq_shock_m18: float = 0.0                         # e.g., -0.15 for -15% dip
    job_loss_months: Tuple[int, ...] = ()             # e.g., (12, 13)


def eff_monthly(r_annual: float) -> float:
    return (1.0 + r_annual) ** (1.0 / 12.0) - 1.0


def determine_weights(horizon_left: int, has_emergency_fund: bool,
                      income_stability: str, risk_capacity: str) -> Dict[str, float]:
    """
    Deterministic rule-based allocator (zero LLM weighting).
    Enforces hard horizon caps to protect near-term goal capital.
    """
    # Step 1: Horizon-based maximum equity cap
    if horizon_left <= 6:
        eq_cap = 0.00
    elif horizon_left <= 12:
        eq_cap = 0.10
    elif horizon_left <= 24:
        eq_cap = 0.25
    else:
        eq_cap = 0.40

    # Step 2: Risk capacity can LOWER (never raise) the equity cap
    risk_mult = {"conservative": 0.6, "moderate": 1.0, "aggressive": 1.0}
    eq = round(min(eq_cap, eq_cap * risk_mult.get(risk_capacity, 1.0)), 2)

    # Step 3: Income stability lowers equity further if unstable
    if income_stability == "low":
        eq = max(0.0, round(eq - 0.10, 2))

    # Step 4: Liquidity floor for savings/liquid bucket
    if horizon_left <= 6:
        sav = 0.40
    elif horizon_left <= 12:
        sav = 0.20
    else:
        sav = 0.15 if has_emergency_fund else 0.30

    # Step 5: Remaining allocation goes to short-duration debt MF
    debt = round(1.0 - sav - eq, 2)
    if debt < 0:
        eq = max(0.0, round(eq + debt, 2))
        debt = round(1.0 - sav - eq, 2)

    return {"savings": sav, "debt": debt, "equity": eq}


def future_target(inp: GoalInput) -> float:
    years = inp.horizon_months / 12.0
    if years <= 1.0:
        return inp.price_today * ((1.0 + inp.annual_inflation_yr1) ** years)
    return inp.price_today * (1.0 + inp.annual_inflation_yr1) * (
        (1.0 + inp.annual_inflation_yr2) ** (years - 1.0)
    )


def run_simulation(inp: GoalInput, return_ledger: bool = False):
    r_s = eff_monthly(inp.r_savings_annual)
    r_d = eff_monthly(inp.r_debt_annual)
    r_e_base = eff_monthly(inp.r_equity_annual_base)
    r_e_1_12 = (
        eff_monthly(inp.eq_return_override_m1_12)
        if inp.eq_return_override_m1_12 is not None
        else r_e_base
    )

    w0 = determine_weights(inp.horizon_months, inp.has_emergency_fund,
                           inp.income_stability, inp.risk_capacity)
    s = inp.current_savings * w0["savings"]
    d = inp.current_savings * w0["debt"]
    e = inp.current_savings * w0["equity"]

    ledger: List[Dict[str, object]] = []
    if return_ledger:
        ledger.append({
            "month": 0, "event": "Initial allocation (consent approved)",
            "open_total": round(inp.current_savings, 2),
            "growth": 0.0, "contribution": 0.0,
            "rebalance_note": f"Start {int(w0['savings']*100)}/{int(w0['debt']*100)}/{int(w0['equity']*100)}",
            "savings": round(s, 2), "debt": round(d, 2), "equity": round(e, 2),
            "close_total": round(s + d + e, 2),
        })

    for m in range(1, inp.horizon_months + 1):
        open_tot = s + d + e
        # 1. Monthly growth
        gs = s * r_s
        gd = d * r_d
        ge = e * (r_e_1_12 if m <= 12 else r_e_base)
        s += gs
        d += gd
        e += ge
        tot_growth = gs + gd + ge

        # 2. End-of-month contribution (respecting job-loss pause)
        pmt = 0.0 if m in inp.job_loss_months else inp.monthly_sip
        if m <= 12:
            wm = w0
        elif m <= 18:
            wm = determine_weights(12, inp.has_emergency_fund,
                                   inp.income_stability, inp.risk_capacity)
        else:
            wm = determine_weights(6, inp.has_emergency_fund,
                                   inp.income_stability, inp.risk_capacity)
        s += pmt * wm["savings"]
        d += pmt * wm["debt"]
        e += pmt * wm["equity"]

        # 3. Optional shock event
        event = "Job-loss pause (₹0 SIP)" if m in inp.job_loss_months else "Routine EOM SIP"
        if m == 12 and inp.eq_return_override_m1_12 is not None:
            event = f"+{int(inp.eq_return_override_m1_12*100)}% eq. rally by M12"
        if m == 18 and inp.eq_shock_m18 != 0.0:
            loss = e * (-inp.eq_shock_m18)
            e *= (1.0 + inp.eq_shock_m18)
            tot_growth -= loss
            event = f"{int(inp.eq_shock_m18*100)}% eq. dip (−₹{loss:,.0f})"

        # 4. Glide-path rebalance checkpoints (consent-gated)
        rebal_note = "-"
        if m in (12, 18):
            rem = inp.horizon_months - m
            wn = determine_weights(rem, inp.has_emergency_fund,
                                   inp.income_stability, inp.risk_capacity)
            tot = s + d + e
            ds = tot * wn["savings"] - s
            dd = tot * wn["debt"] - d
            de = tot * wn["equity"] - e
            rebal_note = (
                f"To {int(wn['savings']*100)}/{int(wn['debt']*100)}/{int(wn['equity']*100)} "
                f"(Eq {de:+,.0f}, Debt {dd:+,.0f}, Sav {ds:+,.0f})"
            )
            s, d, e = tot * wn["savings"], tot * wn["debt"], tot * wn["equity"]

        if return_ledger:
            ledger.append({
                "month": m, "event": event,
                "open_total": round(open_tot, 2),
                "growth": round(tot_growth, 2),
                "contribution": round(pmt, 2),
                "rebalance_note": rebal_note,
                "savings": round(s, 2), "debt": round(d, 2), "equity": round(e, 2),
                "close_total": round(s + d + e, 2),
            })

    target = future_target(inp)
    final_val = s + d + e
    shortfall = target - final_val
    return {
        "target": round(target, 2),
        "final_corpus": round(final_val, 2),
        "shortfall": round(shortfall, 2),
        "initial_weights": w0,
        "ledger": ledger,
    }


def build_consent_audit_card(inp: GoalInput, res: Dict[str, object]) -> Dict[str, object]:
    """Sample structured audit trail & consent review payload (zero autonomous moves)."""
    w = res["initial_weights"]
    return {
        "audit_id": "GG-AUDIT-2026-1228-AARAV-001",
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "engine_mode": "DETERMINISTIC_RULES_V1 (LLM_EXPLAINER_ONLY)",
        "user_inputs": {
            "goal": inp.goal_name,
            "horizon_months": inp.horizon_months,
            "price_today_inr": inp.price_today,
            "current_savings_inr": inp.current_savings,
            "monthly_sip_inr": inp.monthly_sip,
            "separate_emergency_fund": inp.has_emergency_fund,
            "income_stability": inp.income_stability,
            "risk_capacity": inp.risk_capacity,
        },
        "computed_outputs": {
            "inflation_adjusted_target_inr": res["target"],
            "initial_allocation_pct": {
                "savings_liquid": int(w["savings"] * 100),
                "debt_mf": int(w["debt"] * 100),
                "equity_large_cap": int(w["equity"] * 100),
            },
            "initial_split_inr": {
                "savings_liquid": round(inp.current_savings * w["savings"], 2),
                "debt_mf": round(inp.current_savings * w["debt"], 2),
                "equity_large_cap": round(inp.current_savings * w["equity"], 2),
            },
            "illustrative_m24_corpus_inr": res["final_corpus"],
            "projected_shortfall_inr": res["shortfall"],
            "recovery_levers": [
                "Zero-equity option: raise SIP by +₹375/mo (to ₹3,375/mo) in 100% debt MF",
                "Timeline option: extend deadline by ~3 months at ₹3,000/mo",
            ],
        },
        "disclosures": {
            "returns_guaranteed": False,
            "tax_and_exit_load_note": "STCG/LTCG taxes, fund expense ratios, and applicable exit loads are excluded from baseline projections and shown prior to order placement.",
            "regulatory_boundary": "Informational planning support; not personalised SEBI-registered investment advice.",
        },
        "consent_gate": {
            "autonomous_execution_allowed": False,
            "required_action": "EXPLICIT_USER_TAP_APPROVE",
            "status": "AWAITING_USER_CONSENT",
            "approved_at_utc": None,
        },
    }


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    base = GoalInput()
    res_base = run_simulation(base, return_ledger=True)

    # Save outputs inside an 'output' folder right next to this script
    out_dir = Path(__file__).resolve().parent / "output"
    out_dir.mkdir(parents=True, exist_ok=True)

    csv_path = out_dir / "aarav_m0_m24_ledger.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(res_base["ledger"][0].keys()))
        writer.writeheader()
        writer.writerows(res_base["ledger"])

    audit = build_consent_audit_card(base, res_base)
    json_path = out_dir / "aarav_consent_audit_sample.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(audit, f, indent=2)

    print("=== BASE RUN ===")
    print(
        f"Target: ₹{res_base['target']:,.2f} | "
        f"Final: ₹{res_base['final_corpus']:,.2f} | "
        f"Shortfall: ₹{res_base['shortfall']:,.2f}"
    )
    print(f"Saved CSV ledger: {csv_path} ({len(res_base['ledger'])} rows)")
    print(f"Saved JSON audit: {json_path}")


if __name__ == "__main__":
    main()
