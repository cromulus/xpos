<template>
	<Dialog :open="!!customer" @update:open="(val: boolean) => !val && emit('close')">
		<DialogContent class="max-w-md flex flex-col p-0 gap-0">
			<DialogHeader class="shrink-0 px-5 pt-5 pb-3 border-b border-border">
				<div class="flex items-center gap-2">
					<div
						class="w-8 h-8 rounded-lg bg-emerald-500/10 text-emerald-600 flex items-center justify-center"
					>
						<Banknote class="w-4 h-4" />
					</div>
					<div>
						<DialogTitle class="text-base">{{ __("Receive on Account") }}</DialogTitle>
						<DialogDescription class="text-xs">
							{{ __("Paid toward the oldest tickets first") }}
						</DialogDescription>
					</div>
				</div>
			</DialogHeader>

			<div v-if="customer" class="p-5 space-y-4">
				<div class="rounded-lg border border-border p-3 space-y-1.5 text-sm">
					<div class="flex items-center justify-between">
						<span class="text-muted-foreground">{{ __("Customer") }}</span>
						<span class="font-medium">{{ customerLabel || customer }}</span>
					</div>
					<div class="flex items-center justify-between">
						<span class="text-muted-foreground">{{ __("Balance") }}</span>
						<span class="font-semibold text-primary">{{ money(balance) }}</span>
					</div>
				</div>

				<div>
					<label class="text-sm font-semibold text-foreground mb-1.5 block">
						{{ __("Amount") }}
					</label>
					<NumberInput v-model="amount" :precision="moneyPrecision" data-testid="on-account-amount" />
					<p v-if="overBalance" class="text-xs text-muted-foreground mt-1.5">
						{{ __("{0} more than the balance stays on account as a credit.", [money(amount - balance)]) }}
					</p>
				</div>

				<div>
					<label class="text-sm font-semibold text-foreground mb-1.5 block">
						{{ __("Mode of Payment") }}
					</label>
					<Select
						v-model="modeOfPayment"
						:items="modeOptions"
						:placeholder="__('Select mode of payment')"
					/>
				</div>
				<CheckNumberField v-if="paidByCheck" v-model="checkNumber" />
				<CashierInitialsField
					v-if="till.required.value"
					v-model="till.initials.value"
					:cashiers="till.cashiers.value"
					:hint="__('Required to take the payment')"
				/>
			</div>

			<DialogFooter class="shrink-0 border-t border-border px-5 py-4">
				<Button variant="outline" class="flex-1" @click="emit('close')">
					{{ __("Cancel") }}
				</Button>
				<Button class="flex-1" :disabled="!canSubmit" data-testid="on-account-confirm" @click="submit">
					<Loader2 v-if="isSaving" class="w-4 h-4 me-2 animate-spin" />
					{{ __("Take Payment") }}
				</Button>
			</DialogFooter>
		</DialogContent>
	</Dialog>
</template>

<script setup lang="ts">
import { tenderLabel } from "@/utils/tenders";
/**
 * A customer pays toward what they owe ("on account"), the standard ERPNext way:
 * one Payment Entry that ERPNext allocates to the oldest unpaid tickets first,
 * any remainder left as a credit (xpos.api.payments.receive_on_account).
 */
import { ref, computed, watch } from "vue";
import { usePosStore } from "@/stores/posStore";
import { useMoney } from "@/composables/useMoney";
import { roundTo } from "@/utils/numberFormat";
import { call, showSuccess, showError } from "@/services/api";
import { extractErrorMessage } from "@/utils";
import {
	Dialog,
	DialogContent,
	DialogDescription,
	DialogFooter,
	DialogHeader,
	DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { NumberInput } from "@/components/ui/number-input";
import { Select } from "@/components/ui/select";
import { Banknote, Loader2 } from "lucide-vue-next";
import { __ } from "@/lib/translate";
import CashierInitialsField from "@/components/dialogs/CashierInitialsField.vue";
import CheckNumberField from "@/components/dialogs/CheckNumberField.vue";
import { checkNumberProblem, cleanCheckNumber, isCheckMode } from "@/utils/checkTender";
import { useTillCashier } from "@/composables/useTillCashier";

const props = defineProps<{ customer: string | null; customerLabel?: string; balance: number }>();
const emit = defineEmits<{ (e: "close"): void; (e: "received"): void }>();

const posStore = usePosStore();
const { money, moneyPrecision } = useMoney();
// Money is in cents (MuleCity-vz28.17.14.4): the box shows and sends the
// currency's precision, never the 3-decimal float precision ("19.750", $14.755).
const toCents = (value: number) => roundTo(Number(value) || 0, moneyPrecision.value);

const amount = ref(0);
const modeOfPayment = ref("");
// A check needs its number (MuleCity-zegl), saved on the Payment Entry.
const checkNumber = ref("");
const paidByCheck = computed(() => isCheckMode(modeOfPayment.value));
const checkOk = computed(() => !paidByCheck.value || !checkNumberProblem(checkNumber.value));
const isSaving = ref(false);
// On the shared login, who took the money (MuleCity-b9df), as at Pay.
const till = useTillCashier();

const modeOptions = computed(() =>
	(posStore.posProfile?.payments || []).map((p) => ({
		label: tenderLabel(p.mode_of_payment),
		value: p.mode_of_payment,
	})),
);

const overBalance = computed(() => amount.value > props.balance + 0.009);
const canSubmit = computed(
	() => !isSaving.value && amount.value > 0 && !!modeOfPayment.value && checkOk.value && till.ok.value,
);

watch(
	() => props.customer,
	(customer) => {
		if (!customer) return;
		till.reset();
		checkNumber.value = "";
		amount.value = toCents(Math.max(Number(props.balance) || 0, 0));
		modeOfPayment.value =
			posStore.posProfile?.payments?.find((p) => p.default)?.mode_of_payment ||
			modeOptions.value[0]?.value ||
			"";
	},
	{ immediate: true },
);

async function submit() {
	if (!props.customer || !canSubmit.value) return;

	const shiftName = posStore.posOpeningShift?.name || "";
	if (!shiftName) {
		showError(__("No open shift found. Please open a shift first."));
		return;
	}

	isSaving.value = true;
	try {
		await call("xpos.api.payments.receive_on_account", {
			customer: props.customer,
			amount: toCents(amount.value),
			mode_of_payment: modeOfPayment.value,
			...(paidByCheck.value ? { check_number: cleanCheckNumber(checkNumber.value) } : {}),
			pos_opening_shift: shiftName,
			pos_profile: posStore.profileName,
			...till.payload(),
		});
		till.remember();
		showSuccess(__("Payment of {0} recorded on account", [money(amount.value)]));
		emit("received");
	} catch (error: unknown) {
		showError(__("Failed to take the payment: {0}", [extractErrorMessage(error)]));
	} finally {
		isSaving.value = false;
	}
}
</script>
