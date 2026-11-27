import { TrendingUp, TrendingDown, DollarSign, BarChart3, Clock } from "lucide-react"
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
            <div className="grid gap-2.5 grid-cols-1 sm:grid-cols-3">
                {[1, 2, 3].map((i) => (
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
    // The API sends decimals as strings (e.g. "0.00"), so convert before comparing or dividing
    const netRevenue = Number(summary.net_total_revenue) || 0
    const netDifference = Number(summary.net_difference) || 0
    // Margin = net profit ÷ net revenue (one basis, decision 5)
    const profitMargin = netRevenue !== 0
        ? Math.round((netDifference / netRevenue) * 100 * 10) / 10
        : null

    // ROI, total profit and VAT liability were removed on 25 Nov 2026 (numbers audit);
    // their code is kept in .agents/artifacts/numbers-audit/retired-metrics.md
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
        // One profit figure, without VAT (decisions 5 and 6, 26 Nov 2026); gross profit is retired
        {
            label: t("financialSummary.netProfit", "Net Profit"),
            value: summary.net_difference,
            subLabel: null,
            subValue: null,
            icon: DollarSign,
            color: netDifference >= 0 ? "text-[#318d6c]" : "text-[#d23a69]",
            bgColor: netDifference >= 0 ? "bg-emerald-500/10" : "bg-rose-500/10",
        },
    ]

    return (
        <div className="space-y-2">
            {/* Primary financial cards — 3 card grid */}
            <div className="grid gap-2.5 grid-cols-1 sm:grid-cols-3">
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
                                    {card.subLabel && (
                                        <p className="text-[10px] text-gray-400 dark:text-muted-foreground truncate font-mono">
                                            {card.subLabel}: {formatCurrency(card.subValue ?? 0)}
                                        </p>
                                    )}
                                </div>
                            </div>
                        </div>
                    )
                })}
            </div>

            {/* Secondary metrics strip — margin, Days on Stock */}
            {(profitMargin !== null || summary.avg_days_on_stock !== undefined) && (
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
