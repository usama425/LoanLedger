// Loan Calculator: a schedule from any terms, its true cost (APR and effective rate, fees included), and the
// four interest methods side by side, so a borrower can see what "10% flat" really costs.
frappe.pages["loan-calculator"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Loan Calculator"), single_column: true });
	wrapper.calculator = new loan_ledger.Calculator(page);
};

frappe.pages["loan-calculator"].on_page_show = function (wrapper) {
	const product = frappe.route_options && frappe.route_options.product;
	frappe.route_options = null;
	if (product && wrapper.calculator) wrapper.calculator.form.set_value("product", product);
};

frappe.provide("loan_ledger");

loan_ledger.METHODS = ["Reducing Balance (EMI)", "Flat", "Reducing Balance (Equal Principal)", "Interest Only (Bullet)"];

loan_ledger.Calculator = class Calculator {
	constructor(page) {
		this.page = page;
		const $body = $(`<div class="ll-calc"><div class="ll-card ll-calc__form"></div><div><div class="ll-calc__result"></div><div class="ll-card ll-calc__compare"></div></div></div>`).appendTo(page.main);
		this.form = new frappe.ui.FieldGroup({
			fields: [
				{ fieldname: "product", fieldtype: "Link", options: "Lend Product", label: __("Product"), change: () => this.from_product() },
				{ fieldname: "amount", fieldtype: "Currency", label: __("Amount"), default: 10000, reqd: 1 },
				{ fieldname: "instalments", fieldtype: "Int", label: __("Instalments"), default: 12, reqd: 1 },
				{ fieldname: "annual_rate", fieldtype: "Percent", label: __("Interest Rate (% a Year)"), default: 24, reqd: 1 },
				{ fieldname: "interest_method", fieldtype: "Select", label: __("Interest Method"), options: loan_ledger.METHODS.join("\n"), default: loan_ledger.METHODS[0] },
				{ fieldname: "repayment_frequency", fieldtype: "Select", label: __("Repayments"), options: ["Monthly", "Weekly", "Fortnightly", "Quarterly", "Half-Yearly", "Yearly"].join("\n"), default: "Monthly" },
				{ fieldname: "grace_instalments", fieldtype: "Int", label: __("Interest-Only Instalments"), default: 0 },
				{ fieldname: "fees", fieldtype: "Currency", label: __("Fees Deducted"), default: 0 },
			],
			body: $body.find(".ll-calc__form"),
		});
		this.form.make();
		this.form.fields_list.forEach((f) => f.df.fieldname !== "product" && (f.df.change = () => this.run()));
		page.set_primary_action(__("Calculate"), () => this.run());
		this.$result = $body.find(".ll-calc__result");
		this.$compare = $body.find(".ll-calc__compare");
		this.run();
	}

	from_product() {
		const product = this.form.get_value("product");
		if (!product) return;
		frappe.db.get_value("Lend Product", product, ["annual_rate", "interest_method", "repayment_frequency", "min_instalments"]).then(({ message: p }) => {
			this.form.set_values({ annual_rate: p.annual_rate, interest_method: p.interest_method, repayment_frequency: p.repayment_frequency });
			this.run();
		});
	}

	args(method) {
		const v = this.form.get_values(true);
		return {
			amount: v.amount,
			instalments: v.instalments,
			annual_rate: v.annual_rate,
			interest_method: method || v.interest_method,
			repayment_frequency: v.repayment_frequency,
			grace_instalments: v.grace_instalments || 0,
			fees: v.fees || 0,
		};
	}

	async run() {
		const v = this.form.get_values(true);
		if (!flt(v.amount) || !cint(v.instalments)) return;
		const data = await loan_ledger.call("schedule_preview", this.args());
		this.$result.html(`<div class="ll-card"><h5>${__("Schedule")}</h5>${loan_ledger.cost_summary(data)}${loan_ledger.schedule_table(data.rows)}</div>`);
		const all = await Promise.all(loan_ledger.METHODS.map((m) => loan_ledger.call("schedule_preview", Object.assign(this.args(m), { grace_instalments: m.includes("Bullet") ? 0 : this.args().grace_instalments }))));
		this.$compare.html(`<h5>${__("The same rate, four ways")}</h5>
			<table class="table table-sm"><thead><tr><th>${__("Method")}</th><th class="text-right">${__("First instalment")}</th>
				<th class="text-right">${__("Total interest")}</th><th class="text-right">${__("APR")}</th></tr></thead>
			<tbody>${all.map((r, i) => `<tr><td>${__(loan_ledger.METHODS[i])}</td><td class="text-right">${format_currency(r.rows[0].total)}</td>
				<td class="text-right">${format_currency(r.interest)}</td><td class="text-right">${loan_ledger.pct(r.apr)}</td></tr>`).join("")}</tbody></table>
			<div class="ll-note">${__("A flat rate charges interest on the whole amount for the whole term, so its real rate is about twice as high.")}</div>`);
	}
};
