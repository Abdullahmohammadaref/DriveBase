import { useState } from "react"
import { useTranslation } from "react-i18next"
import { AlertCircle, CheckCircle2, FileSearch, FolderOpen, Landmark, Plus, RefreshCw, Trash2, Wand2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { DynamicSelect } from "@/components/ui/dynamic-select"
import { BankFormatDialog } from "@/components/transactions/BankFormatDialog"
import { useTransactionChoices } from "@/hooks/useTransactions"
import {
    bankFileCodeText,
    bankFileErrorText,
    inspectBankFile,
    useBankFormats,
    useDeleteBankAccountRule,
    useDeleteBankFormat,
    useSaveBankAccountRule,
    useUpdateBankFormat,
} from "@/hooks/useBankFiles"
import { DEFAULT_BANK_FILES_DIR, useBankFileSync, type FolderFile, type UnknownAccount } from "@/hooks/useBankFileSync"
import { pickBankFilesDir } from "@/lib/desktop/platform"
import { cn, formatDate } from "@/lib/utils"
import type { BankAccountRule, BankFileFormat, BankFileInspectResult, CsvGuess } from "@/types/bankFiles"

type MethodOption = { id: number; name: string }

interface TeachState {
    file: File
    guess: CsvGuess
    paymentMethodId: number | null
    onDone: () => void
}

function splitList(value: string): string[] {
    return value.split(/[,;\n]/).map((v) => v.trim()).filter(Boolean)
}

function Toggle({ checked, disabled, onChange, label }: {
    checked: boolean
    disabled?: boolean
    onChange: (value: boolean) => void
    label: string
}) {
    return (
        <button
            type="button"
            role="switch"
            aria-checked={checked}
            aria-label={label}
            title={label}
            disabled={disabled}
            onClick={() => onChange(!checked)}
            className={cn(
                "relative inline-flex h-5 w-9 shrink-0 items-center rounded-full transition-colors",
                checked ? "bg-primary" : "bg-muted",
                disabled && "opacity-40 cursor-not-allowed",
            )}
        >
            <span className={cn("inline-block h-4 w-4 rounded-full bg-white shadow transition-transform", checked ? "translate-x-4" : "translate-x-0.5")} />
        </button>
    )
}

/** "CAMT (XML)", "MT940", the saved format's name, ... */
function useFormatLabel() {
    const { t } = useTranslation()
    return (formatKey: string, formatName: string | null) =>
        formatName ? t("bankFiles.formats.saved", { name: formatName }) : t(`bankFiles.formats.${formatKey}`, { defaultValue: formatKey || "—" })
}

/**
 * Settings → Bank files (plan, Part F; 28 Nov 2026; replaces the StarMoney sync card).
 * One line per bank account rule; in the desktop app also the bank files folder and the accounts found there that
 * have no rule yet (one grey line per account); the saved CSV formats.
 */
export default function BankFilesSettingsCard() {
    const { t } = useTranslation()
    const sync = useBankFileSync()
    const { data: choices } = useTransactionChoices()
    const methodOptions: MethodOption[] = choices?.method_choices?.map((m) => ({ id: parseInt(m.value), name: m.label })) ?? []
    const saveRule = useSaveBankAccountRule()
    const [teach, setTeach] = useState<TeachState | null>(null)
    const [newRuleMethod, setNewRuleMethod] = useState<number | null>(null)
    const [feedback, setFeedback] = useState<{ type: "success" | "error"; message: string } | null>(null)

    const show = (type: "success" | "error", message: string) => {
        setFeedback({ type, message })
        setTimeout(() => setFeedback(null), 5000)
    }

    const ruleIds = new Set(sync.rules.map((r) => r.payment_method_id))
    const freeMethods = methodOptions.filter((m) => !ruleIds.has(m.id))

    const handleAddRule = async () => {
        if (newRuleMethod === null) return
        try {
            await saveRule.mutateAsync({ paymentMethodId: newRuleMethod, rule: { account_ids: [], name_words: [], is_active: false } })
            setNewRuleMethod(null)
        } catch (err) {
            show("error", bankFileErrorText(t, err, t("bankFiles.settings.saveFailed")))
        }
    }

    const handleCheckNow = async () => {
        const results = await sync.checkNow()
        const created = results.reduce((sum, r) => sum + r.created, 0)
        const failed = results.filter((r) => !r.success).length
        if (failed > 0) show("error", t("bankFiles.sync.failed", { count: failed }))
        else if (created > 0) show("success", t("bankFiles.sync.imported", { count: created }))
        else show("success", t("bankFiles.sync.upToDate"))
    }

    const handleBrowse = async () => {
        const picked = await pickBankFilesDir()
        if (picked) await sync.setWatchDir(picked)
    }

    const openTeach = (state: TeachState) => setTeach(state)

    return (
        <div className="bg-card rounded-xl border border-border/80 shadow-xs overflow-hidden">
            {/* Header */}
            <div className="px-5 py-4 border-b border-border/60 bg-muted/20 flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-3">
                    <div className="h-9 w-9 rounded-lg bg-primary/10 flex items-center justify-center text-primary shrink-0">
                        <Landmark className="h-5 w-5" />
                    </div>
                    <div>
                        <h2 className="text-sm font-semibold text-foreground">{t("bankFiles.settings.title")}</h2>
                        <p className="text-xs text-muted-foreground mt-0.5">{t("bankFiles.settings.desc")}</p>
                    </div>
                </div>
                {sync.isDesktop && (
                    <Button type="button" size="sm" variant="outline" className="h-8 text-xs gap-1.5" onClick={handleCheckNow} disabled={sync.isSyncing || sync.isScanning}>
                        <RefreshCw className={cn("h-3.5 w-3.5", (sync.isSyncing || sync.isScanning) && "animate-spin")} />
                        {sync.isSyncing ? t("bankFiles.sync.checking") : t("bankFiles.sync.checkFiles")}
                    </Button>
                )}
            </div>

            <div className="p-5 space-y-6">
                {/* The bank files folder (desktop app only) */}
                {sync.isDesktop && (
                    <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
                        <div className="rounded-lg border border-border/60 bg-muted/10 p-3 space-y-2">
                            <div className="flex items-center justify-between">
                                <label className="text-xs font-semibold text-foreground flex items-center gap-1.5">
                                    <FolderOpen className="h-4 w-4 text-primary" />
                                    {t("bankFiles.settings.folder")}
                                </label>
                                <span className={cn("text-[11px] font-medium px-2 py-0.5 rounded-full border", sync.dirExists ? "bg-success-bg text-success border-success/30" : "bg-warning-bg text-warning border-warning/30")}>
                                    {sync.dirExists ? t("bankFiles.settings.folderReady") : t("bankFiles.settings.folderMissing")}
                                </span>
                            </div>
                            <div className="flex gap-2">
                                <FolderPathInput key={sync.watchDir} saved={sync.watchDir} onSave={(dir) => void sync.setWatchDir(dir)} />
                                <Button type="button" variant="outline" size="sm" className="h-8 text-xs shrink-0" onClick={handleBrowse}>
                                    {t("bankFiles.settings.browse")}
                                </Button>
                            </div>
                            <p className="text-[11px] text-muted-foreground">{t("bankFiles.settings.folderHelp")}</p>
                        </div>
                        <div className="rounded-lg border border-border/60 bg-muted/10 p-3 flex items-start justify-between gap-4">
                            <div className="space-y-0.5">
                                <p className="text-xs font-semibold text-foreground">{t("bankFiles.settings.autoImport")}</p>
                                <p className="text-[11px] text-muted-foreground">{t("bankFiles.settings.autoImportHelp")}</p>
                                {sync.lastResults.length > 0 && (
                                    <p className="text-[11px] text-muted-foreground pt-1">
                                        {t("bankFiles.settings.lastRun", {
                                            created: sync.lastResults.reduce((sum, r) => sum + r.created, 0),
                                            files: sync.lastResults.filter((r) => r.success && !r.skipped).length,
                                        })}
                                    </p>
                                )}
                            </div>
                            <Toggle checked={sync.autoImport} onChange={(v) => void sync.setAutoImport(v)} label={t("bankFiles.settings.autoImport")} />
                        </div>
                    </div>
                )}

                {feedback && (
                    <div className={cn("p-3 rounded-lg border text-xs flex items-center gap-2", feedback.type === "success" ? "bg-success-bg text-success border-success/30" : "bg-destructive/10 text-destructive border-destructive/30")}>
                        {feedback.type === "success" ? <CheckCircle2 className="h-4 w-4 shrink-0" /> : <AlertCircle className="h-4 w-4 shrink-0" />}
                        <span>{feedback.message}</span>
                    </div>
                )}

                {/* One line per bank account */}
                <div className="space-y-2">
                    <div>
                        <h3 className="text-xs font-semibold text-foreground">{t("bankFiles.settings.accounts")}</h3>
                        <p className="text-[11px] text-muted-foreground">{t("bankFiles.settings.accountsHelp")}</p>
                    </div>
                    <div className="border border-border/80 rounded-lg overflow-x-auto">
                        <table className="w-full text-xs text-left">
                            <thead className="bg-muted/40 text-muted-foreground font-semibold border-b border-border/60">
                                <tr>
                                    <th className="py-2 px-3 w-[130px]">{t("bankFiles.settings.colBankAccount")}</th>
                                    <th className="py-2 px-3">{t("bankFiles.settings.colAccountIds")}</th>
                                    <th className="py-2 px-3 w-[150px]">{t("bankFiles.settings.colNameWords")}</th>
                                    <th className="py-2 px-3 w-[190px]">{t("bankFiles.settings.colLastImport")}</th>
                                    <th className="py-2 px-3 w-[70px] text-center">{t("bankFiles.settings.colFolder")}</th>
                                    <th className="py-2 px-2 w-[40px]" />
                                </tr>
                            </thead>
                            <tbody className="divide-y divide-border/40">
                                {sync.rules.length === 0 ? (
                                    <tr>
                                        <td colSpan={6} className="py-6 px-4 text-center text-[11px] text-muted-foreground">
                                            {t("bankFiles.settings.noAccounts")}
                                        </td>
                                    </tr>
                                ) : (
                                    sync.rules.map((rule) => (
                                        <RuleRow
                                            // Rebuilt (fresh inputs) when the saved values change
                                            key={`${rule.payment_method_id}|${rule.account_ids.join(",")}|${rule.name_words.join(",")}`}
                                            rule={rule}
                                            problemFiles={sync.folderFiles.filter((f) => f.rule?.payment_method_id === rule.payment_method_id && sync.problems[f.key])}
                                            problems={sync.problems}
                                            onError={(message) => show("error", message)}
                                            onSwitchedOn={() => (sync.isDesktop ? sync.afterRuleSwitchedOn().then(() => undefined) : Promise.resolve())}
                                            onTeach={async (file) => {
                                                const loaded = await sync.loadFile(file)
                                                if (!loaded) return
                                                const result = await inspectBankFile(loaded)
                                                if (result.guess) {
                                                    openTeach({
                                                        file: loaded,
                                                        guess: result.guess,
                                                        paymentMethodId: rule.payment_method_id,
                                                        onDone: () => void sync.checkNow(),
                                                    })
                                                }
                                            }}
                                        />
                                    ))
                                )}
                            </tbody>
                        </table>
                    </div>
                    <div className="flex items-center gap-2 max-w-md">
                        <div className="flex-1">
                            <DynamicSelect
                                choiceType="method"
                                options={freeMethods}
                                value={newRuleMethod}
                                onChange={setNewRuleMethod}
                                placeholder={t("bankFiles.selectBankAccount")}
                                allowCreate={true}
                                createLabel={t("bankFiles.bankAccount")}
                            />
                        </div>
                        <Button type="button" variant="outline" size="sm" className="h-8 text-xs gap-1" onClick={handleAddRule} disabled={newRuleMethod === null || saveRule.isPending}>
                            <Plus className="h-3.5 w-3.5" />
                            {t("bankFiles.settings.addAccount")}
                        </Button>
                    </div>
                </div>

                {/* Accounts found in the folder that have no rule yet (desktop app only) */}
                {sync.isDesktop && sync.unknownAccounts.length > 0 && (
                    <div className="space-y-2">
                        <div>
                            <h3 className="text-xs font-semibold text-foreground">{t("bankFiles.settings.unknownAccounts")}</h3>
                            <p className="text-[11px] text-muted-foreground">{t("bankFiles.settings.unknownAccountsHelp")}</p>
                        </div>
                        <div className="border border-border/80 rounded-lg divide-y divide-border/40">
                            {sync.unknownAccounts.map((group) => (
                                <UnknownAccountRow
                                    key={group.account || "-"}
                                    group={group}
                                    rules={sync.rules}
                                    methodOptions={methodOptions}
                                    loadFile={sync.loadFile}
                                    onTeach={openTeach}
                                    onError={(message) => show("error", message)}
                                    onActivated={() => sync.afterRuleSwitchedOn().then(() => undefined)}
                                />
                            ))}
                        </div>
                    </div>
                )}

                <FormatsList methodOptions={methodOptions} onError={(message) => show("error", message)} />
            </div>

            {teach && (
                <BankFormatDialog
                    open={true}
                    onOpenChange={(open) => !open && setTeach(null)}
                    file={teach.file}
                    guess={teach.guess}
                    methodOptions={methodOptions}
                    defaultPaymentMethodId={teach.paymentMethodId}
                    saveLabel={t("bankFiles.settings.saveFormat")}
                    onSaved={() => {
                        const done = teach.onDone
                        setTeach(null)
                        done()
                    }}
                />
            )}
        </div>
    )
}

/** The folder path; rebuilt (key) when the saved path changes */
function FolderPathInput({ saved, onSave }: { saved: string; onSave: (dir: string) => void }) {
    const [value, setValue] = useState(saved)
    return (
        <Input
            value={value}
            onChange={(e) => setValue(e.target.value)}
            onBlur={() => value !== saved && onSave(value.trim() || DEFAULT_BANK_FILES_DIR)}
            placeholder={DEFAULT_BANK_FILES_DIR}
            className="h-8 text-xs font-mono"
        />
    )
}

function RuleRow({ rule, problemFiles, problems, onError, onSwitchedOn, onTeach }: {
    rule: BankAccountRule
    problemFiles: FolderFile[]
    problems: Record<string, { code: string | null; message: string }>
    onError: (message: string) => void
    onSwitchedOn: () => Promise<void>
    onTeach: (file: FolderFile) => Promise<void>
}) {
    const { t } = useTranslation()
    const formatLabel = useFormatLabel()
    const saveRule = useSaveBankAccountRule()
    const deleteRule = useDeleteBankAccountRule()
    const [accounts, setAccounts] = useState(rule.account_ids.join(", "))
    const [words, setWords] = useState(rule.name_words.join(", "))

    const save = async (changes: { account_ids?: string[]; name_words?: string[]; is_active?: boolean }) => {
        try {
            await saveRule.mutateAsync({
                paymentMethodId: rule.payment_method_id,
                rule: {
                    account_ids: changes.account_ids ?? splitList(accounts),
                    name_words: changes.name_words ?? splitList(words),
                    is_active: changes.is_active ?? rule.is_active,
                },
            })
            return true
        } catch (err) {
            onError(bankFileErrorText(t, err, t("bankFiles.settings.saveFailed")))
            return false
        }
    }

    const last = rule.last_import
    return (
        <>
            <tr className={cn("hover:bg-muted/10", !rule.payment_method_active && "opacity-60")}>
                <td className="py-2 px-3 font-medium">{rule.payment_method_name}</td>
                <td className="py-2 px-3">
                    <Input
                        value={accounts}
                        onChange={(e) => setAccounts(e.target.value)}
                        onBlur={() => accounts !== rule.account_ids.join(", ") && void save({ account_ids: splitList(accounts) })}
                        placeholder={t("bankFiles.settings.accountIdsPlaceholder")}
                        className="h-7 text-xs font-mono"
                    />
                </td>
                <td className="py-2 px-3">
                    <Input
                        value={words}
                        onChange={(e) => setWords(e.target.value)}
                        onBlur={() => words !== rule.name_words.join(", ") && void save({ name_words: splitList(words) })}
                        placeholder={t("bankFiles.settings.nameWordsPlaceholder")}
                        className="h-7 text-xs"
                    />
                </td>
                <td className="py-2 px-3 text-[11px] text-muted-foreground">
                    {last
                        ? t("bankFiles.settings.lastImportText", {
                            date: formatDate(last.imported_at),
                            format: formatLabel(last.format_key, last.format_name),
                            created: last.created_count,
                        })
                        : "—"}
                </td>
                <td className="py-2 px-3 text-center">
                    <Toggle
                        checked={rule.is_active}
                        disabled={saveRule.isPending}
                        label={t("bankFiles.settings.colFolder")}
                        onChange={async (on) => {
                            if ((await save({ is_active: on })) && on) await onSwitchedOn()
                        }}
                    />
                </td>
                <td className="py-2 px-2 text-center">
                    <button
                        type="button"
                        className="p-1.5 text-muted-foreground hover:text-destructive hover:bg-destructive/10 rounded"
                        title={t("common.delete", "Delete")}
                        onClick={() => {
                            if (window.confirm(t("bankFiles.settings.confirmDeleteRule", { name: rule.payment_method_name }))) {
                                deleteRule.mutate(rule.payment_method_id)
                            }
                        }}
                    >
                        <Trash2 className="h-3.5 w-3.5" />
                    </button>
                </td>
            </tr>
            {problemFiles.map((file) => (
                <tr key={file.key} className="bg-warning-bg/50">
                    <td colSpan={6} className="py-1.5 px-3 text-[11px] text-warning">
                        <div className="flex items-center gap-2">
                            <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                            <span className="truncate">{t("bankFiles.settings.fileProblem", { file: file.name, message: bankFileCodeText(t, problems[file.key]?.code ?? null, problems[file.key]?.message ?? "") })}</span>
                            {problems[file.key]?.code === "unknown_format" && (
                                <Button type="button" size="sm" variant="outline" className="h-6 text-[11px] gap-1 ml-auto" onClick={() => void onTeach(file)}>
                                    <Wand2 className="h-3 w-3" />
                                    {t("bankFiles.settings.teachFormat")}
                                </Button>
                            )}
                        </div>
                    </td>
                </tr>
            ))}
        </>
    )
}

function UnknownAccountRow({ group, rules, methodOptions, loadFile, onTeach, onError, onActivated }: {
    group: UnknownAccount
    rules: BankAccountRule[]
    methodOptions: MethodOption[]
    loadFile: (file: FolderFile) => Promise<File | null>
    onTeach: (state: TeachState) => void
    onError: (message: string) => void
    onActivated: () => Promise<void>
}) {
    const { t } = useTranslation()
    const formatLabel = useFormatLabel()
    const saveRule = useSaveBankAccountRule()
    const [paymentMethodId, setPaymentMethodId] = useState<number | null>(null)
    const [word, setWord] = useState("")
    const [checking, setChecking] = useState(false)
    const [inspected, setInspected] = useState<BankFileInspectResult | null>(null)

    const checkFormat = async () => {
        setChecking(true)
        try {
            const file = await loadFile(group.newest)
            if (!file) return
            const result = await inspectBankFile(file)
            setInspected(result)
            if (paymentMethodId === null && result.payment_method_id !== null) setPaymentMethodId(result.payment_method_id)
            return { file, result }
        } catch (err) {
            onError(bankFileErrorText(t, err, t("bankFiles.importFailed")))
        } finally {
            setChecking(false)
        }
    }

    const formatKnown = inspected !== null && inspected.format_key !== "unknown_csv"
    const canRecognise = !!group.account || !!word.trim()
    const ready = paymentMethodId !== null && formatKnown && canRecognise

    const activate = async () => {
        if (!ready || paymentMethodId === null) return
        const existing = rules.find((r) => r.payment_method_id === paymentMethodId)
        try {
            await saveRule.mutateAsync({
                paymentMethodId,
                rule: {
                    account_ids: Array.from(new Set([...(existing?.account_ids ?? []), ...(group.account ? [group.account] : [])])),
                    name_words: Array.from(new Set([...(existing?.name_words ?? []), ...(word.trim() ? [word.trim().toLowerCase()] : [])])),
                    is_active: true,
                },
            })
            await onActivated()
        } catch (err) {
            onError(bankFileErrorText(t, err, t("bankFiles.settings.saveFailed")))
        }
    }

    return (
        <div className="p-3 flex flex-wrap items-center gap-3 bg-muted/20 text-muted-foreground">
            <div className="min-w-[220px] flex-1">
                <p className="text-xs font-medium text-foreground/80 font-mono">{group.account || t("bankFiles.settings.noAccountNumber")}</p>
                <p className="text-[11px]">
                    {t("bankFiles.settings.unknownLine", {
                        count: group.files.length,
                        date: formatDate(new Date(group.newest.last_modified * 1000)),
                        file: group.newest.name,
                    })}
                    {!ready && <span className="italic"> · {t("bankFiles.settings.needs")}</span>}
                </p>
            </div>
            <div className="w-48">
                <DynamicSelect
                    choiceType="method"
                    options={methodOptions}
                    value={paymentMethodId}
                    onChange={setPaymentMethodId}
                    placeholder={t("bankFiles.selectBankAccount")}
                    allowCreate={true}
                    createLabel={t("bankFiles.bankAccount")}
                />
            </div>
            {!group.account && (
                <Input
                    value={word}
                    onChange={(e) => setWord(e.target.value)}
                    placeholder={t("bankFiles.settings.wordForFile")}
                    className="h-8 w-44 text-xs"
                />
            )}
            {inspected === null ? (
                <Button type="button" size="sm" variant="outline" className="h-8 text-xs gap-1" onClick={() => void checkFormat()} disabled={checking}>
                    <FileSearch className={cn("h-3.5 w-3.5", checking && "animate-pulse")} />
                    {t("bankFiles.settings.checkFormat")}
                </Button>
            ) : formatKnown ? (
                <span className="text-[11px] text-success">
                    {t("bankFiles.settings.formatOk", { format: formatLabel(inspected.format_key, inspected.format_name) })}
                </span>
            ) : (
                <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    className="h-8 text-xs gap-1"
                    onClick={async () => {
                        const file = await loadFile(group.newest)
                        if (file && inspected.guess) {
                            onTeach({ file, guess: inspected.guess, paymentMethodId, onDone: () => void checkFormat() })
                        }
                    }}
                >
                    <Wand2 className="h-3.5 w-3.5" />
                    {t("bankFiles.settings.teachFormat")}
                </Button>
            )}
            <Toggle checked={false} disabled={!ready || saveRule.isPending} onChange={() => void activate()} label={t("bankFiles.settings.colFolder")} />
        </div>
    )
}

function FormatsList({ methodOptions, onError }: { methodOptions: MethodOption[]; onError: (message: string) => void }) {
    const { t } = useTranslation()
    const { data: formats } = useBankFormats()
    const deleteFormat = useDeleteBankFormat()

    return (
        <div className="space-y-2">
            <div>
                <h3 className="text-xs font-semibold text-foreground">{t("bankFiles.settings.formatsTitle")}</h3>
                <p className="text-[11px] text-muted-foreground">{t("bankFiles.settings.formatsHelp")}</p>
            </div>
            <div className="border border-border/80 rounded-lg overflow-x-auto">
                <table className="w-full text-xs text-left">
                    <thead className="bg-muted/40 text-muted-foreground font-semibold border-b border-border/60">
                        <tr>
                            <th className="py-2 px-3">{t("bankFiles.settings.colFormatName")}</th>
                            <th className="py-2 px-3 w-[220px]">{t("bankFiles.settings.colBankAccount")}</th>
                            <th className="py-2 px-3 w-[110px]">{t("bankFiles.settings.colCreated")}</th>
                            <th className="py-2 px-2 w-[40px]" />
                        </tr>
                    </thead>
                    <tbody className="divide-y divide-border/40">
                        {!formats || formats.length === 0 ? (
                            <tr>
                                <td colSpan={4} className="py-5 px-4 text-center text-[11px] text-muted-foreground">{t("bankFiles.settings.noFormats")}</td>
                            </tr>
                        ) : (
                            formats.map((format) => (
                                <FormatRow
                                    key={`${format.id}|${format.name}`}
                                    format={format}
                                    methodOptions={methodOptions}
                                    onError={onError}
                                    onDelete={() => {
                                        if (window.confirm(t("bankFiles.settings.confirmDeleteFormat", { name: format.name }))) {
                                            deleteFormat.mutate(format.id)
                                        }
                                    }}
                                />
                            ))
                        )}
                    </tbody>
                </table>
            </div>
        </div>
    )
}

function FormatRow({ format, methodOptions, onError, onDelete }: {
    format: BankFileFormat
    methodOptions: MethodOption[]
    onError: (message: string) => void
    onDelete: () => void
}) {
    const { t } = useTranslation()
    const updateFormat = useUpdateBankFormat()
    const [name, setName] = useState(format.name)

    const update = (changes: { name?: string; paymentMethodId?: number | null }) =>
        updateFormat.mutate({ id: format.id, ...changes }, { onError: (err) => onError(bankFileErrorText(t, err, t("bankFiles.settings.saveFailed"))) })

    return (
        <tr className="hover:bg-muted/10">
            <td className="py-2 px-3">
                <Input
                    value={name}
                    maxLength={100}
                    onChange={(e) => setName(e.target.value)}
                    onBlur={() => name.trim() && name !== format.name && update({ name: name.trim() })}
                    className="h-7 text-xs"
                />
            </td>
            <td className="py-2 px-3">
                <DynamicSelect
                    choiceType="method"
                    options={methodOptions}
                    value={format.payment_method_id}
                    onChange={(id) => update({ paymentMethodId: id })}
                    placeholder={t("bankFiles.settings.formatNoAccount")}
                    allowDeselect={true}
                />
            </td>
            <td className="py-2 px-3 text-[11px] text-muted-foreground">{formatDate(format.created_at)}</td>
            <td className="py-2 px-2 text-center">
                <button type="button" className="p-1.5 text-muted-foreground hover:text-destructive hover:bg-destructive/10 rounded" title={t("common.delete", "Delete")} onClick={onDelete}>
                    <Trash2 className="h-3.5 w-3.5" />
                </button>
            </td>
        </tr>
    )
}
