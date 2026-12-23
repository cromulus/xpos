"""XPOS never sets a site's document numbering (GSC erpnext-app-snz0).

x_pos/custom/*.json syncs on every migrate, and a Property Setter for
``naming_series`` options there replaces the site's own: Gaston Sealey's
``INV-.YY.-.####`` became ``ACC-SINV-.YYYY.-`` on each migrate. The till names
nothing by series, so the series belongs to the site (stock ERPNext's default
when the site sets none).
"""

import json
import unittest
from pathlib import Path

CUSTOM = Path(__file__).resolve().parents[2] / "x_pos" / "custom"


class TestSiteNamingSeries(unittest.TestCase):
	def test_no_sales_invoice_naming_series_in_the_fixtures(self):
		for path in CUSTOM.glob("*.json"):
			for row in json.loads(path.read_text()).get("property_setters") or []:
				self.assertFalse(
					row.get("doc_type") == "Sales Invoice" and row.get("field_name") == "naming_series",
					f"{path.name}: {row.get('name')} would overwrite the site's Sales Invoice naming series",
				)
