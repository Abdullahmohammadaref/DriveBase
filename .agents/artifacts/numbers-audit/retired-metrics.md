# Retired metrics (kept in case we want them again)

On 25 November 2026 we agreed to cut: **VAT liability, "Total Profit", break-even, ROI, profit distribution and the repeated tables**.
At the time of writing they are **still in the app**; this is the snapshot to restore from (commit `59c8e13`).
A whole file can be brought back with `git show 59c8e13:<path>`.

## What each one was, and what to fix before bringing it back

| Metric | Formula in the code | Where it showed | Fix before reuse |
|---|---|---|---|
| VAT liability | absolute value of (sale VAT − buy VAT), per car | Vehicle page strip, vehicles list card | A refund shows as a debt; margin-tax (§25a) VAT is missing; the list includes unsold cars |
| Total Profit | net profit − VAT liability | Vehicle page, vehicles list | Subtracts VAT a second time |
| Break-even | COGS × (1 + target annual return) | Vehicle page | COGS sign is wrong; it adds a target margin, so it is not break-even; a net figure shown next to gross prices |
| ROI | gross profit ÷ COGS (vehicle pages); profit ÷ cost (dashboard) | Vehicle page, vehicles list, dashboard | Mixes gross and net |
| Profit distribution | highest, lowest and average profit, average margin | Dashboard | Ignores expenses |
| Repeated breakdown table | net / tax / gross of sold cars | Dashboard | Ignores expenses; "Total Tax" means something else on the transactions page |
| Holding cost, adjusted profit | COGS × rate ÷ 365 × days on stock | Already switched off | Marked in the code as not implemented correctly |

**Still to confirm** (we agreed on "one profit figure", but these were not named):
gross profit (second profit figure, also the badge in the vehicle page header) and the "top performers" list on the dashboard.

Side effect: the **target annual return** setting in Business Settings only feeds break-even. **Target days on stock** is still used.

## Formulas (screen side)

`frontend/src/lib/vehicleFinancials.ts` (lines 13–20)

```tsx
// Configuration
// =============================================================================

/** Annual target return rate for holding cost calculation (10%) */
export const ANNUAL_TARGET_RATE = 0.10

/** Target margin for break-even price calculation (10%) */
export const TARGET_MARGIN = 0.10
```

`frontend/src/lib/vehicleFinancials.ts` (lines 202–265)

```tsx
/** grossProfit = (saleGross − buyGross) + netExpensesEarnings */
export function calcGrossProfit(
    saleGross: number | null | undefined,
    buyGross: number | null | undefined,
    netExpensesEarnings: number | null | undefined = 0,
): number | null {
    const sg = safeNum(saleGross)
    const bg = safeNum(buyGross)
    if (sg === null || bg === null) return null
    const netExp = safeNum(netExpensesEarnings) ?? 0
    return roundMoney(sg - bg + netExp)
}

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

/** totalProfit = netProfit − taxLiability  (the real bottom line) */
export function calcTotalProfit(
    netProfit: number | null | undefined,
    taxLiability: number | null | undefined,
): number | null {
    const np = safeNum(netProfit)
    if (np === null) return null
    return roundMoney(np - (safeNum(taxLiability) ?? 0))
}

/** revenue = saleNet */
export function calcRevenue(
    saleNet: number | null | undefined,
): number | null {
    return safeNum(saleNet)
}

/** profitMargin = (grossProfit ÷ saleNet) × 100, displayed as % */
export function calcProfitMargin(
    grossProfit: number | null | undefined,
    saleNet: number | null | undefined,
): number | null {
    const gp = safeNum(grossProfit)
    const sn = safeNum(saleNet)
    if (gp === null || sn === null || sn === 0) return null
    return roundMoney((gp / sn) * 100)
}

/** ROI = (grossProfit ÷ COGS) × 100, displayed as % */
export function calcROI(
    grossProfit: number | null | undefined,
    cogs: number | null | undefined,
): number | null {
    const gp = safeNum(grossProfit)
    const c = safeNum(cogs)
    if (gp === null || c === null || c === 0) return null
    return roundMoney((gp / c) * 100)
}
```

`frontend/src/lib/vehicleFinancials.ts` (lines 281–331)

```tsx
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

/**
 * taxLiability = |saleTaxAmount − buyTaxAmount|
 *
 * Represents the net VAT the business owes the government (Umsatzsteuerzahllast).
 * Both amounts are treated as positive (absolute values) before subtracting,
 * then the result is made absolute to handle the loss case (negative VAT → refund).
 *
 * Returns null if saleTaxAmount is null (sale not set yet, cannot compute liability).
 */
export function calcTaxLiability(
    buyTaxAmount: number | null | undefined,
    saleTaxAmount: number | null | undefined,
): number | null {
    const b = safeNum(buyTaxAmount)
    const s = safeNum(saleTaxAmount)
    if (s === null) return null
    return roundMoney(Math.abs(Math.abs(s) - Math.abs(b ?? 0)))
}

/** breakEvenPrice = COGS × (1 + targetMargin) */
export function calcBreakEvenPrice(
    cogs: number | null | undefined,
    targetMargin: number = TARGET_MARGIN,
): number | null {
    const c = safeNum(cogs)
    if (c === null) return null
    return roundMoney(c * (1 + targetMargin))
}
```


## Vehicle page strip

`frontend/src/components/vehicles/FinancialMetricsStrip.tsx` (lines 120–237)

```tsx
    // Build KPI items
    const kpiList: KpiItem[] = []

    // 1. COGS
    kpiList.push({
        id: "cogs",
        label: t("vehicles.metrics.cogs", "COGS"),
        value: fc(f.cogs),
        tone: "neutral",
        formula: t("vehicles.metrics.cogsFormula", "Buy Net + Expenses"),
        steps: [
            { label: t("vehicles.metrics.buyNet", "Buy Net"), value: fc(f.buyNet) },
            { label: t("vehicles.metrics.netExpenses", "+ Net Expenses"), value: fc(f.netExpensesEarnings || 0) },
            { label: t("vehicles.metrics.totalCogs", "= Total COGS"), value: fc(f.cogs) },
        ],
    })

    // 2. VAT Liability
    if (!hideTransactions) {
        kpiList.push({
            id: "vat",
            label: t("vehicles.metrics.vatLiability", "VAT Liability"),
            value: fc(f.taxLiability),
            tone: f.taxLiability && f.taxLiability > 0 ? "warning" : "neutral",
            formula: t("vehicles.metrics.vatLiabilityFormula", "|Sale VAT − Buy VAT|"),
            steps: [
                { label: t("vehicles.metrics.saleVat", "Sale VAT"), value: fc(f.saleTax) },
                { label: t("vehicles.metrics.buyVat", "Buy VAT"), value: fc(f.buyTax) },
                { label: t("vehicles.metrics.netVatLiability", "= Net VAT Liability"), value: fc(f.taxLiability) },
            ],
        })
    }

    // 3. Break-Even
    kpiList.push({
        id: "break-even",
        label: t("vehicles.metrics.breakEven", "Break-Even"),
        value: fc(f.breakEvenPrice),
        tone: "warning",
        formula: t("vehicles.metrics.breakEvenFormula", "COGS × (1 + Target Return {{rate}}%)", { rate: annualTargetRate }),
        steps: [
            { label: t("vehicles.metrics.cogs", "COGS"), value: fc(f.cogs) },
            { label: t("vehicles.metrics.targetReturnRate", "Target Return Rate"), value: `${annualTargetRate}%` },
            { label: t("vehicles.metrics.breakEvenPrice", "= Break-Even Price"), value: fc(f.breakEvenPrice) },
        ],
    })

    // 4. Gross Profit
    kpiList.push({
        id: "gross-profit",
        label: t("vehicles.metrics.grossProfit", "Gross Profit"),
        value: fc(f.grossProfit),
        tone: f.grossProfit !== null && f.grossProfit >= 0 ? "success" : f.grossProfit !== null ? "danger" : "neutral",
        formula: t("vehicles.metrics.grossProfitFormula", "Sale Gross − Buy Gross + Expenses/Earnings"),
        steps: [
            { label: t("vehicles.metrics.saleGross", "Sale Gross"), value: fc(f.saleGross) },
            { label: t("vehicles.metrics.buyGrossMinus", "− Buy Gross"), value: fc(f.buyGross) },
            { label: t("vehicles.metrics.netExpensesEarningsPlus", "+ Net Expenses/Earnings"), value: fc(f.netExpensesEarnings) },
            { label: t("vehicles.metrics.grossProfitEquals", "= Gross Profit"), value: fc(f.grossProfit) },
        ],
    })

    // 5. Net Profit
    kpiList.push({
        id: "net-profit",
        label: t("vehicles.metrics.netProfit", "Net Profit"),
        value: fc(f.netProfit),
        tone: f.netProfit !== null && f.netProfit >= 0 ? "success" : f.netProfit !== null ? "danger" : "neutral",
        formula: t("vehicles.metrics.netProfitFormula", "Sale Net − Buy Net + Expenses/Earnings"),
        steps: [
            { label: t("vehicles.metrics.saleNet", "Sale Net"), value: fc(f.saleNet) },
            { label: t("vehicles.metrics.buyNetMinus", "− Buy Net"), value: fc(f.buyNet) },
            { label: t("vehicles.metrics.netExpensesEarningsPlus", "+ Net Expenses/Earnings"), value: fc(f.netExpensesEarnings) },
            { label: t("vehicles.metrics.netProfitEquals", "= Net Profit"), value: fc(f.netProfit) },
        ],
    })

    // 6. Total Profit
    kpiList.push({
        id: "total-profit",
        label: t("vehicles.metrics.totalProfit", "Total Profit"),
        value: fc(f.totalProfit),
        tone: f.totalProfit !== null && f.totalProfit >= 0 ? "success" : f.totalProfit !== null ? "danger" : "neutral",
        formula: t("vehicles.metrics.totalProfitFormula", "Net Profit − VAT Liability"),
        steps: [
            { label: t("vehicles.metrics.netProfit", "Net Profit"), value: fc(f.netProfit) },
            { label: t("vehicles.metrics.vatLiabilityMinus", "− VAT Liability"), value: fc(f.taxLiability) },
            { label: t("vehicles.metrics.totalProfitEquals", "= Total Profit"), value: fc(f.totalProfit) },
        ],
    })

    // 7. Margin
    kpiList.push({
        id: "margin",
        label: t("vehicles.metrics.margin", "Margin"),
        value: f.profitMargin !== null ? formatPercent(f.profitMargin) : "—",
        tone: f.profitMargin !== null && f.profitMargin >= 0 ? "success" : f.profitMargin !== null ? "danger" : "neutral",
        formula: t("vehicles.metrics.marginFormula", "Gross Profit ÷ Sale Net × 100"),
        steps: [
            { label: t("vehicles.metrics.grossProfit", "Gross Profit"), value: fc(f.grossProfit) },
            { label: t("vehicles.metrics.saleNet", "Sale Net"), value: fc(f.saleNet) },
            { label: t("vehicles.metrics.marginPercentEquals", "= Margin %"), value: f.profitMargin !== null ? formatPercent(f.profitMargin) : "—" },
        ],
    })

    // 8. ROI
    kpiList.push({
        id: "roi",
        label: t("vehicles.metrics.roi", "ROI"),
        value: f.roi !== null ? formatPercent(f.roi) : "—",
        tone: f.roi !== null && f.roi >= 0 ? "success" : f.roi !== null ? "danger" : "neutral",
        formula: t("vehicles.metrics.roiFormula", "Gross Profit ÷ COGS × 100"),
        steps: [
            { label: t("vehicles.metrics.grossProfit", "Gross Profit"), value: fc(f.grossProfit) },
            { label: t("vehicles.metrics.cogs", "COGS"), value: fc(f.cogs) },
            { label: t("vehicles.metrics.roiPercentEquals", "= ROI %"), value: f.roi !== null ? formatPercent(f.roi) : "—" },
        ],
    })
```


## Vehicles list: server calculation and cards

`backend/manager/api.py` (lines 548–636)

```python
def calculate_financial_summary(vehicles_qs) -> dict:
    """Calculate financial summary for a vehicle queryset based on vehicle financial rules"""
    gross_revenue = Decimal("0")
    net_revenue = Decimal("0")
    gross_expenses = Decimal("0")
    net_expenses = Decimal("0")
    gross_profit = Decimal("0")
    net_profit = Decimal("0")
    total_vat_liability = Decimal("0")
    total_profit = Decimal("0")

    total_active_days = 0
    vehicle_count = 0

    # Prefetch relations for performance
    vehicles = vehicles_qs.prefetch_related('expenses_earnings', 'buy_tax', 'sale_tax')

    for vehicle in vehicles:
        if vehicle.status == 'inactive':
            continue

        vehicle_count += 1
        total_active_days += (vehicle.active_for or 0)

        # 1. Buy Details & Tax
        buy_gross = Decimal(str(vehicle.buy_price)) if vehicle.buy_price is not None else Decimal("0")
        buy_net = Decimal(str(vehicle.buy_price_net)) if vehicle.buy_price_net is not None else buy_gross
        buy_tax_amount = buy_gross - buy_net

        # 2. Net Expenses & Earnings (signed: earnings - expenses)
        net_exp_earn = Decimal("0")
        for ee in vehicle.expenses_earnings.all():
            amt = Decimal(str(ee.amount)) if ee.amount is not None else Decimal("0")
            if ee.type == 'earning':
                net_exp_earn += amt
            elif ee.type == 'expense':
                net_exp_earn -= amt

        # 3. COGS & Gross COGS
        # COGS = buy_net + net_exp_earn
        # Gross COGS = buy_gross + net_exp_earn
        cogs = buy_net + net_exp_earn
        gross_cogs = buy_gross + net_exp_earn

        net_expenses += cogs
        gross_expenses += gross_cogs

        # 4. Sale Details & Tax
        if vehicle.sale_price is not None:
            sale_gross = Decimal(str(vehicle.sale_price))
            sale_net = Decimal(str(vehicle.sale_price_net)) if vehicle.sale_price_net is not None else sale_gross
            sale_tax_amount = sale_gross - sale_net

            gross_revenue += sale_gross
            net_revenue += sale_net

            v_vat_liability = abs(sale_tax_amount - buy_tax_amount)
            total_vat_liability += v_vat_liability

            # Gross Profit = (sale_gross - buy_gross) + net_exp_earn
            # Net Profit = (sale_net - buy_net) + net_exp_earn
            # Total Profit = net_profit - v_vat_liability
            v_gross_profit = (sale_gross - buy_gross) + net_exp_earn
            v_net_profit = (sale_net - buy_net) + net_exp_earn
            v_total_profit = v_net_profit - v_vat_liability

            gross_profit += v_gross_profit
            net_profit += v_net_profit
            total_profit += v_total_profit

    avg_days = Decimal(total_active_days) / Decimal(vehicle_count) if vehicle_count > 0 else Decimal("0")
    avg_roi = (gross_profit / net_expenses * Decimal("100")) if net_expenses > 0 else Decimal("0")
    avg_margin = (gross_profit / net_revenue * Decimal("100")) if net_revenue > 0 else Decimal("0")

    return {
        "net_total_revenue": net_revenue,
        "net_total_expenses": net_expenses,
        "net_difference": net_profit,
        "tax_total_revenue": Decimal("0"),
        "tax_total_expenses": Decimal("0"),
        "tax_difference": total_vat_liability,
        "gross_total_revenue": gross_revenue,
        "gross_total_expenses": gross_expenses,
        "gross_difference": gross_profit,
        "avg_days_on_stock": avg_days.quantize(Decimal("0.1")),
        "avg_roi": avg_roi.quantize(Decimal("0.01")),
        "avg_profit_margin": avg_margin.quantize(Decimal("0.01")),
        "total_profit": total_profit,
    }
```

`frontend/src/components/vehicles/FinancialSummary.tsx` (lines 1–169)

```tsx
import { TrendingUp, TrendingDown, DollarSign, BarChart3, Target, Clock, Scale } from "lucide-react"
import { useTranslation } from "react-i18next"
import { formatCurrency } from "@/lib/utils"
import {
    formatPercent,
} from "@/lib/vehicleFinancials"
import type { FinancialSummary } from "@/types/vehicle"

interface FinancialSummaryCardProps {
    summary: FinancialSummary | undefined
    isLoading: boolean
}

export function FinancialSummaryCard({
    summary,
    isLoading,
}: FinancialSummaryCardProps) {
    const { t } = useTranslation()
    if (isLoading || !summary) {
        return (
            <div className="grid gap-2.5 grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-5">
                {[1, 2, 3, 4, 5].map((i) => (
                    <div
                        key={i}
                        className="animate-pulse rounded-lg border border-gray-200 dark:border-border bg-white dark:bg-card p-2.5 shadow-xs"
                    >
                        <div className="h-3 w-16 rounded bg-muted" />
                        <div className="mt-1.5 h-5 w-20 rounded bg-muted" />
                    </div>
                ))}
            </div>
        )
    }

    // Calculate derived aggregate metrics
    const profitMargin = summary.net_total_revenue !== 0
        ? Math.round((summary.gross_difference / summary.net_total_revenue) * 100 * 10) / 10
        : null

    const roi = summary.net_total_expenses !== 0
        ? Math.round((summary.gross_difference / summary.net_total_expenses) * 100 * 10) / 10
        : null

    const vatLiability = summary.tax_difference !== undefined && summary.tax_difference !== 0
        ? Math.abs(summary.tax_difference)
        : Math.abs(summary.tax_total_revenue - summary.tax_total_expenses)
    const totalProfit = summary.total_profit !== undefined && summary.total_profit !== null
        ? summary.total_profit
        : summary.net_difference - vatLiability

    const cards = [
        {
            label: t("financialSummary.grossRevenue", "Gross Revenue"),
            value: summary.gross_total_revenue,
            subLabel: t("financialSummary.net", "Net"),
            subValue: summary.net_total_revenue,
            icon: TrendingUp,
            color: "text-[#318d6c]",
            bgColor: "bg-emerald-500/10",
        },
        {
            label: t("financialSummary.grossExpenses", "Gross Expenses"),
            value: summary.gross_total_expenses,
            subLabel: t("financialSummary.net", "Net"),
            subValue: summary.net_total_expenses,
            icon: TrendingDown,
            color: "text-[#d23a69]",
            bgColor: "bg-rose-500/10",
        },
        {
            label: t("financialSummary.grossProfit", "Gross Profit"),
            value: summary.gross_difference,
            subLabel: t("financialSummary.net", "Net"),
            subValue: summary.net_difference,
            icon: DollarSign,
            color: summary.gross_difference >= 0 ? "text-[#318d6c]" : "text-[#d23a69]",
            bgColor: summary.gross_difference >= 0 ? "bg-emerald-500/10" : "bg-rose-500/10",
        },
        {
            label: t("financialSummary.totalProfit", "Total Profit"),
            value: totalProfit,
            subText: t("financialSummary.netProfitMinusVat", "Net Profit − VAT Liability"),
            icon: DollarSign,
            color: totalProfit >= 0 ? "text-[#318d6c]" : "text-[#d23a69]",
            bgColor: totalProfit >= 0 ? "bg-emerald-500/10" : "bg-rose-500/10",
        },
        {
            label: t("financialSummary.vatLiability", "VAT Liability"),
            value: vatLiability,
            subText: t("financialSummary.vatFormula", "|Sale VAT − Buy VAT|"),
            icon: Scale,
            color: "text-[#d97706]",
            bgColor: "bg-amber-500/10",
        },
    ]

    return (
        <div className="space-y-2">
            {/* Primary financial cards — 5 card grid */}
            <div className="grid gap-2.5 grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-5">
                {cards.map((card) => {
                    const Icon = card.icon
                    return (
                        <div
                            key={card.label}
                            className="rounded-lg border border-gray-200 dark:border-border bg-white dark:bg-card p-2.5 shadow-xs"
                        >
                            <div className="flex items-center gap-2.5">
                                <div
                                    className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-md ${card.bgColor}`}
                                >
                                    <Icon className={`h-4 w-4 ${card.color}`} />
                                </div>
                                <div className="min-w-0">
                                    <p className="text-[11px] font-semibold uppercase tracking-wider text-gray-500 dark:text-muted-foreground truncate">{card.label}</p>
                                    <p className={`text-[15px] font-bold font-mono ${card.color} truncate`}>
                                        {formatCurrency(card.value)}
                                    </p>
                                    {card.subLabel !== undefined ? (
                                        <p className="text-[10px] text-gray-400 dark:text-muted-foreground truncate font-mono">
                                            {card.subLabel}: {formatCurrency(card.subValue ?? 0)}
                                        </p>
                                    ) : (
                                        <p className="text-[10px] text-gray-400 dark:text-muted-foreground truncate font-mono">
                                            {card.subText}
                                        </p>
                                    )}
                                </div>
                            </div>
                        </div>
                    )
                })}
            </div>

            {/* Secondary metrics strip — margin, ROI, Days on Stock */}
            {(profitMargin !== null || roi !== null || summary.avg_days_on_stock !== undefined) && (
                <div className="flex flex-wrap items-center gap-3 rounded-md border border-gray-200 dark:border-border bg-white dark:bg-card px-3 py-1 shadow-xs divide-x divide-gray-100 dark:divide-border text-xs">
                    {profitMargin !== null && (
                        <div className="flex items-center gap-1.5 first:pl-0 pl-3">
                            <BarChart3 className="h-3 w-3 text-muted-foreground" />
                            <span className="text-[11px] text-muted-foreground">{t("financialSummary.avgMargin", "Avg Margin:")}</span>
                            <span className={`font-mono font-bold ${profitMargin >= 0 ? "text-[#318d6c]" : "text-[#d23a69]"}`}>
                                {formatPercent(profitMargin)}
                            </span>
                        </div>
                    )}
                    {roi !== null && (
                        <div className="flex items-center gap-1.5 pl-3">
                            <Target className="h-3 w-3 text-muted-foreground" />
                            <span className="text-[11px] text-muted-foreground">{t("financialSummary.roi", "ROI:")}</span>
                            <span className={`font-mono font-bold ${roi >= 0 ? "text-[#318d6c]" : "text-[#d23a69]"}`}>
                                {formatPercent(roi)}
                            </span>
                        </div>
                    )}
                    {summary.avg_days_on_stock !== undefined && (
                        <div className="flex items-center gap-1.5 pl-3">
                            <Clock className="h-3 w-3 text-muted-foreground" />
                            <span className="text-[11px] text-muted-foreground">{t("financialSummary.avgDaysOnStock", "Avg Days on Stock:")}</span>
                            <span className="font-mono font-bold text-[#d97706]">
                                {summary.avg_days_on_stock}d
                            </span>
                        </div>
                    )}
                </div>
            )}
        </div>
    )
}
```


## Dashboard: server

`backend/manager/dashboard_api.py` (lines 41–45)

```python
class ProfitDistributionSchema(Schema):
    highest: Optional[float] = None
    lowest: Optional[float] = None
    avg_profit: Optional[float] = None
    avg_margin: Optional[float] = None
```

`backend/manager/dashboard_api.py` (lines 235–250)

```python
    # Profit distribution
    profit_distribution = ProfitDistributionSchema(
        highest=max(profit_list) if profit_list else None,
        lowest=min(profit_list) if profit_list else None,
        avg_profit=round(sum(profit_list) / len(profit_list), 2) if profit_list else None,
        avg_margin=round(sum(margin_list) / len(margin_list), 1) if margin_list else None,
    )

    # ROI and margin
    overall_roi = round((total_profit / total_cost) * 100, 1) if total_cost > 0 else None
    overall_margin = round((total_profit / total_revenue) * 100, 1) if total_revenue > 0 else None

    # Top/worst vehicles (by profit)
    sorted_vehicles = sorted(top_vehicles_data, key=lambda x: x["profit"], reverse=True)
    top_vehicles = [TopVehicleSchema(**v) for v in sorted_vehicles[:5]]
    worst_vehicles = [TopVehicleSchema(**v) for v in sorted_vehicles[-5:]] if len(sorted_vehicles) >= 5 else [TopVehicleSchema(**v) for v in reversed(sorted_vehicles)]
```

`backend/manager/dashboard_api.py` (lines 299–333)

```python
    # ── Financial Breakdown (Net/Tax/Gross) ──
    # Revenue side: sale prices of sold vehicles
    gross_revenue = 0.0
    tax_revenue = 0.0
    net_revenue = 0.0
    gross_expenses = 0.0
    tax_expenses = 0.0
    net_expenses = 0.0

    for v in sold_vehicles:
        sg = _safe_float(v.sale_price)
        st = _calc_tax_amount(v.sale_price, v.sale_tax.percentage if v.sale_tax else 0)
        sn = _calc_net(v.sale_price, v.sale_tax.percentage if v.sale_tax else 0)
        gross_revenue += sg
        tax_revenue += st
        net_revenue += sn

        bg = _safe_float(v.buy_price)
        bt = _calc_tax_amount(v.buy_price, v.buy_tax.percentage if v.buy_tax else 0)
        bn = _calc_net(v.buy_price, v.buy_tax.percentage if v.buy_tax else 0)
        gross_expenses += bg
        tax_expenses += bt
        net_expenses += bn

    financial_breakdown = FinancialBreakdownSchema(
        net_total_revenue=round(net_revenue, 2),
        net_total_expenses=round(net_expenses, 2),
        net_difference=round(net_revenue - net_expenses, 2),
        tax_total_revenue=round(tax_revenue, 2),
        tax_total_expenses=round(tax_expenses, 2),
        tax_difference=round(tax_revenue - tax_expenses, 2),
        gross_total_revenue=round(gross_revenue, 2),
        gross_total_expenses=round(gross_expenses, 2),
        gross_difference=round(gross_revenue - gross_expenses, 2),
    )
```


## Dashboard: screen

`frontend/src/pages/DashboardPage.tsx` (lines 161–169)

```tsx
                    icon={Target}
                    label={t("dashboard.overallRoi", "Overall ROI")}
                    value={d.overall_roi !== null ? formatPercent(d.overall_roi) : "—"}
                    subLabel={`${t("dashboard.margin", "Margin:")} ${d.overall_margin !== null ? formatPercent(d.overall_margin) : "—"}`}
                    color={d.overall_roi !== null && d.overall_roi >= 0 ? "text-[#318d6c] font-mono font-bold" : "text-[#d23a69] font-mono font-bold"}
                    bgColor={d.overall_roi !== null && d.overall_roi >= 0 ? "bg-emerald-50 dark:bg-emerald-900/30" : "bg-rose-50 dark:bg-rose-900/30"}
                    equation="profit ÷ cost × 100"
                />
            </div>
```

`frontend/src/pages/DashboardPage.tsx` (lines 327–395)

```tsx
            {/* Financial Breakdown */}
            <div className="space-y-3">
                <div className="flex items-center justify-between px-1">
                    <div className="flex items-center gap-2">
                        <DollarSign className="h-4 w-4 text-gray-600 dark:text-muted-foreground" />
                        <h3 className="text-xs font-semibold text-gray-600 dark:text-muted-foreground uppercase tracking-wider">
                            {t("dashboard.financialBreakdown", "Financial Performance Breakdown")}
                        </h3>
                    </div>
                    <div className="h-px flex-1 mx-4 bg-gray-200 dark:border-border/40" />
                </div>
                <div className="rounded-lg border border-gray-200 dark:border-border bg-white dark:bg-card p-2 shadow-xs">
                    <FinancialSummaryTable summary={d.financial_breakdown} />
                </div>
            </div>

            {/* Bottom Row — Profit Distribution + Top Vehicles */}
            <div className="grid gap-3 lg:grid-cols-2">
                {/* Profit Distribution */}
                <div className="rounded-lg border border-gray-200 dark:border-border bg-white dark:bg-card p-4 shadow-xs">
                    <h3 className="text-xs font-semibold text-gray-600 dark:text-muted-foreground mb-3 uppercase tracking-wider">
                        {t("dashboard.profitDistribution", "Profit Distribution")}
                    </h3>
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                        <MiniStat label={t("dashboard.highest", "Highest")} value={d.profit_distribution.highest !== null ? formatCurrency(d.profit_distribution.highest) : "—"} color="text-[#318d6c] font-mono font-bold" />
                        <MiniStat label={t("dashboard.lowest", "Lowest")} value={d.profit_distribution.lowest !== null ? formatCurrency(d.profit_distribution.lowest) : "—"} color={d.profit_distribution.lowest !== null && d.profit_distribution.lowest >= 0 ? "text-[#318d6c] font-mono font-bold" : "text-[#d23a69] font-mono font-bold"} />
                        <MiniStat label={t("dashboard.avgProfit", "Avg Profit")} value={d.profit_distribution.avg_profit !== null ? formatCurrency(d.profit_distribution.avg_profit) : "—"} color={d.profit_distribution.avg_profit !== null && d.profit_distribution.avg_profit >= 0 ? "text-[#318d6c] font-mono font-bold" : "text-[#d23a69] font-mono font-bold"} />
                        <MiniStat label={t("dashboard.avgMargin", "Avg Margin")} value={d.profit_distribution.avg_margin !== null ? formatPercent(d.profit_distribution.avg_margin) : "—"} color="text-blue-600 dark:text-blue-400 font-mono font-bold" />
                    </div>
                </div>

                {/* Top Performers */}
                {d.top_vehicles.length > 0 && (
                    <div className="rounded-lg border border-gray-200 dark:border-border bg-white dark:bg-card p-4 shadow-xs">
                        <h3 className="text-xs font-semibold text-gray-600 dark:text-muted-foreground mb-3 uppercase tracking-wider flex items-center gap-1.5">
                            <Trophy className="h-3.5 w-3.5 text-amber-500" />
                            {t("dashboard.topPerformers", "Top Performers")}
                        </h3>
                        <div className="space-y-1">
                            {d.top_vehicles.slice(0, 5).map((v, i) => (
                                <Link
                                    key={v.internal_id}
                                    to={`${basePath}/vehicles/${v.internal_id}/edit`}
                                    className="flex items-center justify-between rounded-md px-2.5 py-1.5 hover:bg-gray-50 dark:hover:bg-muted/50 transition-colors group text-xs"
                                >
                                    <div className="flex items-center gap-2 min-w-0">
                                        <span className="text-gray-400 dark:text-muted-foreground font-mono w-4 text-right">{i + 1}.</span>
                                        <span className="text-gray-900 dark:text-foreground font-medium truncate">
                                            #{v.internal_id} {v.make} {v.model}
                                        </span>
                                    </div>
                                    <div className="flex items-center gap-3 flex-shrink-0">
                                        <span className={`font-bold font-mono ${v.profit >= 0 ? "text-[#318d6c]" : "text-[#d23a69]"}`}>
                                            {formatCurrency(v.profit)}
                                        </span>
                                        {v.margin !== null && (
                                            <span className="text-gray-500 dark:text-muted-foreground font-mono">{formatPercent(v.margin)}</span>
                                        )}
                                        <ArrowUpRight className="h-3 w-3 text-gray-300 group-hover:text-gray-600 dark:text-muted-foreground/0 dark:group-hover:text-muted-foreground transition-colors" />
                                    </div>
                                </Link>
                            ))}
                        </div>
                    </div>
                )}
            </div>
        </div>
    )
}
```

