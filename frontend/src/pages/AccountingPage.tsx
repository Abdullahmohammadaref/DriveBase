import { useMemo, useState } from "react"
import { Link, useParams } from "react-router-dom"
import { useTranslation } from "react-i18next"
import { Calculator, FileDown, FileSpreadsheet, FileText, Loader2, Save, Wallet, AlertTriangle } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { cn, formatCurrency, formatDate } from "@/lib/utils"
import { useChoices } from "@/hooks/useVehicles"
import { openAccountingExport, useCashBook, useUpdateCashBookSettings } from "@/hooks/useAccounting"
import type { CashBook, ExportFormat, Period } from "@/types/accounting"

// =============================================================================
// Period picker: a year plus a month, a quarter or the whole year
// =============================================================================

type PeriodKey = string // "m1".."m12", "q1".."q4", "year"

function iso(year: number, month: number, day: number): string {
    return `${year}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`
}

function lastDay(year: number, month: number): number {
    return new Date(year, month, 0).getDate()
}

function periodRange(year: number, key: PeriodKey): Period {
    if (key.startsWith("m")) {
        const month = Number(key.slice(1))
        return { date_from: iso(year, month, 1), date_to: iso(year, month, lastDay(year, month)) }
    }
    if (key.startsWith("q")) {
        const first = (Number(key.slice(1)) - 1) * 3 + 1
        return { date_from: iso(year, first, 1), date_to: iso(year, first + 2, lastDay(year, first + 2)) }
    }
    return { date_from: iso(year, 1, 1), date_to: iso(year, 12, 31) }
}

const selectClass = "h-8 px-2 text-xs bg-background border border-border rounded-md text-foreground font-medium shadow-xs"

function money(value: string | null | undefined): string {
    return value === null || value === undefined ? "–" : formatCurrency(Number(value))
}

// =============================================================================
// Page
// =============================================================================

export function AccountingPage() {
    const { t, i18n } = useTranslation()
    const today = new Date()
    const [year, setYear] = useState(today.getFullYear())
    const [periodKey, setPeriodKey] = useState<PeriodKey>(`m${today.getMonth() + 1}`)
    const [tab, setTab] = useState<"exports" | "cash">("exports")

    const period = useMemo(() => periodRange(year, periodKey), [year, periodKey])
    const years = Array.from({ length: 7 }, (_, i) => today.getFullYear() - i)
    const monthName = (month: number) =>
        new Intl.DateTimeFormat(i18n.language, { month: "long" }).format(new Date(2026, month - 1, 1))

    return (
        <div className="space-y-3">
            {/* Page header */}
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-gray-200 dark:border-border pb-2">
                <h1 className="text-base font-semibold tracking-tight text-gray-900 dark:text-foreground flex items-center gap-1.5">
                    <Calculator className="h-4 w-4" />
                    {t("accounting.title")}
                </h1>
                <div className="flex items-center gap-2">
                    <label className="text-[11px] font-semibold text-gray-600 dark:text-gray-300">{t("accounting.period")}</label>
                    <select className={selectClass} value={periodKey} onChange={(e) => setPeriodKey(e.target.value)} aria-label={t("accounting.period")}>
                        <optgroup label={t("accounting.months")}>
                            {Array.from({ length: 12 }, (_, i) => (
                                <option key={i} value={`m${i + 1}`}>{monthName(i + 1)}</option>
                            ))}
                        </optgroup>
                        <optgroup label={t("accounting.quarters")}>
                            {[1, 2, 3, 4].map((n) => (
                                <option key={n} value={`q${n}`}>{t("accounting.quarter", { n })}</option>
                            ))}
                        </optgroup>
                        <option value="year">{t("accounting.wholeYear")}</option>
                    </select>
                    <select className={selectClass} value={year} onChange={(e) => setYear(Number(e.target.value))} aria-label={t("accounting.year")}>
                        {years.map((y) => <option key={y} value={y}>{y}</option>)}
                    </select>
                    <span className="text-[11px] text-muted-foreground tabular-nums">
                        {formatDate(period.date_from)} – {formatDate(period.date_to)}
                    </span>
                </div>
            </div>

            {/* Tabs */}
            <div className="flex gap-1 border-b border-gray-200 dark:border-border">
                {([
                    ["exports", t("accounting.tabs.exports"), FileDown],
                    ["cash", t("accounting.tabs.cashBook"), Wallet],
                ] as const).map(([key, label, Icon]) => (
                    <button
                        key={key}
                        type="button"
                        onClick={() => setTab(key)}
                        className={cn(
                            "flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium border-b-2 -mb-px transition-colors",
                            tab === key
                                ? "border-primary text-foreground"
                                : "border-transparent text-muted-foreground hover:text-foreground"
                        )}
                    >
                        <Icon className="h-3.5 w-3.5" />
                        {label}
                    </button>
                ))}
            </div>

            {tab === "exports" ? <ExportsTab period={period} /> : <CashBookTab period={period} />}
        </div>
    )
}

// =============================================================================
// Exports tab
// =============================================================================

function ExportsTab({ period }: { period: Period }) {
    const { t } = useTranslation()
    const [busy, setBusy] = useState<string | null>(null)
    const [failed, setFailed] = useState(false)

    const run = async (key: string, path: string, params: Record<string, string>, format: ExportFormat) => {
        setBusy(`${key}-${format}`)
        setFailed(false)
        try {
            await openAccountingExport(path, params, format)
        } catch (error) {
            console.error("Accounting export failed:", error)
            setFailed(true)
        } finally {
            setBusy(null)
        }
    }

    const periodParams: Record<string, string> = { date_from: period.date_from, date_to: period.date_to }
    const rows: { key: string; path: string; params: Record<string, string>; title: string; desc: string }[] = [
        { key: "vat", path: "vat-report", params: periodParams, title: t("accounting.vatTitle"), desc: t("accounting.vatDesc") },
        { key: "sales", path: "sales-list", params: periodParams, title: t("accounting.salesTitle"), desc: t("accounting.salesDesc") },
        {
            key: "stock", path: "stock-list", params: { on_date: period.date_to },
            title: t("accounting.stockTitle"), desc: t("accounting.stockDesc", { date: formatDate(period.date_to) }),
        },
    ]

    return (
        <div className="space-y-2">
            <div className="rounded-lg border border-gray-200 dark:border-border bg-white dark:bg-card divide-y divide-gray-100 dark:divide-border">
                {rows.map((row) => (
                    <div key={row.key} className="flex flex-wrap items-center justify-between gap-3 px-3 py-2.5">
                        <div className="min-w-0">
                            <div className="text-sm font-semibold text-foreground">{row.title}</div>
                            <div className="text-xs text-muted-foreground">{row.desc}</div>
                        </div>
                        <div className="flex items-center gap-1.5 shrink-0">
                            {(["pdf", "csv"] as const).map((format) => (
                                <Button
                                    key={format}
                                    variant="outline"
                                    size="sm"
                                    className="h-7 text-xs gap-1"
                                    disabled={busy !== null}
                                    onClick={() => run(row.key, row.path, row.params, format)}
                                >
                                    {busy === `${row.key}-${format}`
                                        ? <Loader2 className="h-3.5 w-3.5 animate-spin" />
                                        : format === "pdf" ? <FileText className="h-3.5 w-3.5" /> : <FileSpreadsheet className="h-3.5 w-3.5" />}
                                    {t(`accounting.${format}`)}
                                </Button>
                            ))}
                        </div>
                    </div>
                ))}
            </div>
            {failed && <p className="text-xs font-medium text-red-600">{t("accounting.exportFailed")}</p>}
            <p className="text-[11px] text-muted-foreground">{t("accounting.csvHint")}</p>
        </div>
    )
}

// =============================================================================
// Cash book tab
// =============================================================================

function CashBookTab({ period }: { period: Period }) {
    const { t } = useTranslation()
    const { data, isLoading, isError } = useCashBook(period)
    // Kept here (not in the settings bar) so "Saved" stays visible when the bar reloads with the new values
    const update = useUpdateCashBookSettings(period)
    const [busy, setBusy] = useState<ExportFormat | null>(null)

    const download = async (format: ExportFormat) => {
        setBusy(format)
        try {
            await openAccountingExport("cash-book/export", { ...period }, format)
        } catch (error) {
            console.error("Cash book export failed:", error)
        } finally {
            setBusy(null)
        }
    }

    if (isLoading) {
        return <div className="flex items-center gap-2 text-xs text-muted-foreground py-6"><Loader2 className="h-4 w-4 animate-spin" />{t("accounting.loading")}</div>
    }
    if (isError || !data) {
        return <p className="text-xs font-medium text-red-600 py-4">{t("accounting.loadFailed")}</p>
    }

    const settingsKey = `${data.cash_payment_method?.id ?? "none"}-${data.cash_payment_method_guessed}-${data.opening_balance ?? ""}-${data.opening_date ?? ""}`

    return (
        <div className="space-y-3">
            <CashBookSettingsBar key={settingsKey} data={data} update={update} />

            {/* Summary strip */}
            <div className="flex flex-wrap items-stretch gap-2">
                {[
                    [t("accounting.cash.startBalance"), data.start_balance],
                    [t("accounting.cash.totalIn"), data.total_in],
                    [t("accounting.cash.totalOut"), data.total_out],
                    [t("accounting.cash.endBalance"), data.end_balance],
                ].map(([label, value]) => (
                    <div key={label} className="rounded-md border border-gray-200 dark:border-border bg-white dark:bg-card px-3 py-1.5 min-w-36">
                        <div className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">{label}</div>
                        <div className={cn("text-sm font-semibold tabular-nums", Number(value) < 0 && "text-red-600")}>{money(value)}</div>
                    </div>
                ))}
                <div className="ms-auto flex items-center gap-1.5">
                    {(["pdf", "csv"] as const).map((format) => (
                        <Button key={format} variant="outline" size="sm" className="h-7 text-xs gap-1" disabled={busy !== null} onClick={() => download(format)}>
                            {busy === format
                                ? <Loader2 className="h-3.5 w-3.5 animate-spin" />
                                : format === "pdf" ? <FileText className="h-3.5 w-3.5" /> : <FileSpreadsheet className="h-3.5 w-3.5" />}
                            {t(`accounting.${format}`)}
                        </Button>
                    ))}
                </div>
            </div>

            {(data.opening_missing || data.negative_days > 0) && (
                <div className="space-y-1">
                    {data.opening_missing && <Warning text={t("accounting.cash.openingMissing")} />}
                    {data.negative_days > 0 && <Warning text={t("accounting.cash.negativeDays", { count: data.negative_days })} />}
                </div>
            )}

            <CashTable data={data} />
            <p className="text-[11px] text-muted-foreground">{t("accounting.cash.note")}</p>
        </div>
    )
}

function Warning({ text }: { text: string }) {
    return (
        <p className="flex items-center gap-1.5 text-xs font-medium text-amber-700">
            <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
            {text}
        </p>
    )
}

function CashBookSettingsBar({ data, update }: { data: CashBook; update: ReturnType<typeof useUpdateCashBookSettings> }) {
    const { t } = useTranslation()
    const { data: choices } = useChoices()

    const [methodId, setMethodId] = useState<string>(data.cash_payment_method ? String(data.cash_payment_method.id) : "")
    const [balance, setBalance] = useState<string>(data.opening_balance ?? "")
    const [openingDate, setOpeningDate] = useState<string>(data.opening_date ?? "")
    const [pairError, setPairError] = useState(false)

    const methods = (choices?.payment_methods ?? []).filter(
        (m) => m.applies_to_transactions !== false && (m.is_active !== false || String(m.id) === methodId)
    )

    const save = () => {
        if ((balance === "") !== (openingDate === "")) {
            setPairError(true)
            return
        }
        setPairError(false)
        update.mutate({
            cash_payment_method_id: methodId ? Number(methodId) : null,
            opening_balance: balance === "" ? null : balance,
            opening_date: openingDate === "" ? null : openingDate,
        })
    }

    return (
        <div className="rounded-lg border border-gray-200 dark:border-border bg-white dark:bg-card px-3 py-2 space-y-1.5">
            <div className="flex flex-wrap items-end gap-3">
                <div className="space-y-1">
                    <label className="block text-[11px] font-semibold text-gray-600 dark:text-gray-300">{t("accounting.cash.method")}</label>
                    <select className={cn(selectClass, "min-w-44")} value={methodId} onChange={(e) => setMethodId(e.target.value)}>
                        <option value="">{t("accounting.cash.noMethod")}</option>
                        {methods.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                    </select>
                </div>
                <div className="space-y-1">
                    <label className="block text-[11px] font-semibold text-gray-600 dark:text-gray-300">{t("accounting.cash.openingBalance")}</label>
                    <Input type="number" step="0.01" className="h-8 w-32 text-xs tabular-nums" value={balance} onChange={(e) => setBalance(e.target.value)} placeholder="0,00" />
                </div>
                <div className="space-y-1">
                    <label className="block text-[11px] font-semibold text-gray-600 dark:text-gray-300">{t("accounting.cash.openingDate")}</label>
                    <Input type="date" className="h-8 w-36 text-xs" value={openingDate} onChange={(e) => setOpeningDate(e.target.value)} />
                </div>
                <Button size="sm" className="h-8 text-xs gap-1" onClick={save} disabled={update.isPending}>
                    {update.isPending ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
                    {t("accounting.cash.save")}
                </Button>
                {update.isSuccess && <span className="text-xs text-green-700">{t("accounting.cash.saved")}</span>}
            </div>
            {data.cash_payment_method_guessed && <p className="text-[11px] text-amber-700">{t("accounting.cash.methodGuessed")}</p>}
            {pairError && <p className="text-[11px] font-medium text-red-600">{t("accounting.cash.openingPair")}</p>}
            {update.isError && <p className="text-[11px] font-medium text-red-600">{t("accounting.cash.saveFailed")}</p>}
        </div>
    )
}

function CashTable({ data }: { data: CashBook }) {
    const { t } = useTranslation()
    const { business_slug, locale } = useParams<{ business_slug: string; locale?: string }>()
    const base = locale ? `/${business_slug}/${locale}` : `/${business_slug}`

    if (data.days.length === 0) {
        return <p className="text-xs text-muted-foreground py-4">{t("accounting.cash.empty")}</p>
    }

    const th = "px-2 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-gray-600 dark:text-muted-foreground"
    const td = "px-2 py-1 text-xs"

    return (
        <div className="rounded-lg border border-gray-200 dark:border-border bg-white dark:bg-card overflow-x-auto">
            <table className="w-full border-collapse">
                <thead className="bg-gray-50 dark:bg-muted/30 border-b border-gray-200 dark:border-border">
                    <tr>
                        <th className={cn(th, "text-start w-24")}>{t("accounting.cash.date")}</th>
                        <th className={cn(th, "text-end w-14")}>{t("accounting.cash.number")}</th>
                        <th className={cn(th, "text-start")}>{t("accounting.cash.text")}</th>
                        <th className={cn(th, "text-start")}>{t("accounting.cash.category")}</th>
                        <th className={cn(th, "text-end w-28")}>{t("accounting.cash.in")}</th>
                        <th className={cn(th, "text-end w-28")}>{t("accounting.cash.out")}</th>
                        <th className={cn(th, "text-end w-32")}>{t("accounting.cash.balance")}</th>
                    </tr>
                </thead>
                <tbody>
                    {data.days.map((day) => (
                        <DayRows key={day.date} day={day} base={base} td={td} />
                    ))}
                </tbody>
            </table>
        </div>
    )
}

function DayRows({ day, base, td }: { day: CashBook["days"][number]; base: string; td: string }) {
    const { t } = useTranslation()
    return (
        <>
            {day.rows.map((row, i) => {
                const amount = Number(row.amount)
                return (
                    <tr key={`${day.date}-${row.internal_id ?? i}`} className="border-b border-gray-100 dark:border-border hover:bg-gray-50/60 dark:hover:bg-muted/20">
                        <td className={cn(td, "tabular-nums text-muted-foreground")}>{i === 0 ? formatDate(day.date) : ""}</td>
                        <td className={cn(td, "text-end tabular-nums")}>
                            {row.internal_id
                                ? <Link to={`${base}/transactions/${row.internal_id}/edit`} className="text-primary hover:underline">{row.internal_id}</Link>
                                : "–"}
                        </td>
                        <td className={cn(td, "max-w-md truncate")} title={row.text}>
                            {row.text}
                            {row.needs_review && <span className="ms-1.5 text-[10px] font-semibold text-amber-700">({t("accounting.cash.needsReview")})</span>}
                        </td>
                        <td className={cn(td, "text-muted-foreground max-w-56 truncate")} title={row.category}>{row.category}</td>
                        <td className={cn(td, "text-end tabular-nums text-green-700")}>{amount > 0 ? money(row.amount) : ""}</td>
                        <td className={cn(td, "text-end tabular-nums")}>{amount < 0 ? money(String(-amount)) : ""}</td>
                        <td className={cn(td, "text-end tabular-nums", Number(row.balance) < 0 && "text-red-600")}>{money(row.balance)}</td>
                    </tr>
                )
            })}
            <tr className="border-b border-gray-200 dark:border-border bg-gray-50/70 dark:bg-muted/20">
                <td className={cn(td, "font-semibold text-[11px] text-muted-foreground")} colSpan={4}>{t("accounting.cash.dayTotal")} {formatDate(day.date)}</td>
                <td className={cn(td, "text-end tabular-nums font-semibold")}>{Number(day.cash_in) ? money(day.cash_in) : ""}</td>
                <td className={cn(td, "text-end tabular-nums font-semibold")}>{Number(day.cash_out) ? money(day.cash_out) : ""}</td>
                <td className={cn(td, "text-end tabular-nums font-semibold", Number(day.end_balance) < 0 && "text-red-600")}>{money(day.end_balance)}</td>
            </tr>
        </>
    )
}
