"""LoanLedger's lending math. Pure Python (no Frappe), so every rule is unit-tested on its own.

- Schedules: flat rate, reducing balance with equal instalments (EMI), reducing balance with equal principal,
  and interest-only (bullet); optional interest-only grace instalments; due dates moved off holidays.
- The true cost: APR and effective annual rate from the cash flows (IRR), fees included.
- Payments: allocation over the dues in a chosen order; foreclosure quotes with broken-period interest.
- Arrears: days past due, daily penalties, asset classification (NPA) with the "upgrade only when every arrear is
  paid" rule, and provisioning.
- Affordability: debt-to-income, the largest affordable loan, and portfolio measures (PAR, collection rate).
"""

import calendar
import math
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

FREQUENCIES = {"Weekly": 52, "Fortnightly": 26, "Monthly": 12, "Quarterly": 4, "Half-Yearly": 2, "Yearly": 1}
FLAT = "Flat"
EMI = "Reducing Balance (EMI)"
EQUAL_PRINCIPAL = "Reducing Balance (Equal Principal)"
BULLET = "Interest Only (Bullet)"
METHODS = (FLAT, EMI, EQUAL_PRINCIPAL, BULLET)
ORDERS = ("Penalty, Interest, Principal", "Interest, Principal, Penalty", "Instalment by Instalment")


def money(value, precision: int = 2) -> float:
	"""Round half up, like a cashier (Python's round() rounds half to even)."""
	if value is None:
		return 0.0
	quantum = Decimal(1).scaleb(-precision)
	return float(Decimal(str(value)).quantize(quantum, rounding=ROUND_HALF_UP))


def _f(value) -> float:
	try:
		return float(value or 0)
	except (TypeError, ValueError):
		return 0.0


# ---------------------------------------------------------------- rates and dates
def periods_per_year(frequency: str) -> int:
	if frequency not in FREQUENCIES:
		raise ValueError(f"Unknown repayment frequency {frequency!r}")
	return FREQUENCIES[frequency]


def periodic_rate(annual_rate: float, frequency: str) -> float:
	return _f(annual_rate) / 100 / periods_per_year(frequency)


def add_months(d: date, months: int, anchor_day: int | None = None) -> date:
	"""Calendar months later, keeping the anchor day where the month has it (31 Jan -> 28 Feb -> 31 Mar)."""
	month_index = d.month - 1 + months
	year, month = d.year + month_index // 12, month_index % 12 + 1
	day = min(anchor_day or d.day, calendar.monthrange(year, month)[1])
	return date(year, month, day)


def add_periods(start: date, frequency: str, k: int, anchor_day: int | None = None) -> date:
	if frequency == "Weekly":
		return start + timedelta(days=7 * k)
	if frequency == "Fortnightly":
		return start + timedelta(days=14 * k)
	months = 12 // periods_per_year(frequency)
	return add_months(start, months * k, anchor_day)


def due_dates(first_due: date, frequency: str, n: int, holidays=None) -> list[date]:
	"""n due dates from the first one. A date on a holiday moves to the next working day; the next dates still
	follow the original calendar, so one holiday does not shift the whole schedule."""
	anchor = first_due.day
	dates = [add_periods(first_due, frequency, k, anchor) for k in range(n)]
	return [shift_off_holidays(d, holidays) for d in dates] if holidays else dates


def shift_off_holidays(d: date, holidays) -> date:
	holidays = set(holidays or ())
	for _ in range(60):
		if d not in holidays:
			return d
		d += timedelta(days=1)
	return d


# ---------------------------------------------------------------- schedules
def emi(principal: float, rate: float, n: int, precision: int = 2) -> float:
	"""The equal instalment repaying `principal` in n periods at the periodic `rate`."""
	if n <= 0:
		raise ValueError("The number of instalments must be positive")
	principal = _f(principal)
	if not rate:
		return money(principal / n, precision)
	factor = (1 + rate) ** n
	return money(principal * rate * factor / (factor - 1), precision)


def build_schedule(
	principal: float,
	annual_rate: float,
	n: int,
	method: str,
	frequency: str,
	first_due: date,
	grace: int = 0,
	precision: int = 2,
	holidays=None,
) -> list[dict]:
	"""The repayment schedule: one row per instalment with the opening balance, principal, interest, total and
	closing balance. The first `grace` instalments pay interest only. The last instalment absorbs rounding, so
	principal always adds up exactly to the loan and the balance closes at 0."""
	principal = money(principal, precision)
	if principal <= 0:
		raise ValueError("The loan amount must be positive")
	if method not in METHODS:
		raise ValueError(f"Unknown interest method {method!r}")
	n, grace = int(n), int(grace or 0)
	if n <= 0:
		raise ValueError("The number of instalments must be positive")
	if method == BULLET:
		grace = 0
	if not 0 <= grace < n:
		raise ValueError("The grace instalments must be fewer than the instalments")
	rate = periodic_rate(annual_rate, frequency)
	amortising = n - grace
	dates = due_dates(first_due, frequency, n, holidays)

	flat_interest = []
	if method == FLAT:
		total_interest = money(principal * _f(annual_rate) / 100 * n / periods_per_year(frequency), precision)
		each = money(total_interest / n, precision)
		flat_interest = [each] * (n - 1) + [money(total_interest - each * (n - 1), precision)]
	level = emi(principal, rate, amortising, precision) if method == EMI else 0.0
	equal_part = money(principal / amortising, precision)

	rows, balance = [], principal
	for k in range(n):
		last = k == n - 1
		if method == FLAT:
			interest = flat_interest[k]
		else:
			interest = money(balance * rate, precision)
		if k < grace or (method == BULLET and not last):
			part = 0.0
		elif last:
			part = balance
		elif method == EMI:
			part = min(money(level - interest, precision), balance)
		else:  # flat and equal principal
			part = min(equal_part, balance)
		part = max(part, 0.0)
		closing = money(balance - part, precision)
		rows.append(
			{
				"instalment": k + 1,
				"due_date": dates[k],
				"opening_balance": balance,
				"principal": money(part, precision),
				"interest": money(interest, precision),
				"total": money(part + interest, precision),
				"closing_balance": closing,
			}
		)
		balance = closing
	return rows


def totals(rows: list[dict]) -> dict:
	principal = money(sum(_f(r.get("principal")) for r in rows))
	interest = money(sum(_f(r.get("interest")) for r in rows))
	return {"principal": principal, "interest": interest, "total": money(principal + interest)}


def tenure_for_instalment(
	principal: float, annual_rate: float, method: str, frequency: str, instalment: float
) -> int:
	"""How many instalments of about `instalment` repay `principal` (for prepayments that shorten the loan)."""
	principal, instalment = _f(principal), _f(instalment)
	if principal <= 0:
		return 0
	if instalment <= 0:
		raise ValueError("The instalment must be positive")
	rate = periodic_rate(annual_rate, frequency)
	if method == EMI:
		if not rate:
			return max(1, math.ceil(principal / instalment - 1e-9))
		if instalment <= principal * rate:
			raise ValueError("The instalment does not cover the interest")
		return max(1, math.ceil(-math.log(1 - principal * rate / instalment) / math.log(1 + rate) - 1e-9))
	# flat and equal principal: `instalment` is the principal part
	return max(1, math.ceil(principal / instalment - 1e-9))


# ---------------------------------------------------------------- the true cost
def npv(rate: float, cashflows: list[float]) -> float:
	return sum(cf / (1 + rate) ** t for t, cf in enumerate(cashflows))


def irr(cashflows: list[float], low: float = -0.99, high: float = 10.0) -> float | None:
	"""The periodic internal rate of return (bisection: slow but it never diverges)."""
	if not cashflows or not any(c < 0 for c in cashflows) or not any(c > 0 for c in cashflows):
		return None
	f_low, f_high = npv(low, cashflows), npv(high, cashflows)
	if f_low * f_high > 0:
		return None
	for _ in range(200):
		mid = (low + high) / 2
		f_mid = npv(mid, cashflows)
		if abs(f_mid) < 1e-9:
			return mid
		if f_low * f_mid < 0:
			high = mid
		else:
			low, f_low = mid, f_mid
	return (low + high) / 2


def cost_of_credit(principal: float, rows: list[dict], frequency: str, fees: float = 0.0) -> dict:
	"""The borrower's real price: the APR (nominal annual rate of the cash flows) and the effective annual rate.
	Fees deducted at disbursement lower what the borrower actually receives, so they raise both."""
	received = _f(principal) - _f(fees)
	flows = [-received] + [_f(r.get("total")) for r in rows]
	rate = irr(flows)
	if rate is None:
		return {"apr": None, "effective_rate": None}
	ppy = periods_per_year(frequency)
	return {"apr": round(rate * ppy * 100, 4), "effective_rate": round(((1 + rate) ** ppy - 1) * 100, 4)}


# ---------------------------------------------------------------- dues and payments
def unpaid(row: dict) -> dict:
	"""What is still owed on one instalment, by component."""
	penalty = _f(row.get("penalty")) - _f(row.get("paid_penalty")) - _f(row.get("waived_penalty"))
	return {
		"principal": money(max(_f(row.get("principal")) - _f(row.get("paid_principal")), 0)),
		"interest": money(max(_f(row.get("interest")) - _f(row.get("paid_interest")), 0)),
		"penalty": money(max(penalty, 0)),
	}


def allocate(
	amount: float, dues: list[dict], order: str = ORDERS[0], precision: int = 2
) -> tuple[list[dict], float]:
	"""Spread a payment over the dues (oldest first). dues: [{"key", "penalty", "interest", "principal"}].
	Component orders pay that component on every instalment before the next component; "Instalment by
	Instalment" settles each instalment (penalty, interest, principal) before the next one.
	Returns ([{"key", "penalty", "interest", "principal"}] for the rows that got something, what is left)."""
	if order not in ORDERS:
		raise ValueError(f"Unknown allocation order {order!r}")
	left = money(amount, precision)
	if left < 0:
		raise ValueError("The amount can't be negative")
	got = {d["key"]: {"key": d["key"], "penalty": 0.0, "interest": 0.0, "principal": 0.0} for d in dues}
	owed = {
		d["key"]: {c: money(max(_f(d.get(c)), 0), precision) for c in ("penalty", "interest", "principal")}
		for d in dues
	}

	def take(key, component):
		nonlocal left
		share = min(left, owed[key][component])
		if share > 0:
			got[key][component] = money(got[key][component] + share, precision)
			owed[key][component] = money(owed[key][component] - share, precision)
			left = money(left - share, precision)

	if order == "Instalment by Instalment":
		for d in dues:
			for component in ("penalty", "interest", "principal"):
				take(d["key"], component)
	else:
		for component in [c.strip().lower() for c in order.split(",")]:
			for d in dues:
				take(d["key"], component)
	rows = [g for g in got.values() if g["penalty"] or g["interest"] or g["principal"]]
	return rows, left


def broken_period_interest(
	principal: float, annual_rate: float, start: date, end: date, precision: int = 2
) -> float:
	"""Interest for the days since the last due date (actual/365), charged when a loan is settled early."""
	days = (end - start).days
	if days <= 0 or _f(principal) <= 0:
		return 0.0
	return money(_f(principal) * _f(annual_rate) / 100 * days / 365, precision)


def foreclosure_quote(
	rows: list[dict],
	today: date,
	annual_rate: float,
	period_start: date,
	fee_percent: float = 0.0,
	precision: int = 2,
) -> dict:
	"""What settles the loan today: arrears on instalments already due, all the principal still owed, interest
	for the days since `period_start` (the last due date or the disbursement) on the principal not yet due, and
	the prepayment fee on that principal. Interest of future instalments is not charged."""
	arrears_interest = arrears_penalty = arrears_principal = future_principal = 0.0
	for r in rows:
		u = unpaid(r)
		if r["due_date"] <= today:
			arrears_interest += u["interest"]
			arrears_penalty += u["penalty"]
			arrears_principal += u["principal"]
		else:
			future_principal += u["principal"]
	broken = broken_period_interest(future_principal, annual_rate, period_start, today, precision)
	fee = money(future_principal * _f(fee_percent) / 100, precision)
	quote = {
		"arrears_principal": money(arrears_principal, precision),
		"arrears_interest": money(arrears_interest, precision),
		"penalty": money(arrears_penalty, precision),
		"future_principal": money(future_principal, precision),
		"broken_period_interest": broken,
		"prepayment_fee": fee,
	}
	quote["total"] = money(sum(quote.values()), precision)
	return quote


def row_status(row: dict, today: date, tolerance: float = 0.0) -> str:
	u = unpaid(row)
	if u["principal"] + u["interest"] <= tolerance:
		return "Paid" if u["penalty"] <= tolerance else "Penalty Due"
	if row["due_date"] < today:
		return "Overdue"
	if row["due_date"] == today:
		return "Due"
	paid = _f(row.get("paid_principal")) + _f(row.get("paid_interest"))
	return "Partly Paid" if paid > 0 else "Upcoming"


def position(rows: list[dict], today: date) -> dict:
	"""Outstanding, due and overdue amounts of a loan on a day."""
	out = {
		"principal_outstanding": 0.0,
		"interest_due": 0.0,
		"principal_due": 0.0,
		"penalty_due": 0.0,
		"overdue_amount": 0.0,
		"overdue_instalments": 0,
	}
	for r in rows:
		u = unpaid(r)
		out["principal_outstanding"] += u["principal"]
		if r["due_date"] <= today:
			out["interest_due"] += u["interest"]
			out["principal_due"] += u["principal"]
			out["penalty_due"] += u["penalty"]
		if r["due_date"] < today and u["principal"] + u["interest"] > 0:
			out["overdue_amount"] += u["principal"] + u["interest"]
			out["overdue_instalments"] += 1
	out = {k: (v if isinstance(v, int) else money(v)) for k, v in out.items()}
	out["total_due"] = money(out["interest_due"] + out["principal_due"] + out["penalty_due"])
	return out


# ---------------------------------------------------------------- arrears
def days_past_due(rows: list[dict], today: date, tolerance: float = 0.0) -> int:
	"""Days since the oldest instalment that is still unpaid (beyond `tolerance`) fell due."""
	oldest = None
	for r in rows:
		u = unpaid(r)
		if r["due_date"] < today and u["principal"] + u["interest"] > tolerance:
			oldest = r["due_date"] if oldest is None else min(oldest, r["due_date"])
	return (today - oldest).days if oldest else 0


def penalty_days(due: date, accrued_upto: date | None, today: date, grace_days: int = 0) -> int:
	"""Days of penalty still to charge on an instalment: every day after the due date plus the grace days, up to
	today, not counting days already charged."""
	start = due + timedelta(days=int(grace_days or 0))
	if accrued_upto and accrued_upto > start:
		start = accrued_upto
	return max((today - start).days, 0)


def penalty_for(base: float, annual_rate: float, days: int, precision: int = 2) -> float:
	if days <= 0 or _f(base) <= 0 or _f(annual_rate) <= 0:
		return 0.0
	return money(_f(base) * _f(annual_rate) / 100 * days / 365, precision)


def penalty_base(row: dict, basis: str) -> float:
	u = unpaid(row)
	return u["principal"] if basis == "Overdue Principal" else money(u["principal"] + u["interest"])


def classify(dpd: int, rules: list[dict], previous: str | None = None) -> dict:
	"""The asset class for `dpd` days past due. rules: [{"classification", "from_days", "is_npa",
	"provision_percent"}]; each bucket runs up to the next one's start. A non-performing loan goes back to a
	performing class only when every arrear is paid (dpd 0): paying part of the arrears is not enough."""
	if not rules:
		return {"classification": None, "is_npa": 0, "provision_percent": 0.0}
	ordered = sorted(rules, key=lambda r: int(r.get("from_days") or 0))
	match = ordered[0]
	for r in ordered:  # the bucket is the last one starting at or before dpd
		if dpd >= int(r.get("from_days") or 0):
			match = r
	prev = next((r for r in ordered if r["classification"] == previous), None)
	if prev and prev.get("is_npa") and not match.get("is_npa") and dpd > 0:
		match = prev
	return {
		"classification": match["classification"],
		"is_npa": 1 if match.get("is_npa") else 0,
		"provision_percent": _f(match.get("provision_percent")),
	}


def provision(
	outstanding: float, percent: float, security: float = 0.0, net_of_security: bool = False
) -> float:
	base = max(_f(outstanding) - (_f(security) if net_of_security else 0.0), 0.0)
	return money(base * _f(percent) / 100)


# ---------------------------------------------------------------- affordability and portfolio
def monthly_equivalent(amount: float, frequency: str) -> float:
	return money(_f(amount) * periods_per_year(frequency) / 12)


def debt_to_income(new_monthly: float, other_monthly_debt: float, monthly_income: float) -> float | None:
	if _f(monthly_income) <= 0:
		return None
	return round((_f(new_monthly) + _f(other_monthly_debt)) / _f(monthly_income) * 100, 2)


def max_affordable(capacity: float, annual_rate: float, n: int, frequency: str, method: str = EMI) -> float:
	"""The largest loan whose instalment fits `capacity` per period."""
	capacity, n = _f(capacity), int(n)
	if capacity <= 0 or n <= 0:
		return 0.0
	rate = periodic_rate(annual_rate, frequency)
	if method == FLAT:
		years = n / periods_per_year(frequency)
		return money(capacity * n / (1 + _f(annual_rate) / 100 * years))
	if method == BULLET:
		return money(capacity / rate) if rate else 0.0
	if method == EQUAL_PRINCIPAL:  # the first instalment is the largest
		return money(capacity / (1 / n + rate))
	if not rate:
		return money(capacity * n)
	return money(capacity * (1 - (1 + rate) ** -n) / rate)


def age(birth: date | None, today: date) -> int | None:
	if not birth:
		return None
	return today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))


def portfolio_at_risk(loans: list[dict], days: int) -> float:
	"""PAR(days): the share of the outstanding principal on loans more than `days` past due."""
	total = sum(_f(x.get("outstanding")) for x in loans)
	if total <= 0:
		return 0.0
	risky = sum(_f(x.get("outstanding")) for x in loans if int(x.get("dpd") or 0) > days)
	return round(risky / total * 100, 2)


def collection_rate(due: float, collected: float) -> float | None:
	if _f(due) <= 0:
		return None
	return round(min(_f(collected) / _f(due), 9.99) * 100, 2)


def on_time_share(paid_days_late: list[int], tolerance_days: int = 0) -> float | None:
	"""Share of paid instalments that were paid by their due date (plus the tolerance)."""
	if not paid_days_late:
		return None
	return round(sum(1 for d in paid_days_late if d <= tolerance_days) / len(paid_days_late) * 100, 2)
