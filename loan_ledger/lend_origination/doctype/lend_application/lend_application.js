frappe.ui.form.on("Lend Application", {
	setup(frm) {
		frm.set_query("product", () => ({ filters: { is_active: 1 } }));
		frm.set_query("borrower", () => ({ filters: { status: "Active" } }));
		frm.set_query("collateral", "collateral", () => ({ filters: { status: "Available" } }));
	},
	refresh(frm) {
		frm.trigger("buttons");
		frm.trigger("summary");
	},
	product(frm) {
		if (!frm.doc.product) return;
		frappe.db.get_value("Lend Product", frm.doc.product, ["repayment_frequency", "min_instalments"]).then(({ message }) => {
			if (!frm.doc.repayment_frequency) frm.set_value("repayment_frequency", message.repayment_frequency);
			if (!frm.doc.instalments) frm.set_value("instalments", message.min_instalments || 12);
		});
	},
	buttons(frm) {
		if (frm.is_new()) return;
		const act = (label, fn, group) => frm.add_custom_button(label, fn, group);
		const status = frm.doc.status;
		if (status === "Draft") {
			act(__("Submit for Appraisal"), () => loan_ledger.call("submit_application", { application: frm.doc.name }, { freeze: true }).then(() => frm.reload_doc())).addClass("btn-primary");
		}
		if (["Submitted", "Under Appraisal"].includes(status)) {
			act(__(frm.doc.scored_on ? "Score Again" : "Appraise"), () =>
				loan_ledger.call("appraise", { application: frm.doc.name }, { freeze: true }).then((r) => {
					frappe.show_alert({ message: __("Score {0}%: {1}", [r.percent, __(r.recommendation)]), indicator: loan_ledger.COLORS[r.recommendation] });
					frm.reload_doc();
				})
			);
			if (frm.doc.scored_on) {
				act(__("Approve"), () => frm.trigger("approve"), __("Decide")).addClass("btn-primary");
			}
			act(__("Reject"), () =>
				frappe.prompt({ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 }, (v) =>
					loan_ledger.call("decide_application", { application: frm.doc.name, decision: "Rejected", terms: { reason: v.reason } }, { freeze: true }).then(() => frm.reload_doc())
				, __("Reject the Application"), __("Reject")), __("Decide"));
		}
		if (["Draft", "Submitted", "Under Appraisal", "Approved"].includes(status)) {
			act(__("Withdraw"), () => frappe.confirm(__("Withdraw this application?"), () =>
				loan_ledger.call("decide_application", { application: frm.doc.name, decision: "Withdrawn" }).then(() => frm.reload_doc())
			), __("Decide"));
		}
		if (status === "Approved") {
			act(__("Create Loan"), () =>
				loan_ledger.call("make_loan", { application: frm.doc.name }, { freeze: true }).then((loan) => frappe.set_route("Form", "Lend Loan", loan))
			).addClass("btn-primary");
			act(__("Sanction Letter"), () => window.open(loan_ledger.print_url(frm.doctype, frm.doc.name, "Lend Sanction Letter")));
		}
		if (frm.doc.loan) act(__("Loan"), () => frappe.set_route("Form", "Lend Loan", frm.doc.loan));
		act(__("Schedule Preview"), () => frm.trigger("preview"));
	},
	summary(frm) {
		if (frm.is_new() || !flt(frm.doc.amount)) return;
		const bits = [];
		if (frm.doc.recommendation) {
			bits.push(loan_ledger.pill(__("{0} · score {1}% · grade {2}", [__(frm.doc.recommendation), flt(frm.doc.score, 1), frm.doc.risk_grade || "—"]), loan_ledger.COLORS[frm.doc.recommendation]));
		}
		bits.push(`<span class="text-muted">${__("Instalment about {0} a month, debt-to-income {1}%, largest affordable loan {2}", [
			format_currency(frm.doc.monthly_instalment, frm.doc.currency), flt(frm.doc.debt_to_income, 1), format_currency(frm.doc.max_affordable, frm.doc.currency)])}</span>`);
		frm.dashboard.set_headline(bits.join(" "));
	},
	approve(frm) {
		loan_ledger.call("approval_limit").then((limit) => {
			const d = new frappe.ui.Dialog({
				title: __("Approve the Application"),
				fields: [
					{ fieldname: "amount", fieldtype: "Currency", label: __("Amount"), default: frm.doc.amount, reqd: 1,
						description: limit >= 0 ? __("Your approval limit: {0}", [format_currency(limit)]) : "" },
					{ fieldname: "instalments", fieldtype: "Int", label: __("Instalments"), default: frm.doc.instalments, reqd: 1 },
					{ fieldname: "rate", fieldtype: "Percent", label: __("Interest Rate (% a Year)") },
					{ fieldname: "grace_instalments", fieldtype: "Int", label: __("Interest-Only Instalments") },
					{ fieldname: "conditions", fieldtype: "Small Text", label: __("Conditions") },
				],
				primary_action_label: __("Approve"),
				primary_action(v) {
					loan_ledger.call("decide_application", { application: frm.doc.name, decision: "Approved", terms: v }, { freeze: true }).then(() => {
						d.hide();
						frm.reload_doc();
					});
				},
			});
			frappe.db.get_value("Lend Product", frm.doc.product, "annual_rate").then(({ message }) => d.set_value("rate", message.annual_rate));
			d.show();
		});
	},
	preview(frm) {
		frappe.db.get_value("Lend Product", frm.doc.product, ["annual_rate", "interest_method", "repayment_frequency"]).then(({ message: p }) =>
			loan_ledger.call("schedule_preview", {
				amount: frm.doc.approved_amount || frm.doc.amount,
				instalments: frm.doc.approved_instalments || frm.doc.instalments,
				annual_rate: frm.doc.approved_rate || p.annual_rate,
				interest_method: p.interest_method,
				repayment_frequency: frm.doc.repayment_frequency || p.repayment_frequency,
				grace_instalments: frm.doc.grace_instalments || 0,
			}).then((data) => {
				const d = new frappe.ui.Dialog({ title: __("Repayment Schedule"), size: "extra-large", fields: [{ fieldtype: "HTML", fieldname: "html" }] });
				d.fields_dict.html.$wrapper.html(loan_ledger.cost_summary(data, frm.doc.currency) + loan_ledger.schedule_table(data.rows, frm.doc.currency));
				d.show();
			})
		);
	},
});
