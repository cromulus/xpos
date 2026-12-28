/**
 * @vitest-environment jsdom
 *
 * User story (Bill 2026-12-28, MuleCity-tn49): "xpos needs to have a 'transaction on old
 * school credit card machine' type, just called 'credit', which prints out the receipt for
 * customer and for front desk/cashier to store. once stripe is up and running, we just need
 * the receipt for the customer."
 *
 * - The site labels its card-machine tender ("Credit Card") "Credit"; the till shows that
 *   label and still saves the Mode of Payment's name.
 * - The site lists the tenders whose sale prints a store copy. A reprint of such a sale
 *   offers the customer copy or the store copy, and asks the print for just that one, on the
 *   network printer and in the browser alike.
 * - A sale saved offline and paid with such a tender prints the store copy too.
 * - On a return, "Credit on account" (no refund now) reads "Leave on account", so it is not
 *   mistaken for "Credit" (a refund on the card machine). The value saved is unchanged.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ReceiptContext, ReceiptSnapshot } from "@/types/pos.types";

const { call, showError, showInfo, posStore } = vi.hoisted(() => ({
	call: vi.fn(),
	showError: vi.fn(),
	showInfo: vi.fn(),
	posStore: {
		profileName: "Mule City Retail",
		defaultPrintFormat: "Mule City Ticket",
		printSettings: null as { letter_head?: string } | null,
	},
}));

vi.mock("@/services/api", () => ({ call, showError, showInfo }));
vi.mock("@/services/dbBridge", () => ({
	getCachedReceiptContext: vi.fn(),
	getCachedCurrencyMeta: vi.fn().mockResolvedValue([]),
}));
vi.mock("@/stores/posStore", () => ({ usePosStore: () => posStore }));

import { copySettings, usePrintInvoice } from "@/composables/usePrintInvoice";
import { buildReceiptHtml, CARD_STORE_COPY, STORE_COPY } from "@/services/receiptTemplate";
import { siteMapChanged } from "@/services/siteExtensions";
import { cardPayBlockReason } from "@/services/cardTerminal";
import { resetCurrencyCache } from "@/composables/useCurrency";
import { REFUND_MAIL_CHECK, REFUND_ON_ACCOUNT, refundLabel } from "@/utils/refundMethod";
import { paidWithStoreCopy, storeCopyModes, tenderLabel } from "@/utils/tenders";

const PRINTER = "Mule City Ricoh";
const ENDPOINT = "xpos.api.printing.print_on_network_printer";
const MULE_SITE = {
	default_network_printer: PRINTER,
	tender_labels: { "Credit Card": "Credit" },
	store_copy_modes: ["Credit Card"],
	card_slip_modes: ["Credit Card"],
};

function setBoot(site: Record<string, unknown> | undefined) {
	(window as any).xpos = {
		boot: {
			currencies: [{ name: "USD", symbol: "$", number_format: "#,###.##" }],
			...(site ? { xpos_site: site } : {}),
		},
	};
	siteMapChanged();
}

function setOnline(online: boolean) {
	Object.defineProperty(navigator, "onLine", { value: online, configurable: true });
}

let open: ReturnType<typeof vi.fn>;

beforeEach(() => {
	vi.clearAllMocks();
	call.mockImplementation(async (method: string) => (method === ENDPOINT ? { status: "printed" } : undefined));
	open = vi.fn(() => ({}) as Window);
	window.open = open as unknown as typeof window.open;
	setOnline(true);
	setBoot(MULE_SITE);
	resetCurrencyCache();
});

afterEach(() => {
	setOnline(true);
	setBoot(undefined);
});

describe("the tender's label at the till", () => {
	it("shows the site's label for the card machine and the name for everything else", () => {
		expect(tenderLabel("Credit Card")).toBe("Credit");
		expect(tenderLabel("Cash")).toBe("Cash");
		expect(tenderLabel("Stripe Card")).toBe("Stripe Card");
	});

	it("a plain ERPNext site (no labels) shows the Mode of Payment's name", () => {
		setBoot(undefined);
		expect(tenderLabel("Credit Card")).toBe("Credit Card");
		expect(storeCopyModes()).toEqual([]);
	});

	it("the card reader's refusal of a balance payment names the tender as the till shows it", () => {
		const reason = cardPayBlockReason({
			config: { enabled: true },
			electron: false,
			online: true,
			isReturn: false,
			onAccount: false,
			hasOrderLines: false,
			billsAnOrder: false,
			paysBalance: true,
			redeemsPoints: false,
			writeOff: 0,
		} as any);
		expect(reason).toContain("use Credit, cash or check");
	});
});

describe("which sales printed a store copy", () => {
	it("a sale with a non-zero card-machine payment, alone or split", () => {
		expect(paidWithStoreCopy([{ mode_of_payment: "Credit Card", amount: 42.1 }])).toBe(true);
		expect(paidWithStoreCopy([{ mode_of_payment: "Cash", amount: 20 }, { mode_of_payment: "Credit Card", amount: 5 }])).toBe(true);
		// A refund on the card machine (a return) prints one too.
		expect(paidWithStoreCopy([{ mode_of_payment: "Credit Card", amount: -12 }])).toBe(true);
	});

	it("cash, check, the card reader, or a tender left at 0.00: no store copy", () => {
		expect(paidWithStoreCopy([{ mode_of_payment: "Cash", amount: 20 }])).toBe(false);
		expect(paidWithStoreCopy([{ mode_of_payment: "Stripe Card", amount: 20 }])).toBe(false);
		expect(paidWithStoreCopy([{ mode_of_payment: "Cash", amount: 20 }, { mode_of_payment: "Credit Card", amount: 0 }])).toBe(false);
		expect(paidWithStoreCopy(undefined)).toBe(false);
	});

	it("once the box is unticked on the site (Stripe live), nothing does", () => {
		setBoot({ ...MULE_SITE, store_copy_modes: [] });
		expect(paidWithStoreCopy([{ mode_of_payment: "Credit Card", amount: 42.1 }])).toBe(false);
	});
});

describe("reprinting one copy", () => {
	it("the network printer is asked for just that copy", async () => {
		const { printInvoice } = usePrintInvoice();
		await printInvoice("SINV-0101", { copy: "store" });
		const calls = call.mock.calls.filter(([method]) => method === ENDPOINT);
		expect(calls).toHaveLength(1);
		expect(calls[0][1]).toMatchObject({ name: "SINV-0101", settings: '{"xpos_copy":"store"}' });
		expect(open).not.toHaveBeenCalled();
	});

	it("a full print sends no settings, as before", async () => {
		const { printInvoice } = usePrintInvoice();
		await printInvoice("SINV-0102");
		const calls = call.mock.calls.filter(([method]) => method === ENDPOINT);
		expect(calls[0][1]).not.toHaveProperty("settings");
	});

	it("printing in the browser carries the copy in Frappe's print settings", async () => {
		setOnline(false);
		const { printInvoice } = usePrintInvoice();
		await printInvoice("SINV-0103", { copy: "customer" });
		expect(open).toHaveBeenCalledTimes(1);
		const url = String(open.mock.calls[0][0]);
		expect(url).toContain("name=SINV-0103");
		expect(url).toContain(`&settings=${encodeURIComponent('{"xpos_copy":"customer"}')}`);
		expect(copySettings(undefined)).toBe("");
	});
});

describe("the offline receipt", () => {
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
	const sale = (payments: ReceiptSnapshot["payments"]): ReceiptSnapshot => ({
		name: "LOCAL-9",
		posting_date: "2026-12-28",
		posting_time: "10:00:00",
		is_return: false,
		cashier: "LE",
		customer_name: "Walk-In Customer",
		items: [{ item_code: "FEED", item_name: "Layer Feed", qty: 2, rate: 21.05, amount: 42.1 }],
		taxes: [],
		payments,
		subtotal: 42.1,
		total_discount: 0,
		net_total: 42.1,
		grand_total: 42.1,
		total_qty: 2,
		change: 0,
	});
	const copyLabels = (html: string) => [...html.matchAll(/<span class="mule-copy">(.*?)<\/span>/g)].map((m) => m[1]);

	it("paid on the card machine: the customer copy, then the store copy with what went on the card", () => {
		const html = buildReceiptHtml(sale([{ mode_of_payment: "Credit Card", amount: 42.1 }]), context);
		expect(copyLabels(html)).toEqual(["Customer copy", STORE_COPY]);
		expect(html).toContain("<b>Paid by Credit: $42.10</b> &middot; keep with the card slip");
		expect(html.match(/card slip/g)).toHaveLength(1);
		// The mc71 name still exports, for anything that imported it.
		expect(CARD_STORE_COPY).toBe(STORE_COPY);
	});

	it("paid in cash on a site that flags only the card machine: the customer copy only", () => {
		const html = buildReceiptHtml(sale([{ mode_of_payment: "Cash", amount: 42.1 }]), context);
		expect(copyLabels(html)).toEqual(["Customer copy"]);
		expect(html).not.toContain("card slip");
	});
});

describe("a return's refund choices", () => {
	it("'Credit on account' reads 'Leave on account'; the saved value is unchanged", () => {
		expect(refundLabel(REFUND_ON_ACCOUNT)).toBe("Leave on account");
		expect(REFUND_ON_ACCOUNT).toBe("Credit on account");
		expect(refundLabel(REFUND_MAIL_CHECK)).toBe(REFUND_MAIL_CHECK);
	});
});
