frappe.ui.form.on("Lend Collection Action", {
	setup(frm) {
		frm.set_query("loan", () => ({ filters: { docstatus: 1, status: "Active" } }));
	},
	refresh(frm) {
		if (frm.doc.promise_status) frm.dashboard.set_headline(loan_ledger.pill(__("Promise {0}", [__(frm.doc.promise_status)]), loan_ledger.COLORS[frm.doc.promise_status]));
	},
	action_type(frm) {
		if (frm.doc.action_type === "Promise to Pay") frm.set_value("outcome", "Promised to Pay");
	},
});
