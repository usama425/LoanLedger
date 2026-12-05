frappe.query_reports["Lend Application Funnel"] = {
	filters: [
	{ fieldname: "group_by", label: __("Group By"), fieldtype: "Select", options: ["Product", "Source", "Branch", "Loan Officer", "Month", "Purpose"].join("\n"), default: "Product" },
	{ fieldname: "from_date", label: __("From"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.get_today(), -6), reqd: 1 },
	{ fieldname: "to_date", label: __("To"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
	{ fieldname: "product", label: __("Product"), fieldtype: "Link", options: "Lend Product" },
	],
};
