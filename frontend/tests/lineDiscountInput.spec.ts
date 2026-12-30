/**
 * @vitest-environment jsdom
 *
 * User story (Beads erpnext-app-ialh): at GSC the invoice line keeps its rate to 2
 * places, so a $ line discount the line cannot post comes down to the nearest one
 * it can. The cashier's discount box shows the amount the cart kept, not the one
 * typed, so the box, the line and the receipt agree: $6.66 typed off 4 bags at $10
 * shows 6.64; typing 6.66 again still shows 6.64; 1 cent off 7 bags shows 0.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { setActivePinia, createPinia } from "pinia";
import { mount, flushPromises } from "@vue/test-utils";

vi.mock("@/services/userRights", () => ({
	hasPermission: (key: string) => key === "show_edit_discount_field",
}));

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
		taxes: [],
		taxInclusiveMode: false,
		profileName: "GSC Counter",
		companyName: "Test Co",
		sellingPriceList: "Standard Selling",
		warehouse: "Stores - TC",
		currency: "USD",
		currencySymbol: "$",
		disableRoundedTotal: true,
		allowChangePostingDate: false,
		blockSaleBeyondAvailableQty: false,
		stockSettings: { allow_negative_stock: true },
		maxDiscountAllowed: 0,
	})),
}));

vi.mock("@/stores/itemStore", () => ({
	useItemStore: () => ({ fetchItemDetail: vi.fn(async () => null) }),
}));

vi.mock("@/services/pricingService", () => ({
	resolveCartPricing: vi.fn(),
	refreshPricingRuleSnapshot: vi.fn(async () => []),
}));

import { useCartStore } from "@/stores/cartStore";
import { useSettingsStore } from "@/stores/settingsStore";
import CartItem from "@/components/cart/CartItem.vue";
import type { POSItem } from "@/types/pos.types";

function bag(rate: number): POSItem {
	return {
		item_code: "GSC-BAG",
		item_name: "Bag",
		rate,
		uom: "Nos",
		stock_uom: "Nos",
		item_group: "Products",
		is_stock_item: false,
	} as POSItem;
}

describe("the $ discount box on 2-place line rates", () => {
	beforeEach(() => {
		setActivePinia(createPinia());
		useSettingsStore().currencyPrecision = {
			currency_precision: "",
			float_precision: "3",
			item_rate_precision: 2,
		};
	});

	async function typeDollarDiscount(qty: number, rate: number, values: string[]) {
		const cart = useCartStore();
		cart.addItemWithDetails(bag(rate), qty, rate, "Nos");
		// The cart wires the box to the store as Cart.vue does.
		const wrapper = mount(CartItem, {
			props: {
				item: cart.items[0],
				index: 0,
				currencySymbol: "$",
				onUpdateDiscount: cart.updateItemDiscount,
			},
		});
		await flushPromises();
		await wrapper
			.findAll("button")
			.find((b) => b.text() === "Disc")!
			.trigger("click");
		await wrapper
			.findAll("button")
			.find((b) => b.text() === "$")!
			.trigger("click");
		const input = wrapper.find('input[placeholder="0"][step="0.5"]');
		const shown: string[] = [];
		for (const value of values) {
			await input.setValue(value);
			await input.trigger("keydown.enter");
			await flushPromises();
			shown.push((input.element as HTMLInputElement).value);
		}
		wrapper.unmount();
		return { cart, shown };
	}

	it("shows the discount the cart kept, and again when the same amount is typed", async () => {
		const { cart, shown } = await typeDollarDiscount(4, 10, ["6.66", "6.66"]);
		expect(shown).toEqual(["6.64", "6.64"]);
		expect(cart.items[0].discount_amount).toBe(6.64);
	});

	it("shows 0 when no discount of that size can post", async () => {
		const { cart, shown } = await typeDollarDiscount(7, 1.99, ["0.01"]);
		expect(shown).toEqual(["0"]);
		expect(cart.items[0].discount_amount).toBe(0);
	});

	it("leaves a discount the line can post as typed", async () => {
		const { shown } = await typeDollarDiscount(4, 10, ["10"]);
		expect(shown).toEqual(["10"]);
	});
});
