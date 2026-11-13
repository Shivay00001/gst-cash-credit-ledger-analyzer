#!/usr/bin/env python3
"""GST Cash vs Credit Ledger Analyzer — 270 item #7.

Rules (CGST Act, 2017 + CGST Rules; verify on gst.gov.in / with a CA):
- Two ledgers on the GST portal: the electronic cash ledger
  (money deposited, used to pay tax/interest/penalty/fee) and the
  electronic credit ledger (ITC available).
- ITC utilisation order (Sec 49(5) + Rule 88A): IGST credit is
  used first against IGST, then CGST, then SGST; CGST credit
  against CGST then IGST; SGST credit against SGST then IGST.
  CGST credit can never pay SGST and SGST credit can never pay
  CGST (cross-utilisation of CGST/SGST is barred — Sec 49(5)).
- Interest, late fee and penalty can be paid ONLY in cash — never
  from the credit ledger (Sec 49(3)/(4)).
- A utilisation that exceeds the available ITC balance is
  impossible on the portal; this engine flags any entry that
  would take a head's credit balance negative.
- Cash outflow forecast = tax liability remaining after all
  available ITC is applied in the Rule 88A order, plus any
  interest/late fee entered (cash only).
"""
import datetime

HEADS = ("igst", "cgst", "sgst")


def _num(v, field):
    try:
        n = float(v)
    except (TypeError, ValueError):
        raise ValueError("%s must be a number" % field)
    if n < 0:
        raise ValueError("%s cannot be negative" % field)
    return round(n, 2)


def parse_inputs(payload):
    if not isinstance(payload, dict):
        raise ValueError("payload must be an object")
    liability = payload.get("liability") or {}
    if not isinstance(liability, dict):
        raise ValueError("liability must be an object")
    liab = {h: _num(liability.get(h, 0), "liability." + h) for h in HEADS}
    interest_fee = _num(payload.get("interest_late_fee", 0), "interest_late_fee")
    entries = payload.get("entries") or []
    if not isinstance(entries, list):
        raise ValueError("entries must be a list")
    out = []
    for i, e in enumerate(entries):
        if not isinstance(e, dict):
            raise ValueError("entries[%d] must be an object" % i)
        d = e.get("date")
        try:
            d = datetime.date.fromisoformat(str(d).strip())
        except (ValueError, AttributeError):
            raise ValueError("entries[%d].date must be YYYY-MM-DD" % i)
        head = str(e.get("head", "")).strip().lower()
        if head not in HEADS:
            raise ValueError("entries[%d].head must be igst/cgst/sgst" % i)
        kind = str(e.get("kind", "")).strip().lower()
        if kind not in ("credit", "debit"):
            raise ValueError("entries[%d].kind must be credit or debit" % i)
        ledger = str(e.get("ledger", "")).strip().lower()
        if ledger not in ("cash", "credit"):
            raise ValueError("entries[%d].ledger must be cash or credit" % i)
        out.append({
            "date": d, "party": str(e.get("party", "") or "")[:200],
            "head": head, "kind": kind, "ledger": ledger,
            "amount": _num(e.get("amount", 0), "entries[%d].amount" % i),
            "via": str(e.get("via", "") or "").strip().lower(),
        })
    return {"liability": liab, "interest_late_fee": interest_fee,
            "entries": out}


def _utilise(liability, credit):
    """Rule 88A order. Returns (remaining_liability, itc_used, cash_needed)."""
    rem = dict(liability)
    avail = dict(credit)
    used = {h: 0.0 for h in HEADS}
    for head in ("igst", "cgst", "sgst"):  # IGST credit order
        take = min(avail["igst"], rem[head])
        avail["igst"] -= take
        used["igst"] += take
        rem[head] -= take
    for head in ("cgst", "igst"):  # CGST credit order
        take = min(avail["cgst"], rem[head])
        avail["cgst"] -= take
        used["cgst"] += take
        rem[head] -= take
    for head in ("sgst", "igst"):  # SGST credit order
        take = min(avail["sgst"], rem[head])
        avail["sgst"] -= take
        used["sgst"] += take
        rem[head] -= take
    return ({h: round(v, 2) for h, v in rem.items()},
            {h: round(v, 2) for h, v in used.items()},
            {h: round(v, 2) for h, v in avail.items()})


def build(inp):
    credit_bal = {h: 0.0 for h in HEADS}
    cash_bal = {h: 0.0 for h in HEADS}
    cash_in = cash_out = 0.0
    rows = []
    flags = []
    for e in inp["entries"]:
        bal = credit_bal if e["ledger"] == "credit" else cash_bal
        before = bal[e["head"]]
        if e["kind"] == "credit":
            bal[e["head"]] = round(before + e["amount"], 2)
            if e["ledger"] == "cash":
                cash_in += e["amount"]
            note = ""
        else:
            after = round(before - e["amount"], 2)
            if e["ledger"] == "credit" and after < 0:
                flags.append(
                    "%s: %s %s debit of Rs %.2f exceeds %s credit balance "
                    "Rs %.2f — negative ITC balance is not possible "
                    "(portal would reject it)"
                    % (e["date"].isoformat(), e["party"] or "entry",
                       e["head"].upper(), e["amount"], e["head"].upper(), before))
                note = "NEGATIVE ITC ATTEMPT — blocked"
            else:
                note = ""
            bal[e["head"]] = after
            if e["ledger"] == "cash":
                cash_out += e["amount"]
        rows.append({**{k: (v.isoformat() if isinstance(v, datetime.date) else v)
                        for k, v in e.items()},
                     "balance_after": bal[e["head"]], "note": note})
    remaining, used, leftover = _utilise(inp["liability"], credit_bal)
    cash_needed = round(sum(remaining.values()) + inp["interest_late_fee"], 2)
    return {
        "title": "GST cash vs credit ledger analysis",
        "entries": rows,
        "credit_ledger_balance": {h: round(v, 2) for h, v in credit_bal.items()},
        "cash_ledger_balance": {h: round(v, 2) for h, v in cash_bal.items()},
        "cash_deposited": round(cash_in, 2),
        "cash_used": round(cash_out, 2),
        "liability": inp["liability"],
        "itc_used_rule88a": used,
        "itc_leftover": leftover,
        "liability_remaining_after_itc": remaining,
        "interest_late_fee_cash_only": inp["interest_late_fee"],
        "cash_outflow_forecast": cash_needed,
        "flags": flags,
        "rules": [
            "Rule 88A order: IGST credit -> IGST, CGST, SGST; CGST credit "
            "-> CGST, IGST; SGST credit -> SGST, IGST.",
            "CGST credit can never pay SGST and SGST credit can never pay "
            "CGST (Sec 49(5)).",
            "Interest, late fee and penalty are payable ONLY in cash, "
            "never from the credit ledger (Sec 49(3)/(4)).",
            "A debit that would take a credit-ledger head below zero is "
            "flagged — the portal rejects negative ITC balances.",
        ],
    }


def export_text(result, fmt):
    lines = []
    c, k = result["credit_ledger_balance"], result["cash_ledger_balance"]
    if fmt == "md":
        lines.append("# " + result["title"])
        lines.append("")
        lines.append("Credit ledger (ITC): IGST Rs %.2f, CGST Rs %.2f, SGST Rs %.2f"
                     % (c["igst"], c["cgst"], c["sgst"]))
        lines.append("Cash ledger: IGST Rs %.2f, CGST Rs %.2f, SGST Rs %.2f"
                     % (k["igst"], k["cgst"], k["sgst"]))
        lines.append("ITC used (Rule 88A): IGST Rs %.2f, CGST Rs %.2f, SGST Rs %.2f"
                     % (result["itc_used_rule88a"]["igst"],
                        result["itc_used_rule88a"]["cgst"],
                        result["itc_used_rule88a"]["sgst"]))
        lines.append("Liability remaining after ITC: Rs %.2f"
                     % sum(result["liability_remaining_after_itc"].values()))
        lines.append("**Cash outflow forecast: Rs %.2f** (incl. interest/late fee Rs %.2f, cash only)"
                     % (result["cash_outflow_forecast"],
                        result["interest_late_fee_cash_only"]))
        lines.append("")
        for f in result["flags"]:
            lines.append("- FLAG: " + f)
        for r in result["rules"]:
            lines.append("- " + r)
    else:
        lines.append(result["title"])
        lines.append("Credit ledger total: Rs %.2f" % sum(c.values()))
        lines.append("Cash ledger total: Rs %.2f" % sum(k.values()))
        lines.append("Cash outflow forecast: Rs %.2f" % result["cash_outflow_forecast"])
        for f in result["flags"]:
            lines.append("FLAG: " + f)
    return "\n".join(lines) + "\n"
