/**
 * @vitest-environment jsdom
 *
 * User story (Beads erpnext-app-6ds1): at GSC the invoice line keeps its rate to 2
 * places and the site rounds by Banker's Rounding (an exact half to the even digit).
 * A dealer's % line, a fractional-foot line, or a ticket whose 7% tax lands on half a
 * cent showed a cent or more off what the invoice charged. The cart now prices a %
 * line per unit as the invoice does and rounds money by the site's method, so its
 * line, tax and total are the invoice's. The vectors are shared with the server's
 * test (xpos/api/tests/test_rounding_vectors.py), which posts each one.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setActivePinia, createPinia } from "pinia";
import vectorFile from "../../xpos/api/tests/rounding_vectors.json";

vi.mock("@/services/api", () => ({
	call: vi.fn(),
	default: { call: vi.fn() },
}));

vi.mock("@/services/dbBridge", () => ({
	getCachedItemByCode: vi.fn(async () => null),
	getCachedStockForItem: vi.fn(async () => null),
}));

vi.mock("@/stores/posStore", () => ({
	usePosStore: vi.fn(() => ({
		taxes: [
			{
				charge_type: "On Net Total",
				rate: 7,
				account_head: "Sales Tax - GSC",
				description: "NC Sales Tax",
				included_in_print_rate: 0,
			},
		],
		taxInclusiveMode: false,
		profileName: "GSC Counter POS",
		companyName: "GSC",
		sellingPriceList: "Standard Selling",
		warehouse: "Stores - GSC",
		currency: "USD",
		currencySymbol: "$",
		disableRoundedTotal: true,
		allowChangePostingDate: false,
		blockSaleBeyondAvailableQty: false,
		stockSettings: { allow_negative_stock: true },
		maxDiscountAllowed: 0,
	})),
}));

vi.mock("@/services/pricingService", () => ({
	resolveCartPricing: vi.fn(),
	refreshPricingRuleSnapshot: vi.fn(async () => []),
}));

import { useCartStore } from "@/stores/cartStore";
import { useSettingsStore } from "@/stores/settingsStore";
import { resetNumberFormatSettings, roundTo, setNumberFormatSettings } from "@/utils/numberFormat";
import type { POSItem } from "@/types/pos.types";

type Vector = (typeof vectorFile.vectors)[number];

function part(rate: number): POSItem {
	return {
		item_code: "GSC-PART",
		item_name: "Part",
		rate,
		uom: "Nos",
		stock_uom: "Nos",
		item_group: "Parts",
		is_stock_item: false,
	} as POSItem;
}

function ring(v: Vector) {
	const cart = useCartStore();
	cart.addItemWithDetails(part(v.rate), v.qty, v.rate, "Nos");
	if (v.discount_percentage) cart.updateItemDiscount(0, "percentage", v.discount_percentage);
	if (v.typed_discount) cart.updateItemDiscount(0, "amount", v.typed_discount);
	return cart;
}

describe("the cart charges what the GSC invoice posts", () => {
	beforeEach(() => {
		setActivePinia(createPinia());
		setNumberFormatSettings({ number_format: "#,###.##", rounding_method: vectorFile.rounding_method });
		useSettingsStore().currencyPrecision = {
			currency_precision: "",
			float_precision: "3",
			item_rate_precision: vectorFile.item_rate_precision,
		};
	});

	afterEach(() => resetNumberFormatSettings());

	it.each(vectorFile.vectors.map((v) => [v.name, v] as const))("%s", (_name, v) => {
		const cart = ring(v);
		expect(cart.subtotal).toBe(v.net);
		expect(cart.taxAmount).toBe(v.tax);
		expect(cart.grandTotal).toBe(v.grand_total);

		// The payload the server posts: the % as typed, or the settled per-unit discount.
		const line = cart.getInvoiceData("GSC Counter POS", "SHIFT-1").items[0];
		expect(line.discount_percentage || 0).toBe(v.discount_percentage);
		expect(line.discount_amount || 0).toBe(v.per_unit_discount);

		// The receipt prints amount − discount, which is the posted net.
		const receipt = cart.getReceiptSnapshot("INV-1", "Angela").items[0];
		expect(roundTo(receipt.amount - receipt.discount_amount, 2)).toBe(v.net);
	});
});

describe("the site's rounding method", () => {
	afterEach(() => resetNumberFormatSettings());

	it("takes an exact half to the even cent under Banker's Rounding", () => {
		expect(roundTo(0.805, 2, "Banker's Rounding")).toBe(0.8);
		expect(roundTo(0.815, 2, "Banker's Rounding")).toBe(0.82);
		expect(roundTo(-0.805, 2, "Banker's Rounding")).toBe(-0.8);
		expect(roundTo(8.625, 2, "Banker's Rounding")).toBe(8.62);
		expect(roundTo(0.8051, 2, "Banker's Rounding")).toBe(0.81);
	});

	it("rounds half away from zero under Commercial Rounding and when none is known, as before", () => {
		for (const method of ["Commercial Rounding", ""]) {
			expect(roundTo(0.805, 2, method)).toBe(0.81);
			expect(roundTo(-0.405, 2, method)).toBe(-0.41);
		}
		expect(roundTo(0.805, 2)).toBe(0.81);
	});

	it("follows the settings the till loaded", () => {
		setNumberFormatSettings({ rounding_method: "Banker's Rounding" });
		expect(roundTo(0.805, 2)).toBe(0.8);
		setNumberFormatSettings({ rounding_method: "Commercial Rounding" });
		expect(roundTo(0.805, 2)).toBe(0.81);
	});

	it("keeps Banker's Rounding (legacy) half away from zero except to whole numbers, as Frappe's", () => {
		expect(roundTo(0.805, 2, "Banker's Rounding (legacy)")).toBe(0.81);
		expect(roundTo(2.5, 0, "Banker's Rounding (legacy)")).toBe(2);
	});
});
