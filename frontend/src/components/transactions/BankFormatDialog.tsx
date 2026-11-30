import { useEffect, useMemo, useState } from "react"
import { Loader2, Wand2 } from "lucide-react"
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
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { DynamicSelect } from "@/components/ui/dynamic-select"
import { bankFileErrorText, useCreateBankFormat, usePreviewBankFormat } from "@/hooks/useBankFiles"
import { cn, formatCurrency, formatDate } from "@/lib/utils"
import type {
    CsvAmountMode,
    CsvColumns,
    CsvDateFormat,
    CsvDecimalMark,
    CsvEncoding,
    CsvGuess,
    CsvSeparator,
    CsvSettings,
} from "@/types/bankFiles"

interface BankFormatDialogProps {
    open: boolean
    onOpenChange: (open: boolean) => void
    file: File
    guess: CsvGuess
    methodOptions: { id: number; name: string }[]
    defaultPaymentMethodId: number | null
    /** The format is saved; the caller runs the import with this bank account */
    onSaved: (paymentMethodId: number) => void
    /** The save button's text (default: "Save format and import") */
    saveLabel?: string
}

const NONE = "none"
const SEPARATORS: { value: CsvSeparator; key: string }[] = [
    { value: ";", key: "semicolon" },
    { value: ",", key: "comma" },
    { value: "\t", key: "tab" },
    { value: "|", key: "pipe" },
]
const ENCODINGS: CsvEncoding[] = ["auto", "utf-8", "cp1252"]
const DATE_FORMATS: CsvDateFormat[] = ["dd.mm.yyyy", "dd.mm.yy", "yyyy-mm-dd", "dd/mm/yyyy", "mm/dd/yyyy"]
const AMOUNT_MODES: CsvAmountMode[] = ["signed", "in_out", "sign_column"]
type SingleColumn = Exclude<keyof CsvColumns, "purpose">

/** "1.234" read with the given decimal mark, shown the German way (for the one question) */
function readExample(example: string, mark: CsvDecimalMark): string {
    const thousands = mark === "," ? "." : ","
    const plain = example.split(thousands).join("").replace(mark, ".")
    const value = Number(plain.replace(/[^\d.-]/g, ""))
    return Number.isFinite(value) ? formatCurrency(value) : example
}

/**
 * Teach a CSV bank file format once (plan, Part F). Every choice is pre-filled from the server's guess; the user
 * checks the live preview, names the format and saves it. Saving then runs the import (done by the caller).
 */
export function BankFormatDialog({
    open,
    onOpenChange,
    file,
    guess,
    methodOptions,
    defaultPaymentMethodId,
    onSaved,
    saveLabel,
}: BankFormatDialogProps) {
    const { t } = useTranslation()
    const [settings, setSettings] = useState<CsvSettings>(guess.settings)
    const [name, setName] = useState("")
    const [paymentMethodId, setPaymentMethodId] = useState<number | null>(defaultPaymentMethodId)
    const [questionAnswered, setQuestionAnswered] = useState(false)

    const previewMutation = usePreviewBankFormat()
    const createMutation = useCreateBankFormat()
    const { mutate: runPreview } = previewMutation

    // Live preview: on open and on every change (short pause so fast clicking sends one request)
    useEffect(() => {
        if (!open) return
        const timer = setTimeout(() => runPreview({ file, settings }), 250)
        return () => clearTimeout(timer)
    }, [open, file, settings, runPreview])

    const preview = previewMutation.data
    const rawRows = preview?.raw_rows ?? guess.raw_rows
    const headers = preview?.headers ?? guess.headers
    const columnCount = Math.max(headers.length, ...rawRows.map((r) => r.length), 0)
    const columnOptions = useMemo(
        () => Array.from({ length: columnCount }, (_, i) => ({
            value: String(i),
            label: t("bankFiles.columnLabel", { n: i + 1, name: headers[i] || t("bankFiles.emptyHeader") }),
        })),
        [columnCount, headers, t],
    )

    const columns = settings.columns
    const signValues = useMemo(() => {
        if (columns.sign === null) return []
        const values = rawRows.slice(settings.header_row + 1).map((r) => (r[columns.sign ?? 0] ?? "").trim().toUpperCase())
        return Array.from(new Set([...values.filter(Boolean), ...settings.sign_out_values]))
    }, [rawRows, columns.sign, settings.header_row, settings.sign_out_values])

    const update = (changes: Partial<CsvSettings>) => setSettings((s) => ({ ...s, ...changes }))
    const setColumn = (key: SingleColumn, value: string) =>
        setSettings((s) => ({ ...s, columns: { ...s.columns, [key]: value === NONE ? null : Number(value) } }))
    const togglePurpose = (index: number) =>
        setSettings((s) => {
            const purpose = s.columns.purpose.includes(index)
                ? s.columns.purpose.filter((p) => p !== index)
                : [...s.columns.purpose, index].sort((a, b) => a - b)
            return { ...s, columns: { ...s.columns, purpose } }
        })

    const amountReady =
        settings.amount_mode === "in_out"
            ? columns.money_in !== null && columns.money_out !== null
            : columns.amount !== null &&
              (settings.amount_mode === "signed" || (columns.sign !== null && settings.sign_out_values.length > 0))
    const canSave =
        !!name.trim() &&
        paymentMethodId !== null &&
        columns.booking_date !== null &&
        amountReady &&
        (preview?.row_count ?? 0) > 0 &&
        !createMutation.isPending

    const handleSave = () => {
        if (!canSave || paymentMethodId === null) return
        createMutation.mutate(
            {
                file,
                name: name.trim(),
                settings,
                // Only formats without an own-account column are linked to a bank account
                paymentMethodId: columns.own_account === null ? paymentMethodId : null,
            },
            { onSuccess: () => onSaved(paymentMethodId) },
        )
    }

    const columnSelect = (key: SingleColumn, required = false) => (
        <div className="space-y-1" key={key}>
            <Label className="text-[11px] font-semibold text-muted-foreground">
                {t(`bankFiles.columns.${key}`)}
                {required && <span className="text-destructive"> *</span>}
            </Label>
            <Select value={columns[key] === null ? NONE : String(columns[key])} onValueChange={(v) => setColumn(key, v)}>
                <SelectTrigger className="h-8 text-xs">
                    <SelectValue />
                </SelectTrigger>
                <SelectContent>
                    <SelectItem value={NONE} className="text-xs">{t("bankFiles.notInFile")}</SelectItem>
                    {columnOptions.map((o) => (
                        <SelectItem key={o.value} value={o.value} className="text-xs">{o.label}</SelectItem>
                    ))}
                </SelectContent>
            </Select>
        </div>
    )

    const settingSelect = <T extends string>(
        label: string,
        value: T,
        options: { value: T; label: string }[],
        onChange: (value: T) => void,
    ) => (
        <div className="space-y-1">
            <Label className="text-[11px] font-semibold text-muted-foreground">{label}</Label>
            <Select value={value} onValueChange={(v) => onChange(v as T)}>
                <SelectTrigger className="h-8 text-xs">
                    <SelectValue />
                </SelectTrigger>
                <SelectContent>
                    {options.map((o) => (
                        <SelectItem key={o.value} value={o.value} className="text-xs">{o.label}</SelectItem>
                    ))}
                </SelectContent>
            </Select>
        </div>
    )

    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent className="w-[calc(100%-2rem)] sm:max-w-6xl max-h-[92vh] overflow-y-auto">
                <DialogHeader>
                    <DialogTitle className="flex items-center gap-2">
                        <Wand2 className="h-5 w-5" />
                        {t("bankFiles.teachTitle")}
                    </DialogTitle>
                    <DialogDescription>{t("bankFiles.teachDesc")}</DialogDescription>
                </DialogHeader>

                <div className="space-y-4">
                    {/* Name and bank account */}
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                        <div className="space-y-1">
                            <Label htmlFor="bank-format-name" className="text-[11px] font-semibold text-muted-foreground">
                                {t("bankFiles.formatName")} <span className="text-destructive">*</span>
                            </Label>
                            <Input
                                id="bank-format-name"
                                className="h-8 text-xs"
                                value={name}
                                maxLength={100}
                                placeholder={t("bankFiles.formatNamePlaceholder")}
                                onChange={(e) => setName(e.target.value)}
                            />
                        </div>
                        <div className="space-y-1">
                            <Label className="text-[11px] font-semibold text-muted-foreground">
                                {t("bankFiles.bankAccount")} <span className="text-destructive">*</span>
                            </Label>
                            <DynamicSelect
                                choiceType="method"
                                options={methodOptions}
                                value={paymentMethodId}
                                onChange={setPaymentMethodId}
                                placeholder={t("bankFiles.selectBankAccount")}
                                allowCreate={true}
                                createLabel={t("bankFiles.bankAccount")}
                            />
                            <p className="text-[11px] text-muted-foreground">{t("bankFiles.bankAccountHint")}</p>
                        </div>
                    </div>

                    {/* How the file is written */}
                    <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
                        {settingSelect(
                            t("bankFiles.separator"),
                            settings.separator,
                            SEPARATORS.map((s) => ({ value: s.value, label: t(`bankFiles.separators.${s.key}`) })),
                            (separator) => update({ separator }),
                        )}
                        {settingSelect(
                            t("bankFiles.encoding"),
                            settings.encoding,
                            ENCODINGS.map((e) => ({ value: e, label: t(`bankFiles.encodings.${e}`) })),
                            (encoding) => update({ encoding }),
                        )}
                        {settingSelect(
                            t("bankFiles.headerRow"),
                            String(settings.header_row),
                            rawRows.map((_, i) => ({ value: String(i), label: t("bankFiles.rowNumber", { n: i + 1 }) })),
                            (row) => update({ header_row: Number(row) }),
                        )}
                        {settingSelect(
                            t("bankFiles.dateFormat"),
                            settings.date_format,
                            DATE_FORMATS.map((d) => ({ value: d, label: d.toUpperCase() })),
                            (date_format) => update({ date_format }),
                        )}
                        {settingSelect(
                            t("bankFiles.decimalMark"),
                            settings.decimal_mark,
                            [
                                { value: ",", label: t("bankFiles.decimalComma") },
                                { value: ".", label: t("bankFiles.decimalPoint") },
                            ],
                            (decimal_mark) => update({ decimal_mark }),
                        )}
                    </div>

                    {/* The one question, only when every amount is ambiguous */}
                    {guess.question && !questionAnswered && (
                        <div className="rounded-lg border border-warning/40 bg-warning-bg p-3 text-sm space-y-2">
                            <p className="font-medium">{t("bankFiles.question", { example: guess.question.example })}</p>
                            <div className="flex flex-wrap gap-2">
                                {([",", "."] as CsvDecimalMark[]).map((mark) => (
                                    <Button
                                        key={mark}
                                        size="sm"
                                        variant="outline"
                                        onClick={() => {
                                            update({ decimal_mark: mark })
                                            setQuestionAnswered(true)
                                        }}
                                    >
                                        {t("bankFiles.questionAnswer", {
                                            example: guess.question?.example,
                                            value: readExample(guess.question?.example ?? "", mark),
                                        })}
                                    </Button>
                                ))}
                            </div>
                        </div>
                    )}

                    {/* Column roles */}
                    <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                        {columnSelect("booking_date", true)}
                        {columnSelect("value_date")}
                        {settingSelect(
                            t("bankFiles.amountMode"),
                            settings.amount_mode,
                            AMOUNT_MODES.map((m) => ({ value: m, label: t(`bankFiles.amountModes.${m}`) })),
                            (amount_mode) => update({ amount_mode }),
                        )}
                        {settings.amount_mode === "in_out" ? (
                            <>
                                {columnSelect("money_in", true)}
                                {columnSelect("money_out", true)}
                            </>
                        ) : (
                            columnSelect("amount", true)
                        )}
                        {settings.amount_mode === "sign_column" && (
                            <>
                                {columnSelect("sign", true)}
                                {settingSelect(
                                    t("bankFiles.columns.sign_out"),
                                    settings.sign_out_values[0] ?? NONE,
                                    [
                                        { value: NONE, label: t("bankFiles.notInFile") },
                                        ...signValues.map((v) => ({ value: v, label: v })),
                                    ],
                                    (value) => update({ sign_out_values: value === NONE ? [] : [value] }),
                                )}
                            </>
                        )}
                        {columnSelect("name")}
                        {columnSelect("bank_reference")}
                        {columnSelect("own_account")}
                        {columnSelect("currency")}
                    </div>

                    <div className="space-y-1">
                        <Label className="text-[11px] font-semibold text-muted-foreground">{t("bankFiles.columns.purpose")}</Label>
                        <div className="flex flex-wrap gap-1.5">
                            {columnOptions.map((o, i) => (
                                <button
                                    key={o.value}
                                    type="button"
                                    onClick={() => togglePurpose(i)}
                                    className={cn(
                                        "rounded-md border px-2 py-0.5 text-[11px] transition-colors",
                                        columns.purpose.includes(i)
                                            ? "border-primary bg-primary text-primary-foreground"
                                            : "border-border hover:border-primary/50",
                                    )}
                                >
                                    {o.label}
                                </button>
                            ))}
                        </div>
                        <p className="text-[11px] text-muted-foreground">{t("bankFiles.purposeHint")}</p>
                    </div>

                    {/* The file as it is split */}
                    <div className="space-y-1">
                        <Label className="text-[11px] font-semibold text-muted-foreground">{t("bankFiles.rawRows")}</Label>
                        <div className="max-h-56 overflow-auto rounded-md border">
                            <table className="w-full text-[11px]">
                                <thead className="sticky top-0 bg-muted">
                                    <tr>
                                        <th className="px-2 py-1 text-left font-medium text-muted-foreground">#</th>
                                        {Array.from({ length: columnCount }, (_, i) => (
                                            <th key={i} className="px-2 py-1 text-left font-medium text-muted-foreground">{i + 1}</th>
                                        ))}
                                    </tr>
                                </thead>
                                <tbody>
                                    {rawRows.map((row, r) => (
                                        <tr
                                            key={r}
                                            className={cn(
                                                "border-t",
                                                r === settings.header_row && "bg-primary/10 font-semibold",
                                                r < settings.header_row && "text-muted-foreground/60",
                                            )}
                                        >
                                            <td className="px-2 py-1 text-muted-foreground">{r + 1}</td>
                                            {Array.from({ length: columnCount }, (_, c) => (
                                                <td key={c} className="px-2 py-1 max-w-[180px] truncate" title={row[c] ?? ""}>
                                                    {row[c] ?? ""}
                                                </td>
                                            ))}
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                    </div>

                    {/* Live preview */}
                    <div className="space-y-1">
                        <div className="flex items-center gap-2">
                            <Label className="text-[11px] font-semibold text-muted-foreground">{t("bankFiles.preview")}</Label>
                            {previewMutation.isPending && <Loader2 className="h-3 w-3 animate-spin text-muted-foreground" />}
                            {preview && (
                                <span className="text-[11px] text-muted-foreground">
                                    {t("bankFiles.rowsReadable", { count: preview.row_count })}
                                </span>
                            )}
                        </div>
                        <div className="rounded-md border divide-y text-xs">
                            {preview && preview.rows.length > 0 ? (
                                preview.rows.map((row, i) => (
                                    <div key={i} className="flex gap-2 px-2 py-1">
                                        <span className="shrink-0 tabular-nums">{formatDate(row.booking_date)}</span>
                                        <span className="text-muted-foreground">·</span>
                                        <span className={cn("shrink-0 tabular-nums", Number(row.amount) < 0 ? "text-destructive" : "text-success")}>
                                            {formatCurrency(Number(row.amount), row.currency || "EUR")}
                                        </span>
                                        <span className="text-muted-foreground">·</span>
                                        <span className="shrink-0 font-medium">{row.name || "—"}</span>
                                        <span className="text-muted-foreground">·</span>
                                        <span className="truncate text-muted-foreground" title={row.purpose}>{row.purpose}</span>
                                    </div>
                                ))
                            ) : (
                                <p className="px-2 py-2 text-muted-foreground">{t("bankFiles.previewEmpty")}</p>
                            )}
                        </div>
                        {preview && preview.problem_count > 0 && (
                            <div className="text-[11px] text-warning">
                                <p>{t("bankFiles.problems", { count: preview.problem_count })}</p>
                                {preview.problems.slice(0, 3).map((p) => (
                                    <p key={p} className="truncate">{p}</p>
                                ))}
                            </div>
                        )}
                    </div>

                    {createMutation.isError && (
                        <div className="rounded-lg bg-destructive/10 border border-destructive/30 p-3 text-sm text-destructive">
                            {bankFileErrorText(t, createMutation.error, t("bankFiles.saveFailed"))}
                        </div>
                    )}
                </div>

                <DialogFooter>
                    <Button variant="outline" onClick={() => onOpenChange(false)} disabled={createMutation.isPending}>
                        {t("common.cancel", "Cancel")}
                    </Button>
                    <Button onClick={handleSave} disabled={!canSave}>
                        {createMutation.isPending ? (
                            <>
                                <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                                {t("bankFiles.saving")}
                            </>
                        ) : (
                            saveLabel ?? t("bankFiles.saveAndImport")
                        )}
                    </Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    )
}
