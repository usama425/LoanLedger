// Lending Cockpit: the portfolio at a glance. Outstanding, portfolio at risk, NPAs and provision cover,
// twelve months of disbursements against collections, classes and products, and what needs a decision.
frappe.pages["lending-cockpit"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Lending Cockpit"), single_column: true });
	wrapper.cockpit = new loan_ledger.Cockpit(page);
};

frappe.pages["lending-cockpit"].on_page_show = function (wrapper) {
	wrapper.cockpit && wrapper.cockpit.load();
};

frappe.provide("loan_ledger");

loan_ledger.Cockpit = class Cockpit {
	constructor(page) {
		this.page = page;
		this.company = page.add_field({ fieldname: "company", fieldtype: "Link", options: "Company", label: __("Company"), change: () => this.load() });
		this.branch = page.add_field({ fieldname: "branch", fieldtype: "Link", options: "Branch", label: __("Branch"), change: () => this.load() });
		page.set_primary_action(__("Refresh"), () => this.load(), "refresh");
		page.add_inner_button(__("Collections Queue"), () => frappe.set_route("collections-queue"));
		page.add_inner_button(__("Loan Calculator"), () => frappe.set_route("loan-calculator"));
		page.add_inner_button(__("New Application"), () => frappe.new_doc("Lend Application"));
		this.$root = $(`<div class="ll-cockpit"></div>`).appendTo(page.main);
		frappe.realtime.on("lend_update", () => {
			clearTimeout(this.timer);
			this.timer = setTimeout(() => frappe.get_route()[0] === "lending-cockpit" && this.load(), 2000);
		});
	}

	async load() {
		const d = await loan_ledger.call("cockpit", { company: this.company.get_value() || null, branch: this.branch.get_value() || null });
		this.d = d;
		const k = d.kpis;
		const money = (v) => format_currency(v);
		const kpi = (label, value, cls, route) =>
			`<a class="ll-kpi ${cls || ""}" ${route ? `href="${route}"` : ""}><span class="ll-kpi__value">${value}</span><span class="ll-kpi__label">${label}</span></a>`;
		const risk = (v, warn, bad) => (v > bad ? "red" : v > warn ? "orange" : "green");
		this.$root.html(`
			<div class="ll-kpis">
				${kpi(__("Active loans"), k.loans, "blue", "/desk/lend-loan?status=Active")}
				${kpi(__("Borrowers"), k.borrowers, "")}
				${kpi(__("Outstanding"), money(k.outstanding), "blue")}
				${kpi(__("Overdue"), money(k.overdue), flt(k.overdue) ? "orange" : "green", "/desk/collections-queue")}
				${kpi(__("PAR 1"), loan_ledger.pct(k.par1), risk(k.par1, 5, 10))}
				${kpi(__("PAR 30"), loan_ledger.pct(k.par30), risk(k.par30, 3, 5))}
				${kpi(__("PAR 90"), loan_ledger.pct(k.par90), risk(k.par90, 1, 3))}
				${kpi(__("NPA ratio"), loan_ledger.pct(k.npa_ratio), risk(k.npa_ratio, 2, 5), "/desk/lend-loan?is_npa=1")}
				${kpi(__("Provision held"), money(k.provision), "")}
				${kpi(__("Provision cover"), k.provision_cover == null ? "—" : loan_ledger.pct(k.provision_cover), "")}
				${kpi(__("Collected of due, 12 months"), loan_ledger.pct(k.collection_rate_12m), k.collection_rate_12m == null ? "" : risk(100 - k.collection_rate_12m, 3, 8))}
			</div>
			<div class="ll-grid">
				<div class="ll-card ll-span2"><h5>${__("Disbursed, due and collected")}</h5><div class="ll-flow"></div></div>
				<div class="ll-card"><h5>${__("Portfolio by class")}</h5><div class="ll-classes"></div></div>
				<div class="ll-card"><h5>${__("Portfolio by product")}</h5><div class="ll-products"></div></div>
				<div class="ll-card"><h5>${__("Applications to decide")}</h5>${this.list(d.to_decide, (a) =>
					`${loan_ledger.link("Lend Application", a.name, a.borrower_name)} <span class="text-muted">${money(a.amount)} · ${loan_ledger.e(a.product)}</span>`,
					(a) => (a.recommendation ? loan_ledger.pill(`${__(a.recommendation)} ${flt(a.score, 0)}%`, loan_ledger.COLORS[a.recommendation]) : loan_ledger.pill(a.status)))}</div>
				<div class="ll-card"><h5>${__("Sanctioned, waiting to be disbursed")}</h5>${this.list(d.to_disburse, (l) =>
					`${loan_ledger.link("Lend Loan", l.name, l.borrower_name)} <span class="text-muted">${money(l.principal)}</span>`,
					(l) => `<span class="text-muted">${frappe.datetime.str_to_user(l.disbursement_date)}</span>`)}</div>
				<div class="ll-card ll-span2"><h5>${__("Furthest behind")}</h5>${this.list(d.worst, (l) =>
					`${loan_ledger.link("Lend Loan", l.name, l.borrower_name)} <span class="text-muted">${money(l.overdue_amount)} ${__("overdue")}</span>`,
					(l) => `${loan_ledger.pill(l.classification || "")} <span class="ll-dpd ${this.bucket(l.days_past_due)}">${l.days_past_due}</span>`)}</div>
			</div>`);
		this.charts();
	}

	bucket(dpd) {
		dpd = cint(dpd);
		return dpd > 90 ? "b4" : dpd > 60 ? "b3" : dpd > 30 ? "b2" : dpd > 0 ? "b1" : "";
	}

	list(rows, left, right) {
		if (!rows || !rows.length) return `<div class="ll-empty">${__("Nothing here.")}</div>`;
		return rows.map((r) => `<div class="ll-row"><div>${left(r)}</div><div>${right(r)}</div></div>`).join("");
	}

	charts() {
		const d = this.d;
		new frappe.Chart(this.$root.find(".ll-flow")[0], {
			type: "axis-mixed",
			height: 260,
			data: {
				labels: d.months,
				datasets: [
					{ name: __("Disbursed"), values: d.disbursed, chartType: "bar" },
					{ name: __("Due"), values: d.due, chartType: "line" },
					{ name: __("Collected"), values: d.collected, chartType: "line" },
				],
			},
			colors: ["#0b7285", "#adb5bd", "#2f9e44"],
			axisOptions: { xIsSeries: 1 },
			tooltipOptions: { formatTooltipY: (v) => format_currency(v) },
		});
		const pie = (selector, rows) => {
			if (!rows || !rows.length) return;
			new frappe.Chart(this.$root.find(selector)[0], {
				type: "donut",
				height: 240,
				data: { labels: rows.map((r) => r.label), datasets: [{ values: rows.map((r) => flt(r.amount)) }] },
				tooltipOptions: { formatTooltipY: (v) => format_currency(v) },
			});
		};
		pie(".ll-classes", d.classes);
		pie(".ll-products", d.products);
	}
};
