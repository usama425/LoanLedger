// waits for the user to stop typing before asking the server how a payment would be applied
let preview_timer = null;

frappe.ui.form.on("Lend Repayment", {
	setup(frm) {
		frm.set_query("loan", () => ({ filters: { docstatus: 1, status: ["in", ["Active", "Written Off"]] } }));
		frm.set_query("paid_to_account", () => ({ filters: { company: frm.doc.company, is_group: 0, account_type: ["in", ["Bank", "Cash"]] } }));
	},
	refresh(frm) {
		if (frm.doc.journal_entry) frm.add_custom_button(__("Journal Entry"), () => frappe.set_route("Form", "Journal Entry", frm.doc.journal_entry));
		if (frm.doc.docstatus === 1) frm.add_custom_button(__("Receipt"), () => window.open(loan_ledger.print_url(frm.doctype, frm.doc.name, "Lend Repayment Receipt")));
		if (frm.doc.docstatus === 0) frm.trigger("preview");
	},
	loan: (frm) => frm.trigger("preview"),
	amount: (frm) => frm.trigger("preview"),
	posting_date: (frm) => frm.trigger("preview"),
	repayment_type(frm) {
		if (frm.doc.repayment_type === "Full Settlement" && frm.doc.loan) {
			loan_ledger.call("loan_position", { loan: frm.doc.loan, on: frm.doc.posting_date }).then((r) => {
				if (r.settlement) frm.set_value("amount", r.settlement.total);
			});
		} else {
			frm.trigger("preview");
		}
	},
	preview(frm) {
		const d = frm.doc;
		if (d.docstatus !== 0 || !d.loan || !flt(d.amount)) return;
		clearTimeout(preview_timer);
		preview_timer = setTimeout(() => {
			frappe.call({
				method: "loan_ledger.api.repayment_preview",
				args: { loan: d.loan, amount: d.amount, posting_date: d.posting_date, repayment_type: d.repayment_type },
				error_handlers: {},
				callback(r) {
					const p = r.message;
					if (!p) return;
					const sum = (k) => p.allocations.reduce((a, x) => a + flt(x[k]), 0);
					const parts = [
						[__("Penalty"), sum("penalty")],
						[__("Interest"), sum("interest")],
						[__("Principal"), sum("principal") + flt(p.prepaid_principal)],
						[__("Interest since the last due date"), p.broken_period_interest],
						[__("Prepayment fee"), p.prepayment_fee],
						[__("Recovery after write-off"), p.recovery],
					].filter((x) => flt(x[1]));
					frm.dashboard.set_headline(__("Applied to: {0}", [parts.map((x) => `${x[0]} ${format_currency(x[1], d.currency)}`).join(" · ")]));
				},
			});
		}, 400);
	},
});
