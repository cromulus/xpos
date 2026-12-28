<template>
	<Dialog
		:open="cartStore.showPaymentDialog"
		@update:open="
			(val: boolean) => {
				if (!val) close();
			}
		"
	>
		<DialogContent class="max-w-4xl h-[calc(100vh-2rem)] flex flex-col p-0 gap-0" :hide-close="true">
			<DialogHeader
				class="shrink-0 flex-row items-center justify-between space-y-0 px-5 py-3 border-b border-border"
			>
				<div class="flex items-center gap-3">
					<div
						class="w-8 h-8 rounded-lg bg-linear-to-br from-emerald-500 to-emerald-600 flex items-center justify-center shadow-sm"
					>
						<Wallet class="w-4 h-4 text-white" />
					</div>
					<div>
						<DialogTitle class="text-base">
							{{ cartStore.isReturnMode ? __("Return Payment") : __("Payment") }}
						</DialogTitle>
						<DialogDescription class="text-xs">{{ cartStore.customerName }}</DialogDescription>
					</div>
				</div>
				<div class="flex items-center gap-2">
					<div
						v-if="customerBalance !== null && !cartStore.isReturnMode"
						class="hidden sm:flex items-center gap-2 text-[10px]"
					>
						<span
							v-if="customerBalance > 0"
							class="px-1.5 py-0.5 rounded bg-amber-500/10 text-amber-600 font-medium"
						>
							{{ __("Outstanding") }}: {{ money(customerBalance) }}
						</span>
						<span
							v-if="customerCreditLimit > 0"
							class="px-1.5 py-0.5 rounded bg-blue-500/10 text-blue-600 font-medium"
						>
							{{ __("Credit Limit") }}: {{ money(customerCreditLimit) }}
						</span>
					</div>
					<Badge v-if="cartStore.isReturnMode" variant="warning" class="text-[10px]">
						<RotateCcw class="w-3 h-3" /> {{ __("Return") }}
					</Badge>
					<kbd
						class="hidden sm:inline-flex px-1.5 py-0.5 text-[10px] font-mono text-muted-foreground bg-muted rounded border border-border"
						>Esc</kbd
					>
					<Button variant="ghost" size="icon-sm" @click="close" tabindex="-1">
						<X class="w-5 h-5" />
					</Button>
				</div>
			</DialogHeader>

			<div class="flex-1 flex flex-col lg:flex-row min-h-0 overflow-hidden">
				<div class="flex-1 flex flex-col p-4 gap-3 min-w-0 overflow-y-auto xpos-scrollbar">
					<CashierInitialsField
						v-if="posStore.requireCashierInitials"
						ref="cashierField"
						v-model="cashierInitials"
						:cashiers="posStore.cashiers"
						@done="focusAmountInput"
					/>
					<div
						class="rounded-xl border"
						:class="
							cartStore.isReturnMode
								? 'bg-amber-500/5 border-amber-500/10'
								: 'bg-primary/5 border-primary/10'
						"
					>
						<div class="text-center py-3">
							<p
								class="text-xs font-medium mb-0.5"
								:class="cartStore.isReturnMode ? 'text-amber-600' : 'text-primary'"
							>
								{{ cartStore.isReturnMode ? __("Refund Amount") : __("Amount Due") }}
							</p>
							<p
								class="text-3xl font-extrabold tabular-nums"
								:class="cartStore.isReturnMode ? 'text-amber-600' : 'text-primary'"
							>
								{{ money(Math.abs(cartStore.grandTotal)) }}
							</p>
							<!-- The server changed the cart (e.g. the customer's own stored grain on a $0 line):
							     this is the ticket that will post, and the amount above is its total. -->
							<ul v-if="cartStore.serverLinesDiffer" class="mt-2 px-4 text-xs text-left text-muted-foreground">
								<li v-for="(line, index) in cartStore.serverPreview?.items" :key="index" class="flex justify-between gap-2">
									<span>{{ line.description && line.stored_grain ? line.description : line.item_name }} · {{ line.qty }} {{ line.uom }}</span>
									<span class="tabular-nums">{{ money(line.amount) }}</span>
								</li>
							</ul>
						</div>
						<div
							v-if="
								cartStore.summaryTaxes.length > 0 ||
								cartStore.hasPayBalance ||
								cartStore.offerItemDiscountTotal > 0 ||
								cartStore.offerGrandTotalDiscountPct > 0 ||
								cartStore.appliedCoupon
							"
							class="px-4 pb-3 pt-1 border-t border-border/50"
						>
							<div class="flex items-center justify-between text-xs text-muted-foreground mb-1">
								<span>{{ __("Subtotal") }}</span>
								<span>{{ money(cartStore.summarySubtotal) }}</span>
							</div>
							<!-- The cart summary's taxes: once the site priced a cart with mix orders,
							     the orders' own tax, never the till's estimate (MuleCity-3urg). -->
							<div
								v-for="(tax, idx) in cartStore.summaryTaxes"
								:key="idx"
								class="flex items-center justify-between text-xs text-muted-foreground"
							>
								<span class="flex items-center gap-1">
									{{ tax.description }}
									<span v-if="tax.rate" class="text-[10px]">{{ taxRate(tax.rate) }}</span>
									<span
										v-if="tax.included_in_print_rate"
										class="text-[9px] text-blue-500"
										>{{ __("incl.") }}</span
									>
								</span>
								<span :class="tax.included_in_print_rate ? 'text-blue-500' : ''">
									{{ tax.included_in_print_rate ? "" : "+" }}{{ money(tax.amount) }}
								</span>
							</div>
							<!-- A payment on account in the cart (MuleCity-biez): no tax, added last. -->
							<div
								v-if="cartStore.hasPayBalance"
								class="flex items-center justify-between text-xs text-muted-foreground"
								data-testid="payment-pay-balance"
							>
								<span>{{ __("Pay balance (on account)") }}</span>
								<span>+{{ money(cartStore.payBalanceAmount) }}</span>
							</div>
							<div
								v-if="cartStore.offerItemDiscountTotal > 0"
								class="flex items-center justify-between text-xs text-emerald-600 dark:text-emerald-400"
							>
								<span>{{ __("Offer Discount") }}</span>
								<span>-{{ money(cartStore.offerItemDiscountTotal) }}</span>
							</div>
							<div
								v-if="cartStore.offerGrandTotalDiscountPct > 0"
								class="flex items-center justify-between text-xs text-emerald-600 dark:text-emerald-400"
							>
								<span
									>{{ __("Offer") }} ({{
										percent(cartStore.offerGrandTotalDiscountPct)
									}})</span
								>
								<span>-{{ money(paymentOfferGrandDiscount) }}</span>
							</div>
							<div
								v-if="cartStore.appliedCoupon"
								class="flex items-center justify-between text-xs text-violet-600 dark:text-violet-400"
							>
								<span
									>{{ __("Coupon") }}:
									{{
										cartStore.appliedCoupon.coupon_code || cartStore.appliedCoupon.name
									}}</span
								>
								<span class="text-[10px]">{{ __("Applied") }}</span>
							</div>
						</div>
					</div>

					<!-- Custom mixes to order (Mule City, MuleCity-3j1m): paid now or at pickup. -->
					<div v-if="cartStore.hasOrderLines && cartStore.counterQuote" data-testid="mix-pay-mode" class="space-y-2">
						<h3 class="text-xs font-semibold text-muted-foreground uppercase tracking-wider">
							{{ __("Custom mix order") }}
						</h3>
						<div class="flex gap-2">
							<button
								v-for="mode in mixPayModes"
								:key="mode.value"
								type="button"
								:data-pay-mode="mode.value"
								class="flex-1 px-3 py-2 rounded-md border text-sm"
								:class="cartStore.mixPayMode === mode.value ? 'border-primary bg-primary/10 font-semibold' : 'border-border'"
								@click="cartStore.mixPayMode = mode.value"
							>
								{{ mode.label }}
							</button>
						</div>
						<p class="text-xs text-muted-foreground" data-testid="mix-pay-summary">
							{{ __("Today's ticket {0}. Mix order {1}, pickup {2}: {3}.", [
								formatWithSymbol(invoiceCurrency, cartStore.counterQuote.ticket_due),
								formatWithSymbol(invoiceCurrency, cartStore.counterQuote.orders_total),
								cartStore.pickupDate,
								cartStore.mixPayMode === "now" ? __("paid now") : __("due at pickup"),
							]) }}
						</p>
						<!-- An answer, not an error: shown here, never as a red toast or in the error log (MuleCity-ra6h). -->
						<p v-if="mixRefusal" class="text-xs font-semibold text-amber-700 dark:text-amber-400" data-testid="mix-refusal">
							{{ mixRefusal }}
						</p>
					</div>

					<div>
						<div class="flex items-center justify-between mb-2">
							<h3 class="text-xs font-semibold text-muted-foreground uppercase tracking-wider">
								{{ __("Method") }}
							</h3>
							<div class="flex items-center gap-1">
								<kbd
									class="px-1 py-0.5 text-[9px] font-mono text-muted-foreground bg-muted rounded border border-border"
									>&larr;</kbd
								>
								<kbd
									class="px-1 py-0.5 text-[9px] font-mono text-muted-foreground bg-muted rounded border border-border"
									>&rarr;</kbd
								>
							</div>
						</div>
						<div class="flex gap-2 flex-wrap">
							<button
								v-for="(method, idx) in availableMethods"
								:key="method.mode_of_payment"
								:ref="
									(el) => {
										if (el) methodRefs[idx] = el as HTMLButtonElement;
									}
								"
								data-testid="payment-method"
								:data-mode="method.mode_of_payment"
								@click="selectMethod(method.mode_of_payment)"
								@keydown.left.prevent="focusMethod(idx - 1)"
								@keydown.right.prevent="focusMethod(idx + 1)"
								@keydown.down.prevent="focusAmountInput"
								class="flex-1 min-w-20 p-2.5 rounded-xl border-2 text-center transition-all duration-150 focus:outline-none focus:ring-2 focus:ring-ring"
								:class="
									selectedMethod === method.mode_of_payment
										? 'border-primary bg-primary/5 text-primary shadow-sm'
										: 'border-border bg-card text-muted-foreground hover:border-muted-foreground/30'
								"
							>
								<div class="text-lg mb-0.5">
									<component
										:is="getMethodIcon(method.mode_of_payment)"
										class="w-5 h-5 mx-auto"
									/>
								</div>
								<p class="text-[11px] font-medium truncate">
									{{ tenderLabel(method.mode_of_payment) }}
								</p>
							</button>
							<!-- Mule City: charge the ticket to the customer's account (a credit sale). -->
							<button
								v-if="showOnAccount"
								type="button"
								data-testid="payment-method"
								:data-mode="ON_ACCOUNT"
								@click="selectOnAccount"
								class="flex-1 min-w-20 p-2.5 rounded-xl border-2 text-center transition-all duration-150 focus:outline-none focus:ring-2 focus:ring-ring"
								:class="
									chargingToAccount
										? 'border-primary bg-primary/5 text-primary shadow-sm'
										: 'border-border bg-card text-muted-foreground hover:border-muted-foreground/30'
								"
							>
								<div class="text-lg mb-0.5">
									<NotebookPen class="w-5 h-5 mx-auto" />
								</div>
								<p class="text-[11px] font-medium truncate">{{ __("On Account") }}</p>
							</button>
							<!-- Mule City: a return's refund left on the account, or mailed as a check (MuleCity-rj2o). -->
							<button
								v-for="refund in accountRefunds"
								:key="refund"
								type="button"
								data-testid="payment-method"
								:data-mode="refund"
								@click="selectAccountRefund(refund)"
								class="flex-1 min-w-20 p-2.5 rounded-xl border-2 text-center transition-all duration-150 focus:outline-none focus:ring-2 focus:ring-ring"
								:class="
									selectedMethod === refund
										? 'border-primary bg-primary/5 text-primary shadow-sm'
										: 'border-border bg-card text-muted-foreground hover:border-muted-foreground/30'
								"
							>
								<div class="text-lg mb-0.5">
									<component :is="refund === REFUND_MAIL_CHECK ? Mail : NotebookPen" class="w-5 h-5 mx-auto" />
								</div>
								<p class="text-[11px] font-medium truncate">{{ __(refundLabel(refund)) }}</p>
							</button>
							<!-- Mule City: a payment toward what the customer already owes (Bill 2026-09-29,
							     MuleCity-nfxn.3). Opens Receive on Account; this ticket stays in the cart. -->
							<button
								v-if="canReceiveOnAccount && !cartStore.hasPayBalance"
								type="button"
								data-testid="receive-on-account"
								class="flex-1 min-w-20 p-2.5 rounded-xl border-2 text-center transition-all duration-150 focus:outline-none focus:ring-2 focus:ring-ring border-border bg-card text-muted-foreground hover:border-muted-foreground/30"
								@click="openReceiveOnAccount"
							>
								<div class="text-lg mb-0.5">
									<HandCoins class="w-5 h-5 mx-auto" />
								</div>
								<p class="text-[11px] font-medium truncate">{{ __("Receive on Account") }}</p>
							</button>
						</div>
					</div>

					<p v-if="refundingToAccount" class="text-sm text-foreground" data-testid="refund-to-account-note">
						{{
							selectedMethod === REFUND_MAIL_CHECK
								? __("Nothing is paid out now. {0} stays on {1}'s account until the accountant mails the check; the return is sent to them.", [formatWithSymbol(invoiceCurrency, Math.abs(cartStore.grandTotal)), cartStore.customerName])
								: __("Nothing is paid out now. {0} is a credit on {1}'s account, used on their next tickets.", [formatWithSymbol(invoiceCurrency, Math.abs(cartStore.grandTotal)), cartStore.customerName])
						}}
					</p>
					<div v-if="asksCheckNumber" class="space-y-1">
						<label for="check-number" class="text-xs font-semibold text-muted-foreground uppercase tracking-wider">
							{{ cartStore.isReturnMode ? __("Number of the refund check") : __("Check number") }}
						</label>
						<Input
							id="check-number"
							v-model="checkNumber"
							data-testid="check-number"
							inputmode="numeric"
							autocomplete="off"
							:placeholder="__('Required')"
						/>
					</div>
					<div>
						<div class="flex items-center justify-between mb-1.5">
							<label
								class="text-xs font-semibold text-muted-foreground uppercase tracking-wider"
							>
								{{ __("Tendered") }}</label
							>
							<Button
								v-if="!isSplitPayment"
								variant="link"
								size="sm"
								class="text-xs h-auto p-0"
								@click="enableSplitPayment"
							>
								{{ __("Split Payment") }}
							</Button>
						</div>
						<NumberInput
							ref="amountInput"
							v-model="tenderedAmount"
							:min="0"
							:precision="selectedPrecision"
							class="text-center text-xl font-bold tracking-wider py-3"
							:select-on-focus="true"
							@keydown.enter.stop.prevent="handleAmountInputSubmit"
							@keydown.up.prevent="focusMethodByIndex"
							@keydown.down.prevent="focusFirstQuickAmount"
						/>

						<div v-if="selectedIsForeign" class="mt-1.5 space-y-1">
							<p v-if="selectedRateMissing" class="text-xs font-medium text-destructive">
								{{
									__("No exchange rate for {0}. Set today's rate before accepting it.", [
										selectedCurrency,
									])
								}}
							</p>
							<template v-else>
								<p class="text-xs text-muted-foreground">
									{{ formatWithSymbol(selectedCurrency, tenderedAmount) }}
									{{ __("at") }} {{ formatFor(invoiceCurrency, selectedRate) }} =
									<span class="font-semibold text-foreground">
										{{
											formatWithSymbol(
												invoiceCurrency,
												convertToBase(
													selectedCurrency,
													invoiceCurrency,
													tenderedAmount,
													selectedRate,
												),
											)
										}}
									</span>
								</p>
								<p
									:class="
										selectedRateIsStale
											? 'text-xs font-medium text-amber-600 dark:text-amber-500'
											: 'text-xs text-muted-foreground'
									"
								>
									{{
										selectedRateIsStale
											? __("Rate is from {0} and has not been updated today.", [
													selectedRateDate,
												])
											: __("Rate as of {0}", [selectedRateDate])
									}}
								</p>
							</template>
						</div>
					</div>

					<div v-if="isSplitPayment" class="space-y-2">
						<Button
							variant="outline"
							size="sm"
							class="w-full"
							@click="addSplitPayment"
							:disabled="!selectedMethod || tenderedAmount <= 0"
						>
							<Plus class="w-4 h-4" />
							Add {{ selectedMethod }} &mdash;
							{{ formatWithSymbol(selectedCurrency, tenderedAmount) }}
						</Button>

						<div v-if="splitPayments.length > 0" class="space-y-1">
							<div
								v-for="(sp, idx) in splitPayments"
								:key="sp.id"
								class="flex items-center justify-between bg-muted rounded-lg px-3 py-2 text-sm"
							>
								<div class="flex items-center gap-2">
									<component :is="getMethodIcon(sp.mode_of_payment)" class="w-5 h-5" />
									<span class="font-medium text-foreground">{{ tenderLabel(sp.mode_of_payment) }}</span>
								</div>
								<div class="flex items-center gap-2">
									<div class="text-right">
										<span class="font-bold text-foreground">
											{{ formatWithSymbol(sp.currency, sp.native_amount) }}
										</span>
										<span
											v-if="sp.currency !== invoiceCurrency"
											class="block text-xs text-muted-foreground"
										>
											@ {{ formatFor(invoiceCurrency, sp.exchange_rate) }} =
											{{ formatWithSymbol(invoiceCurrency, sp.base_amount) }}
										</span>
									</div>
									<button
										@click="removeSplitPayment(idx)"
										class="text-muted-foreground hover:text-destructive"
									>
										<X class="w-3.5 h-3.5" />
									</button>
								</div>
							</div>

							<div
								v-if="hasForeignTender"
								class="border-t border-border mt-1 pt-1 space-y-0.5 px-3"
							>
								<div
									v-for="group in tenderByCurrency"
									:key="group.currency"
									class="flex justify-between text-xs text-muted-foreground"
								>
									<span>{{ formatWithSymbol(group.currency, group.native) }}</span>
									<span>{{ formatWithSymbol(invoiceCurrency, group.base) }}</span>
								</div>
							</div>

							<div class="flex justify-between text-sm font-semibold px-3 pt-1">
								<span class="text-muted-foreground">{{ __("Total Paid") }}</span>
								<span class="text-primary">
									{{ formatWithSymbol(invoiceCurrency, splitTotal) }}
								</span>
							</div>
						</div>
					</div>

					<div v-if="!isSplitPayment" class="grid grid-cols-4 gap-1.5">
						<Button
							v-for="(amount, idx) in quickAmounts"
							:key="amount"
							:ref="
								(el) => {
									if (el) quickAmountRefs[idx] = (el as any).$el || el;
								}
							"
							variant="outline"
							size="sm"
							class="active:scale-95"
							@click="setQuickAmount(amount)"
							@keydown.enter.prevent="setQuickAmount(amount)"
							@keydown.up.prevent="focusAmountInput"
							@keydown.down.prevent="focusSubmitBtn"
							@keydown.left.prevent="focusQuickAmount(idx - 1)"
							@keydown.right.prevent="focusQuickAmount(idx + 1)"
						>
							{{ money(amount) }}
						</Button>
					</div>

					<div
						v-if="cartStore.customer && !cartStore.isReturnMode && customerLoyaltyPoints > 0"
						class="bg-violet-500/5 border border-violet-500/20 rounded-xl p-3 space-y-2"
					>
						<div class="flex items-center justify-between">
							<div class="flex items-center gap-2">
								<Gift class="w-4 h-4 text-violet-500" />
								<span class="text-sm font-medium text-foreground">{{
									__("Loyalty Points")
								}}</span>
							</div>
							<Badge variant="secondary" class="text-[10px]">
								{{ customerLoyaltyPoints }} {{ __("pts") }} ({{
									money(customerLoyaltyAmount)
								}})
							</Badge>
						</div>

						<template v-if="cartStore.redeemLoyaltyPoints">
							<div class="flex items-center justify-between text-xs">
								<span class="text-violet-700 dark:text-violet-300 font-medium">
									{{ __("Redeeming") }}: {{ cartStore.loyaltyPoints }} {{ __("pts") }} =
									{{ money(cartStore.loyaltyAmount) }}
								</span>
								<Button
									variant="ghost"
									size="sm"
									class="h-6 px-2 text-[10px] text-destructive"
									@click="
										cartStore.clearLoyalty();
										showLoyaltyInput = false;
									"
								>
									{{ __("Remove") }}
								</Button>
							</div>
						</template>

						<template v-else-if="showLoyaltyInput">
							<div class="space-y-1.5">
								<div class="flex items-center gap-1.5">
									<NumberInput
										v-model="redeemPointsInput"
										:min="1"
										:max="maxRedeemablePoints"
										:precision="0"
										class="flex-1 text-sm"
									/>
									<span class="text-xs text-muted-foreground shrink-0"
										>/ {{ maxRedeemablePoints }} {{ __("pts") }}</span
									>
								</div>
								<p class="text-[11px] text-violet-600 dark:text-violet-400">
									{{ __("Discount") }}: {{ money(redeemInputAmount) }}
								</p>
								<div class="flex gap-1.5">
									<Button
										variant="default"
										size="sm"
										class="flex-1 bg-violet-600 hover:bg-violet-700 text-white text-xs"
										:disabled="redeemPointsInput < 1"
										@click="applyLoyalty"
									>
										{{ __("Apply") }}
									</Button>
									<Button
										variant="outline"
										size="sm"
										class="flex-1 text-xs"
										@click="cancelLoyaltyInput"
									>
										{{ __("Cancel") }}
									</Button>
								</div>
							</div>
						</template>

						<template v-else>
							<Button
								variant="outline"
								size="sm"
								class="w-full text-violet-600 dark:hover:bg-violet-950 text-xs"
								@click="openLoyaltyInput"
							>
								<Gift class="w-3 h-3" />
								{{ __("Redeem Points") }}
							</Button>
						</template>
					</div>

					<div v-if="posStore.allowWriteOffChange && !cartStore.isReturnMode" class="space-y-1">
						<div class="flex items-center justify-between">
							<label
								class="text-xs font-semibold text-muted-foreground uppercase tracking-wider"
							>
								{{ __("Write Off") }}
							</label>
							<span class="text-xs text-muted-foreground">{{
								__("Small remaining amounts")
							}}</span>
						</div>
						<NumberInput
							v-model="writeOffInput"
							:min="0"
							:precision="moneyPrecision"
							placeholder="0.00"
							class="text-sm"
							@change="cartStore.writeOffAmount = writeOffInput || 0"
						/>
					</div>

					<div
						v-if="showChangeAllocator"
						class="mt-auto rounded-xl border border-emerald-500/20 bg-emerald-500/5 p-3 space-y-2"
					>
						<div class="flex items-center justify-between">
							<p class="text-[10px] font-medium text-emerald-600 dark:text-emerald-400">
								{{ __("Change") }}
							</p>
							<p
								class="text-lg font-extrabold text-emerald-700 dark:text-emerald-300 tabular-nums"
							>
								{{ formatWithSymbol(invoiceCurrency, changeAmount) }}
							</p>
						</div>

						<div
							v-for="(leg, idx) in changeLegs"
							:key="`${leg.mode_of_payment}-${idx}`"
							data-testid="change-leg"
							:data-mode="leg.mode_of_payment"
							:data-currency="leg.currency"
						>
							<div class="flex items-center gap-2">
								<component
									:is="getMethodIcon(leg.mode_of_payment)"
									class="w-4 h-4 shrink-0"
								/>
								<span class="text-xs font-medium text-foreground truncate flex-1">
									{{ leg.mode_of_payment }}
								</span>
								<NumberInput
									:model-value="leg.amount"
									:min="0"
									:precision="precisionFor(leg.currency)"
									class="w-28 text-right text-sm py-1"
									data-testid="change-leg-input"
									@update:model-value="updateChangeLeg(idx, Number($event) || 0)"
								/>
								<button
									v-if="changeLegs.length > 1"
									@click="removeChangeLeg(idx)"
									class="text-muted-foreground hover:text-destructive"
								>
									<X class="w-3.5 h-3.5" />
								</button>
							</div>
							<p
								v-if="leg.currency !== invoiceCurrency"
								class="pl-6 text-[10px] text-muted-foreground"
							>
								@ {{ formatFor(invoiceCurrency, leg.exchange_rate) }} =
								{{ formatWithSymbol(invoiceCurrency, leg.base_amount) }}
							</p>
						</div>

						<div class="flex flex-wrap gap-1">
							<Button
								v-for="mode in posStore.cashTenderModes"
								:key="mode.mode_of_payment"
								variant="outline"
								size="sm"
								class="text-xs h-7"
								data-testid="add-change-leg"
								:data-mode="mode.mode_of_payment"
								:disabled="changeRemaining <= 0"
								@click="addChangeLeg(mode.mode_of_payment)"
							>
								<Plus class="w-3 h-3" />
								{{ mode.mode_of_payment }}
								<span v-if="changeRemaining > 0" class="text-muted-foreground">
									{{
										formatWithSymbol(
											mode.pos_tender_currency,
											changeRemainingIn(mode.pos_tender_currency),
										)
									}}
								</span>
							</Button>
						</div>

						<p
							v-if="!changeAllocationValid"
							class="text-xs font-medium text-destructive tabular-nums"
						>
							{{
								__("{0} of change is still unallocated", [
									formatWithSymbol(invoiceCurrency, changeRemaining),
								])
							}}
						</p>
					</div>

					<div class="flex gap-2" :class="showChangeAllocator ? 'mt-2' : 'mt-auto'">
						<div
							v-if="changeAmount > 0 && !showChangeAllocator"
							class="flex-1 bg-emerald-500/5 border border-emerald-500/20 rounded-xl p-3 text-center"
						>
							<p class="text-[10px] font-medium text-emerald-600 dark:text-emerald-400 mb-0.5">
								{{ __("Change") }}
							</p>
							<p
								class="text-lg font-extrabold text-emerald-700 dark:text-emerald-300 tabular-nums"
							>
								{{ formatWithSymbol(invoiceCurrency, changeAmount) }}
							</p>
						</div>
						<div
							v-if="remainingAmount > 0"
							class="flex-1 bg-amber-500/5 border border-amber-500/20 rounded-xl p-3 text-center"
						>
							<p class="text-[10px] font-medium text-amber-600 dark:text-amber-400 mb-0.5">
								{{ remainingLabel }}
							</p>
							<p class="text-lg font-extrabold text-amber-700 dark:text-amber-300 tabular-nums">
								{{ money(remainingAmount) }}
							</p>
							<p
								v-if="outstandingSubmissionHint"
								class="mt-1 text-[10px] font-medium text-amber-600 dark:text-amber-400"
							>
								{{ outstandingSubmissionHint }}
							</p>
						</div>
					</div>

					<div class="space-y-1">
						<div class="flex items-center justify-between">
							<label
								class="text-xs font-semibold text-muted-foreground uppercase tracking-wider"
							>
								{{ __("Posting Date") }}
							</label>
							<span
								v-if="!posStore.allowChangePostingDate"
								class="text-xs text-muted-foreground"
							>
								{{ __("Locked by POS Profile") }}
							</span>
						</div>
						<DateTimePicker
							v-model="cartStore.postingDate"
							mode="date"
							:disabled="!posStore.allowChangePostingDate"
							:clearable="false"
							placeholder="Posting date"
							class="text-sm"
						/>
					</div>
				</div>

				<div class="hidden lg:flex flex-col w-64 border-s border-border p-4 gap-3">
					<h3 class="text-xs font-semibold text-muted-foreground uppercase tracking-wider">
						{{ __("Numpad") }}
					</h3>
					<div class="grid grid-cols-3 gap-1.5 flex-1">
						<Button
							v-for="(key, idx) in numpadKeys"
							:key="key"
							:ref="
								(el) => {
									if (el) numpadRefs[idx] = (el as any).$el || el;
								}
							"
							:variant="key === '⌫' ? 'destructive' : key === 'C' ? 'secondary' : 'outline'"
							class="text-base h-12"
							@click="handleNumpad(key)"
							@keydown.enter.prevent="handleNumpad(key)"
						>
							<Delete v-if="key === '⌫'" class="w-5 h-5" />
							<template v-else>{{ key }}</template>
						</Button>
					</div>
				</div>
			</div>

			<!-- A charge the site refused (credit limit, past due) and its manager override: only when
			     the site provides one (xpos_site charge_override). -->
			<div v-if="chargeRefusal && chargeOverrideOn" class="shrink-0 border-t border-border px-5 py-3">
				<ManagerOverride
					:message="chargeRefusal.message"
					:busy="isSubmitting"
					:error="overrideError"
					@approve="approveOverride"
				/>
			</div>

			<p
				v-if="showPayByCard && cardBlock"
				class="shrink-0 border-t border-border px-5 py-1.5 text-[11px] text-muted-foreground"
				data-testid="pay-by-card-hint"
			>
				{{ cardBlock }}
			</p>

			<DialogFooter
				class="shrink-0 border-t border-border px-5 py-3 bg-muted/30 justify-between sm:justify-between"
			>
				<div class="hidden sm:flex items-center gap-2 text-[10px] text-muted-foreground">
					<kbd class="px-1.5 py-0.5 font-mono bg-muted rounded border border-border">Enter</kbd>
					<span>{{ __("Save & Print") }}</span>
					<span class="mx-1">|</span>
					<kbd class="px-1.5 py-0.5 font-mono bg-muted rounded border border-border"
						>Ctrl+Enter</kbd
					>
					<span>{{ __("Save Only") }}</span>
					<span class="mx-1">|</span>
					<kbd class="px-1.5 py-0.5 font-mono bg-muted rounded border border-border">Esc</kbd>
					<span>{{ __("Cancel") }}</span>
				</div>
				<div class="flex items-center gap-2">
					<Button variant="outline" @click="close" tabindex="-1">{{ __("Cancel") }}</Button>
					<!-- Mule City: the card reader collects the card balance (MuleCity-bjjv.3). -->
					<Button
						v-if="showPayByCard"
						variant="default"
						class="font-medium"
						data-testid="pay-by-card"
						:disabled="isSubmitting || card.busy || !!cardBlock"
						:title="cardBlock || ''"
						@click="payByCard"
					>
						<CreditCard class="w-4 h-4" />
						{{ cardButtonLabel }}
					</Button>
					<Button
						variant="outline"
						class="font-medium"
						data-testid="save-payment"
						:disabled="isSubmitting || !canSubmit"
						@click="submitPayment(false)"
					>
						<template v-if="isSubmitting && !printAfterSave">
							<Loader2 class="w-4 h-4 animate-spin" />
						</template>
						<template v-else>
							<Save class="w-4 h-4" />
						</template>
						{{ __("Save Only") }}
					</Button>
					<Button
						ref="submitBtn"
						:variant="cartStore.isReturnMode ? 'destructive' : 'success'"
						class="font-bold px-4 shadow-md"
						:disabled="isSubmitting || !canSubmit"
						@click="submitPayment(true)"
					>
						<template v-if="isSubmitting && printAfterSave">
							<Loader2 class="w-4 h-4 animate-spin" />
							{{ __("Processing...") }}
						</template>
						<template v-else>
							<Printer class="w-4 h-4" />
							{{ cartStore.isReturnMode ? __("Return & Print") : __("Save & Print") }}
						</template>
					</Button>
				</div>
			</DialogFooter>
		</DialogContent>
	</Dialog>
</template>

<script setup lang="ts">
import { tenderLabel } from "@/utils/tenders";
import { ref, computed, watch, onMounted, onUnmounted, nextTick } from "vue";
import { usePosStore } from "@/stores/posStore";
import { useMoney } from "@/composables/useMoney";
import { useCartStore } from "@/stores/cartStore";
import { useCustomerStore } from "@/stores/customerStore";
import { useAuthStore } from "@/stores/authStore";
import { usePaymentStore } from "@/stores/paymentStore";
import { useCardPaymentStore } from "@/stores/cardPaymentStore";
import { cardPayBlockReason, roundCents } from "@/services/cardTerminal";
import { payBalanceTenderRefusal, type PayBalanceCheckoutResult } from "@/utils/payBalance";
import { call, showSuccess, showError, showInfo, isNetworkError } from "@/services/api";
import { __ } from "@/lib/translate";
import { usePrintInvoice } from "@/composables/usePrintInvoice";
import { submitDurableInvoice } from "@/services/invoiceSubmission";
import { useOfflineSale } from "@/composables/useOfflineSale";
import { isElectron } from "@/services/electronBridge";
import { fiscalizeViaLocalService } from "@/services/fbrLocalService";
import {
	Dialog,
	DialogContent,
	DialogDescription,
	DialogFooter,
	DialogHeader,
	DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { DateTimePicker } from "@/components/ui/datetime-picker";
import { NumberInput } from "@/components/ui/number-input";
import { Badge } from "@/components/ui/badge";
import {
	Wallet,
	X,
	Check,
	Loader2,
	Delete,
	Gift,
	RotateCcw,
	Plus,
	Save,
	Printer,
	Banknote,
	CreditCard,
	Landmark,
	Smartphone,
	FileText,
	DollarSign,
	NotebookPen,
	HandCoins,
	Mail,
} from "lucide-vue-next";
import { Input } from "@/components/ui/input";

import {
	convertToBase,
	formatFor,
	formatWithSymbol,
	precisionFor,
	roundFor,
} from "@/composables/useCurrency";
import {
	buildChangeLeg,
	buildTenderLeg,
	changeBaseTotal,
	changeRemaining as remainingChange,
	groupTenderByCurrency,
	isChangeAllocationValid,
	mergeTenderLeg,
	negateForReturn,
	remainingIn,
	tenderBaseTotal,
	toInvoicePayments,
	type TenderContext,
} from "@/services/tenderLegs";
import type { InvoiceChangeLeg, InvoiceData, InvoicePayment, TenderLeg } from "@/types/pos.types";
import { isOnline, extractErrorMessage, isTabConflictError, isTicketChangedError } from "@/utils";
import { ON_ACCOUNT, canChargeToAccount } from "@/utils/onAccount";
import {
	ACCOUNT_REFUNDS,
	REFUND_MAIL_CHECK,
	REFUND_PAID_OUT,
	canRefundToAccount,
	isAccountRefund,
	refundLabel,
	isCheckMode,
	withCheckNumber,
} from "@/utils/refundMethod";
import { useCustomerAccount } from "@/composables/useCustomerAccount";
import { cachedDeliveryPolicy } from "@/composables/useDelivery";
import { isWalkInCustomer, type DeliveryPolicy } from "@/services/delivery";
import { checkCustomerProblem, checkNumberProblem } from "@/utils/checkTender";
import CashierInitialsField from "@/components/dialogs/CashierInitialsField.vue";
import ManagerOverride from "@/components/dialogs/ManagerOverride.vue";
import { requireSiteMethod, siteFeature } from "@/services/siteExtensions";
import { mixOrderPrintUrl, payBalanceReceiptFormat } from "@/services/printFormats";
// The site's manager override for a refused charge (xpos_site charge_override); off without one.
const chargeOverrideOn = computed(() => siteFeature("charge_override"));
import { isChargeRefusal, isOverrideAnswer, payWithOverride } from "@/services/chargeOverride";
import { applyCashier, cashierInitialsOk, normalizeInitials } from "@/utils/cashierInitials";
import { nowDate } from "@/utils/datetime";
import {
	isPaymentDialogSaveAndPrintShortcut,
	isPaymentDialogSaveOnlyShortcut,
} from "@/components/dialogs/paymentDialogShortcuts";

const posStore = usePosStore();
const { moneyPrecision, percent, taxRate } = useMoney();
const { printInvoice, printInvoiceLocal } = usePrintInvoice();
const { completeOfflineSale } = useOfflineSale();
const cartStore = useCartStore();
const customerStore = useCustomerStore();
const authStore = useAuthStore();
const paymentStore = usePaymentStore();
const card = useCardPaymentStore();

const amountInput = ref<InstanceType<typeof NumberInput> | null>(null);
// Who rang this sale on a shared login (MuleCity-fb00.2); empty on every sale
// because this dialog is mounted afresh each time Pay opens.
const cashierInitials = ref("");
const cashierField = ref<InstanceType<typeof CashierInitialsField> | null>(null);
const receiptCashier = computed(
	() => (posStore.requireCashierInitials && normalizeInitials(cashierInitials.value)) || authStore.userFullName,
);
const submitBtn = ref<InstanceType<typeof Button> | null>(null);
const methodRefs: Record<number, HTMLButtonElement> = {};
const quickAmountRefs: Record<number, HTMLElement> = {};
const numpadRefs: Record<number, HTMLElement> = {};

const selectedMethod = ref("");
const tenderedAmount = ref(0);
const isSubmitting = ref(false);
const writeOffInput = ref(0);
const printAfterSave = ref(false);

const isSplitPayment = ref(false);
const splitPayments = ref<TenderLeg[]>([]);

const changeLegs = ref<InvoiceChangeLeg[]>([]);
const changeTouched = ref(false);

const customerLoyaltyPoints = ref(0);
const customerLoyaltyAmount = ref(0);
const customerConversionFactor = ref(1);
const customerBalance = ref<number | null>(null);
const customerCreditLimit = ref(0);

const showLoyaltyInput = ref(false);
const redeemPointsInput = ref(0);

const numpadKeys = ["7", "8", "9", "4", "5", "6", "1", "2", "3", "C", "0", "⌫"];

const availableMethods = computed(() => {
	// The card reader's mode is filled in only by the payments app on capture (MuleCity-bjjv.3).
	const methods = posStore.paymentMethods.filter((method) => !card.isCardMode(method.mode_of_payment));
	if (methods.length > 0) return methods;
	return [{ mode_of_payment: "Cash" }, { mode_of_payment: "Card" }];
});

const quickAmounts = computed(() => {
	const total = Math.abs(cartStore.grandTotal);
	const amounts: number[] = [];
	const rounded = Math.ceil(total);
	amounts.push(rounded);
	amounts.push(Math.ceil(total / 10) * 10);
	amounts.push(Math.ceil(total / 50) * 50);
	amounts.push(Math.ceil(total / 100) * 100);
	return [...new Set(amounts)].sort((a, b) => a - b).slice(0, 4);
});

const invoiceCurrency = computed(() => posStore.invoiceCurrency || posStore.currency || "");

const selectedCurrency = computed(
	() => posStore.tenderCurrencyFor(selectedMethod.value) || invoiceCurrency.value,
);
const selectedRate = computed(() => posStore.tenderRateFor(selectedMethod.value));
const selectedPrecision = computed(() => precisionFor(selectedCurrency.value));
const selectedIsForeign = computed(() => selectedCurrency.value !== invoiceCurrency.value);
const selectedRateDate = computed(() => posStore.tenderModeFor(selectedMethod.value)?.rate_date || "");

const selectedRateIsStale = computed(
	() => selectedIsForeign.value && !!selectedRateDate.value && selectedRateDate.value < nowDate(),
);
const selectedRateMissing = computed(() => selectedIsForeign.value && !selectedRate.value);

const tenderContext = computed<TenderContext>(() => ({
	invoiceCurrency: invoiceCurrency.value,
	modeInfo: (mode: string) => posStore.tenderModeFor(mode),
}));

function buildLeg(mode: string, nativeAmount: number, id?: string): TenderLeg {
	return buildTenderLeg(mode, nativeAmount, tenderContext.value, id);
}

const { canReceive: canReceiveOnAccount, openReceiveOnAccount } = useCustomerAccount();

// "On Account": the whole ticket is charged, so nothing is tendered.
const chargingToAccount = computed(() => selectedMethod.value === ON_ACCOUNT && !isSplitPayment.value);

// A return's refund (MuleCity-rj2o): paid out (a check needs its number), or left on the account.
const accountRefunds = computed<string[]>(() =>
	canRefundToAccount({
		isReturnMode: cartStore.isReturnMode,
		online: isOnline(),
		customer: cartStore.customer?.name,
		defaultCustomer: posStore.defaultCustomer,
	})
		? [...ACCOUNT_REFUNDS]
		: [],
);
const refundingToAccount = computed(
	() => cartStore.isReturnMode && isAccountRefund(selectedMethod.value) && !isSplitPayment.value,
);
const checkNumber = ref("");
/** The offline receipt's facts, a check row with its number (the store copy's "Paid by Check #N", MuleCity-kqqk). */
function receiptSnapshot() {
	const snapshot = cartStore.getReceiptSnapshot("", receiptCashier.value);
	return { ...snapshot, payments: withCheckNumber(snapshot.payments, checkNumber.value) };
}
// The site's walk-in accounts (the cached delivery policy), for the check refusal.
const walkInPolicy = ref<Pick<DeliveryPolicy, "walk_in_customers"> | null>(null);
const asksCheckNumber = computed(() =>
	!refundingToAccount.value &&
	(isSplitPayment.value
		? splitPayments.value.some((leg) => isCheckMode(leg.mode_of_payment))
		: isCheckMode(selectedMethod.value)),
);
const mixPayModes = [
	{ value: "now" as const, label: __("Pay now") },
	{ value: "pickup" as const, label: __("Pay at pickup") },
];
// A prepaid mix is paid with cash, card or check, never on account.
// A Pay balance line (MuleCity-biez) is paid now too: never charged back to the account.
const showOnAccount = computed(() =>
	!cartStore.hasPayBalance &&
	!(cartStore.hasOrderLines && cartStore.mixPayMode === "now") &&
	canChargeToAccount({
		allowCreditSale: !!posStore.allowCreditSale,
		online: isOnline(),
		isReturnMode: cartStore.isReturnMode,
		customer: cartStore.customer?.name,
		defaultCustomer: posStore.defaultCustomer,
	}),
);

const activeLegs = computed<TenderLeg[]>(() => {
	if (isSplitPayment.value) return splitPayments.value;
	if (chargingToAccount.value || refundingToAccount.value) return [];
	if (!selectedMethod.value || tenderedAmount.value <= 0) return [];
	return [buildLeg(selectedMethod.value, tenderedAmount.value, "single")];
});

const splitTotal = computed(() => tenderBaseTotal(splitPayments.value, invoiceCurrency.value));
const legsBaseTotal = computed(() => tenderBaseTotal(activeLegs.value, invoiceCurrency.value));

const tenderByCurrency = computed(() => groupTenderByCurrency(activeLegs.value, invoiceCurrency.value));

const hasForeignTender = computed(() =>
	activeLegs.value.some((leg) => leg.currency !== invoiceCurrency.value),
);

const maxRedeemablePoints = computed(() => {
	const total = Math.abs(cartStore.grandTotal);
	const conversionFactor = customerConversionFactor.value || 1;
	const maxByTotal = Math.floor(total / conversionFactor);
	return Math.min(customerLoyaltyPoints.value, maxByTotal);
});

const redeemInputAmount = computed(() => {
	return redeemPointsInput.value * (customerConversionFactor.value || 1);
});

const paymentOfferGrandDiscount = computed(() => {
	if (cartStore.offerGrandTotalDiscountPct <= 0) return 0;
	const taxAmt = cartStore.calculatedTaxes
		.filter((t) => !t.included_in_print_rate)
		.reduce((s, t) => s + t.amount, 0);
	const base = cartStore.subtotal + taxAmt - cartStore.offerItemDiscountTotal;
	return (base * cartStore.offerGrandTotalDiscountPct) / 100;
});

const effectiveTendered = computed(() => legsBaseTotal.value);

const changeAmount = computed(() => {
	const total = Math.abs(cartStore.grandTotal);
	const diff = roundCurrency(effectiveTendered.value - total);
	return diff > 0 ? diff : 0;
});

const remainingAmount = computed(() => {
	const total = Math.abs(cartStore.grandTotal);
	const diff = roundCurrency(total - effectiveTendered.value);
	return diff > 0 ? diff : 0;
});

const hasRecordedPayment = computed(() => roundCurrency(effectiveTendered.value) > 0);

const defaultChangeMode = computed(() => {
	const modes = posStore.cashTenderModes;
	const configured = modes.find((mode) => mode.mode_of_payment === posStore.cashModeOfPayment);
	if (configured) return configured.mode_of_payment;
	const inInvoiceCurrency = modes.find((mode) => mode.pos_tender_currency === invoiceCurrency.value);
	return (inInvoiceCurrency || modes[0])?.mode_of_payment || posStore.cashModeOfPayment;
});

function buildChangeLegFor(mode: string, nativeAmount: number): InvoiceChangeLeg {
	return buildChangeLeg(mode, nativeAmount, tenderContext.value);
}

const changeAllocatedBase = computed(() => changeBaseTotal(changeLegs.value, invoiceCurrency.value));

const changeRemaining = computed(() =>
	remainingChange(changeAmount.value, changeLegs.value, invoiceCurrency.value),
);

const changeAllocationValid = computed(() =>
	isChangeAllocationValid(changeAmount.value, changeLegs.value, invoiceCurrency.value),
);

const showChangeAllocator = computed(
	() => changeAmount.value > 0 && posStore.allowMixedCurrencyTender && !cartStore.isReturnMode,
);

watch(
	changeAmount,
	(amount) => {
		if (amount <= 0 || cartStore.isReturnMode) {
			changeLegs.value = [];
			changeTouched.value = false;
			return;
		}
		if (!changeTouched.value) {
			changeLegs.value = [buildChangeLegFor(defaultChangeMode.value, amount)];
		}
	},
	{ immediate: true },
);

function addChangeLeg(mode: string) {
	const native = changeRemainingIn(posStore.tenderCurrencyFor(mode));
	changeTouched.value = true;
	changeLegs.value.push(buildChangeLegFor(mode, native));
}

function updateChangeLeg(index: number, nativeAmount: number) {
	const leg = changeLegs.value[index];
	if (!leg) return;
	changeTouched.value = true;
	changeLegs.value[index] = buildChangeLegFor(leg.mode_of_payment, nativeAmount);
}

function removeChangeLeg(index: number) {
	changeTouched.value = true;
	changeLegs.value.splice(index, 1);
}

function changeRemainingIn(currency: string): number {
	const mode = posStore.cashTenderModes.find((m) => m.pos_tender_currency === currency);
	return remainingIn(changeRemaining.value, currency, invoiceCurrency.value, mode?.exchange_rate || 0);
}

const canSubmitOutstanding = computed(() => {
	if (cartStore.isReturnMode || remainingAmount.value <= 0) return false;
	// A charge is chosen explicitly with the "On Account" tender (Mule City),
	// only offered online: the credit limit is checked on the server.
	if (chargingToAccount.value) return showOnAccount.value;
	return hasRecordedPayment.value && posStore.allowPartialPayment;
});

const remainingLabel = computed(() => {
	return canSubmitOutstanding.value ? __("Outstanding After Save") : __("Remaining");
});

const outstandingSubmissionHint = computed(() => {
	if (!canSubmitOutstanding.value) return "";
	if (chargingToAccount.value) {
		return __("Charged to {0}'s account; the store copy prints for their signature.", [cartStore.customerName]);
	}
	return __("Invoice will be submitted with a partial payment.");
});

const canSubmit = computed(() => {
	if (cartStore.isEmpty) return false;
	if (!cashierInitialsOk(posStore.requireCashierInitials, posStore.cashiers, cashierInitials.value)) return false;
	if (selectedRateMissing.value) return false;
	if (refundingToAccount.value) return true;
	const total = roundCurrency(Math.abs(cartStore.grandTotal));
	if (total <= 0) return true;
	if (remainingAmount.value > 0) {
		return canSubmitOutstanding.value;
	}
	if (!changeAllocationValid.value) return false;
	if (!isSplitPayment.value && !selectedMethod.value) return false;
	return roundCurrency(effectiveTendered.value) >= total;
});

// ---------------------------------------------------------------- Pay by Card (MuleCity-bjjv.3)
// Split payment: the cash legs are taken first and the card collects the rest.
// One tender: the card collects the whole ticket.
const cardCashLegs = computed<TenderLeg[]>(() =>
	isSplitPayment.value ? splitPayments.value.filter((leg) => Math.abs(leg.base_amount || 0) > 0) : [],
);
const cardCash = computed(() => roundCents(tenderBaseTotal(cardCashLegs.value, invoiceCurrency.value)));
const showPayByCard = computed(() => card.config.enabled && !cartStore.isReturnMode);
const cardBlock = computed(() =>
	cardPayBlockReason({
		config: card.config,
		online: isOnline(),
		electron: isElectron(),
		isReturn: cartStore.isReturnMode,
		onAccount: chargingToAccount.value,
		hasOrderLines: cartStore.hasOrderLines,
		paysBalance: cartStore.hasPayBalance,
		billsAnOrder: cartStore.items.some((item) => !!(item as { so_detail?: string }).so_detail),
		redeemsPoints: !!cartStore.redeemLoyaltyPoints,
		writeOff: writeOffInput.value || 0,
		total: roundCents(Math.abs(cartStore.grandTotal)),
		cash: cardCash.value,
		nonCashLegs: cardCashLegs.value
			.filter((leg) => (posStore.tenderModeFor(leg.mode_of_payment)?.type || "") !== "Cash")
			.map((leg) => leg.mode_of_payment),
		foreignTender: cardCashLegs.value.some((leg) => leg.currency !== invoiceCurrency.value),
	}),
);
const cardButtonLabel = computed(() => {
	const due = roundCents(Math.abs(cartStore.grandTotal) - cardCash.value);
	return due > 0 ? __("Pay {0} by Card", [money(due)]) : __("Pay by Card");
});

/** The cart for the card reader: the cash legs only; the server adds the card row at 0.00. */
function buildCardPayload(): InvoiceData {
	const invoiceData = buildInvoicePayload();
	invoiceData.payments = toInvoicePayments(cardCashLegs.value, invoiceCurrency.value);
	delete invoiceData.change_amount;
	delete invoiceData.pos_change_legs;
	delete invoiceData.is_credit_sale;
	return invoiceData;
}

async function payByCard() {
	if (isSubmitting.value || card.busy || cardBlock.value) return;
	if (!cashierInitialsOk(posStore.requireCashierInitials, posStore.cashiers, cashierInitials.value)) {
		showError(__("Enter your cashier initials to complete this sale."));
		return;
	}
	// The card pays what the tender does not cover, so only the cart checks apply here.
	if (cartStore.isEmpty || !cartStore.customer?.name) {
		showError(cartStore.isEmpty ? __("Cart is empty") : __("Customer is required"));
		return;
	}
	if (cartStore.items.some((item) => item.qty <= 0)) {
		showError(__("All items must have positive quantities"));
		return;
	}
	const stockCheck = await cartStore.revalidateStock();
	if (!stockCheck.valid) {
		showError(stockCheck.messages.join("\n"));
		return;
	}
	if (posStore.requireCashierInitials) posStore.rememberCashier(cashierInitials.value);
	await card.begin({
		profile: posStore.profileName,
		invoiceData: buildCardPayload() as unknown as Record<string, unknown>,
		cash: cardCash.value,
		withPrint: true,
	});
}

onMounted(async () => {
	void cachedDeliveryPolicy()
		.then((policy) => (walkInPolicy.value = policy))
		.catch(() => (walkInPolicy.value = null));
	if (!posStore.allowChangePostingDate || !cartStore.postingDate) {
		cartStore.postingDate = nowDate();
	}

	tenderedAmount.value = roundCurrency(Math.abs(cartStore.grandTotal));
	if (availableMethods.value.length > 0) {
		selectedMethod.value = availableMethods.value[0].mode_of_payment;
	}
	nextTick(() => {
		(cashierField.value ?? amountInput.value)?.focus();
	});

	if (cartStore.customer) {
		try {
			const credit = await paymentStore.fetchAvailableCredit(
				cartStore.customer.name,
				posStore.companyName,
			);
			if (credit) {
				customerLoyaltyPoints.value = credit.loyalty_points || 0;
				customerLoyaltyAmount.value = credit.loyalty_amount || 0;
			}
		} catch {
			/* ignore */
		}

		try {
			if (customerStore.selectedCustomerInfo?.name !== cartStore.customer.name) {
				await customerStore.getCustomerInfo(cartStore.customer.name);
			}
			const info = customerStore.selectedCustomerInfo;
			if (info && info.name === cartStore.customer.name) {
				customerBalance.value = info.balance ?? null;
				customerCreditLimit.value = info.credit_limit ?? 0;
				if ((info.loyalty_points ?? 0) > 0) {
					const conversionFactor = info.loyalty_program?.conversion_factor || 1;
					customerLoyaltyPoints.value = info.loyalty_points!;
					customerConversionFactor.value = conversionFactor;
					customerLoyaltyAmount.value = info.loyalty_points! * conversionFactor;
				}
			}
		} catch {
			/* non-critical */
		}
	}

	document.addEventListener("keydown", handleGlobalKeydown);
});

// A custom-mix order's amount due moves with Pay now / Pay at pickup and when the
// site's quote arrives (Mule City, MuleCity-vz28.17.14.3). The amount tendered was
// set once, on opening, so Pay at pickup showed Amount Due 0.00 with Change 11.48
// (and a mix-only cart sent the 11.48 as cash to give back). It follows the new
// total unless the cashier typed another amount; with nothing due, nothing is
// tendered, whatever was typed (it would all come back as change).
watch(
	() => roundCurrency(Math.abs(cartStore.grandTotal)),
	(newTotal, oldTotal) => {
		if (!cartStore.hasOrderLines || isSplitPayment.value) return;
		if (newTotal > 0 && roundCurrency(tenderedAmount.value) !== oldTotal) return;
		tenderedAmount.value = newTotal;
		nextTick(() => {
			amountInput.value?.setValue(newTotal);
		});
	},
);

watch(
	() => cartStore.loyaltyAmount,
	() => {
		if (!isSplitPayment.value) {
			const newTotal = roundCurrency(Math.abs(cartStore.grandTotal));
			tenderedAmount.value = newTotal;
			nextTick(() => {
				amountInput.value?.setValue(newTotal);
			});
		}
	},
);

onUnmounted(() => {
	document.removeEventListener("keydown", handleGlobalKeydown);
});

function handleAmountInputSubmit(event: KeyboardEvent) {
	if (isSubmitting.value) return;

	if (isPaymentDialogSaveOnlyShortcut(event)) {
		if (canSubmit.value) {
			submitPayment(false);
		}
		return;
	}

	if (isSplitPayment.value) {
		addSplitPayment();
		return;
	}

	if (isPaymentDialogSaveAndPrintShortcut(event) && canSubmit.value) {
		submitPayment(true);
	}
}

function handleGlobalKeydown(e: KeyboardEvent) {
	if (!cartStore.showPaymentDialog || isSubmitting.value) return;

	if (isPaymentDialogSaveOnlyShortcut(e) && canSubmit.value) {
		e.preventDefault();
		e.stopPropagation();
		submitPayment(false);
		return;
	}

	if (isPaymentDialogSaveAndPrintShortcut(e) && canSubmit.value) {
		const target = e.target as HTMLElement;
		if (target.tagName === "INPUT" || target.tagName === "TEXTAREA") return;
		e.preventDefault();
		e.stopPropagation();
		submitPayment(true);
	}
}

function focusMethod(idx: number) {
	const methods = availableMethods.value;
	const clamped = Math.max(0, Math.min(idx, methods.length - 1));
	methodRefs[clamped]?.focus();
	selectMethod(methods[clamped].mode_of_payment);
}

function focusMethodByIndex() {
	const currentIdx = availableMethods.value.findIndex((m) => m.mode_of_payment === selectedMethod.value);
	focusMethod(currentIdx >= 0 ? currentIdx : 0);
}

function focusAmountInput() {
	amountInput.value?.focus();
}

function focusFirstQuickAmount() {
	(quickAmountRefs[0] as HTMLElement)?.focus();
}

function focusQuickAmount(idx: number) {
	const clamped = Math.max(0, Math.min(idx, quickAmounts.value.length - 1));
	(quickAmountRefs[clamped] as HTMLElement)?.focus();
}

function focusSubmitBtn() {
	const el = submitBtn.value?.$el as HTMLElement | undefined;
	(el as HTMLButtonElement)?.focus();
}

function selectMethod(method: string) {
	// Back from "On Account": tender the whole ticket again.
	if ((selectedMethod.value === ON_ACCOUNT || isAccountRefund(selectedMethod.value)) && tenderedAmount.value <= 0) {
		tenderedAmount.value = roundCurrency(Math.abs(cartStore.grandTotal));
	}
	selectedMethod.value = method;
}

function selectAccountRefund(method: string) {
	isSplitPayment.value = false;
	selectedMethod.value = method;
	tenderedAmount.value = 0;
	nextTick(() => amountInput.value?.setValue(0));
}

function selectOnAccount() {
	isSplitPayment.value = false;
	selectedMethod.value = ON_ACCOUNT;
	tenderedAmount.value = 0;
	nextTick(() => amountInput.value?.setValue(0));
}

function setQuickAmount(amount: number) {
	const rounded = roundCurrency(amount);
	tenderedAmount.value = rounded;
	setTimeout(() => {
		amountInput.value?.setValue(rounded);
	});
	focusAmountInput();
}

function enableSplitPayment() {
	isSplitPayment.value = true;
	splitPayments.value = [];
	tenderedAmount.value = 0;
}

function refillTenderRemainder() {
	const owed = Math.max(0, roundCurrency(Math.abs(cartStore.grandTotal) - splitTotal.value));
	const rate = posStore.tenderRateFor(selectedMethod.value) || 1;
	tenderedAmount.value = roundFor(selectedCurrency.value, owed / rate);
}

function addSplitPayment() {
	if (!selectedMethod.value || tenderedAmount.value <= 0) return;
	const leg = buildLeg(selectedMethod.value, tenderedAmount.value);
	mergeTenderLeg(splitPayments.value, leg, tenderContext.value);
	refillTenderRemainder();
}

function removeSplitPayment(idx: number) {
	splitPayments.value.splice(idx, 1);
	refillTenderRemainder();
}

watch(selectedCurrency, (next, prev) => {
	if (!prev || next === prev) return;
	refillTenderRemainder();
});

function openLoyaltyInput() {
	if (maxRedeemablePoints.value <= 0) {
		showInfo(__("No redeemable loyalty points for this invoice total"));
		return;
	}
	redeemPointsInput.value = maxRedeemablePoints.value;
	showLoyaltyInput.value = true;
}

function applyLoyalty() {
	const maxPoints = maxRedeemablePoints.value;
	if (maxPoints <= 0) return;

	const points = Math.min(Math.max(Number(redeemPointsInput.value) || 0, 1), maxPoints);
	const amount = roundCurrency(points * (customerConversionFactor.value || 1));
	if (amount <= 0) return;

	cartStore.setLoyalty(points, amount);
	if (!isSplitPayment.value) {
		const newTotal = roundCurrency(Math.abs(cartStore.grandTotal));
		tenderedAmount.value = newTotal;
		nextTick(() => {
			amountInput.value?.setValue(newTotal);
		});
	}
	showLoyaltyInput.value = false;
}

function cancelLoyaltyInput() {
	showLoyaltyInput.value = false;
}

function getMethodIcon(method: string) {
	const lower = method.toLowerCase();
	if (lower.includes("cash")) return Banknote;
	if (lower.includes("card") || lower.includes("credit") || lower.includes("debit")) return CreditCard;
	if (lower.includes("bank") || lower.includes("transfer")) return Landmark;
	if (lower.includes("mobile") || lower.includes("wallet")) return Smartphone;
	if (lower.includes("check") || lower.includes("cheque")) return FileText;
	return DollarSign;
}

function handleNumpad(key: string) {
	const current = String(tenderedAmount.value || "");
	if (key === "C") {
		tenderedAmount.value = 0;
		return;
	}
	const next = key === "⌫" ? parseFloat(current.slice(0, -1)) : parseFloat(current + key);
	tenderedAmount.value = roundFor(selectedCurrency.value, next || 0);
}

function validateForSubmission(): { valid: boolean; message?: string } {
	if (cartStore.isEmpty) {
		return { valid: false, message: __("Cart is empty") };
	}

	if (!cartStore.customer?.name) {
		return { valid: false, message: __("Customer is required") };
	}

	if (cartStore.isReturnMode) {
		if (!cartStore.returnAgainst) {
			return { valid: false, message: __("Return against invoice is required for returns") };
		}

		const invalidItems = cartStore.items.filter((item) => item.qty >= 0);
		if (invalidItems.length > 0) {
			return { valid: false, message: __("Return items must have negative quantities") };
		}

		if (cartStore.grandTotal >= 0) {
			return { valid: false, message: __("Return total must be negative (refund amount)") };
		}

		const refundCheck = asksCheckNumber.value ? checkNumberProblem(checkNumber.value, true) : null;
		if (refundCheck) return { valid: false, message: refundCheck };
	} else {
		const invalidItems = cartStore.items.filter((item) => item.qty <= 0);
		if (invalidItems.length > 0) {
			return { valid: false, message: __("All items must have positive quantities") };
		}
		// A check taken at the till: its number, and never from the walk-in account (MuleCity-zegl).
		if (asksCheckNumber.value) {
			const problem =
				checkCustomerProblem(
					isWalkInCustomer(cartStore.customer?.name, walkInPolicy.value, posStore.defaultCustomer),
				) || checkNumberProblem(checkNumber.value);
			if (problem) return { valid: false, message: problem };
		}
	}

	if (selectedRateMissing.value) {
		return {
			valid: false,
			message: __("No exchange rate is available for {0}. Set today's rate before accepting it.", [
				selectedCurrency.value,
			]),
		};
	}

	if (!cartStore.isReturnMode && remainingAmount.value > 0 && !canSubmitOutstanding.value) {
		return {
			valid: false,
			message: __("Tendered {0} covers {1}. {2} is still due.", [
				formatWithSymbol(invoiceCurrency.value, effectiveTendered.value),
				formatWithSymbol(invoiceCurrency.value, Math.abs(cartStore.grandTotal)),
				formatWithSymbol(invoiceCurrency.value, remainingAmount.value),
			]),
		};
	}

	if (!changeAllocationValid.value) {
		return {
			valid: false,
			message: __("Change of {0} is not fully allocated. {1} is unaccounted for.", [
				formatWithSymbol(invoiceCurrency.value, changeAmount.value),
				formatWithSymbol(invoiceCurrency.value, changeRemaining.value),
			]),
		};
	}

	return { valid: true };
}

function buildSubmissionPayments(): InvoicePayment[] {
	return withCheckNumber(toInvoicePayments(activeLegs.value, invoiceCurrency.value), checkNumber.value);
}

function buildInvoicePayload(): InvoiceData {
	const shiftName = posStore.posOpeningShift?.name || "";
	const payments = cartStore.isReturnMode
		? negateForReturn(buildSubmissionPayments())
		: buildSubmissionPayments();

	cartStore.setPayments(payments);
	cartStore.setChangeAmount(cartStore.isReturnMode ? 0 : changeAmount.value);
	cartStore.setChangeLegs(cartStore.isReturnMode ? [] : changeLegs.value.filter((leg) => leg.amount > 0));

	const invoiceData = cartStore.getInvoiceData(posStore.profileName, shiftName);
	if (cartStore.previewExpectedTotal !== null) invoiceData.expected_total = cartStore.previewExpectedTotal;
	applyCashier(invoiceData, posStore.requireCashierInitials, cashierInitials.value);

	if (!cartStore.isReturnMode && remainingAmount.value > 0 && chargingToAccount.value && showOnAccount.value) {
		invoiceData.is_credit_sale = true;
	}
	if (cartStore.isReturnMode) {
		invoiceData.pos_refund_method = refundingToAccount.value ? selectedMethod.value : REFUND_PAID_OUT;
	}

	return invoiceData;
}

async function submitPayment(withPrint: boolean = true) {
	if (isSubmitting.value) return;

	if (showLoyaltyInput.value && !cartStore.redeemLoyaltyPoints && (redeemPointsInput.value || 0) > 0) {
		applyLoyalty();
	}

	if (!canSubmit.value) return;

	const validation = validateForSubmission();
	if (!validation.valid) {
		showError(validation.message || "Validation failed");
		return;
	}

	const stockCheck = await cartStore.revalidateStock();
	if (!stockCheck.valid) {
		showError(stockCheck.messages.join("\n"));
		return;
	}

	isSubmitting.value = true;
	printAfterSave.value = withPrint;
	chargeRefusal.value = null;
	overrideError.value = "";
	// Who is at the till: on a shared login the avatar shows these until the next sale (MuleCity-qajl.1).
	if (posStore.requireCashierInitials) posStore.rememberCashier(cashierInitials.value);

	const invoiceData = buildInvoicePayload();
	try {
		const shiftName = posStore.posOpeningShift?.name || "";

		if (cartStore.hasOrderLines) {
			await submitMixOrder(invoiceData, withPrint);
			return;
		}
		// A Pay balance line (MuleCity-biez): the site's checkout, online only, never queued offline.
		if (cartStore.hasPayBalance) {
			await submitPayBalance(invoiceData, withPrint);
			return;
		}

		if (isElectron() && window.electronAPI?.db) {
			const result = await window.electronAPI.db.addPendingInvoice({
				data: {
					...invoiceData,
					pos_opening_shift_local_id: shiftName,
					is_draft: false,
					is_return: cartStore.isReturnMode,
					receipt: receiptSnapshot(),
				},
				customer_name: cartStore.customerName,
				grand_total: cartStore.grandTotal,
			});

			const localId = result.id;
			posStore.lastInvoiceName = `LOCAL-${localId}`;

			if (cartStore.isReturnMode) {
				showSuccess(
					__("Return saved locally (#{0}). It will sync to server automatically.", [localId]),
				);
			} else {
				showSuccess(
					__("Invoice saved locally (#{0}). It will sync to server automatically.", [localId]),
				);
			}

			if (withPrint && localId && window.electronAPI?.print) {
				await printInvoiceLocal(localId);
			}

			cartStore.clearAll();
			return;
		}

		if (!isOnline()) {
			const saved = await completeOfflineSale(invoiceData, {
				withPrint,
				cashier: receiptCashier.value,
			});
			if (!saved) showError(__("Failed to save invoice offline"));
			return;
		}
		const result = await submitDurableInvoice(
			invoiceData,
			receiptSnapshot(),
			async () => {
				let response = await call<CreateInvoiceResult>(
					"xpos.api.invoices.create_invoice",
					{ data: JSON.stringify(invoiceData) },
					undefined,
					{ answers: isOverrideAnswer },
				);
				if (response.status === "fbr_local_required") response = await finalizeWithLocalFbr(response);
				return response;
			},
		);
		await finishSale(result, withPrint);
	} catch (error: unknown) {
		if (chargeOverrideOn.value && isChargeRefusal(error)) {
			// Not an error toast: the message, and a manager override (MuleCity-zstm.13).
			const mix = cartStore.hasOrderLines;
			chargeRefusal.value = {
				message: extractErrorMessage(error),
				// A mix cart is paid again exactly as submitMixOrder sent it.
				invoiceData: mix ? ({ ...invoiceData, pay_mode: cartStore.mixPayMode } as InvoiceData) : invoiceData,
				withPrint,
				mix,
			};
		} else if (isTicketChangedError(error)) {
			showError(extractErrorMessage(error));
			cartStore.ticketChanged(extractErrorMessage(error));
		} else if (isTabConflictError(error)) {
			showError(__("This tab was changed on another terminal. Reload it and try again."));
			close();
			cartStore.openDraftDialog();
		} else if (isNetworkError(error) && cartStore.hasPayBalance) {
			// The payment may or may not have posted: Pay again sends the same cart id, which finds it.
			showError(__("The connection dropped while taking the balance payment. Press Pay again when the till is online; it will not be taken twice."));
		} else if (isNetworkError(error) && cartStore.hasOrderLines) {
			// An order and its advance need the server; never queue them as a plain sale.
			mixRefusal.value = __("Custom mixes can't be ordered offline. Go online, or take the order at the desk.");
		} else if (isNetworkError(error)) {
			const saved = await completeOfflineSale(invoiceData, {
				withPrint,
				cashier: receiptCashier.value,
			});
			if (saved) return;
			showError(__("You are offline. Invoice could not be saved locally."));
		} else {
			showError(__("Payment failed: {0}", [extractErrorMessage(error)]));
		}
		if (!chargeRefusal.value) console.error("Payment error:", error);
	} finally {
		isSubmitting.value = false;
		printAfterSave.value = false;
	}
}

async function finishSale(result: CreateInvoiceResult, withPrint: boolean) {
	posStore.lastInvoiceName = result.name;

	if (cartStore.isReturnMode) {
		showSuccess(__("Return {0} saved successfully!", [result.name]));
	} else {
		showSuccess(__("Invoice {0} saved successfully!", [result.name]));
	}

	cartStore.clearAll();
	if (withPrint && result.name) {
		try {
			await printInvoice(result.name);
		} catch {
			showError(__("Sale saved. Receipt printing failed; use Reprint."));
		}
	}
}

/** A charge the site refused (credit limit or past due) and the cart it refused (MuleCity-zstm.13). */
const chargeRefusal = ref<{ message: string; invoiceData: InvoiceData; withPrint: boolean; mix: boolean } | null>(null);
const overrideError = ref("");

/**
 * Ben or Matt typed their PIN and the reason: pay the same cart again under
 * their approval. The site checks both and posts the sale in one request; the
 * PIN is not kept anywhere on the till.
 */
async function approveOverride({ approver, pin, reason }: { approver: string; pin: string; reason: string }) {
	const refused = chargeRefusal.value;
	if (!refused || isSubmitting.value) return;
	isSubmitting.value = true;
	printAfterSave.value = refused.withPrint;
	overrideError.value = "";
	try {
		if (refused.mix) {
			const result = await payWithOverride<CounterCheckoutResult>(
				refused.invoiceData,
				approver,
				pin,
				reason,
				true,
			);
			chargeRefusal.value = null;
			await finishMixOrder(result, refused.withPrint);
			return;
		}
		const result = await submitDurableInvoice(
			refused.invoiceData,
			receiptSnapshot(),
			() => payWithOverride<CreateInvoiceResult>(refused.invoiceData, approver, pin, reason),
		);
		chargeRefusal.value = null;
		await finishSale(result, refused.withPrint);
	} catch (error: unknown) {
		overrideError.value = extractErrorMessage(error);
	} finally {
		isSubmitting.value = false;
		printAfterSave.value = false;
	}
}

interface CounterCheckoutResult {
	invoice: { name: string } | null;
	orders: { sales_order: string; grand_total: number; advance_paid: number }[];
	change_amount: number;
	duplicate?: boolean;
}

/**
 * Pay for a cart holding custom mixes to order (Mule City, MuleCity-3j1m). The site
 * does it all in one request: the orders (priced and locked at placement), the
 * advance on each when paid now, and XPOS's own ticket for everything else. The
 * ticket prints with an "Ordered today" block; a mix-only cart prints the order.
 */
/** Why a mix order can't be placed right now (offline): shown in the dialog's mix block. */
const mixRefusal = ref("");

async function submitMixOrder(invoiceData: InvoiceData, withPrint: boolean) {
	if (!isOnline()) {
		mixRefusal.value = __("Custom mixes can't be ordered offline. Go online, or take the order at the desk.");
		return;
	}
	mixRefusal.value = "";
	const result = await call<CounterCheckoutResult>(
		requireSiteMethod("mix.checkout"),
		{ data: JSON.stringify({ ...invoiceData, pay_mode: cartStore.mixPayMode }) },
		undefined,
		{ answers: isOverrideAnswer },
	);
	await finishMixOrder(result, withPrint);
}

/**
 * Pay for a cart holding a "Pay balance" line (Bill 2026-11-05, MuleCity-biez). The
 * site does it all in one request: a Payment Entry per tender that pays the balance
 * (card and check first, then cash), then XPOS's own ticket for the rest of the cart.
 * The ticket prints with a "Paid on account" block; a balance-only cart prints the
 * payment receipt. Offline it is refused: nothing is queued.
 */
async function submitPayBalance(invoiceData: InvoiceData, withPrint: boolean) {
	const refusal = payBalanceTenderRefusal({ online: isOnline(), electron: isElectron(), onAccount: !!invoiceData.is_credit_sale });
	if (refusal) {
		showError(__(refusal));
		return;
	}
	const settings = cartStore.payBalanceSettings!;
	const result = await call<PayBalanceCheckoutResult>(settings.checkout_method, { data: JSON.stringify(invoiceData) });
	const paid = money(result.paid_on_account);
	const balance = money(result.balance_after);
	posStore.lastInvoiceName = result.invoice?.name || "";
	showSuccess(
		result.invoice
			? __("Ticket {0} saved; {1} paid on account. Balance now {2}.", [result.invoice.name, paid, balance])
			: __("{0} paid on account. Balance now {1}.", [paid, balance]),
	);
	cartStore.clearAll();
	if (!withPrint) return;
	try {
		if (result.invoice?.name) await printInvoice(result.invoice.name);
		else if (result.payments[0])
			for (const payment of result.payments)
				await printInvoice(payment.payment_entry, {
					doctype: "Payment Entry",
					format: payBalanceReceiptFormat(settings.receipt_format),
				});
	} catch {
		showError(__("Payment saved. Receipt printing failed; use Reprint."));
	}
}

async function finishMixOrder(result: CounterCheckoutResult, withPrint: boolean) {
	const orders = result.orders.map((row) => row.sales_order).join(", ");
	posStore.lastInvoiceName = result.invoice?.name || "";
	showSuccess(
		result.invoice
			? __("Ticket {0} saved; mix ordered on {1}.", [result.invoice.name, orders])
			: __("Mix ordered on {0}.", [orders]),
	);
	cartStore.clearAll();
	if (!withPrint) return;
	try {
		if (result.invoice?.name) {
			await printInvoice(result.invoice.name);
		} else {
			for (const row of result.orders) window.open(mixOrderPrintUrl(row.sales_order), "_blank");
		}
	} catch {
		showError(__("Saved. Printing failed; reprint from the order."));
	}
}

interface CreateInvoiceResult {
	name: string;
	status?: string;
	doctype?: string;
	fbr_payload?: Record<string, unknown>;
	fbr_local_service_url?: string;
}

async function finalizeWithLocalFbr(pending: CreateInvoiceResult): Promise<CreateInvoiceResult> {
	try {
		const { invoiceNumber } = await fiscalizeViaLocalService(
			pending.fbr_payload || {},
			pending.fbr_local_service_url || "",
		);
		return await call<CreateInvoiceResult>("xpos.api.invoices.finalize_fiscal_invoice", {
			name: pending.name,
			fbr_invoice_number: invoiceNumber,
			doctype: pending.doctype,
		});
	} catch (err) {
		await call("xpos.api.invoices.discard_draft_invoice", {
			name: pending.name,
			doctype: pending.doctype,
		}).catch(() => {
			/* best-effort cleanup */
		});
		throw new Error(
			__("FBR fiscalization failed — both the FBR cloud and the local service are unavailable.") +
				" " +
				extractErrorMessage(err),
		);
	}
}

function close() {
	cartStore.closePaymentDialog();
}

function roundCurrency(value: number): number {
	return roundFor(invoiceCurrency.value, value);
}

function formatPrice(price: number | string) {
	return formatFor(invoiceCurrency.value, parseFloat(String(price) || "0"));
}

/** The same amount with the currency symbol, on the side the Currency doctype asks for. */
function money(price: number | string) {
	return formatWithSymbol(invoiceCurrency.value, parseFloat(String(price) || "0"));
}
</script>
