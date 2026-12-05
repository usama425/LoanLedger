"""Credit scorecards. Pure Python, so the rules are unit-tested on their own.

A scorecard is a list of bands: (factor, from, to, points). For each factor the first band that contains the
applicant's value gives its points; a band can instead apply when the value is unknown (a new borrower has no
repayment history), and a band can be a knockout that declines the application whatever the total. The score is
the points as a share of the best possible points, so scorecards of any size compare on the same 0-100 scale.
"""

FACTORS = {
	"age": "Age (years)",
	"monthly_income": "Monthly income",
	"debt_to_income": "Debt-to-income ratio (%)",
	"employment_years": "Years in business or employment",
	"active_loans": "Active loans with us",
	"on_time_share": "Instalments paid on time (%)",
	"worst_dpd": "Worst days past due on past loans",
	"collateral_cover": "Collateral cover (%)",
	"guarantors": "Guarantors",
	"bureau_score": "Credit bureau score",
	"group_member": "Member of a lending group (1/0)",
	"kyc_verified": "Identity verified (1/0)",
}
GRADES = ((80, "A"), (65, "B"), (50, "C"), (35, "D"), (0, "E"))


def _num(value):
	if value in (None, ""):
		return None
	try:
		return float(value)
	except (TypeError, ValueError):
		return None


def _in_band(value: float, low, high) -> bool:
	low, high = _num(low), _num(high)
	return (low is None or value >= low) and (high is None or value <= high)


def grade(percent: float | None) -> str | None:
	if percent is None:
		return None
	return next(g for floor, g in GRADES if percent >= floor)


def score(values: dict, rules: list[dict], approve_at: float = 70, refer_at: float = 50) -> dict:
	"""values: {factor: number or None}. rules: [{"factor", "from_value", "to_value", "points", "knockout",
	"when_missing", "label"}], in the order they should be tried.
	Returns {"points", "max_points", "percent", "grade", "decision", "knockouts", "lines"}."""
	factors: dict[str, list[dict]] = {}
	for r in rules:
		factors.setdefault(r["factor"], []).append(r)
	lines, knockouts, points, best = [], [], 0.0, 0.0
	for factor, bands in factors.items():
		value = _num(values.get(factor))
		best += max([_num(b.get("points")) or 0.0 for b in bands] + [0.0])
		if value is None:
			hit = next((b for b in bands if b.get("when_missing")), None)
		else:
			hit = next(
				(
					b
					for b in bands
					if not b.get("when_missing") and _in_band(value, b.get("from_value"), b.get("to_value"))
				),
				None,
			)
		got = (_num(hit.get("points")) or 0.0) if hit else 0.0
		points += got
		knockout = bool(hit and hit.get("knockout"))
		if knockout:
			knockouts.append(FACTORS.get(factor, factor))
		lines.append(
			{
				"factor": factor,
				"label": FACTORS.get(factor, factor),
				"value": value,
				"band": (hit.get("label") or _band_text(hit))
				if hit
				else ("unknown" if value is None else "no band"),
				"points": got,
				"knockout": 1 if knockout else 0,
			}
		)
	percent = round(max(points, 0.0) / best * 100, 2) if best > 0 else 0.0
	if knockouts:
		decision = "Decline"
	elif percent >= float(approve_at):
		decision = "Approve"
	elif percent >= float(refer_at):
		decision = "Refer"
	else:
		decision = "Decline"
	return {
		"points": round(points, 2),
		"max_points": round(best, 2),
		"percent": percent,
		"grade": grade(percent),
		"decision": decision,
		"knockouts": knockouts,
		"lines": lines,
	}


def _band_text(band: dict) -> str:
	if band.get("when_missing"):
		return "unknown"
	low, high = _num(band.get("from_value")), _num(band.get("to_value"))
	fmt = lambda v: f"{v:g}"  # noqa: E731
	if low is None and high is None:
		return "any"
	if low is None:
		return f"up to {fmt(high)}"
	if high is None:
		return f"{fmt(low)} or more"
	return f"{fmt(low)} to {fmt(high)}"
