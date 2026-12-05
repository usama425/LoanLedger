frappe.ui.form.on("Lend Collateral", {
	market_value: (frm) => frm.trigger("lendable"),
	haircut_percent: (frm) => frm.trigger("lendable"),
	lendable(frm) {
		frm.set_value("lendable_value", flt(flt(frm.doc.market_value) * (1 - flt(frm.doc.haircut_percent) / 100), 2));
	},
});
