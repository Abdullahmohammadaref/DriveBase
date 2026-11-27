import { useState } from "react"
import { useTranslation } from "react-i18next"
import { AlertTriangle, Ban, Download, Eye, FileCheck2, Loader2 } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { cn, formatCurrency, formatDate } from "@/lib/utils"
import { useAuth } from "@/lib/auth"
import {
    downloadEInvoice,
    openEInvoicePreview,
    problemsFromError,
    useCancelEInvoice,
    useEInvoiceStatus,
    useIssueEInvoice,
} from "@/hooks/useEInvoices"
import type { EInvoice } from "@/types/einvoice"

/**
 * E-invoice box in "Sale Details" (27 Nov 2026).
 * Preview (draft, nothing stored) → "Create final" with a checked confirmation → stored for good.
 * A mistake is fixed with "Cancel" (a credit note) and then a new e-invoice.
 */
export function EInvoicePanel({ vehicleInternalId }: { vehicleInternalId: number }) {
    const { t } = useTranslation()
    const { user } = useAuth()
    // Issuing and cancelling: the manager, or employees with "accounting access" (the server checks this too)
    const canIssue = Boolean(user?.is_manager || user?.is_superuser || user?.accounting_access)
    const { data, isLoading } = useEInvoiceStatus(vehicleInternalId)
    const issue = useIssueEInvoice(vehicleInternalId)
    const cancel = useCancelEInvoice(vehicleInternalId)

    const [previewBusy, setPreviewBusy] = useState(false)
    const [errorCodes, setErrorCodes] = useState<string[]>([])
    const [confirmOpen, setConfirmOpen] = useState(false)
    const [checked, setChecked] = useState(false)
    const [cancelTarget, setCancelTarget] = useState<EInvoice | null>(null)
    const [cancelChecked, setCancelChecked] = useState(false)
    const [reason, setReason] = useState("")

    if (isLoading || !data) {
        return <div className="mt-3 flex items-center gap-2 text-xs text-muted-foreground"><Loader2 className="h-3.5 w-3.5 animate-spin" />{t("eInvoice.loading")}</div>
    }

    const draftProblems = data.problems.filter((p) => p !== "already_issued")
    const canPreview = draftProblems.length === 0
    const problemText = (code: string) => t(`eInvoice.problems.${code}`, { defaultValue: code })

    const preview = async () => {
        setPreviewBusy(true)
        setErrorCodes([])
        try {
            await openEInvoicePreview(vehicleInternalId)
        } catch (error) {
            setErrorCodes(problemsFromError(error).length ? problemsFromError(error) : ["unknown"])
        } finally {
            setPreviewBusy(false)
        }
    }

    const create = () => {
        setErrorCodes([])
        issue.mutate(undefined, {
            onSuccess: () => { setConfirmOpen(false); setChecked(false) },
            onError: (error) => setErrorCodes(problemsFromError(error).length ? problemsFromError(error) : ["unknown"]),
        })
    }

    const doCancel = () => {
        if (!cancelTarget) return
        setErrorCodes([])
        cancel.mutate({ number: cancelTarget.number, reason }, {
            onSuccess: () => { setCancelTarget(null); setCancelChecked(false); setReason("") },
            onError: (error) => setErrorCodes(problemsFromError(error).length ? problemsFromError(error) : ["unknown"]),
        })
    }

    const download = (doc: EInvoice) => {
        downloadEInvoice(vehicleInternalId, doc.number, doc.kind).catch(() => setErrorCodes(["download_failed"]))
    }

    const a = data.amounts
    const openInvoice = data.e_invoices.find((doc) => doc.kind === "invoice" && !doc.cancelled_by_number)
    const changed = data.changed_since_issue ?? []

    return (
        <div className="mt-3 rounded-md border border-gray-200 dark:border-border bg-gray-50/60 dark:bg-muted/20 p-2.5 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-gray-600 dark:text-gray-300">
                    {t("eInvoice.title")}
                </span>
                <div className="flex items-center gap-1.5">
                    <Button type="button" variant="outline" size="sm" className="h-7 text-xs gap-1" disabled={!canPreview || previewBusy} onClick={preview}>
                        {previewBusy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Eye className="h-3.5 w-3.5" />}
                        {t("eInvoice.preview")}
                    </Button>
                    {canIssue && (
                        <Button type="button" size="sm" className="h-7 text-xs gap-1" disabled={!data.can_issue} onClick={() => { setChecked(false); setConfirmOpen(true) }}>
                            <FileCheck2 className="h-3.5 w-3.5" />
                            {t("eInvoice.createFinal")}
                        </Button>
                    )}
                </div>
            </div>

            {data.e_invoices.length === 0 && (
                <p className="text-[11px] text-muted-foreground">{t("eInvoice.onlyCompanies")}</p>
            )}

            {!canIssue && (
                <p className="text-[11px] text-muted-foreground">{t("eInvoice.managerOnly")}</p>
            )}

            {openInvoice && changed.length > 0 && (
                <div className="space-y-0.5 rounded border border-red-300 bg-red-50 dark:bg-red-900/20 p-1.5">
                    {changed.includes("amounts") && (
                        <p className="flex items-center gap-1.5 text-[11px] font-medium text-red-700">
                            <AlertTriangle className="h-3 w-3 shrink-0" />{t("eInvoice.changedAmounts", { number: openInvoice.number })}
                        </p>
                    )}
                    {changed.includes("buyer") && (
                        <p className="flex items-center gap-1.5 text-[11px] font-medium text-red-700">
                            <AlertTriangle className="h-3 w-3 shrink-0" />{t("eInvoice.changedBuyer", { number: openInvoice.number })}
                        </p>
                    )}
                </div>
            )}

            {draftProblems.length > 0 && (
                <ul className="space-y-0.5">
                    {draftProblems.map((code) => (
                        <li key={code} className="flex items-center gap-1.5 text-[11px] text-amber-700">
                            <AlertTriangle className="h-3 w-3 shrink-0" />{problemText(code)}
                        </li>
                    ))}
                </ul>
            )}

            {data.e_invoices.length > 0 && (
                <div className="divide-y divide-gray-200 dark:divide-border rounded border border-gray-200 dark:border-border bg-white dark:bg-card">
                    {data.e_invoices.map((doc) => {
                        const cancelled = !!doc.cancelled_by_number
                        const isCredit = doc.kind === "cancellation"
                        return (
                            <div key={doc.number} className="flex flex-wrap items-center justify-between gap-2 px-2 py-1.5 text-xs">
                                <div className="min-w-0">
                                    <span className={cn("font-semibold", cancelled && "line-through text-muted-foreground")}>
                                        {isCredit ? t("eInvoice.creditNote") : t("eInvoice.invoice")} {doc.number}
                                    </span>
                                    <span className="ms-2 text-muted-foreground tabular-nums">{formatDate(doc.issue_date)}</span>
                                    <span className="ms-2 font-mono tabular-nums">{isCredit ? "−" : ""}{formatCurrency(Number(doc.gross_amount))}</span>
                                    {cancelled && <span className="ms-2 text-[11px] text-red-600">{t("eInvoice.cancelledBy", { number: doc.cancelled_by_number })}</span>}
                                    {isCredit && doc.cancels_number && <span className="ms-2 text-[11px] text-muted-foreground">{t("eInvoice.cancels", { number: doc.cancels_number })}</span>}
                                </div>
                                <div className="flex items-center gap-1">
                                    <Button type="button" variant="ghost" size="sm" className="h-6 px-2 text-xs gap-1" onClick={() => download(doc)}>
                                        <Download className="h-3.5 w-3.5" />{t("eInvoice.download")}
                                    </Button>
                                    {canIssue && !isCredit && !cancelled && (
                                        <Button type="button" variant="ghost" size="sm" className="h-6 px-2 text-xs gap-1 text-red-600 hover:text-red-700"
                                            onClick={() => { setCancelTarget(doc); setCancelChecked(false); setReason("") }}>
                                            <Ban className="h-3.5 w-3.5" />{t("eInvoice.cancel")}
                                        </Button>
                                    )}
                                </div>
                            </div>
                        )
                    })}
                </div>
            )}

            {errorCodes.length > 0 && (
                <p className="text-[11px] font-medium text-red-600">{errorCodes.map(problemText).join(" · ")}</p>
            )}

            {/* Create: shows the numbers and needs the box ticked */}
            <Dialog open={confirmOpen} onOpenChange={(open) => { if (!issue.isPending) setConfirmOpen(open) }}>
                <DialogContent className="sm:max-w-md">
                    <DialogHeader>
                        <DialogTitle className="text-base font-semibold">{t("eInvoice.confirmTitle")}</DialogTitle>
                    </DialogHeader>
                    <div className="space-y-2 text-xs">
                        <p className="text-muted-foreground">{t("eInvoice.confirmText")}</p>
                        {a && (
                            <table className="w-full">
                                <tbody>
                                    <tr><td className="py-0.5 text-muted-foreground">{t("eInvoice.buyer")}</td><td className="py-0.5 text-end font-medium">{data.buyer_name}</td></tr>
                                    <tr><td className="py-0.5 text-muted-foreground">{t("eInvoice.net")}</td><td className="py-0.5 text-end font-mono">{formatCurrency(Number(a.net_amount))}</td></tr>
                                    <tr><td className="py-0.5 text-muted-foreground">{a.tax_category === "S" ? t("eInvoice.vat", { rate: Number(a.vat_rate) }) : t("eInvoice.margin")}</td><td className="py-0.5 text-end font-mono">{formatCurrency(Number(a.vat_amount))}</td></tr>
                                    <tr className="border-t border-border"><td className="py-1 font-semibold">{t("eInvoice.total")}</td><td className="py-1 text-end font-mono font-semibold">{formatCurrency(Number(a.gross_amount))}</td></tr>
                                </tbody>
                            </table>
                        )}
                        <label className="flex items-start gap-2 rounded border border-amber-300 bg-amber-50 dark:bg-amber-900/20 p-2 cursor-pointer">
                            <input type="checkbox" className="mt-0.5" checked={checked} onChange={(e) => setChecked(e.target.checked)} />
                            <span>{t("eInvoice.confirmCheck")}</span>
                        </label>
                    </div>
                    <DialogFooter className="gap-2 sm:gap-0">
                        <Button type="button" variant="outline" size="sm" onClick={() => setConfirmOpen(false)} disabled={issue.isPending}>{t("eInvoice.back")}</Button>
                        <Button type="button" size="sm" onClick={create} disabled={!checked || issue.isPending}>
                            {issue.isPending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                            {t("eInvoice.createFinal")}
                        </Button>
                    </DialogFooter>
                </DialogContent>
            </Dialog>

            {/* Cancel: a credit note for the same amounts, needs the box ticked */}
            <Dialog open={cancelTarget !== null} onOpenChange={(open) => { if (!open && !cancel.isPending) setCancelTarget(null) }}>
                <DialogContent className="sm:max-w-md">
                    <DialogHeader>
                        <DialogTitle className="text-base font-semibold">{t("eInvoice.cancelTitle", { number: cancelTarget?.number ?? "" })}</DialogTitle>
                    </DialogHeader>
                    <div className="space-y-2 text-xs">
                        <p className="text-muted-foreground">{t("eInvoice.cancelText")}</p>
                        <label className="block space-y-1">
                            <span className="text-muted-foreground">{t("eInvoice.reason")}</span>
                            <textarea
                                className="w-full rounded-md border border-border bg-background p-2 text-xs"
                                rows={2}
                                maxLength={500}
                                value={reason}
                                onChange={(e) => setReason(e.target.value)}
                                placeholder={t("eInvoice.reasonPlaceholder")}
                            />
                        </label>
                        <label className="flex items-start gap-2 rounded border border-red-300 bg-red-50 dark:bg-red-900/20 p-2 cursor-pointer">
                            <input type="checkbox" className="mt-0.5" checked={cancelChecked} onChange={(e) => setCancelChecked(e.target.checked)} />
                            <span>{t("eInvoice.cancelCheck", { number: cancelTarget?.number ?? "" })}</span>
                        </label>
                    </div>
                    <DialogFooter className="gap-2 sm:gap-0">
                        <Button type="button" variant="outline" size="sm" onClick={() => setCancelTarget(null)} disabled={cancel.isPending}>{t("eInvoice.back")}</Button>
                        <Button type="button" variant="destructive" size="sm" onClick={doCancel} disabled={!cancelChecked || cancel.isPending}>
                            {cancel.isPending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                            {t("eInvoice.cancel")}
                        </Button>
                    </DialogFooter>
                </DialogContent>
            </Dialog>
        </div>
    )
}
