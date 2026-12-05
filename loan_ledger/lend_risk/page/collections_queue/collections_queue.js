// Collections Queue: every loan in arrears (and everything due today), worst first, with the borrower's phone,
// the last action and any promise to pay. Log a call, a visit or a promise without leaving the page.
frappe.pages["collections-queue"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Collections Queue"), single_column: true });
	wrapper.queue = new loan_ledger.Queue(page);
};

frappe.pages["collections-queue"].on_page_show = function (wrapper) {
	wrapper.queue && wrapper.queue.load();
};

frappe.provide("loan_ledger");

loan_ledger.Queue = class Queue {
	constructor(page) {
		this.page = page;
		this.bucket = page.add_field({ fieldname: "bucket", fieldtype: "Select", label: __("Days Past Due"),
			options: ["", "Due Today", "1-30", "31-60", "61-90", "90+"].join("\n"), change: () => this.load() });
		this.branch = page.add_field({ fieldname: "branch", fieldtype: "Link", options: "Branch", label: __("Branch"), change: () => this.load() });
		this.officer = page.add_field({ fieldname: "officer", fieldtype: "Link", options: "User", label: __("Loan Officer"), change: () => this.load() });
		page.add_inner_button(__("Mine"), () => this.officer.set_value(frappe.session.user));
		page.set_primary_action(__("Refresh"), () => this.load(), "refresh");
		this.$root = $(`<div class="ll-card"></div>`).appendTo(page.main);
	}

	async load() {
		const rows = await loan_ledger.call("collections_queue", {
			bucket: this.bucket.get_value() || null,
			branch: this.branch.get_value() || null,
			officer: this.officer.get_value() || null,
		});
		this.rows = rows || [];
		const total = this.rows.reduce((a, r) => a + flt(r.overdue_amount), 0);
		if (!this.rows.length) {
			this.$root.html(`<div class="ll-empty">${__("No loan is behind. Nicely done.")}</div>`);
			return;
		}
		const action = (a) => {
			if (!a) return `<span class="text-muted">${__("No action yet")}</span>`;
			let text = `${__(a.action_type)} · ${frappe.datetime.str_to_user(a.action_date)}${a.outcome ? ` · ${__(a.outcome)}` : ""}`;
			if (a.promise_status) text += ` ${loan_ledger.pill(__("Promise {0}", [__(a.promise_status)]), loan_ledger.COLORS[a.promise_status])}`;
			return text;
		};
		this.$root.html(`
			<div class="ll-note">${__("{0} loans · {1} overdue", [this.rows.length, format_currency(total)])}</div>
			<div class="ll-scroll"><table class="table table-sm ll-queue">
				<thead><tr><th>${__("Borrower")}</th><th>${__("Days")}</th><th class="text-right">${__("Overdue")}</th><th class="text-right">${__("Due now")}</th>
					<th>${__("Class")}</th><th>${__("Last action")}</th><th></th></tr></thead>
				<tbody>${this.rows.map((r, i) => `<tr>
					<td>${loan_ledger.link("Lend Loan", r.name, r.borrower_name)}<div class="text-muted small">${loan_ledger.e(r.mobile_no || "")} ${r.lending_group ? `· ${loan_ledger.e(r.lending_group)}` : ""}</div></td>
					<td><span class="ll-dpd ${loan_ledger.Cockpit.prototype.bucket(r.days_past_due)}">${cint(r.days_past_due)}</span></td>
					<td class="text-right">${format_currency(r.overdue_amount)}</td>
					<td class="text-right"><b>${format_currency(r.total_due)}</b></td>
					<td>${r.classification ? loan_ledger.pill(r.classification, r.is_npa ? "red" : null) : ""}</td>
					<td class="small">${action(r.last_action)}</td>
					<td class="text-right text-nowrap">
						<button class="btn btn-xs btn-default ll-log" data-i="${i}">${__("Log")}</button>
						<button class="btn btn-xs btn-primary ll-pay" data-i="${i}">${__("Payment")}</button></td>
				</tr>`).join("")}</tbody></table></div>`);
		this.$root.find(".ll-log").on("click", (e) => this.log(this.rows[cint(e.currentTarget.dataset.i)]));
		this.$root.find(".ll-pay").on("click", (e) => {
			const r = this.rows[cint(e.currentTarget.dataset.i)];
			frappe.new_doc("Lend Repayment", { loan: r.name, amount: r.total_due });
		});
	}

	log(row) {
		const d = new frappe.ui.Dialog({
			title: __("Action on {0}", [row.borrower_name]),
			fields: [
				{ fieldname: "action_type", fieldtype: "Select", label: __("Action"), reqd: 1, default: "Call",
					options: ["Call", "SMS", "Visit", "Promise to Pay", "Demand Notice", "Legal Notice", "Repossession"].join("\n") },
				{ fieldname: "outcome", fieldtype: "Select", label: __("Outcome"), options: ["", "Reached", "Not Reachable", "Promised to Pay", "Paid", "Refused", "Other"].join("\n") },
				{ fieldname: "promise_date", fieldtype: "Date", label: __("Will Pay On"), depends_on: "eval:doc.outcome=='Promised to Pay' || doc.action_type=='Promise to Pay'" },
				{ fieldname: "promise_amount", fieldtype: "Currency", label: __("Will Pay"), default: row.overdue_amount, depends_on: "eval:doc.outcome=='Promised to Pay' || doc.action_type=='Promise to Pay'" },
				{ fieldname: "next_action_on", fieldtype: "Date", label: __("Follow Up On") },
				{ fieldname: "notes", fieldtype: "Small Text", label: __("Notes") },
			],
			primary_action_label: __("Save"),
			primary_action: (v) =>
				loan_ledger.call("log_action", { loan: row.name, values: v }, { freeze: true }).then(() => {
					d.hide();
					frappe.show_alert({ message: __("Saved"), indicator: "green" });
					this.load();
				}),
		});
		d.show();
	}
};
