frappe.ui.form.on("Lend Loan", {
	setup(frm) {
		frm.set_query("product", () => ({ filters: { is_active: 1 } }));
		frm.set_query("borrower", () => ({ filters: { status: "Active" } }));
		frm.set_query("collateral", "collateral", () => ({ filters: { status: "Available", borrower: frm.doc.borrower } }));
		const leaf = (root_type) => () => ({ filters: { company: frm.doc.company, is_group: 0, root_type } });
		frm.set_query("loan_account", leaf("Asset"));
		frm.set_query("interest_receivable_account", leaf("Asset"));
		["interest_income_account", "penalty_income_account", "fee_income_account"].forEach((f) => frm.set_query(f, leaf("Income")));
	},
	refresh(frm) {
		frm.trigger("buttons");
		frm.trigger("position");
		// the schedule is worked out from the terms
		frm.set_df_property("schedule", "cannot_add_rows", true);
		frm.set_df_property("schedule", "cannot_delete_rows", true);
	},
	buttons(frm) {
		if (frm.doc.docstatus !== 1) return;
		const status = frm.doc.status;
		const make = (doctype, extra) => frappe.new_doc(doctype, Object.assign({ loan: frm.doc.name }, extra || {}));
		if (status === "Sanctioned") {
			frm.add_custom_button(__("Disburse"), () => make("Lend Disbursement")).addClass("btn-primary");
		}
		if (status === "Active" || status === "Written Off") {
			frm.add_custom_button(__("Record a Payment"), () => make("Lend Repayment", { amount: frm.doc.total_due || frm.doc.next_due_amount })).addClass("btn-primary");
		}
		if (status === "Active") {
			frm.add_custom_button(__("Settlement Figure"), () => frm.trigger("settlement"));
			frm.add_custom_button(__("Log an Action"), () => make("Lend Collection Action"), __("Collections"));
			frm.add_custom_button(__("Actions Taken"), () => frappe.set_route("List", "Lend Collection Action", { loan: frm.doc.name }), __("Collections"));
			frm.add_custom_button(__("Demand Notice"), () => window.open(loan_ledger.print_url(frm.doctype, frm.doc.name, "Lend Demand Notice")), __("Collections"));
			frm.add_custom_button(__("Waive Penalty"), () => make("Lend Penalty Waiver", { amount: frm.doc.penalty_due }), __("Change"));
			frm.add_custom_button(__("Restructure"), () => make("Lend Restructure"), __("Change"));
			frm.add_custom_button(__("Write Off"), () => make("Lend Write Off"), __("Change"));
			frm.add_custom_button(__("Update Figures"), () =>
				loan_ledger.call("refresh_loan", { loan: frm.doc.name }, { freeze: true }).then(() => frm.reload_doc())
			, __("Change"));
		}
		frm.add_custom_button(__("Statement"), () => window.open(loan_ledger.print_url(frm.doctype, frm.doc.name, "Lend Loan Statement")), __("Print"));
		frm.add_custom_button(__("Repayment Schedule"), () => window.open(loan_ledger.print_url(frm.doctype, frm.doc.name, "Lend Repayment Schedule")), __("Print"));
		if (status === "Closed") {
			frm.add_custom_button(__("No Dues Certificate"), () => window.open(loan_ledger.print_url(frm.doctype, frm.doc.name, "Lend No Dues Certificate")), __("Print"));
		}
		frm.add_custom_button(__("Journal Entries"), () => frappe.set_route("List", "Journal Entry", { lend_loan: frm.doc.name }), __("View"));
		frm.add_custom_button(__("Payments"), () => frappe.set_route("List", "Lend Repayment", { loan: frm.doc.name }), __("View"));
	},
	position(frm) {
		const d = frm.doc;
		if (d.docstatus === 0) {
			if (d.schedule && d.schedule.length) {
				frm.dashboard.set_headline(__("{0} instalments of {1} · total interest {2} · APR {3}", [
					d.instalments, format_currency(d.instalment_amount, d.currency), format_currency(d.total_interest, d.currency), loan_ledger.pct(d.apr)]));
			}
			return;
		}
		const cls = d.classification ? loan_ledger.pill(d.classification, d.is_npa ? "red" : loan_ledger.COLORS[d.classification]) : "";
		frm.dashboard.set_headline(`${loan_ledger.pill(d.status)} ${cls}
			${cint(d.days_past_due) ? `<span class="text-danger">${__("{0} days past due", [d.days_past_due])}</span>` : ""}`);
		if (!["Active", "Closed", "Written Off"].includes(d.status)) return;
		const box = (label, value, cls = "") => `<div class="${cls}"><span class="text-muted">${label}</span><b>${value}</b></div>`;
		const html = `<div class="ll-position">
			${box(__("Principal outstanding"), format_currency(d.principal_outstanding, d.currency))}
			${box(__("Due now"), format_currency(d.total_due, d.currency), flt(d.overdue_amount) ? "bad" : "good")}
			${box(__("Overdue"), format_currency(d.overdue_amount, d.currency), flt(d.overdue_amount) ? "bad" : "")}
			${box(__("Penalty due"), format_currency(d.penalty_due, d.currency), flt(d.penalty_due) ? "bad" : "")}
			${box(__("Next instalment"), d.next_due_date ? `${format_currency(d.next_due_amount, d.currency)} · ${frappe.datetime.str_to_user(d.next_due_date)}` : "—")}
			${box(__("Paid so far"), format_currency(d.total_paid, d.currency), "good")}
		</div>`;
		frm.dashboard.add_section(html, __("Position"));
		frm.dashboard.show();
	},
	settlement(frm) {
		frappe.prompt({ fieldname: "on", fieldtype: "Date", label: __("Settle On"), default: frappe.datetime.get_today(), reqd: 1 }, (v) =>
			loan_ledger.call("loan_position", { loan: frm.doc.name, on: v.on }).then((r) => {
				const q = r.settlement || {};
				const line = (label, value) => `<tr><td>${label}</td><td class="text-right">${format_currency(value, frm.doc.currency)}</td></tr>`;
				frappe.msgprint({
					title: __("Settlement on {0}", [frappe.datetime.str_to_user(v.on)]),
					message: `<table class="table table-sm">
						${line(__("Overdue principal"), q.arrears_principal)}${line(__("Overdue interest"), q.arrears_interest)}
						${line(__("Penalty"), q.penalty)}${line(__("Principal not yet due"), q.future_principal)}
						${line(__("Interest for the days since the last due date"), q.broken_period_interest)}
						${line(__("Prepayment fee"), q.prepayment_fee)}
						<tr><th>${__("To settle")}</th><th class="text-right">${format_currency(q.total, frm.doc.currency)}</th></tr></table>
						<p class="text-muted">${__("Interest of the instalments not yet due is not charged.")}</p>`,
					primary_action: {
						label: __("Record the Settlement"),
						action: () => frappe.new_doc("Lend Repayment", { loan: frm.doc.name, repayment_type: "Full Settlement", posting_date: v.on, amount: q.total }),
					},
				});
			})
		, __("Settlement Figure"));
	},
});

