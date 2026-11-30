import { useState, useRef } from "react"
import { Upload, FileText, X, Loader2, AlertTriangle, Wand2 } from "lucide-react"
import { useTranslation } from "react-i18next"
import {
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
} from "@/components/ui/dialog"
import { Button } from "@/components/ui/button"
import { Label } from "@/components/ui/label"
import { DynamicSelect } from "@/components/ui/dynamic-select"
import { useTransactionChoices } from "@/hooks/useTransactions"
import { bankFileErrorText, useImportBankFile, useInspectBankFile } from "@/hooks/useBankFiles"
import { cn, formatDate } from "@/lib/utils"
import type { BankFileInspectResult } from "@/types/bankFiles"
import { BankFormatDialog } from "./BankFormatDialog"

interface ImportTransactionsModalProps {
    open: boolean
    onOpenChange: (open: boolean) => void
}

// 28 Nov 2026 (bank files, phase 3): CAMT (XML, ZIP), MT940 and any CSV
const ACCEPTED_EXTENSIONS = [".csv", ".txt", ".xml", ".zip", ".sta", ".mt940"]

/**
 * Modal for importing a bank file. The server finds the format and the bank account (the user can change the bank
 * account); a CSV format it has never seen is taught once on the teach screen.
 */
export function ImportTransactionsModal({
    open,
    onOpenChange,
}: ImportTransactionsModalProps) {
    const { t } = useTranslation()
    const [selectedFile, setSelectedFile] = useState<File | null>(null)
    const [inspected, setInspected] = useState<BankFileInspectResult | null>(null)
    const [selectedMethod, setSelectedMethod] = useState<number | null>(null)
    const [fileError, setFileError] = useState<string | null>(null)
    const [teachOpen, setTeachOpen] = useState(false)
    const [isDragging, setIsDragging] = useState(false)
    const fileInputRef = useRef<HTMLInputElement>(null)

    const { data: choices, isLoading: choicesLoading } = useTransactionChoices()
    const inspectMutation = useInspectBankFile()
    const importMutation = useImportBankFile()

    // Convert method choices to DynamicSelect format (id, name)
    const methodOptions = choices?.method_choices?.map((m) => ({
        id: parseInt(m.value),
        name: m.label,
    })) ?? []

    const clearFile = () => {
        setSelectedFile(null)
        setInspected(null)
        setFileError(null)
        setTeachOpen(false)
        inspectMutation.reset()
        importMutation.reset()
    }

    // Reset form when modal closes
    const handleOpenChange = (newOpen: boolean) => {
        if (!newOpen) {
            clearFile()
            setSelectedMethod(null)
        }
        onOpenChange(newOpen)
    }

    // Handle file selection: the server reads it and says what it is
    const handleFileSelect = (file: File) => {
        clearFile()
        const lower = file.name.toLowerCase()
        if (!ACCEPTED_EXTENSIONS.some((ext) => lower.endsWith(ext))) {
            setFileError(t("bankFiles.wrongFileType"))
            return
        }
        setSelectedFile(file)
        inspectMutation.mutate(file, {
            onSuccess: (result) => {
                setInspected(result)
                if (result.payment_method_id !== null) setSelectedMethod(result.payment_method_id)
                if (result.format_key === "unknown_csv" && result.guess) setTeachOpen(true)
            },
        })
    }

    // Handle file input change
    const handleFileInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
        const file = e.target.files?.[0]
        if (file) {
            handleFileSelect(file)
        }
        e.target.value = ""
    }

    // Handle drag and drop
    const handleDragOver = (e: React.DragEvent) => {
        e.preventDefault()
        setIsDragging(true)
    }

    const handleDragLeave = (e: React.DragEvent) => {
        e.preventDefault()
        setIsDragging(false)
    }

    const handleDrop = (e: React.DragEvent) => {
        e.preventDefault()
        setIsDragging(false)
        const file = e.dataTransfer.files[0]
        if (file) {
            handleFileSelect(file)
        }
    }

    const runImport = (paymentMethodId: number) => {
        if (!selectedFile) return
        importMutation.mutate({ file: selectedFile, paymentMethodId })
    }

    // Handle import
    const handleImport = () => {
        if (selectedMethod !== null) runImport(selectedMethod)
    }

    const isUnknownCsv = inspected?.format_key === "unknown_csv"
    const formatLabel = (result: BankFileInspectResult) => {
        if (result.format_name) return t("bankFiles.formats.saved", { name: result.format_name })
        return t(`bankFiles.formats.${result.format_key}`, { defaultValue: result.format_key })
    }
    const matchedLabel = inspected
        ? t(`bankFiles.matchedBy.${inspected.matched_by || "none"}`)
        : ""
    const result = importMutation.data

    return (
        <Dialog open={open} onOpenChange={handleOpenChange}>
            <DialogContent className="sm:max-w-lg w-full overflow-hidden">
                <DialogHeader>
                    <DialogTitle className="flex items-center gap-2">
                        <Upload className="h-5 w-5" />
                        {t("bankFiles.importTitle")}
                    </DialogTitle>
                    <DialogDescription>
                        {t("bankFiles.importDesc")}
                    </DialogDescription>
                </DialogHeader>

                <div className="space-y-4 py-2">
                    {/* File Drop Zone */}
                    <div className="space-y-2">
                        <Label>{t("bankFiles.file")}</Label>
                        <div
                            onClick={() => fileInputRef.current?.click()}
                            onDragOver={handleDragOver}
                            onDragLeave={handleDragLeave}
                            onDrop={handleDrop}
                            className={cn(
                                "border-2 border-dashed rounded-lg p-5 text-center cursor-pointer transition-colors w-full max-w-full overflow-hidden",
                                isDragging ? "border-primary bg-primary/5" : "border-border hover:border-primary/50",
                                selectedFile && "border-success bg-success/5"
                            )}
                        >
                            <input
                                ref={fileInputRef}
                                type="file"
                                accept={ACCEPTED_EXTENSIONS.join(",")}
                                onChange={handleFileInputChange}
                                className="hidden"
                            />

                            {selectedFile ? (
                                <div className="flex items-center justify-between gap-3 w-full min-w-0">
                                    <div className="flex items-center gap-3 min-w-0 flex-1">
                                        <FileText className="h-8 w-8 shrink-0 text-success" />
                                        <div className="text-left min-w-0 flex-1">
                                            <p className="font-medium truncate text-sm" title={selectedFile.name}>
                                                {selectedFile.name}
                                            </p>
                                            <p className="text-xs text-muted-foreground">
                                                {(selectedFile.size / 1024).toFixed(1)} KB
                                            </p>
                                        </div>
                                    </div>
                                    <Button
                                        variant="ghost"
                                        size="icon"
                                        className="shrink-0 h-8 w-8 text-muted-foreground hover:text-foreground"
                                        onClick={(e) => {
                                            e.stopPropagation()
                                            clearFile()
                                        }}
                                    >
                                        <X className="h-4 w-4" />
                                    </Button>
                                </div>
                            ) : (
                                <div className="flex flex-col items-center gap-2 text-muted-foreground">
                                    <Upload className="h-8 w-8" />
                                    <p>{t("bankFiles.clickOrDrag")}</p>
                                    <p className="text-xs">{t("bankFiles.acceptedFormats")}</p>
                                </div>
                            )}
                        </div>
                        {fileError && <p className="text-xs text-destructive">{fileError}</p>}
                    </div>

                    {inspectMutation.isPending && (
                        <div className="flex items-center gap-2 text-sm text-muted-foreground">
                            <Loader2 className="h-4 w-4 animate-spin" />
                            {t("bankFiles.reading")}
                        </div>
                    )}

                    {inspectMutation.isError && (
                        <div className="rounded-lg bg-destructive/10 border border-destructive/30 p-3 text-sm text-destructive">
                            {bankFileErrorText(t, inspectMutation.error, t("bankFiles.importFailed"))}
                        </div>
                    )}

                    {/* What the file is */}
                    {inspected && (
                        <div className="rounded-lg border bg-muted/30 p-3 text-xs space-y-1">
                            <div className="flex justify-between gap-2">
                                <span className="text-muted-foreground">{t("bankFiles.format")}</span>
                                <span className="font-medium text-right">{formatLabel(inspected)}</span>
                            </div>
                            {!isUnknownCsv && (
                                <>
                                    <div className="flex justify-between gap-2">
                                        <span className="text-muted-foreground">{t("bankFiles.bookings", { count: inspected.row_count })}</span>
                                        {inspected.first_date && inspected.last_date && (
                                            <span className="tabular-nums">
                                                {t("bankFiles.dateRange", {
                                                    from: formatDate(inspected.first_date),
                                                    to: formatDate(inspected.last_date),
                                                })}
                                            </span>
                                        )}
                                    </div>
                                    <div className="flex justify-between gap-2">
                                        <span className="text-muted-foreground">{t("bankFiles.inTheApp")}</span>
                                        <span>{t("bankFiles.newAndKnown", { new: inspected.new_count, known: inspected.known_count })}</span>
                                    </div>
                                </>
                            )}
                            {inspected.own_accounts.length > 0 && (
                                <div className="flex justify-between gap-2">
                                    <span className="text-muted-foreground">{t("bankFiles.accountInFile")}</span>
                                    <span className="font-mono truncate">{inspected.own_accounts.join(", ")}</span>
                                </div>
                            )}
                            {inspected.already_imported && inspected.last_imported_at && (
                                <p className="flex items-center gap-1.5 pt-1 text-warning">
                                    <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                                    {t("bankFiles.alreadyImported", { date: formatDate(inspected.last_imported_at) })}
                                </p>
                            )}
                            {!isUnknownCsv && inspected.problem_count > 0 && (
                                <div className="pt-1 text-warning">
                                    <p>{t("bankFiles.problems", { count: inspected.problem_count })}</p>
                                    {inspected.problems.slice(0, 3).map((p) => (
                                        <p key={p} className="truncate">{p}</p>
                                    ))}
                                </div>
                            )}
                            {isUnknownCsv && (
                                <div className="pt-1 space-y-2">
                                    <p>{t("bankFiles.unknownCsv")}</p>
                                    {inspected.guess && (
                                        <Button size="sm" variant="outline" onClick={() => setTeachOpen(true)}>
                                            <Wand2 className="h-4 w-4 mr-2" />
                                            {t("bankFiles.teach")}
                                        </Button>
                                    )}
                                </div>
                            )}
                        </div>
                    )}

                    {/* Bank account: found from the file, the user can change it */}
                    {inspected && !isUnknownCsv && (
                        <div className="space-y-2">
                            <Label htmlFor="method">{t("bankFiles.bankAccount")}</Label>
                            <DynamicSelect
                                choiceType="method"
                                options={methodOptions}
                                value={selectedMethod}
                                onChange={(id) => setSelectedMethod(id)}
                                placeholder={t("bankFiles.selectBankAccount")}
                                disabled={choicesLoading || importMutation.isSuccess}
                                allowCreate={true}
                                createLabel={t("bankFiles.bankAccount")}
                            />
                            <p className="text-[11px] text-muted-foreground">{matchedLabel}</p>
                        </div>
                    )}

                    {/* Result message */}
                    {result && (
                        <div className="rounded-lg bg-success-bg border border-success/30 p-3 text-sm text-success">
                            {t("bankFiles.result", {
                                created: result.created_count,
                                updated: result.updated_count,
                                skipped: result.skipped_count,
                                errors: result.error_count,
                            })}
                        </div>
                    )}

                    {importMutation.isError && (
                        <div className="rounded-lg bg-destructive/10 border border-destructive/30 p-3 text-sm text-destructive">
                            {bankFileErrorText(t, importMutation.error, t("bankFiles.importFailed"))}
                        </div>
                    )}
                </div>

                <DialogFooter>
                    <Button
                        variant="outline"
                        onClick={() => handleOpenChange(false)}
                        disabled={importMutation.isPending}
                    >
                        {importMutation.isSuccess ? t("common.close", "Close") : t("common.cancel", "Cancel")}
                    </Button>
                    {!importMutation.isSuccess && (
                        <Button
                            onClick={handleImport}
                            disabled={!inspected || isUnknownCsv || selectedMethod === null || importMutation.isPending}
                        >
                            {importMutation.isPending ? (
                                <>
                                    <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                                    {t("bankFiles.importing")}
                                </>
                            ) : (
                                t("bankFiles.import")
                            )}
                        </Button>
                    )}
                </DialogFooter>

                {selectedFile && inspected?.guess && (
                    <BankFormatDialog
                        open={teachOpen}
                        onOpenChange={setTeachOpen}
                        file={selectedFile}
                        guess={inspected.guess}
                        methodOptions={methodOptions}
                        defaultPaymentMethodId={selectedMethod}
                        onSaved={(paymentMethodId) => {
                            // Read the file again (now in its saved format), then import it
                            setTeachOpen(false)
                            setSelectedMethod(paymentMethodId)
                            inspectMutation.mutate(selectedFile, {
                                onSuccess: (again) => {
                                    setInspected(again)
                                    runImport(paymentMethodId)
                                },
                            })
                        }}
                    />
                )}
            </DialogContent>
        </Dialog>
    )
}
