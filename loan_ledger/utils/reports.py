"""Small helpers shared by LoanLedger's script reports."""

from frappe.utils import add_days, getdate, nowdate

GROUPS = {
	"Product": "l.product",
	"Branch": "l.branch",
	"Loan Officer": "l.loan_officer",
	"Class": "l.classification",
	"Lending Group": "l.lending_group",
	"Interest Method": "l.interest_method",
	"Company": "l.company",
}
LOAN_FILTERS = {
	"company": "l.company",
	"product": "l.product",
	"branch": "l.branch",
	"loan_officer": "l.loan_officer",
}


def conditions(filters, mapping: dict) -> tuple[str, dict]:
	"""SQL conditions and values for the filters that are set ({filter: column})."""
	parts, values = [], {}
	for key, column in mapping.items():
		value = filters.get(key)
		if value in (None, ""):
			continue
		parts.append(f"{column} = %({key})s")
		values[key] = value
	return "".join(f" and {p}" for p in parts), values


def group_column(filters, default: str = "Product") -> tuple[str, str]:
	label = filters.get("group_by") or default
	return label, GROUPS.get(label, GROUPS[default])


def period(filters, days: int = 30):
	to_date = getdate(filters.get("to_date") or nowdate())
	from_date = getdate(filters.get("from_date") or add_days(to_date, -days))
	if from_date > to_date:
		from_date, to_date = to_date, from_date
	return from_date, to_date


def pct(part, whole, digits: int = 1):
	return round(part / whole * 100, digits) if whole else None
