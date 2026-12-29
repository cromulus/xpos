# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

"""The server enforces who may post a return (erpnext-app-qv4d).

The till shows Return only when the POS Profile has ``allow_return`` and the
user's POS Role grants ``sale_return``; the server checked neither, so any user
of a profile could post a return through the API. Now every path that saves or
submits a return (``xpos.api.invoices.create_invoice`` and
``finalize_fiscal_invoice``, the legacy ``update_invoice`` and
``submit_invoice``) refuses one unless all of:

1. the POS Profile has ``allow_return``;
2. the user holds ``sale_return`` for that profile (System Manager and
   Administrator hold every right, as for the other rights);
3. it names the invoice it returns (``return_against``), unless the profile has
   ``allow_return_without_invoice``; a named original must be one the caller
   may read, sold at the same POS Profile.

A negative item quantity or payment amount makes a return whatever
``is_return`` says, and a saved return is checked as stored before the payload
is applied: it cannot be cleared into a sale.

A sale is untouched: nothing is read for it. The database is stubbed, so these
run on any site:

    bench --site <site> run-tests --module xpos.api.tests.test_return_rights
"""

import json
import unittest
from unittest.mock import MagicMock, patch

import frappe

from xpos.api import auth, card_terminal, invoices
from xpos.x_pos.api.invoice_processing import creation

PROFILE = frappe._dict(name="Mule City Retail", company="Mule City")
CASHIER = "cashier@mulecity.com"
MANAGER = "manager@mulecity.com"
_REAL_GET_DOC = frappe.get_doc
REAL_HAS_RIGHT = auth.user_has_pos_permission


class PastTheReturnCheck(Exception):
	"""The endpoint reached its next step: the return check let the invoice through."""


class FakeInvoice(frappe._dict):
	"""An invoice whose ``update`` applies the payload, as a Document's does."""

	def update(self, data):
		super().update(data)
		return self


class ReturnRightsCase(unittest.TestCase):
	"""Profile flags and POS rights, stubbed: ``self.flags`` and ``self.holders``."""

	def setUp(self):
		self.flags = {"allow_return": 1, "allow_return_without_invoice": 0}
		self.holders = {MANAGER}
		self.user = CASHIER
		self.profile_reads = []
		# Originals the caller may read, by the POS Profile they were sold at.
		self.originals = {"ACC-SINV-1": PROFILE.name, "ACC-SINV-OTHER": "Other Till"}
		for target, kwargs in (
			("frappe.db.get_value", {"side_effect": self._get_value}),
			("frappe.db.exists", {"return_value": True}),
			("xpos.api.auth.user_has_pos_permission", {"side_effect": self._has_right}),
			("xpos.api.invoices.get_pos_invoice", {"side_effect": self._original}),
			("xpos.api.utilities.get_invoice_type", {"return_value": "Sales Invoice"}),
		):
			patcher = patch(target, **kwargs)
			setattr(self, target.rsplit(".", 1)[-1], patcher.start())
			self.addCleanup(patcher.stop)

	def _get_value(self, doctype, name=None, fieldname=None, *args, as_dict=False, **kwargs):
		if doctype == "POS Profile" and name == PROFILE.name:
			self.profile_reads.append(fieldname)
			if isinstance(fieldname, list | tuple):
				return frappe._dict({field: self.flags.get(field, 0) for field in fieldname})
			return self.flags.get(fieldname, 0)
		return None

	def _original(self, doctype, name, ptype="read"):
		if ptype != "read" or name not in self.originals:
			raise frappe.PermissionError(f"You are not permitted to access invoice {name}.")
		return frappe._dict(name=name, doctype=doctype, pos_profile=self.originals[name])

	def _has_right(self, key, user=None, pos_profile=None):
		return key == "sale_return" and (user or self.user) in self.holders

	def refused(self, call):
		with self.assertRaises(frappe.PermissionError) as refused:
			call()
		return str(refused.exception)


def a_return(**fields):
	return {"pos_profile": PROFILE.name, "is_return": 1, "return_against": "ACC-SINV-1", **fields}


class TestRequireReturnRights(ReturnRightsCase):
	"""``xpos.api.auth.require_return_rights``, the one check every path calls."""

	def check(self, **fields):
		return auth.require_return_rights(a_return(**fields), user=self.user)

	def test_negative_a_cashier_without_sale_return_is_refused(self):
		message = self.refused(self.check)
		self.assertIn("not permitted to make returns", message)
		self.user_has_pos_permission.assert_called_once_with("sale_return", CASHIER, PROFILE.name)

	def test_negative_a_profile_without_allow_return_refuses_even_a_holder(self):
		self.flags["allow_return"] = 0
		self.user = MANAGER
		self.assertIn("does not allow returns", self.refused(self.check))

	def test_negative_a_profile_without_allow_return_refuses_a_system_manager_too(self):
		"""System Manager holds every POS right, but the profile setting still applies."""
		self.flags["allow_return"] = 0
		self.user_has_pos_permission.side_effect = None
		self.user_has_pos_permission.return_value = True
		self.assertIn("does not allow returns", self.refused(self.check))

	def test_negative_a_return_without_its_invoice_is_refused(self):
		self.user = MANAGER
		for missing in (None, ""):
			with self.subTest(return_against=missing):
				self.assertIn("original invoice", self.refused(lambda: self.check(return_against=missing)))

	def test_a_return_without_its_invoice_passes_where_the_profile_allows_it(self):
		self.user = MANAGER
		self.flags["allow_return_without_invoice"] = 1
		self.check(return_against=None)

	def test_a_managers_return_passes(self):
		self.user = MANAGER
		self.check()
		self.user_has_pos_permission.assert_called_once_with("sale_return", MANAGER, PROFILE.name)

	def test_a_system_manager_holds_sale_return_as_for_every_right(self):
		"""The real helper: is_superuser grants every POS right (xpos.api.auth)."""
		self.user_has_pos_permission.side_effect = REAL_HAS_RIGHT
		with patch("xpos.api.auth.is_superuser", return_value=True):
			auth.require_return_rights(a_return(), user="sysadmin@mulecity.com")

	def test_a_sale_is_not_checked_at_all(self):
		for is_return in (0, None, "", False):
			with self.subTest(is_return=is_return):
				auth.require_return_rights(
					{
						"pos_profile": PROFILE.name,
						"is_return": is_return,
						"items": [{"item_code": "X", "qty": 2}],
						"payments": [{"mode_of_payment": "Cash", "amount": 40}],
					},
					user=self.user,
				)
		self.assertEqual(self.profile_reads, [])
		self.user_has_pos_permission.assert_not_called()

	def test_negative_a_return_against_another_registers_invoice_is_refused(self):
		"""No return crosses POS Profiles, not even a manager's."""
		self.user = MANAGER
		self.assertIn("return it there", self.refused(lambda: self.check(return_against="ACC-SINV-OTHER")))

	def test_negative_a_return_against_an_invoice_the_caller_may_not_read_is_refused(self):
		self.user = MANAGER
		self.assertIn(
			"not permitted to access", self.refused(lambda: self.check(return_against="ACC-SINV-SECRET"))
		)

	def test_negative_a_negative_quantity_without_is_return_is_refused(self):
		for flag in (0, None, False, ""):
			with self.subTest(is_return=flag):
				self.assertIn(
					"is not marked as a return",
					self.refused(lambda: self.check(is_return=flag, items=[{"item_code": "X", "qty": -1}])),
				)

	def test_negative_a_negative_payment_without_is_return_is_refused(self):
		self.assertIn(
			"is not marked as a return",
			self.refused(
				lambda: self.check(is_return=0, payments=[{"mode_of_payment": "Cash", "amount": -20}])
			),
		)

	def test_negative_even_a_managers_negative_lines_need_is_return(self):
		"""Never silently a sale, never silently made a return: the original's checks must run."""
		self.user = MANAGER
		self.assertIn(
			"is not marked as a return",
			self.refused(lambda: self.check(is_return=0, items=[{"item_code": "X", "qty": -1}])),
		)

	def test_a_managers_negative_lines_marked_as_a_return_pass(self):
		self.user = MANAGER
		self.check(
			items=[{"item_code": "X", "qty": -1}], payments=[{"mode_of_payment": "Cash", "amount": -20}]
		)

	def test_negative_a_string_zero_is_checked_as_a_return(self):
		"""create_invoice's builder makes a return of any truthy is_return, "0" included."""
		with self.assertRaises(frappe.PermissionError):
			self.check(is_return="0")

	def test_a_document_is_checked_like_a_payload(self):
		with self.assertRaises(frappe.PermissionError):
			auth.require_return_rights(FakeInvoice(a_return()), user=self.user)


class TestLegacyEndpointsCheckReturns(ReturnRightsCase):
	"""``update_invoice`` and ``submit_invoice`` (xpos.x_pos.api.invoice_processing.creation)."""

	def setUp(self):
		super().setUp()
		self.draft = FakeInvoice(
			name="ACC-SINV-9",
			doctype="Sales Invoice",
			pos_profile=PROFILE.name,
			company=PROFILE.company,
			customer="Greenview",
			is_return=0,
			docstatus=0,
		)
		self.made = []
		for target, kwargs in (
			("get_pos_invoice", {"return_value": self.draft}),
			("get_invoice_type", {"return_value": "Sales Invoice"}),
			("resolve_pos_profile", {"return_value": PROFILE}),
			# The next step after the return check on each path.
			("_get_return_validity_settings", {"side_effect": PastTheReturnCheck}),
			("_deduplicate_free_items", {"side_effect": PastTheReturnCheck}),
		):
			patcher = patch.object(creation, target, **kwargs)
			setattr(self, target, patcher.start())
			self.addCleanup(patcher.stop)
		for target, kwargs in (
			("frappe.get_doc", {"side_effect": self._get_doc}),
			("xpos.api.customers.require_customer_access", {"return_value": PROFILE}),
			("frappe.session", {"new": frappe._dict(user=CASHIER)}),
		):
			patcher = patch(target, **kwargs)
			patcher.start()
			self.addCleanup(patcher.stop)

	def _get_doc(self, *args, **kwargs):
		if args and isinstance(args[0], dict):
			doc = FakeInvoice(args[0])
			self.made.append(doc)
			return doc
		return _REAL_GET_DOC(*args, **kwargs)

	def as_manager(self):
		self.holders.add(CASHIER)

	def new(self, **data):
		return creation.update_invoice(json.dumps({"pos_profile": PROFILE.name, **data}))

	def test_negative_update_invoice_refuses_a_cashiers_new_return(self):
		self.assertIn("not permitted to make returns", self.refused(lambda: self.new(**a_return())))
		self._get_return_validity_settings.assert_not_called()

	def test_negative_update_invoice_refuses_where_the_profile_has_no_returns(self):
		self.flags["allow_return"] = 0
		self.as_manager()
		self.assertIn("does not allow returns", self.refused(lambda: self.new(**a_return())))

	def test_negative_update_invoice_refuses_a_return_without_its_invoice(self):
		self.as_manager()
		self.assertIn("original invoice", self.refused(lambda: self.new(**a_return(return_against=None))))

	def test_update_invoice_lets_a_managers_return_through(self):
		self.as_manager()
		with self.assertRaises(PastTheReturnCheck):
			self.new(**a_return())

	def test_update_invoice_lets_a_return_without_its_invoice_through_where_allowed(self):
		self.as_manager()
		self.flags["allow_return_without_invoice"] = 1
		with self.assertRaises(PastTheReturnCheck):
			self.new(**a_return(return_against=None))

	def test_update_invoice_leaves_a_sale_alone(self):
		with self.assertRaises(PastTheReturnCheck):
			self.new(customer="Greenview", items=[{"item_code": "LAYER-PELLET", "qty": 1}])
		self.assertEqual(self.profile_reads, [])
		self.user_has_pos_permission.assert_not_called()

	def test_negative_a_saved_sale_cannot_be_turned_into_a_return(self):
		with self.assertRaises(frappe.PermissionError):
			creation.update_invoice(
				json.dumps({"name": self.draft.name, "is_return": 1, "return_against": "X"})
			)
		self._get_return_validity_settings.assert_not_called()

	def test_negative_submit_invoice_refuses_a_saved_return_draft_sent_without_the_flag(self):
		"""The stored draft is a return: what the payload leaves out does not matter."""
		self.draft.update({"is_return": 1, "return_against": "ACC-SINV-1"})
		with self.assertRaises(frappe.PermissionError):
			creation.submit_invoice(json.dumps({"name": self.draft.name}), "{}")
		self._deduplicate_free_items.assert_not_called()

	def test_negative_submit_invoice_refuses_clearing_is_return_on_a_saved_return(self):
		"""The stored draft is checked before the payload is applied; is_return=0 cannot skip it."""
		self.draft.update({"is_return": 1, "return_against": "ACC-SINV-1"})
		with self.assertRaises(frappe.PermissionError):
			creation.submit_invoice(json.dumps({"name": self.draft.name, "is_return": 0}), "{}")
		self.assertEqual(self.draft.is_return, 1)
		self._deduplicate_free_items.assert_not_called()

	def test_negative_even_a_manager_cannot_turn_a_saved_return_into_a_sale(self):
		self.as_manager()
		self.draft.update({"is_return": 1, "return_against": "ACC-SINV-1"})
		for call in (
			lambda: creation.submit_invoice(json.dumps({"name": self.draft.name, "is_return": 0}), "{}"),
			lambda: creation.update_invoice(json.dumps({"name": self.draft.name, "is_return": 0})),
		):
			with self.assertRaises(frappe.PermissionError) as refused:
				call()
			self.assertIn("cannot be saved as a sale", str(refused.exception))
		self.assertEqual(self.draft.is_return, 1)

	def test_negative_update_invoice_refuses_clearing_is_return_on_a_saved_return(self):
		self.draft.update({"is_return": 1, "return_against": "ACC-SINV-1"})
		with self.assertRaises(frappe.PermissionError):
			creation.update_invoice(json.dumps({"name": self.draft.name, "is_return": 0}))
		self.assertEqual(self.draft.is_return, 1)

	def test_negative_update_invoice_refuses_negative_lines_sent_as_a_sale(self):
		with self.assertRaises(frappe.PermissionError):
			self.new(is_return=0, items=[{"item_code": "LAYER-PELLET", "qty": -1}])
		self._get_return_validity_settings.assert_not_called()

	def test_negative_submit_invoice_refuses_a_saved_sale_with_negative_lines_even_for_a_manager(self):
		self.as_manager()
		self.draft.update({"items": [frappe._dict(item_code="LAYER-PELLET", qty=-1)]})
		with self.assertRaises(frappe.PermissionError) as refused:
			creation.submit_invoice(json.dumps({"name": self.draft.name}), "{}")
		self.assertIn("is not marked as a return", str(refused.exception))
		self._deduplicate_free_items.assert_not_called()

	def test_negative_update_invoice_refuses_a_return_against_another_registers_invoice(self):
		self.as_manager()
		with self.assertRaises(frappe.PermissionError):
			self.new(**a_return(return_against="ACC-SINV-OTHER"))

	def test_negative_submit_invoice_refuses_a_new_return_through_update_invoice(self):
		with self.assertRaises(frappe.PermissionError):
			creation.submit_invoice(json.dumps({"pos_profile": PROFILE.name, **a_return()}), "{}")

	def test_submit_invoice_lets_a_managers_saved_return_through(self):
		self.as_manager()
		self.draft.update({"is_return": 1, "return_against": "ACC-SINV-1"})
		with self.assertRaises(PastTheReturnCheck):
			creation.submit_invoice(json.dumps({"name": self.draft.name}), "{}")

	def test_submit_invoice_leaves_a_saved_sale_alone(self):
		with self.assertRaises(PastTheReturnCheck):
			creation.submit_invoice(json.dumps({"name": self.draft.name}), "{}")
		self.assertEqual(self.profile_reads, [])
		self.user_has_pos_permission.assert_not_called()


class TestCreateInvoiceChecksReturns(ReturnRightsCase):
	"""``xpos.api.invoices.create_invoice``: the till's own Pay posts here."""

	def setUp(self):
		super().setUp()
		for name, kwargs in (
			("find_invoice_by_local_id", {"return_value": None}),
			("check_may_sell", {}),
			("resolve_new_shipping_address", {}),
			("_build_invoice_doc", {"side_effect": PastTheReturnCheck}),
		):
			patcher = patch.object(invoices, name, **kwargs)
			setattr(self, name, patcher.start())
			self.addCleanup(patcher.stop)
		patcher = patch("frappe.session", new=frappe._dict(user=CASHIER))
		patcher.start()
		self.addCleanup(patcher.stop)

	def cart(self, **fields):
		return {
			"pos_profile": PROFILE.name,
			"warehouse": "Store - MC",
			"customer": "Greenview",
			"items": [{"item_code": "LAYER-PELLET", "qty": -1, "rate": 20}],
			"payments": [{"mode_of_payment": "Cash", "amount": -20}],
			**fields,
		}

	def test_negative_a_cashiers_return_is_refused_before_anything_is_made(self):
		self.assertIn(
			"not permitted to make returns",
			self.refused(
				lambda: invoices.create_invoice(self.cart(is_return=1, return_against="ACC-SINV-1"))
			),
		)
		self._build_invoice_doc.assert_not_called()
		self.resolve_new_shipping_address.assert_not_called()

	def test_negative_an_offline_replay_of_a_cashiers_return_is_refused_too(self):
		"""``local_id`` is the caller's to send; it is no exemption."""
		with self.assertRaises(frappe.PermissionError):
			invoices.create_invoice(self.cart(is_return=1, return_against="ACC-SINV-1"), local_id="inv_ret")
		self._build_invoice_doc.assert_not_called()

	def test_negative_a_profile_without_allow_return_refuses_a_managers_return(self):
		self.holders.add(CASHIER)
		self.flags["allow_return"] = 0
		with self.assertRaises(frappe.PermissionError):
			invoices.create_invoice(self.cart(is_return=1, return_against="ACC-SINV-1"))
		self._build_invoice_doc.assert_not_called()

	def test_a_managers_return_goes_on(self):
		self.holders.add(CASHIER)
		with self.assertRaises(PastTheReturnCheck):
			invoices.create_invoice(self.cart(is_return=1, return_against="ACC-SINV-1"))

	def test_negative_a_negative_quantity_cart_sent_as_a_sale_is_refused(self):
		"""The offline queue and Pay alike: is_return=0 does not make negative lines a sale."""
		for local_id in (None, "inv_neg"):
			with self.subTest(local_id=local_id), self.assertRaises(frappe.PermissionError):
				invoices.create_invoice(self.cart(is_return=0), local_id=local_id)
		self._build_invoice_doc.assert_not_called()

	def test_negative_a_return_against_another_registers_invoice_is_refused(self):
		self.holders.add(CASHIER)
		with self.assertRaises(frappe.PermissionError):
			invoices.create_invoice(self.cart(is_return=1, return_against="ACC-SINV-OTHER"))
		self._build_invoice_doc.assert_not_called()

	def test_a_sale_goes_on_unchecked(self):
		with self.assertRaises(PastTheReturnCheck):
			invoices.create_invoice(
				self.cart(
					items=[{"item_code": "LAYER-PELLET", "qty": 1, "rate": 20}],
					payments=[{"mode_of_payment": "Cash", "amount": 20}],
				)
			)
		self.assertEqual(self.profile_reads, [])
		self.user_has_pos_permission.assert_not_called()

	def test_a_replayed_return_already_posted_still_answers_duplicate(self):
		"""The duplicate answer comes first, so a committed return never dead-letters."""
		posted = MagicMock()
		self.find_invoice_by_local_id.return_value = ("Sales Invoice", "ACC-SINV-7")
		with (
			patch("frappe.get_doc", return_value=posted),
			patch.object(invoices, "_build_invoice_response", return_value={"name": "ACC-SINV-7"}),
		):
			result = invoices.create_invoice(
				self.cart(is_return=1, return_against="ACC-SINV-1"), local_id="inv_ret"
			)
		self.assertTrue(result["duplicate"])
		posted.check_permission.assert_called_once_with("read")


class TestFinalizeFiscalInvoiceChecksReturns(ReturnRightsCase):
	"""``finalize_fiscal_invoice`` submits a pending draft: a return draft is checked there too."""

	def setUp(self):
		super().setUp()
		self.draft = MagicMock(
			doctype="Sales Invoice",
			docstatus=0,
			pos_profile=PROFILE.name,
			is_return=1,
			return_against="ACC-SINV-1",
			items=[],
			payments=[],
		)
		self.draft.get.side_effect = lambda key, default=None: getattr(self.draft, key, default)
		self.fiscal = MagicMock(side_effect=PastTheReturnCheck)
		for target, kwargs in (
			("frappe.get_doc", {"return_value": self.draft}),
			("frappe.session", {"new": frappe._dict(user=CASHIER)}),
			("xpos.api.invoices.is_pos_cashier", {"return_value": True}),
			("xpos.x_pos.integrations.fbr.apply_fiscal_number", {"new": self.fiscal}),
		):
			patcher = patch(target, **kwargs)
			patcher.start()
			self.addCleanup(patcher.stop)

	def finalize(self):
		return invoices.finalize_fiscal_invoice("ACC-SINV-9", "FBR-1", doctype="Sales Invoice")

	def test_negative_a_cashier_cannot_finalize_a_return_draft(self):
		with self.assertRaises(frappe.PermissionError):
			self.finalize()
		self.fiscal.assert_not_called()

	def test_a_manager_finalizes_a_return_draft(self):
		self.holders.add(CASHIER)
		with self.assertRaises(PastTheReturnCheck):
			self.finalize()

	def test_a_sale_draft_is_finalized_unchecked(self):
		self.draft.is_return = 0
		with self.assertRaises(PastTheReturnCheck):
			self.finalize()
		self.assertEqual(self.profile_reads, [])

	def test_negative_a_sale_draft_with_negative_lines_is_not_finalized(self):
		self.holders.add(CASHIER)
		self.draft.is_return = 0
		self.draft.items = [frappe._dict(item_code="LAYER-PELLET", qty=-1)]
		with self.assertRaises(frappe.PermissionError):
			self.finalize()
		self.fiscal.assert_not_called()


class TestParkedDraftsCheckReturns(ReturnRightsCase):
	"""``save_draft_invoice`` (Hold, Send to Cashier) never saves a return: it has no is_return."""

	def setUp(self):
		super().setUp()
		for name, kwargs in (
			("check_may_sell", {}),
			# The next step after the return check.
			("get_invoice_type", {"side_effect": PastTheReturnCheck}),
		):
			patcher = patch.object(invoices, name, **kwargs)
			setattr(self, name, patcher.start())
			self.addCleanup(patcher.stop)
		patcher = patch("frappe.get_cached_doc", return_value=PROFILE)
		patcher.start()
		self.addCleanup(patcher.stop)

	def park(self, qty):
		return invoices.save_draft_invoice(
			{
				"pos_profile": PROFILE.name,
				"customer": "Greenview",
				"items": [{"item_code": "BAG", "qty": qty}],
			}
		)

	def test_negative_a_parked_return_is_refused_even_for_a_manager(self):
		self.holders.add(CASHIER)
		with self.assertRaises(frappe.ValidationError) as refused:
			self.park(-1)
		self.assertIn("cannot be held as a draft", str(refused.exception))
		self.get_invoice_type.assert_not_called()

	def test_a_parked_sale_goes_on(self):
		with self.assertRaises(PastTheReturnCheck):
			self.park(1)
		self.assertEqual(self.profile_reads, [])


class TestCardDraftRefusesRefunds(unittest.TestCase):
	"""``card_terminal.save_card_draft`` takes no refund, by flag or by sign (erpnext-app-qv4d)."""

	def refused(self, **data):
		with self.assertRaises(frappe.ValidationError):
			card_terminal._refuse_ineligible({"items": [{"item_code": "BAG", "qty": 1}], **data})

	def test_negative_a_refund_by_sign_is_refused_whatever_the_flag_says(self):
		self.refused(is_return=0, items=[{"item_code": "BAG", "qty": -1}])
		self.refused(payments=[{"mode_of_payment": "Cash", "amount": -5}])
		self.refused(is_return="0")

	def test_negative_a_built_draft_that_is_a_refund_is_not_saved(self):
		built = MagicMock(is_return=0, items=[frappe._dict(item_code="BAG", qty=-1)], payments=[])
		built.get.side_effect = lambda key, default=None: getattr(built, key, default)
		pos = frappe._dict(name=PROFILE.name, company=PROFILE.company, warehouse="Store - MC", currency="USD")
		with (
			patch.object(card_terminal, "check_may_sell"),
			patch("frappe.get_cached_doc", return_value=pos),
			patch.object(card_terminal, "card_modes", return_value=["Stripe Card"]),
			patch.object(card_terminal, "get_invoice_type", return_value="Sales Invoice"),
			patch.object(card_terminal, "find_invoice_by_local_id", return_value=None),
			patch.object(card_terminal, "_card_payments", return_value=[]),
			patch.object(card_terminal, "resolve_new_shipping_address"),
			patch.object(
				card_terminal, "_build_invoice_doc", return_value=(built, pos, "Sales Invoice", False)
			),
			patch.object(card_terminal, "apply_pos_cashier") as cashier,
		):
			with self.assertRaises(frappe.ValidationError):
				card_terminal.save_card_draft(
					{
						"pos_profile": PROFILE.name,
						"customer": "Greenview",
						"items": [{"item_code": "BAG", "qty": 1}],
					}
				)
		cashier.assert_not_called()
		built.insert.assert_not_called()
		built.save.assert_not_called()
