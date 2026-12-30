# CI only: a counter POS Profile on ERPNext's test company, so the till's integration tests
# that need one run in CI instead of skipping (Beads erpnext-app-nnxx). Run after
# erpnext.tests.bootstrap_test_data: tests.yml execs it in bench --site test_site console.
# test_replay_rounding still skips: it needs Mule City's own site app and profile.
# The site is set like Mule City's where a test's figures are Mule City's (see below).
import frappe
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

COMPANY = "_Test Company"
PROFILE = "XPOS CI Counter"


def make_counter_profile():
	company = frappe.get_doc("Company", COMPANY)
	cash_account = company.default_cash_account or frappe.db.get_value(
		"Account", {"company": COMPANY, "account_type": "Cash", "is_group": 0}, "name"
	)
	warehouse = frappe.db.get_value(
		"Warehouse", {"company": COMPANY, "is_group": 0, "warehouse_name": "_Test Warehouse"}, "name"
	)
	leaf_group = frappe.db.get_value(
		"Customer Group", {"is_group": 0, "name": "_Test Customer Group"}, "name"
	)

	# Cash lands in the company's cash account; the tender has no currency of its own.
	cash = frappe.get_doc("Mode of Payment", "Cash")
	if not any(row.company == COMPANY for row in cash.accounts):
		cash.append("accounts", {"company": COMPANY, "default_account": cash_account})
		cash.save()

	# Like the real sites, not ERPNext's test bootstrap (which sets both precisions to 2): Frappe's
	# default float precision of 3 and no currency override, so a 9-decimal per-pound price keeps
	# its cents (test_line_discount). The till's change rows need change-amount ledger entries on,
	# as GSC and Mule City have them (test_change_legs; XPOS refuses change otherwise).
	# Saved as a document so its on_update also sets the float_precision default XPOS reads.
	settings = frappe.get_doc("System Settings")
	settings.float_precision = 3
	settings.currency_precision = ""
	settings.save()
	frappe.db.set_single_value("POS Settings", "post_change_gl_entries", 1)

	# Mule City keeps 9 places on the invoice line's rates for per-pound feed; the line
	# discount tests' figures are Mule City's. A site with fewer can charge a cent or two
	# off the cart (Beads erpnext-app-ialh).
	for doctype in ("Sales Invoice Item", "POS Invoice Item"):
		for fieldname in ("rate", "price_list_rate", "discount_amount"):
			make_property_setter(
				doctype, fieldname, "precision", "9", "Select", validate_fields_for_doctype=False
			)

	# The roles Mule City's cashier tests give their test users (test_batch_picker, test_walk_in_cache).
	if not frappe.db.exists("Role", "Mule POS Cashier"):
		frappe.get_doc({"doctype": "Role", "role_name": "Mule POS Cashier", "desk_access": 1}).insert()

	if not frappe.db.exists("POS Profile", PROFILE):
		frappe.get_doc(
			{
				"doctype": "POS Profile",
				"name": PROFILE,
				"company": COMPANY,
				"currency": company.default_currency,
				"warehouse": warehouse,
				"selling_price_list": "Standard Selling",
				"write_off_account": company.write_off_account,
				"write_off_cost_center": company.cost_center,
				"cost_center": company.cost_center,
				"write_off_limit": 1,
				"update_stock": 1,
				"payments": [{"mode_of_payment": "Cash", "default": 1}],
				"customer_groups": [{"customer_group": leaf_group}],
				"applicable_for_users": [{"user": "Administrator", "default": 1}],
			}
		).insert()
	# bench console does not commit by itself; this is a CI setup script, not app code.
	frappe.db.commit()  # nosemgrep
	print(
		"CI counter profile:",
		PROFILE,
		warehouse,
		cash_account,
		leaf_group,
		frappe.db.get_default("float_precision"),
	)


make_counter_profile()
