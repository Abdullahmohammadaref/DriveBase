/**
 * Vehicle Financial Calculations — Pure Utility Functions
 *
 * Every financial variable in the DriveBase system is computed here.
 * All pages import from this single source. No calculation logic
 * is duplicated across components.
 *
 * Functions are pure: numbers in → numbers out, no side effects.
 * Nulls and division-by-zero are handled safely (return null or 0).
 */

// =============================================================================
// Configuration
// =============================================================================

/** Annual target return rate for holding cost calculation (10%) */
export const ANNUAL_TARGET_RATE = 0.10

// Total profit, VAT liability, ROI and break-even were removed on 25 Nov 2026 (numbers audit);
// their code is kept in .agents/artifacts/numbers-audit/retired-metrics.md

// =============================================================================
// Helpers
// =============================================================================

function roundMoney(value: number): number {
    return Math.round((value + Number.EPSILON) * 100) / 100
}

function safeNum(value: number | string | null | undefined): number | null {
    if (value === null || value === undefined) return null
    const n = typeof value === "string" ? parseFloat(value) : value
    return Number.isNaN(n) || !Number.isFinite(n) ? null : n
}

// =============================================================================
// Buy Side
// =============================================================================

/** buyNet = buyGross − buyTax */
export function calcBuyNet(
    buyGross: number | null | undefined,
    buyTax: number | null | undefined,
): number | null {
    const g = safeNum(buyGross)
    const t = safeNum(buyTax)
    if (g === null) return null
    return roundMoney(g - (t ?? 0))
}

/** Calculate buyTax from gross price and tax percentage */
export function calcBuyTaxAmount(
    buyGross: number | null | undefined,
    taxPercentage: number | null | undefined,
): number | null {
    const g = safeNum(buyGross)
    const pct = safeNum(taxPercentage)
    if (g === null) return null
    if (pct === null || pct === 0) return 0
    const divisor = 1 + pct / 100
    return roundMoney(g - g / divisor)
}

/** Calculate buyNet from gross and tax percentage */
export function calcBuyNetFromPercentage(
    buyGross: number | null | undefined,
    taxPercentage: number | null | undefined,
): number | null {
    const g = safeNum(buyGross)
    const pct = safeNum(taxPercentage)
    if (g === null) return null
    if (pct === null || pct === 0) return g
    const divisor = 1 + pct / 100
    return roundMoney(g / divisor)
}

// =============================================================================
// Sale Side
// =============================================================================

/** saleNet = saleGross − saleTax */
export function calcSaleNet(
    saleGross: number | null | undefined,
    saleTax: number | null | undefined,
): number | null {
    const g = safeNum(saleGross)
    const t = safeNum(saleTax)
    if (g === null) return null
    return roundMoney(g - (t ?? 0))
}

/** Calculate saleTax from gross price and tax percentage */
export function calcSaleTaxAmount(
    saleGross: number | null | undefined,
    taxPercentage: number | null | undefined,
): number | null {
    const g = safeNum(saleGross)
    const pct = safeNum(taxPercentage)
    if (g === null) return null
    if (pct === null || pct === 0) return 0
    const divisor = 1 + pct / 100
    return roundMoney(g - g / divisor)
}

/** Calculate saleNet from gross and tax percentage */
export function calcSaleNetFromPercentage(
    saleGross: number | null | undefined,
    taxPercentage: number | null | undefined,
): number | null {
    const g = safeNum(saleGross)
    const pct = safeNum(taxPercentage)
    if (g === null) return null
    if (pct === null || pct === 0) return g
    const divisor = 1 + pct / 100
    return roundMoney(g / divisor)
}

/**
 * 26 Nov 2026 (user agreed): a car bought WITHOUT VAT and sold with VAT only owes VAT on the margin.
 * saleTax = margin − margin ÷ (1 + rate), 0 on a loss.
 * Example: buy 3.000, sell 4.000 at 19 % → 1.000 − 840,34 = 159,66 (not 638,66 off the whole price).
 */
export function calcSaleTaxOnMargin(
    saleGross: number | null | undefined,
    buyGross: number | null | undefined,
    taxPercentage: number | null | undefined,
): number | null {
    const g = safeNum(saleGross)
    const b = safeNum(buyGross)
    const pct = safeNum(taxPercentage)
    if (g === null) return null
    if (pct === null || pct === 0 || b === null) return calcSaleTaxAmount(g, pct)
    const margin = g - b
    if (margin <= 0) return 0
    return roundMoney(margin - roundMoney(margin / (1 + pct / 100)))
}

// =============================================================================
// Transaction Aggregation
// =============================================================================

export interface TransactionForCalc {
    amount: number | string | null
    tax: number | string | null
}

export interface ExpenseEarningForCalc {
    type: "expense" | "earning"
    /** as typed (with VAT) */
    amount: number | string | null
    /** without VAT, from the server (27 Nov 2026); falls back to amount when missing */
    net_amount?: number | string | null
}

/** txnNet = txnGross − (txnGross × taxPct / (100 + taxPct)) */
export function calcTxnNet(
    txnGross: number | string | null | undefined,
    taxPercentage: number | string | null | undefined,
): number | null {
    const g = safeNum(txnGross)
    const pct = safeNum(taxPercentage)
    if (g === null) return null
    if (pct === null || pct === 0) return g
    const divisor = 1 + pct / 100
    return roundMoney(g / divisor)
}

/** totalTxnCost = Σ txnNet across all linked transactions */
export function calcTotalTxnCost(
    transactions: TransactionForCalc[] | null | undefined,
): number {
    if (!transactions || transactions.length === 0) return 0
    return roundMoney(
        transactions.reduce((sum, txn) => {
            const net = calcTxnNet(txn.amount, txn.tax)
            return sum + (net ?? 0)
        }, 0),
    )
}

/** Count of transactions linked to this vehicle */
export function countLinkedTransactions(
    transactions: TransactionForCalc[] | null | undefined,
): number {
    return transactions?.length ?? 0
}

/** netExpensesEarnings = Σ earnings − Σ expenses, without VAT (27 Nov 2026, "repairs in") */
export function calcNetExpensesEarnings(
    entries: ExpenseEarningForCalc[] | null | undefined,
): number {
    if (!entries || entries.length === 0) return 0
    return roundMoney(
        entries.reduce((sum, e) => {
            const amt = safeNum(e.net_amount ?? e.amount) ?? 0
            return sum + (e.type === "earning" ? amt : -amt)
        }, 0),
    )
}

/** grossExpensesEarnings = Σ earnings − Σ expenses as typed (with VAT), for the gross cost */
export function calcGrossExpensesEarnings(
    entries: ExpenseEarningForCalc[] | null | undefined,
): number {
    if (!entries || entries.length === 0) return 0
    return roundMoney(
        entries.reduce((sum, e) => {
            const amt = safeNum(e.amount) ?? 0
            return sum + (e.type === "earning" ? amt : -amt)
        }, 0),
    )
}

// =============================================================================
// Derived Metrics
// =============================================================================

/** COGS = buyNet + expenses − earnings (netExpensesEarnings is earnings − expenses, so it is subtracted) */
export function calcCOGS(
    buyNet: number | null | undefined,
    netExpensesEarnings: number | null | undefined = 0,
): number | null {
    const bn = safeNum(buyNet)
    if (bn === null) return null
    return roundMoney(bn - (safeNum(netExpensesEarnings) ?? 0))
}

/** Gross COGS = buyGross + expenses − earnings */
export function calcGrossCOGS(
    buyGross: number | null | undefined,
    netExpensesEarnings: number | null | undefined = 0,
): number | null {
    const bg = safeNum(buyGross)
    if (bg === null) return null
    return roundMoney(bg - (safeNum(netExpensesEarnings) ?? 0))
}

// calcGrossProfit was removed on 26 Nov 2026 (decision 6: one profit figure, the net one);
// its code is kept in .agents/artifacts/numbers-audit/retired-metrics.md

/** netProfit = (saleNet − buyNet) + netExpensesEarnings */
export function calcNetProfit(
    saleNet: number | null | undefined,
    buyNet: number | null | undefined,
    netExpensesEarnings: number | null | undefined = 0,
): number | null {
    const sn = safeNum(saleNet)
    const bn = safeNum(buyNet)
    if (sn === null || bn === null) return null
    const netExp = safeNum(netExpensesEarnings) ?? 0
    return roundMoney(sn - bn + netExp)
}

/** revenue = saleNet */
export function calcRevenue(
    saleNet: number | null | undefined,
): number | null {
    return safeNum(saleNet)
}

/** profitMargin = (netProfit ÷ saleNet) × 100, displayed as %. Both sides without VAT (one basis) */
export function calcProfitMargin(
    netProfit: number | null | undefined,
    saleNet: number | null | undefined,
): number | null {
    const np = safeNum(netProfit)
    const sn = safeNum(saleNet)
    if (np === null || sn === null || sn === 0) return null
    return roundMoney((np / sn) * 100)
}

/** daysOnStock = saleDate − purchaseDate (or today − purchaseDate if unsold) */
export function calcDaysOnStock(
    purchaseDate: string | null | undefined,
    saleDate: string | null | undefined,
): number | null {
    if (!purchaseDate) return null
    // Count whole calendar days, so the time of day never adds an extra day
    const toDay = (d: Date) => Date.UTC(d.getFullYear(), d.getMonth(), d.getDate())
    const parseDay = (s: string): number | null => {
        const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s)
        if (m) return Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]))
        const d = new Date(s)
        return isNaN(d.getTime()) ? null : toDay(d)
    }
    const buy = parseDay(purchaseDate)
    if (buy === null) return null
    const end = saleDate ? parseDay(saleDate) : toDay(new Date())
    if (end === null) return null
    return Math.max(0, Math.round((end - buy) / (1000 * 60 * 60 * 24)))
}

/** holdingCost = COGS × (annualRate ÷ 365) × daysOnStock */
export function calcHoldingCost(
    cogs: number | null | undefined,
    daysOnStock: number | null | undefined,
    annualTargetRate: number = ANNUAL_TARGET_RATE,
): number | null {
    const c = safeNum(cogs)
    const d = safeNum(daysOnStock)
    if (c === null || d === null) return null
    return roundMoney(c * (annualTargetRate / 365) * d)
}

/** adjustedProfit = totalProfit − holdingCost */
export function calcAdjustedProfit(
    totalProfit: number | null | undefined,
    holdingCost: number | null | undefined,
): number | null {
    const tp = safeNum(totalProfit)
    const hc = safeNum(holdingCost)
    if (tp === null) return null
    return roundMoney(tp - (hc ?? 0))
}

// =============================================================================
// Full Financial Summary (convenience)
// =============================================================================

export interface VehicleFinancials {
    // Buy side
    buyGross: number | null
    buyTax: number | null
    buyNet: number | null
    // Sale side
    saleGross: number | null
    saleTax: number | null
    saleNet: number | null
    // Expenses & Earnings
    netExpensesEarnings: number
    // Derived
    cogs: number | null
    grossCogs: number | null
    netProfit: number | null
    revenue: number | null
    profitMargin: number | null
    daysOnStock: number | null
    // COMMENTED OUT — recoverable: uncomment calc call in calcVehicleFinancials + MetricCell in FinancialMetricsStrip
    // holdingCost: number | null
    // adjustedProfit: number | null
}

export interface CalcVehicleFinancialsInput {
    buyGross: number | null | undefined
    buyTaxPercentage: number | null | undefined
    saleGross: number | null | undefined
    saleTaxPercentage: number | null | undefined
    buyDate: string | null | undefined
    saleDate: string | null | undefined
    transactions?: TransactionForCalc[] | null
    entries?: ExpenseEarningForCalc[] | null
    annualTargetRate?: number
    targetDaysOnStock?: number
    status?: string | null
}

/**
 * Calculate ALL financial metrics for a single vehicle in one call.
 * This is the main entry point used by detail/edit pages.
 */
export function calcVehicleFinancials(input: CalcVehicleFinancialsInput): VehicleFinancials {
    const buyGross = safeNum(input.buyGross)
    const buyTax = calcBuyTaxAmount(buyGross, input.buyTaxPercentage)
    const buyNet = calcBuyNetFromPercentage(buyGross, input.buyTaxPercentage)

    let { saleGross: rawSaleGross, saleTaxPercentage: rawSaleTaxPct, saleDate: rawSaleDate } = input;
    if (input.status === "purchased" || input.status === "inactive") {
        rawSaleGross = null;
        rawSaleTaxPct = null;
        rawSaleDate = null;
    }

    const saleGross = safeNum(rawSaleGross)
    // Bought without VAT (no rate or 0 %) → VAT only on the margin, same rule as the server (Vehicle.sale_price_net)
    const buyHasNoVat = !safeNum(input.buyTaxPercentage)
    const marginRule = buyHasNoVat && buyGross !== null && saleGross !== null && !!safeNum(rawSaleTaxPct)
    const saleTax = marginRule
        ? calcSaleTaxOnMargin(saleGross, buyGross, rawSaleTaxPct)
        : calcSaleTaxAmount(saleGross, rawSaleTaxPct)
    const saleNet = marginRule
        ? calcSaleNet(saleGross, saleTax)
        : calcSaleNetFromPercentage(saleGross, rawSaleTaxPct)

    const netExpensesEarnings = calcNetExpensesEarnings(input.entries)
    const grossExpensesEarnings = calcGrossExpensesEarnings(input.entries)

    const cogs = calcCOGS(buyNet, netExpensesEarnings)
    const grossCogs = calcGrossCOGS(buyGross, grossExpensesEarnings)
    const netProfit = calcNetProfit(saleNet, buyNet, netExpensesEarnings)
    const revenue = calcRevenue(saleNet)
    const profitMargin = calcProfitMargin(netProfit, saleNet)
    const daysOnStock = calcDaysOnStock(input.buyDate, rawSaleDate)
    // COMMENTED OUT — re-enable when holding cost logic is re-implemented correctly
    // const holdingCost = calcHoldingCost(cogs, daysOnStock, input.annualTargetRate)
    // const adjustedProfit = calcAdjustedProfit(totalProfit, holdingCost)

    return {
        buyGross,
        buyTax,
        buyNet,
        saleGross,
        saleTax,
        saleNet,
        netExpensesEarnings,
        cogs,
        grossCogs,
        netProfit,
        revenue,
        profitMargin,
        daysOnStock,
        // holdingCost,     // COMMENTED OUT
        // adjustedProfit,  // COMMENTED OUT
    }
}

// =============================================================================
// Color System — Consistent variable → color mapping
// =============================================================================

/**
 * Returns Tailwind color classes for a financial variable name.
 * Each variable has one consistent color across the entire app.
 */
export function getFinancialColor(variable: string): string {
    const colors: Record<string, string> = {
        buyGross: "text-blue-700 dark:text-blue-300",
        buyTax: "text-emerald-600 dark:text-emerald-400",
        buyNet: "text-sky-600 dark:text-sky-400",
        saleGross: "text-teal-600 dark:text-teal-400",
        saleTax: "text-teal-800 dark:text-teal-300",
        saleNet: "text-cyan-600 dark:text-cyan-400",
        txnGross: "text-amber-600 dark:text-amber-400",
        txnTax: "text-orange-600 dark:text-orange-400",
        txnNet: "text-yellow-700 dark:text-amber-300",
        totalTxnCost: "text-pink-600 dark:text-pink-400",
        netExpensesEarnings: "text-amber-600 dark:text-amber-400",
        cogs: "text-slate-600 dark:text-slate-400",
        grossCogs: "text-slate-600 dark:text-slate-400",
        grossProfit: "text-purple-600 dark:text-purple-400",
        netProfit: "text-violet-700 dark:text-violet-400",
        totalProfit: "text-indigo-600 dark:text-indigo-400",
        revenue: "text-rose-600 dark:text-rose-400",
        profitMargin: "text-purple-500 dark:text-purple-300",
        roi: "text-fuchsia-600 dark:text-fuchsia-400",
        daysOnStock: "text-slate-600 dark:text-slate-400",
        taxLiability: "text-orange-600 dark:text-orange-400",
        holdingCost: "text-red-600 dark:text-red-400",
        adjustedProfit: "text-red-700 dark:text-red-300",
        breakEvenPrice: "text-amber-700 dark:text-amber-500",
    }
    return colors[variable] ?? "text-foreground"
}

/**
 * Returns color classes for profit/loss values (positive = variable color, negative = red).
 */
export function getProfitColor(value: number | null): string {
    if (value === null || value === 0) return "text-muted-foreground"
    return value > 0 ? "text-emerald-600 dark:text-emerald-400" : "text-red-500 dark:text-red-400"
}

/**
 * Returns color for totalProfit specifically — the most important metric.
 */
export function getTotalProfitColor(value: number | null): string {
    if (value === null || value === 0) return "text-muted-foreground"
    return value > 0 ? "text-indigo-600 dark:text-indigo-400" : "text-red-500 dark:text-red-400"
}

/**
 * Returns urgency color for days on stock.
 * Green < (target/2), Amber (target/2) to target, Red > target.
 */
export function getDaysOnStockColor(days: number | null, targetDays: number = 45): string {
    if (days === null) return "text-muted-foreground"
    if (days < targetDays * 0.5) return "text-emerald-600 dark:text-emerald-400"
    if (days <= targetDays) return "text-amber-600 dark:text-amber-400"
    return "text-red-500 dark:text-red-400"
}

/**
 * Returns background badge color for days on stock urgency dot.
 */
export function getDaysOnStockBgColor(days: number | null, targetDays: number = 45): string {
    if (days === null) return "bg-slate-400"
    if (days < targetDays * 0.5) return "bg-emerald-500"
    if (days <= targetDays) return "bg-amber-500"
    return "bg-red-500"
}

// =============================================================================
// Formatting Helpers
// =============================================================================

/** Format as percentage with 1 decimal */
export function formatPercent(value: number | null): string {
    if (value === null) return "—"
    return `${value.toFixed(1)}%`
}

/** Format days on stock */
export function formatDays(value: number | null): string {
    if (value === null) return "—"
    return `${value}d`
}
