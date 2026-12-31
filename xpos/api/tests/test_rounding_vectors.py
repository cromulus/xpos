"""User story (Beads erpnext-app-6ds1): the GSC counter's ticket is the invoice's.

GSC's invoice line keeps its rate to 2 places and the site rounds by Banker's Rounding.
The cart priced a % line off the whole line and rounded every half cent away from zero,
so a dealer's % line, a fractional-foot line, or a 7% tax landing on half a cent showed
a cent or more off the invoice. The cart (frontend/tests/roundingVectors.spec.ts) and
this test share rounding_vectors.json: here each one-line ticket is posted as the cart
sends it, on a site set as GSC's, and its line, tax and total must be the vector's.
"""

import json
import os

import frappe
from frappe.utils import flt

from xpos.api.invoices import _build_invoice_doc
from xpos.api.tests.test_line_discount import (
	TestALineDiscountChargesWhatTheCartShowed,
	_uom,
	take_off_line_precision,
)

with open(os.path.join(os.path.dirname(__file__), "rounding_vectors.json")) as f:
	VECTORS = json.load(f)


class TestTheInvoicePostsTheCartsTicket(TestALineDiscountChargesWhatTheCartShowed):
	def setUp(self):
		super().setUp()
		take_off_line_precision(self)
		if frappe.get_system_settings("rounding_method") != VECTORS["rounding_method"]:
			# The vectors are GSC's tickets: a site that rounds otherwise (Mule City's
			# Commercial Rounding) posts other cents by design, so they do not apply there.
			self.skipTest(f"needs a site set to {VECTORS['rounding_method']}")
		company = frappe.db.get_value("POS Profile", self.profile, "company")
		self.tax_account = frappe.db.get_value(
			"Account", {"company": company, "account_type": "Tax", "is_group": 0}, "name"
		)
		if not self.tax_account:
			self.skipTest("needs a tax account")

	def _ticket(self, v):
		uom = _uom("XPOS Test Fractional Pound") if flt(v["qty"]) % 1 else _uom("XPOS Test Bag", whole=1)
		item = {
			"item_code": self._item(uom, v["rate"]),
			"qty": v["qty"],
			"rate": v["rate"],
			"price_list_rate": v["rate"],
			"uom": uom,
			"discount_percentage": v["discount_percentage"],
			"discount_amount": v["per_unit_discount"],
		}
		doc = _build_invoice_doc({"pos_profile": self.profile, "customer": self.customer, "items": [item]})[0]
		doc.taxes = []
		doc.append(
			"taxes",
			{
				"charge_type": "On Net Total",
				"account_head": self.tax_account,
				"rate": VECTORS["tax_rate"],
				"description": "TRAINING 7% sales tax",
			},
		)
		doc.insert(ignore_permissions=True)
		return doc

	def test_each_ticket_posts_what_the_cart_showed(self):
		for v in VECTORS["vectors"]:
			with self.subTest(v["name"]):
				doc = self._ticket(v)
				self.assertEqual(flt(doc.items[0].amount, 2), v["net"])
				self.assertEqual(flt(doc.net_total, 2), v["net"])
				self.assertEqual(flt(doc.total_taxes_and_charges, 2), v["tax"])
				self.assertEqual(flt(doc.grand_total, 2), v["grand_total"])

	# The line discount stories run in their own classes; not again here.
	test_by_the_bag_at_one_three_and_four_bags = None
	test_by_the_pound = None
	test_the_old_payload_took_the_line_discount_off_every_unit = None
