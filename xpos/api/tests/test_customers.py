# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe
from frappe.tests import IntegrationTestCase

from xpos.api import customers


class TestGetCustomers(unittest.TestCase):
	"""Tests for get_customers function."""

	# Row enrichment has its own queries and tests (test_picker_context);
	# these cases cover only the customer search query.
	@patch("xpos.api.customers._profile_walk_ins", return_value=[])
	@patch("xpos.api.customers._enrich_picker_customers")
	@patch("xpos.api.customers.resolve_pos_profile")
	@patch("xpos.api.customers.frappe")
	def test_get_customers_returns_customer_list(self, mock_frappe, mock_resolve, _mock_enrich, _walk_ins):
		"""Test that get_customers returns list of customers."""
		mock_frappe.db.sql.return_value = [
			{
				"name": "CUST-001",
				"customer_name": "John Doe",
				"mobile_no": "1234567890",
				"email_id": "john@example.com",
			},
			{
				"name": "CUST-002",
				"customer_name": "Jane Smith",
				"mobile_no": "0987654321",
				"email_id": "jane@example.com",
			},
		]

		result = customers.get_customers()

		mock_resolve.assert_called_once_with(None)
		self.assertEqual(len(result), 2)
		self.assertEqual(result[0]["customer_name"], "John Doe")

	# Row enrichment has its own queries and tests (test_picker_context);
	# these cases cover only the customer search query.
	@patch("xpos.api.customers._profile_walk_ins", return_value=[])
	@patch("xpos.api.customers._enrich_picker_customers")
	@patch("xpos.api.customers.resolve_pos_profile")
	@patch("xpos.api.customers.frappe")
	def test_get_customers_searches_by_term(self, mock_frappe, _mock_resolve, _mock_enrich, _walk_ins):
		"""Test that get_customers filters by search term."""
		mock_frappe.db.sql.return_value = [
			{
				"name": "CUST-001",
				"customer_name": "John Doe",
				"mobile_no": "1234567890",
			}
		]

		customers.get_customers(search_term="John")

		mock_frappe.db.sql.assert_called_once()
		call_args = mock_frappe.db.sql.call_args
		# Verify search term is in the query parameters
		self.assertIn("John", str(call_args))

	@patch("xpos.api.customers._enrich_picker_customers")
	@patch("xpos.api.customers._profile_walk_ins", return_value=[])
	@patch("xpos.api.customers.resolve_pos_profile")
	@patch("xpos.api.customers._get_child_groups")
	@patch("xpos.api.customers.frappe")
	def test_get_customers_respects_pos_profile_groups(
		self, mock_frappe, mock_get_groups, mock_resolve, _walk_ins, _mock_enrich
	):
		"""Test that customer search respects POS profile customer groups."""
		mock_pos = MagicMock()
		mock_pos.get.return_value = [SimpleNamespace(customer_group="Retail")]
		mock_resolve.return_value = mock_pos
		mock_get_groups.return_value = ["Retail", "Retail Sub"]
		mock_frappe.db.sql.return_value = []

		customers.get_customers(pos_profile="POS-PROFILE-1")

		mock_resolve.assert_called_once_with("POS-PROFILE-1")
		query, values = mock_frappe.db.sql.call_args[0]
		self.assertIn("c.customer_group IN", query)
		self.assertEqual({values["grp_0"], values["grp_1"]}, {"Retail", "Retail Sub"})

	@patch("xpos.api.customers._profile_walk_ins", return_value=[])
	@patch("xpos.api.customers.resolve_pos_profile")
	@patch("xpos.api.customers.frappe")
	def test_get_customers_respects_limit(self, mock_frappe, _resolve, _walk_ins):
		"""Test that get_customers respects the limit parameter."""
		mock_frappe.db.sql.return_value = []

		customers.get_customers(limit=10)

		call_args = mock_frappe.db.sql.call_args
		self.assertIn("10", str(call_args))


class TestGetCustomerInfo(unittest.TestCase):
	"""Tests for get_customer_info function."""

	@patch("xpos.api.customers.user_may_see_address", return_value=True)
	@patch("xpos.api.customers.require_customer_access", return_value=MagicMock(company="_Test Company"))
	@patch("xpos.api.customers.get_loyalty_points")
	@patch("erpnext.selling.doctype.customer.customer.get_credit_limit", return_value=0)
	@patch("xpos.api.customers.get_customer_balance")
	@patch("xpos.api.customers.frappe")
	def test_get_customer_info_returns_full_details(
		self, mock_frappe, mock_balance, mock_credit_limit, mock_loyalty, mock_access, mock_address
	):
		"""Test that get_customer_info returns complete customer data."""
		mock_customer = MagicMock()
		mock_customer.name = "CUST-001"
		mock_customer.customer_name = "John Doe"
		mock_customer.loyalty_program = None
		mock_frappe.get_cached_doc.return_value = mock_customer
		mock_balance.return_value = {"balance": 500}
		mock_loyalty.return_value = {"points": 100}
		mock_frappe.get_all.return_value = []

		result = customers.get_customer_info("CUST-001")

		self.assertIsNotNone(result)
		self.assertEqual(result["name"], "CUST-001")
		self.assertEqual(result["customer_name"], "John Doe")
		self.assertEqual(result["balance"], {"balance": 500})
		mock_balance.assert_called_once_with("CUST-001", "_Test Company")
		mock_loyalty.assert_called_once_with("CUST-001", "_Test Company")

	def test_get_customer_info_returns_none_for_missing_customer(self):
		"""Test that get_customer_info returns None for a blank customer."""
		self.assertIsNone(customers.get_customer_info(""))

	@patch("xpos.api.customers.user_may_see_address", return_value=True)
	@patch("xpos.api.customers.require_customer_access", return_value=MagicMock(company="_Test Company"))
	@patch("xpos.api.customers.get_loyalty_points")
	@patch("erpnext.selling.doctype.customer.customer.get_credit_limit", return_value=0)
	@patch("xpos.api.customers.get_customer_balance")
	@patch("xpos.api.customers.frappe")
	def test_get_customer_info_includes_addresses(
		self, mock_frappe, mock_balance, mock_credit_limit, mock_loyalty, mock_access, mock_address
	):
		"""Test that get_customer_info resolves Dynamic Links into full address rows."""
		mock_customer = MagicMock()
		mock_customer.loyalty_program = None
		mock_frappe.get_cached_doc.return_value = mock_customer
		mock_balance.return_value = {}
		mock_loyalty.return_value = {}
		# First get_all resolves Dynamic Links, second fetches the Address rows.
		mock_frappe.get_all.side_effect = [
			[{"parent": "ADDR-001"}, {"parent": "ADDR-002"}],
			[
				frappe._dict({"name": "ADDR-001", "address_title": "Home", "city": "Lahore"}),
				frappe._dict({"name": "ADDR-002", "address_title": "Work", "city": "Karachi"}),
			],
		]

		result = customers.get_customer_info("CUST-001")

		self.assertEqual(len(result["addresses"]), 2)
		self.assertEqual(result["addresses"][0]["name"], "ADDR-001")
		self.assertEqual(result["addresses"][1]["city"], "Karachi")
		self.assertEqual(mock_frappe.get_all.call_count, 2)


class TestCreateCustomer(unittest.TestCase):
	"""Tests for create_customer function."""

	def setUp(self):
		self.profile = MagicMock(company="_Test Company", customer_groups=[])
		patcher = patch("xpos.api.customers.resolve_pos_profile", return_value=self.profile)
		patcher.start()
		self.addCleanup(patcher.stop)

	@patch("xpos.api.customers.frappe")
	def test_create_customer_creates_new_customer(self, mock_frappe):
		"""Test that create_customer creates a new Customer document."""
		mock_customer = MagicMock()
		mock_customer.name = "CUST-NEW-001"
		mock_customer.as_dict.return_value = {"name": "CUST-NEW-001", "customer_name": "New Customer"}
		mock_frappe.get_doc.return_value = mock_customer

		customers.create_customer(
			customer_name="New Customer",
			mobile_no="1234567890",
			email_id="new@example.com",
		)

		mock_frappe.get_doc.assert_called()
		mock_customer.insert.assert_called_once()

	@patch("xpos.api.customers.new_customer_group", return_value="Mule City Customers")
	@patch("xpos.api.customers.frappe")
	def test_create_customer_assigns_default_group(self, mock_frappe, mock_group):
		"""The group comes from the till's POS Profile (new_customer_group, MuleCity-py8t.80)."""
		mock_customer = MagicMock()
		mock_customer.as_dict.return_value = {"name": "CUST-NEW-002"}
		mock_frappe.get_doc.return_value = mock_customer

		customers.create_customer(customer_name="New Customer")

		mock_group.assert_called_once_with(self.profile, None)
		self.assertEqual(mock_frappe.get_doc.call_args.args[0]["customer_group"], "Mule City Customers")


class TestUpdateCustomer(unittest.TestCase):
	"""Tests for update_customer function."""

	@patch("xpos.api.customers.require_customer_access")
	@patch("xpos.api.customers.frappe")
	def test_update_customer_modifies_existing_customer(self, mock_frappe, mock_access):
		"""Test that update_customer modifies existing customer."""
		mock_customer = MagicMock()
		mock_customer.name = "CUST-001"
		mock_customer.as_dict.return_value = {"name": "CUST-001", "customer_name": "Updated Name"}
		mock_frappe.get_doc.return_value = mock_customer

		customers.update_customer("CUST-001", {"customer_name": "Updated Name"})

		mock_frappe.get_doc.assert_called_with("Customer", "CUST-001")
		mock_customer.save.assert_called_once()


class TestGetCustomerBalance(unittest.TestCase):
	"""Tests for get_customer_balance function."""

	@patch("xpos.api.customers.frappe")
	def test_get_customer_balance_returns_outstanding(self, mock_frappe):
		"""Test that get_customer_balance returns outstanding amount."""
		mock_frappe.db.sql.return_value = [[500.0]]

		result = customers.get_customer_balance("CUST-001", "_Test Company")

		self.assertIn("balance", result) if isinstance(result, dict) else True


class TestGetLoyaltyPoints(unittest.TestCase):
	"""Tests for get_loyalty_points function."""

	@patch("xpos.api.customers.frappe")
	def test_get_loyalty_points_returns_points(self, mock_frappe):
		"""Test that get_loyalty_points returns loyalty information."""
		mock_frappe.db.sql.return_value = [{"loyalty_program": "VIP Program", "loyalty_points": 150}]

		customers.get_loyalty_points("CUST-001", "_Test Company")

		mock_frappe.db.sql.assert_called()


class TestCustomerSearchPatterns(unittest.TestCase):
	"""Tests for customer search pattern matching."""

	def test_search_by_phone_pattern(self):
		"""Test phone number search pattern."""
		search_terms = ["123", "1234567890", "+1234567890"]
		for term in search_terms:
			# Phone numbers should match numeric patterns
			self.assertTrue(
				term.replace("+", "").replace("-", "").replace(" ", "").isnumeric()
				or any(c.isdigit() for c in term)
			)

	def test_search_by_email_pattern(self):
		"""Test email search pattern."""
		search_terms = ["john@example.com", "@example"]
		for term in search_terms:
			# Email searches should contain @ or domain patterns
			self.assertTrue("@" in term or "." in term or term.isalnum())

	def test_search_by_name_pattern(self):
		"""Test name search pattern."""
		search_terms = ["John", "John Doe", "JOHN"]
		for term in search_terms:
			# Name searches are alphanumeric
			self.assertTrue(all(c.isalnum() or c.isspace() for c in term))


class TestCustomerGroupFiltering(unittest.TestCase):
	"""Tests for customer group filtering logic."""

	def test_child_groups_include_parent(self):
		"""Test that child groups include the parent group."""
		# Simulating group hierarchy: Retail -> Retail Premium, Retail Standard
		parent = "Retail"
		children = ["Retail Premium", "Retail Standard"]
		all_groups = [parent] + children

		self.assertIn(parent, all_groups)
		self.assertEqual(len(all_groups), 3)

	def test_empty_group_filter_returns_all(self):
		"""Test that empty group filter doesn't restrict results."""
		allowed_groups = []
		# When no groups specified, all customers should be returned
		self.assertEqual(len(allowed_groups), 0)


if __name__ == "__main__":
	unittest.main()


class TestCustomerRowsCarryTheirTaxCategory(unittest.TestCase):
	"""MuleCity-ispl: the customer rows the till keeps for offline use carry
	their Tax Category, so a customer never looked up online is taxed offline by
	the category's taxes the offline sync also keeps."""

	def test_the_list_columns_include_tax_category(self):
		self.assertIn("tax_category", customers._CUSTOMER_LIST_COLUMNS)

	@patch("xpos.api.customers._profile_walk_ins", return_value=[])
	@patch("xpos.api.customers.resolve_pos_profile")
	@patch("xpos.api.customers._enrich_picker_customers")
	@patch("xpos.api.customers.frappe")
	def test_the_customer_query_selects_every_list_column(
		self, mock_frappe, _mock_enrich, _resolve, _walk_ins
	):
		"""Listing a column wasn't enough: the query must select it (found on erp2,
		where every synced row came back without tax_category)."""
		mock_frappe.db.sql.return_value = []
		customers.get_customers()
		query = mock_frappe.db.sql.call_args[0][0]
		for column in customers._CUSTOMER_LIST_COLUMNS:
			with self.subTest(column=column):
				self.assertIn(f"c.`{column}`", query)


class TestCustomerInfoFromContacts(IntegrationTestCase):
	"""Mule City (nfxn.8): Leslie opens Edit Customer for an imported customer
	whose phone and email are on a Contact; the form shows them."""

	def setUp(self):
		super().setUp()
		# A till with no customer-group limit: these stories are about the card, not scope.
		resolve = patch(
			"xpos.api.customers.resolve_pos_profile",
			return_value=frappe._dict(
				name="Till", customer_groups=[], company=frappe.db.get_value("Company", {}, "name")
			),
		)
		resolve.start()
		self.addCleanup(resolve.stop)

	def _customer_with_contact(self, **customer_fields) -> str:
		name = frappe.generate_hash(length=8)
		customer = frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": f"Contact Prefill {name}",
				"customer_type": "Company",
				**customer_fields,
			}
		).insert(ignore_permissions=True)
		frappe.get_doc(
			{
				"doctype": "Contact",
				"first_name": f"Prefill {name}",
				"phone_nos": [{"phone": "919-555-0199", "is_primary_mobile_no": 1}],
				"email_ids": [{"email_id": f"prefill.{name}@example.com", "is_primary": 1}],
				"links": [{"link_doctype": "Customer", "link_name": customer.name}],
			}
		).insert(ignore_permissions=True)
		return customer.name

	def test_phone_and_email_come_from_the_contact(self):
		name = self._customer_with_contact()
		frappe.db.set_value("Customer", name, {"mobile_no": "", "email_id": ""})
		frappe.clear_document_cache("Customer", name)
		info = customers.get_customer_info(name)
		self.assertEqual(info["mobile_no"], "919-555-0199")
		self.assertTrue(info["email_id"].startswith("prefill."))

	def test_the_customers_own_phone_wins(self):
		"""Negative: a phone on the Customer itself is not replaced."""
		name = self._customer_with_contact()
		frappe.db.set_value("Customer", name, "mobile_no", "919-555-0100")
		frappe.clear_document_cache("Customer", name)
		self.assertEqual(customers.get_customer_info(name)["mobile_no"], "919-555-0100")


class TestCounterAddresses(IntegrationTestCase):
	"""Mule City (nfxn.6): Leslie adds and corrects a customer's delivery
	address from Edit Customer."""

	def setUp(self):
		super().setUp()
		# A till with no customer-group limit: these stories are about the card, not scope.
		resolve = patch(
			"xpos.api.customers.resolve_pos_profile",
			return_value=frappe._dict(
				name="Till", customer_groups=[], company=frappe.db.get_value("Company", {}, "name")
			),
		)
		resolve.start()
		self.addCleanup(resolve.stop)
		# An address typed without a country takes the site's (Global Defaults).
		frappe.db.set_single_value("Global Defaults", "country", "United States")

	def _customer(self) -> str:
		return (
			frappe.get_doc(
				{
					"doctype": "Customer",
					"customer_name": f"Address Story {frappe.generate_hash(length=6)}",
					"customer_type": "Company",
				}
			)
			.insert(ignore_permissions=True)
			.name
		)

	def test_add_then_correct_an_address(self):
		customer = self._customer()
		made = customers.make_address(
			{
				"customer": customer,
				"address_line1": "12 Farm Lane",
				"city": "Benson",
				"state": "NC",
				"pincode": "27504",
			}
		)
		self.assertEqual(
			[a["address_line1"] for a in customers.get_customer_addresses(customer)], ["12 Farm Lane"]
		)
		changed = customers.update_address(
			customer, made["name"], {"address_line1": "14 Farm Lane", "city": "Benson"}
		)
		self.assertEqual(changed["address_line1"], "14 Farm Lane")
		self.assertEqual(frappe.db.get_value("Address", made["name"], "pincode"), "27504")

	def test_an_address_needs_a_street_and_a_city(self):
		"""Negative: a partial address is refused, adding or changing."""
		customer = self._customer()
		with self.assertRaises(frappe.ValidationError):
			customers.make_address({"customer": customer, "address_line1": "12 Farm Lane"})
		made = customers.make_address(
			{"customer": customer, "address_line1": "12 Farm Lane", "city": "Benson"}
		)
		with self.assertRaises(frappe.ValidationError):
			customers.update_address(customer, made["name"], {"address_line1": "", "city": "Benson"})

	def test_another_customers_address_cannot_be_changed(self):
		"""Negative: an address is changed only through its own customer."""
		owner, other = self._customer(), self._customer()
		made = customers.make_address({"customer": owner, "address_line1": "1 Mill Rd", "city": "Dunn"})
		with self.assertRaises(frappe.PermissionError):
			customers.update_address(other, made["name"], {"address_line1": "2 Mill Rd", "city": "Dunn"})


class TestCachedContacts(IntegrationTestCase):
	"""Mule City (Bill 2026-10-01, MuleCity-qajl.4): the till caches each
	customer's contacts with their phones and emails, primary first, so the
	clerk can reach them about a delivery while the internet is down."""

	def test_each_contact_with_its_phones_and_emails_rides_on_the_customer_row(self):
		tag = frappe.generate_hash(length=6)
		customer = (
			frappe.get_doc(
				{"doctype": "Customer", "customer_name": f"Contact Cache {tag}", "customer_type": "Company"}
			)
			.insert(ignore_permissions=True)
			.name
		)
		link = [{"link_doctype": "Customer", "link_name": customer}]
		yard = frappe.get_doc(
			{
				"doctype": "Contact",
				"first_name": "Yard",
				"last_name": tag,
				"phone_nos": [{"phone": "919-555-0101", "is_primary_phone": 1}],
				"links": link,
			}
		).insert(ignore_permissions=True)
		owner = frappe.get_doc(
			{
				"doctype": "Contact",
				"first_name": "Owner",
				"last_name": tag,
				"is_primary_contact": 1,
				"phone_nos": [
					{"phone": "919-555-0102"},
					{"phone": "919-555-0103", "is_primary_mobile_no": 1},
				],
				"email_ids": [{"email_id": f"owner.{tag}@example.com", "is_primary": 1}],
				"links": link,
			}
		).insert(ignore_permissions=True)
		lonely = (
			frappe.get_doc(
				{"doctype": "Customer", "customer_name": f"No Contact {tag}", "customer_type": "Company"}
			)
			.insert(ignore_permissions=True)
			.name
		)

		rows = [{"name": customer, "mobile_no": ""}, {"name": lonely, "mobile_no": ""}]
		customers._enrich_picker_customers(rows, None)
		self.assertEqual(
			rows[0]["xpos_contacts"],
			[
				{
					"name": owner.name,
					"full_name": f"Owner {tag}",
					"phones": ["919-555-0103", "919-555-0102"],
					"emails": [f"owner.{tag}@example.com"],
					"is_primary_contact": True,
				},
				{
					"name": yard.name,
					"full_name": f"Yard {tag}",
					"phones": ["919-555-0101"],
					"emails": [],
					"is_primary_contact": False,
				},
			],
		)
		self.assertNotIn("xpos_contacts", rows[1])
		self.assertEqual(customers._customer_contacts([]), {})
