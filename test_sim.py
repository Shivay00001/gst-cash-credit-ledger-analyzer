#!/usr/bin/env python3
"""Sim tests for gst-cash-credit-ledger-analyzer (no server, no LLM).

Run: python3 test_sim.py
"""
import sys

import gst_cash_credit_ledger_analyzer as E

PASSED = 0
FAILED = []


def check(name, cond, extra=""):
    global PASSED
    if cond:
        PASSED += 1
    else:
        FAILED.append("%s %s" % (name, extra))


def ent(date="2026-11-10", party="x", head="igst", kind="credit",
        ledger="credit", amount=0):
    return {"date": date, "party": party, "head": head, "kind": kind,
            "ledger": ledger, "amount": amount}


def base(**kw):
    p = {"liability": {"igst": 50000, "cgst": 30000, "sgst": 30000},
         "interest_late_fee": 0, "entries": []}
    p.update(kw)
    return p


def main():
    # (a) no entries: cash outflow = full liability 110000
    r = E.build(E.parse_inputs(base()))
    check("a: outflow 110000", r["cash_outflow_forecast"] == 110000.0,
          str(r["cash_outflow_forecast"]))
    check("a: ITC used 0", r["itc_used_rule88a"] == {"igst": 0.0, "cgst": 0.0, "sgst": 0.0})
    # (b) IGST ITC 110000 covers everything (Rule 88A order)
    r = E.build(E.parse_inputs(base(entries=[
        ent(head="igst", amount=110000)])))
    check("b: outflow 0", r["cash_outflow_forecast"] == 0.0,
          str(r["cash_outflow_forecast"]))
    check("b: IGST ITC used 110000", r["itc_used_rule88a"]["igst"] == 110000.0)
    # (c) CGST ITC cannot pay SGST: liability SGST 30000 only, CGST ITC 30000
    r = E.build(E.parse_inputs(base(
        liability={"igst": 0, "cgst": 0, "sgst": 30000},
        entries=[ent(head="cgst", amount=30000)])))
    check("c: CGST ITC cannot pay SGST, outflow 30000",
          r["cash_outflow_forecast"] == 30000.0, str(r["cash_outflow_forecast"]))
    check("c: CGST ITC leftover 30000", r["itc_leftover"]["cgst"] == 30000.0)
    # (d) SGST ITC cannot pay CGST
    r = E.build(E.parse_inputs(base(
        liability={"igst": 0, "cgst": 30000, "sgst": 0},
        entries=[ent(head="sgst", amount=30000)])))
    check("d: SGST ITC cannot pay CGST, outflow 30000",
          r["cash_outflow_forecast"] == 30000.0, str(r["cash_outflow_forecast"]))
    # (e) CGST ITC pays IGST: liability IGST 30000, CGST ITC 30000
    r = E.build(E.parse_inputs(base(
        liability={"igst": 30000, "cgst": 0, "sgst": 0},
        entries=[ent(head="cgst", amount=30000)])))
    check("e: CGST ITC pays IGST, outflow 0",
          r["cash_outflow_forecast"] == 0.0, str(r["cash_outflow_forecast"]))
    # (f) negative ITC attempt flagged: debit 50000 with balance 20000
    r = E.build(E.parse_inputs(base(entries=[
        ent(head="igst", amount=20000),
        ent(head="igst", kind="debit", amount=50000)])))
    check("f: negative flag raised", len(r["flags"]) == 1, str(r["flags"]))
    check("f: flag mentions negative", "negative" in r["flags"][0].lower())
    check("f: balance goes -30000 recorded", r["credit_ledger_balance"]["igst"] == -30000.0,
          str(r["credit_ledger_balance"]))
    # (g) interest/late fee is cash-only and adds to outflow
    r = E.build(E.parse_inputs(base(interest_late_fee=5000, entries=[
        ent(head="igst", amount=110000)])))
    check("g: outflow = fee 5000 only", r["cash_outflow_forecast"] == 5000.0,
          str(r["cash_outflow_forecast"]))
    # (h) cash ledger balances tracked separately
    r = E.build(E.parse_inputs(base(entries=[
        ent(head="cgst", kind="credit", ledger="cash", amount=40000),
        ent(head="cgst", kind="debit", ledger="cash", amount=15000)])))
    check("h: cash CGST balance 25000", r["cash_ledger_balance"]["cgst"] == 25000.0,
          str(r["cash_ledger_balance"]))
    check("h: cash deposited 40000", r["cash_deposited"] == 40000.0)
    check("h: cash used 15000", r["cash_used"] == 15000.0)
    # (i) partial ITC: IGST ITC 50000 vs IGST liability 50000 -> CGST/SGST cash
    r = E.build(E.parse_inputs(base(entries=[ent(head="igst", amount=50000)])))
    check("i: outflow 60000", r["cash_outflow_forecast"] == 60000.0,
          str(r["cash_outflow_forecast"]))
    check("i: remaining CGST 30000", r["liability_remaining_after_itc"]["cgst"] == 30000.0)
    # (j) zero liability, zero entries -> outflow 0
    r = E.build(E.parse_inputs(base(
        liability={"igst": 0, "cgst": 0, "sgst": 0})))
    check("j: outflow 0", r["cash_outflow_forecast"] == 0.0)
    # (k) validation
    for bad, why in [
            (base(entries=[ent(head="vat")]), "bad head"),
            (base(entries=[ent(kind="spend")]), "bad kind"),
            (base(entries=[ent(ledger="bank")]), "bad ledger"),
            (base(entries=[ent(amount=-5)]), "negative amount"),
            (base(entries=[ent(date="10-11-2026")]), "bad date"),
            ("not a dict", "non-dict payload"),
    ]:
        try:
            E.parse_inputs(bad)
            check("reject: " + why, False, "no ValueError")
        except ValueError:
            check("reject: " + why, True)
    md = E.export_text(r, "md")
    check("export md has Cash outflow", "Cash outflow" in md)
    check("export mentions Rule 88A", "88A" in md)

    print("%d passed, %d failed" % (PASSED, len(FAILED)))
    for f in FAILED:
        print("FAIL:", f)
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
