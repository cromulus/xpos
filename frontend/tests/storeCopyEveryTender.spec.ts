/**
 * @vitest-environment jsdom
 *
 * User story (Bill 2026-12-28, MuleCity-kqqk): "yes, print store copy too" (cash and check);
 * "receipts: there is Paid by Credit Card, Charged to Account, etc. those should print local
 * receipts as well. both customer and to keep in store." The card reader stays customer-only
 * ("once stripe is up and running, we just need the receipt for the customer").
 *
 * - The site flags Cash, Check and Credit (the card machine) as store-copy tenders; a sale
 *   saved offline and paid with any of them prints the customer copy, then "Store copy — keep
 *   in the store", which says how it was paid, a line a tender, by the till's label:
 *   "Paid by Cash: $20.00", "Paid by Check #1042: $22.10", "Paid by Credit: $42.10 · keep with
 *   the card slip".
 * - Cash says what the sale took, not what was handed over (the change comes off).
 * - A reprint of such a sale offers the customer copy or the store copy.
 */
import { beforeEach, describe, expect, it } from "vitest";
import type { ReceiptContext, ReceiptSnapshot } from "@/types/pos.types";
import { buildReceiptHtml, STORE_COPY } from "@/services/receiptTemplate";
import { siteMapChanged } from "@/services/siteExtensions";
import { resetCurrencyCache } from "@/composables/useCurrency";
import { paidByLines, paidByText, paidWithStoreCopy } from "@/utils/tenders";
import { withCheckNumber } from "@/utils/refundMethod";

const MULE_SITE = {
	tender_labels: { "Credit Card": "Credit" },
	store_copy_modes: ["Cash", "Check", "Credit Card"],
	card_slip_modes: ["Credit Card"],
};

beforeEach(() => {
	(window as any).xpos = {
		boot: { currencies: [{ name: "USD", symbol: "$", number_format: "#,###.##" }], xpos_site: MULE_SITE },
	};
	siteMapChanged();
	resetCurrencyCache();
});

const context: ReceiptContext = {
	company_name: "Mule City",
	company_phone: "",
	company_email: "",
	company_website: "",
	company_address: "",
	company_tax_id: "",
	company_logo: "",
	receipt_header: "",
	receipt_footer: "",
	currency: "USD",
	print_discount_amount: 0,
	print_format: "Mule City Ticket",
	css: "",
};
const sale = (payments: ReceiptSnapshot["payments"], change = 0): ReceiptSnapshot => ({
	name: "LOCAL-10",
	posting_date: "2026-12-28",
	posting_time: "10:00:00",
	is_return: false,
	cashier: "LE",
	customer_name: "A Farm",
	items: [{ item_code: "FEED", item_name: "Layer Feed", qty: 2, rate: 21.05, amount: 42.1 }],
	taxes: [],
	payments,
	subtotal: 42.1,
	total_discount: 0,
	net_total: 42.1,
	grand_total: 42.1,
	total_qty: 2,
	change,
});
const copyLabels = (html: string) => [...html.matchAll(/<span class="mule-copy">(.*?)<\/span>/g)].map((m) => m[1]);
const paidByOf = (html: string) =>
	[...html.matchAll(/<div class="mule-paid-by">(.*?)<\/div>/g)].map((m) => m[1].replace(/<[^>]+>/g, "").replace(/&middot;/g, "·"));

describe("every till tender prints a store copy", () => {
	it("cash: the customer copy, then the store copy saying Paid by Cash", () => {
		const html = buildReceiptHtml(sale([{ mode_of_payment: "Cash", amount: 42.1 }]), context);
		expect(copyLabels(html)).toEqual(["Customer copy", STORE_COPY]);
		expect(paidByOf(html)).toEqual(["Paid by Cash: $42.10"]);
		expect(html).not.toContain("card slip");
	});

	it("cash with change: the store copy says what the sale took", () => {
		const html = buildReceiptHtml(sale([{ mode_of_payment: "Cash", amount: 50 }], 7.9), context);
		expect(paidByOf(html)).toEqual(["Paid by Cash: $42.10"]);
	});

	it("a check: its number on the store copy", () => {
		const payments = withCheckNumber([{ mode_of_payment: "Check", amount: 42.1 }], "1042");
		const html = buildReceiptHtml(sale(payments), context);
		expect(copyLabels(html)).toEqual(["Customer copy", STORE_COPY]);
		expect(paidByOf(html)).toEqual(["Paid by Check #1042: $42.10"]);
	});

	it("split: one store copy, a line a tender, the card machine's with its slip", () => {
		const html = buildReceiptHtml(
			sale([
				{ mode_of_payment: "Cash", amount: 20 },
				{ mode_of_payment: "Credit Card", amount: 22.1 },
			]),
			context,
		);
		expect(copyLabels(html)).toEqual(["Customer copy", STORE_COPY]);
		expect(paidByOf(html)).toEqual(["Paid by Cash: $20.00", "Paid by Credit: $22.10 · keep with the card slip"]);
	});

	it("the card reader: the customer copy only", () => {
		const html = buildReceiptHtml(sale([{ mode_of_payment: "Stripe Card", amount: 42.1 }]), context);
		expect(copyLabels(html)).toEqual(["Customer copy"]);
		expect(paidWithStoreCopy([{ mode_of_payment: "Square Card", amount: 5 }])).toBe(false);
	});

	it("a cash or check sale offers both copies on a reprint", () => {
		expect(paidWithStoreCopy([{ mode_of_payment: "Cash", amount: 5 }])).toBe(true);
		expect(paidWithStoreCopy([{ mode_of_payment: "Check", amount: 5 }])).toBe(true);
	});
});

describe("the paid-by lines", () => {
	it("leave out a tender left at 0.00 and tenders with no store copy", () => {
		const lines = paidByLines([
			{ mode_of_payment: "Cash", amount: 10 },
			{ mode_of_payment: "Credit Card", amount: 0 },
			{ mode_of_payment: "Stripe Card", amount: 5 },
		]);
		expect(lines.map(paidByText)).toEqual(["Paid by Cash"]);
	});

	it("add up rows of the same tender and check, keep two checks apart", () => {
		const lines = paidByLines([
			{ mode_of_payment: "Check", amount: 10, reference_no: "1" },
			{ mode_of_payment: "Check", amount: 5, reference_no: "2" },
			{ mode_of_payment: "Cash", amount: 3 },
			{ mode_of_payment: "Cash", amount: 4 },
		]);
		expect(lines.map((l) => [paidByText(l), l.amount])).toEqual([
			["Paid by Check #1", 10],
			["Paid by Check #2", 5],
			["Paid by Cash", 7],
		]);
	});

	it("a return refunds", () => {
		const [line] = paidByLines([{ mode_of_payment: "Credit Card", amount: -12 }], { isReturn: true });
		expect([paidByText(line), line.amount, line.cardSlip]).toEqual(["Refunded by Credit", 12, true]);
	});

	it("change comes off its change leg's tender", () => {
		const lines = paidByLines([{ mode_of_payment: "Cash", amount: 50 }], {
			change: 7.9,
			changeLegs: [{ mode_of_payment: "Cash", base_amount: 7.9, amount: 7.9 }],
		});
		expect(lines[0].amount).toBe(42.1);
	});
});
