// Shared desk helpers for LoanLedger.
frappe.provide("loan_ledger");

loan_ledger.COLORS = {
	Draft: "gray",
	Submitted: "blue",
	"Under Appraisal": "orange",
	Approved: "green",
	Rejected: "red",
	Withdrawn: "gray",
	"Loan Created": "purple",
	Sanctioned: "blue",
	Active: "green",
	Closed: "gray",
	"Written Off": "red",
	Cancelled: "gray",
	Upcoming: "gray",
	Due: "orange",
	"Partly Paid": "blue",
	Overdue: "red",
	"Penalty Due": "yellow",
	Paid: "green",
	Approve: "green",
	Refer: "orange",
	Decline: "red",
	Pending: "yellow",
	Verified: "green",
	Blacklisted: "red",
	Inactive: "gray",
	Available: "green",
	Pledged: "blue",
	Released: "gray",
	Repossessed: "red",
	Open: "orange",
	Kept: "green",
	Broken: "red",
	Standard: "green",
	Watch: "orange",
	Substandard: "red",
	Doubtful: "red",
	Loss: "red",
	A: "green",
	B: "blue",
	C: "orange",
	D: "red",
	E: "red",
};

loan_ledger.e = (value) => frappe.utils.escape_html(value == null ? "" : String(value));

loan_ledger.pill = (text, color) => {
	const c = color || loan_ledger.COLORS[text] || "gray";
	return `<span class="indicator-pill ${c}">${loan_ledger.e(__(text || ""))}</span>`;
};

loan_ledger.indicator = (status, field = "status") => [__(status), loan_ledger.COLORS[status] || "gray", `${field},=,${status}`];

loan_ledger.link = (doctype, name, label) =>
	`<a href="/desk/${frappe.router.slug(doctype)}/${encodeURIComponent(name)}">${loan_ledger.e(label || name)}</a>`;

loan_ledger.money = (value, currency) => format_currency(flt(value), currency);

loan_ledger.pct = (value) => (value == null ? "—" : `${flt(value, 2)}%`);

loan_ledger.call = (method, args, opts = {}) =>
	frappe
		.call(Object.assign({ method: method.includes(".") ? method : `loan_ledger.api.${method}`, args: args || {} }, opts))
		.then((r) => r && r.message);

loan_ledger.print_url = (doctype, name, format) =>
	`/printview?doctype=${encodeURIComponent(doctype)}&name=${encodeURIComponent(name)}&format=${encodeURIComponent(format)}&trigger_print=1`;

// A schedule as an HTML table (calculator, application and restructuring previews)
loan_ledger.schedule_table = (rows, currency, limit = 400) => {
	const head = [__("No"), __("Due Date"), __("Principal"), __("Interest"), __("Instalment"), __("Balance")]
		.map((h, i) => `<th class="${i > 1 ? "text-right" : ""}">${h}</th>`)
		.join("");
	const body = (rows || [])
		.slice(0, limit)
		.map(
			(r) => `<tr><td>${cint(r.instalment)}</td><td>${frappe.datetime.str_to_user(r.due_date)}</td>
			<td class="text-right">${loan_ledger.money(r.principal, currency)}</td>
			<td class="text-right">${loan_ledger.money(r.interest, currency)}</td>
			<td class="text-right"><b>${loan_ledger.money(r.total, currency)}</b></td>
			<td class="text-right">${loan_ledger.money(r.closing_balance, currency)}</td></tr>`
		)
		.join("");
	return `<div class="ll-scroll"><table class="table table-sm table-bordered ll-schedule"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`;
};

loan_ledger.cost_summary = (data, currency) => `
	<div class="ll-kpis ll-kpis--small">
		<div class="ll-kpi"><span class="ll-kpi__value">${loan_ledger.money(data.rows && data.rows.length ? Math.max(...data.rows.map((r) => r.total)) : 0, currency)}</span><span class="ll-kpi__label">${__("Largest instalment")}</span></div>
		<div class="ll-kpi"><span class="ll-kpi__value">${loan_ledger.money(data.interest, currency)}</span><span class="ll-kpi__label">${__("Total interest")}</span></div>
		<div class="ll-kpi"><span class="ll-kpi__value">${loan_ledger.money(data.total, currency)}</span><span class="ll-kpi__label">${__("Total repaid")}</span></div>
		<div class="ll-kpi"><span class="ll-kpi__value">${loan_ledger.pct(data.apr)}</span><span class="ll-kpi__label">${__("APR")}</span></div>
		<div class="ll-kpi"><span class="ll-kpi__value">${loan_ledger.pct(data.effective_rate)}</span><span class="ll-kpi__label">${__("Effective annual rate")}</span></div>
	</div>`;

// live pop-ups from the server (loan_ledger.utils.notify.notify)
$(document).on("app_ready", () => {
	if (!frappe.realtime || loan_ledger._listening) return;
	loan_ledger._listening = true;
	frappe.realtime.on("lend_alert", (data) => {
		frappe.show_alert({ message: loan_ledger.e(data.subject), indicator: "blue" }, 8);
	});
});
