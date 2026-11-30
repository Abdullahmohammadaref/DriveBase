import { useState, useEffect, useCallback, useRef, useMemo } from "react"
import { useQueryClient } from "@tanstack/react-query"
import { useAuth } from "@/lib/auth"
import { apiErrorMessage } from "@/lib/api"
import { transactionKeys } from "@/hooks/useTransactions"
import {
    bankFileErrorCode,
    bankFileKeys,
    handledBankFiles,
    importBankFile,
    listBankAccountRules,
    saveBankAccountRule,
    skipBankFiles,
    useBankAccountRules,
} from "@/hooks/useBankFiles"
import { fileKey, localFileInfo, looksLikeAccount, ruleForFile, sha256Hex, type LocalFileKind } from "@/lib/bankFileMatching"
import {
    isTauri,
    readBankFile,
    saveBankFilesConfig,
    loadBankFilesConfig,
    loadOldStarMoneySyncConfig,
    scanBankFilesDir,
    ensureBankFilesDir,
    type ScannedBankFile,
} from "@/lib/desktop/platform"
import type { BankAccountRule } from "@/types/bankFiles"

/**
 * The desktop app's bank files folder (plan, Part F; phase 4 on 28 Nov 2026; this was useStarMoneySync).
 *
 * Every 3 seconds (and when the window gets focus) the folder is listed. A file belongs to a bank account rule by a
 * cheap local check (file name + first 4 KB). New files of active rules are imported automatically (when automatic
 * import is on): every file not handled before, by this PC's list and by its SHA-256 on the server (so two PCs do not
 * import the same file twice). The first time a rule is active on this PC, only its newest file is imported and the
 * older ones are marked as handled. Files of no rule are grouped by the account they show ("unknown accounts").
 * On the first start, the old StarMoney folder sync settings are moved over once (the old file is kept).
 */

export const DEFAULT_BANK_FILES_DIR = "C:\\DriveBase\\BankExports"
const POLL_MS = 3000

interface HandledFile {
    name: string
    size: number
    modified: number
}

/** bank_files.json: local to this PC */
interface BankFilesConfig {
    watch_dir: string
    auto_import: boolean
    handled: HandledFile[]
    /** Rules (payment method ids) whose first activation was done on this PC */
    activated: number[]
    moved_from_starmoney?: boolean
}

export interface FolderFile extends ScannedBankFile {
    key: string
    kind: LocalFileKind
    account: string
    rule: BankAccountRule | null
    handled: boolean
}

export interface UnknownAccount {
    /** The account the files show ("" = no account number found) */
    account: string
    files: FolderFile[]
    newest: FolderFile
}

export interface FolderImportResult {
    fileName: string
    paymentMethodName: string
    success: boolean
    /** Handled on another PC already */
    skipped?: boolean
    created: number
    updated: number
    code?: string | null
    error?: string
}

export interface FileProblem {
    code: string | null
    message: string
}

function emptyConfig(): BankFilesConfig {
    return { watch_dir: DEFAULT_BANK_FILES_DIR, auto_import: true, handled: [], activated: [] }
}

function parseConfig(raw: string): BankFilesConfig | null {
    if (!raw.trim()) return null
    try {
        const parsed = JSON.parse(raw) as Partial<BankFilesConfig>
        return {
            watch_dir: parsed.watch_dir || DEFAULT_BANK_FILES_DIR,
            auto_import: parsed.auto_import ?? true,
            handled: Array.isArray(parsed.handled) ? parsed.handled : [],
            activated: Array.isArray(parsed.activated) ? parsed.activated : [],
            moved_from_starmoney: parsed.moved_from_starmoney,
        }
    } catch {
        return null
    }
}

interface OldMapping {
    payment_method_id?: number
    payment_method_name?: string
    patterns?: string
    last_file_modified?: number
}

/** The old starmoney_sync.json: { watch_dir, mappings, auto_import } or (older) a plain array of mappings */
function parseOldConfig(raw: string): { watch_dir?: string; auto_import?: boolean; mappings: OldMapping[] } | null {
    if (!raw.trim()) return null
    try {
        const parsed: unknown = JSON.parse(raw)
        if (Array.isArray(parsed)) return { mappings: parsed as OldMapping[] }
        if (parsed && typeof parsed === "object") {
            const p = parsed as { watch_dir?: string; auto_import?: boolean; mappings?: unknown }
            return {
                watch_dir: p.watch_dir,
                auto_import: p.auto_import,
                mappings: Array.isArray(p.mappings) ? (p.mappings as OldMapping[]) : [],
            }
        }
    } catch {
        return null
    }
    return null
}

function unique<T>(values: T[]): T[] {
    return Array.from(new Set(values))
}

// One load (and one move of the old settings) at a time: React mounts a page twice in development, and two hooks may
// start together. A second caller waits for the load already running instead of moving the old settings again.
let configLoading: Promise<BankFilesConfig> | null = null

function loadConfigOnce(moveOldSettings: () => Promise<BankFilesConfig>): Promise<BankFilesConfig> {
    if (!configLoading) {
        configLoading = (async () => {
            let cfg = parseConfig(await loadBankFilesConfig())
            if (!cfg) {
                cfg = await moveOldSettings()
                await saveBankFilesConfig(JSON.stringify(cfg, null, 2))
            }
            return cfg
        })().finally(() => {
            configLoading = null
        })
    }
    return configLoading
}

export function useBankFileSync() {
    const { user } = useAuth()
    const queryClient = useQueryClient()
    const desktop = isTauri()
    const { data: rules } = useBankAccountRules()

    const [config, setConfig] = useState<BankFilesConfig>(emptyConfig)
    const [scanned, setScanned] = useState<ScannedBankFile[]>([])
    const [isLoadingConfig, setIsLoadingConfig] = useState(desktop)
    const [isScanning, setIsScanning] = useState(false)
    const [isSyncing, setIsSyncing] = useState(false)
    const [lastResults, setLastResults] = useState<FolderImportResult[]>([])
    const [problems, setProblems] = useState<Record<string, FileProblem>>({})
    const [dirExists, setDirExists] = useState(true)

    const configRef = useRef(config)
    configRef.current = config
    const rulesRef = useRef<BankAccountRule[]>(rules ?? [])
    rulesRef.current = rules ?? []
    const problemsRef = useRef(problems)
    problemsRef.current = problems
    const isSyncingRef = useRef(false)
    const loadedRef = useRef(false)

    const persist = useCallback(async (next: BankFilesConfig) => {
        configRef.current = next
        setConfig(next)
        try {
            await saveBankFilesConfig(JSON.stringify(next, null, 2))
        } catch (err) {
            console.error("[BankFileSync] Failed to save config:", err)
        }
    }, [])

    const classify = useCallback((files: ScannedBankFile[], ruleList: BankAccountRule[], cfg: BankFilesConfig): FolderFile[] => {
        const handled = new Set(cfg.handled.map((h) => `${h.name}|${h.size}|${h.modified}`))
        return files.map((f) => {
            const info = localFileInfo(f)
            const key = fileKey(f)
            return { ...f, key, kind: info.kind, account: info.account, rule: ruleForFile(f, info, ruleList), handled: handled.has(key) }
        })
    }, [])

    const folderFiles = useMemo(() => classify(scanned, rules ?? [], config), [classify, scanned, rules, config])

    const unknownAccounts = useMemo((): UnknownAccount[] => {
        const groups = new Map<string, FolderFile[]>()
        for (const f of folderFiles) {
            if (f.rule) continue
            groups.set(f.account, [...(groups.get(f.account) ?? []), f])
        }
        return Array.from(groups.entries()).map(([account, files]) => {
            const sorted = [...files].sort((a, b) => b.last_modified - a.last_modified)
            return { account, files: sorted, newest: sorted[0] }
        })
    }, [folderFiles])

    /** What an import run would do now: files per active rule (newest only on a rule's first activation) */
    const planImports = useCallback((files: FolderFile[], cfg: BankFilesConfig, includeFailed: boolean, ruleList: BankAccountRule[]) => {
        const toImport: FolderFile[] = []
        const toSkip: FolderFile[] = []
        const active = ruleList.filter((r) => r.is_active && r.payment_method_active)
        // A rule active for the first time on this PC: its newest file is imported, the older ones are skipped. A rule
        // switched on while the folder holds none of its files counts as activated too (later files are all new).
        const firstActivations = active.map((r) => r.payment_method_id).filter((id) => !cfg.activated.includes(id))
        for (const rule of active) {
            const ruleFiles = files.filter((f) => f.rule?.payment_method_id === rule.payment_method_id)
            const open = ruleFiles.filter((f) => !f.handled && (includeFailed || !problemsRef.current[f.key]))
            if (!firstActivations.includes(rule.payment_method_id)) {
                toImport.push(...open)
                continue
            }
            const newest = [...ruleFiles].sort((a, b) => b.last_modified - a.last_modified)[0]
            for (const f of open) {
                if (f.key === newest.key) toImport.push(f)
                else toSkip.push(f)
            }
        }
        return { toImport, toSkip, firstActivations }
    }, [])

    const pendingImports = useMemo(
        () => (desktop ? planImports(folderFiles, config, false, rules ?? []).toImport : []),
        [desktop, folderFiles, config, planImports, rules],
    )

    /** Import (and skip) as planned. Returns what happened per imported file. */
    const runImports = useCallback(async (files: FolderFile[], includeFailed: boolean): Promise<FolderImportResult[]> => {
        if (!desktop || !user || isSyncingRef.current) return []
        const { toImport, toSkip, firstActivations } = planImports(files, configRef.current, includeFailed, rulesRef.current)
        if (toImport.length === 0 && toSkip.length === 0 && firstActivations.length === 0) return []
        isSyncingRef.current = true
        setIsSyncing(true)
        const handled: HandledFile[] = []
        const results: FolderImportResult[] = []
        const newProblems: Record<string, FileProblem> = { ...problemsRef.current }
        try {
            // Read and fingerprint every file first, then ask the server once which were handled already
            const loaded: { file: FolderFile; bytes: Uint8Array<ArrayBuffer>; sha: string }[] = []
            for (const file of [...toImport, ...toSkip]) {
                const meta = await readBankFile(file.path)
                if (!meta.exists || !meta.bytes) continue
                const bytes = new Uint8Array(meta.bytes)
                loaded.push({ file, bytes, sha: await sha256Hex(bytes) })
            }
            const onServer = new Set(await handledBankFiles(loaded.map((l) => l.sha)))
            const mark = (f: FolderFile) => handled.push({ name: f.name, size: f.size_bytes, modified: f.last_modified })

            const skipping = loaded.filter((l) => toSkip.includes(l.file))
            await skipBankFiles(
                skipping
                    .filter((l) => !onServer.has(l.sha))
                    .map((l) => ({ sha256: l.sha, file_name: l.file.name, payment_method_id: l.file.rule?.payment_method_id ?? null })),
            )
            skipping.forEach((l) => mark(l.file))

            for (const { file, bytes, sha } of loaded.filter((l) => toImport.includes(l.file))) {
                const rule = file.rule as BankAccountRule
                if (onServer.has(sha)) {
                    mark(file)
                    results.push({ fileName: file.name, paymentMethodName: rule.payment_method_name, success: true, skipped: true, created: 0, updated: 0 })
                    continue
                }
                try {
                    const outcome = await importBankFile({
                        file: new File([bytes], file.name),
                        paymentMethodId: rule.payment_method_id,
                        source: "folder",
                        isAutoSync: true,
                    })
                    mark(file)
                    delete newProblems[file.key]
                    results.push({
                        fileName: file.name,
                        paymentMethodName: rule.payment_method_name,
                        success: true,
                        created: outcome.created_count,
                        updated: outcome.updated_count,
                    })
                } catch (err) {
                    const code = bankFileErrorCode(err)
                    const message = apiErrorMessage(err, "Import failed")
                    // Not retried every 3 seconds; "Check now" tries again
                    newProblems[file.key] = { code, message }
                    results.push({ fileName: file.name, paymentMethodName: rule.payment_method_name, success: false, created: 0, updated: 0, code, error: message })
                }
            }

            const cfg = configRef.current
            await persist({
                ...cfg,
                handled: [...cfg.handled, ...handled],
                activated: unique([...cfg.activated, ...firstActivations]),
            })
            setProblems(newProblems)
            setLastResults(results)
            if (results.some((r) => r.success && !r.skipped)) {
                void queryClient.invalidateQueries({ queryKey: transactionKeys.lists() })
                void queryClient.invalidateQueries({ queryKey: bankFileKeys.accounts() })
            }
            return results
        } catch (err) {
            console.error("[BankFileSync] Import run failed:", err)
            return results
        } finally {
            isSyncingRef.current = false
            setIsSyncing(false)
        }
    }, [desktop, user, planImports, persist, queryClient])

    const scan = useCallback(async (autoRun: boolean = true): Promise<FolderFile[]> => {
        if (!desktop || !loadedRef.current) return []
        const cfg = configRef.current
        setIsScanning(true)
        try {
            const files = await scanBankFilesDir(cfg.watch_dir)
            setScanned(files)
            // Forget handled files that are no longer in the folder (the server still knows them by SHA-256)
            const present = new Set(files.map((f) => fileKey(f)))
            const kept = cfg.handled.filter((h) => present.has(`${h.name}|${h.size}|${h.modified}`))
            if (kept.length !== cfg.handled.length) await persist({ ...cfg, handled: kept })
            const classified = classify(files, rulesRef.current, configRef.current)
            if (autoRun && configRef.current.auto_import && !isSyncingRef.current && user) {
                void runImports(classified, false)
            }
            return classified
        } catch (err) {
            console.error("[BankFileSync] Scan error:", err)
            return []
        } finally {
            setIsScanning(false)
        }
    }, [desktop, user, classify, persist, runImports])

    /** Move the old StarMoney folder sync over: its banks become server rules, its folder and switch stay */
    const moveOldSettings = useCallback(async (): Promise<BankFilesConfig> => {
        const next = emptyConfig()
        next.moved_from_starmoney = true
        const old = parseOldConfig(await loadOldStarMoneySyncConfig())
        if (!old) return next
        next.watch_dir = old.watch_dir || DEFAULT_BANK_FILES_DIR
        next.auto_import = old.auto_import ?? true
        const currentRules = await queryClient.fetchQuery({
            queryKey: bankFileKeys.accounts(),
            queryFn: listBankAccountRules,
        })
        const files = await scanBankFilesDir(next.watch_dir)
        for (const mapping of old.mappings) {
            if (!mapping.payment_method_id) continue
            const tokens = (mapping.patterns || "").split(/[,;\s]+/).map((t) => t.trim()).filter(Boolean)
            const existing = currentRules.find((r) => r.payment_method_id === mapping.payment_method_id)
            const accountIds = unique([...(existing?.account_ids ?? []), ...tokens.filter(looksLikeAccount)])
            // The old sync also matched the payment method's own name
            const words = unique([
                ...(existing?.name_words ?? []),
                ...tokens.filter((t) => !looksLikeAccount(t)).map((t) => t.toLowerCase()),
                ...(mapping.payment_method_name ? [mapping.payment_method_name.toLowerCase()] : []),
            ])
            let rule: BankAccountRule
            try {
                rule = await saveBankAccountRule(mapping.payment_method_id, { account_ids: accountIds, name_words: words, is_active: true })
            } catch (err) {
                console.warn("[BankFileSync] Old bank setting not moved:", mapping, err)
                continue
            }
            // Files this mapping imported before count as handled; it counts as activated on this PC
            const mine = files.filter((f) => ruleForFile(f, localFileInfo(f), [rule]))
            const newest = [...mine].sort((a, b) => b.last_modified - a.last_modified)[0]
            for (const f of mine) {
                const done = mapping.last_file_modified ? f.last_modified <= mapping.last_file_modified : f !== newest
                if (done) next.handled.push({ name: f.name, size: f.size_bytes, modified: f.last_modified })
            }
            next.activated.push(mapping.payment_method_id)
        }
        void queryClient.invalidateQueries({ queryKey: bankFileKeys.accounts() })
        return next
    }, [queryClient])

    // Load this PC's settings (moving the old StarMoney ones over once), then scan
    useEffect(() => {
        if (!desktop || !user) return
        let cancelled = false
        void (async () => {
            try {
                const cfg = await loadConfigOnce(moveOldSettings)
                if (cancelled) return
                configRef.current = cfg
                setConfig(cfg)
                setDirExists(await ensureBankFilesDir(cfg.watch_dir))
                loadedRef.current = true
                setIsLoadingConfig(false)
                void scan()
            } catch (err) {
                console.warn("[BankFileSync] Failed to load settings:", err)
                setIsLoadingConfig(false)
            }
        })()
        return () => {
            cancelled = true
        }
        // eslint-disable-next-line react-hooks/exhaustive-deps -- load once per user; scan() is called directly
    }, [desktop, user, moveOldSettings])

    // Check the folder every 3 seconds while the app is open, and when the window gets focus
    useEffect(() => {
        if (!desktop) return
        const timer = setInterval(() => void scan(true), POLL_MS)
        const onFocus = () => void scan(true)
        window.addEventListener("focus", onFocus)
        return () => {
            clearInterval(timer)
            window.removeEventListener("focus", onFocus)
        }
    }, [desktop, scan])

    const setWatchDir = useCallback(async (dir: string) => {
        const next = { ...configRef.current, watch_dir: dir }
        await persist(next)
        setDirExists(await ensureBankFilesDir(dir))
        void scan()
    }, [persist, scan])

    const setAutoImport = useCallback(async (value: boolean) => {
        await persist({ ...configRef.current, auto_import: value })
        if (value) void scan()
    }, [persist, scan])

    /** "Check now": scan, then import what is due, trying failed files again */
    const checkNow = useCallback(async (): Promise<FolderImportResult[]> => {
        setProblems({})
        problemsRef.current = {}
        const classified = await scan(false)
        return runImports(classified, true)
    }, [scan, runImports])

    /** Switch on a rule from this PC's settings (the server rule is saved by the caller), then import */
    const afterRuleSwitchedOn = useCallback(async () => {
        await queryClient.invalidateQueries({ queryKey: bankFileKeys.accounts() })
        const fresh = await queryClient.fetchQuery({
            queryKey: bankFileKeys.accounts(),
            queryFn: listBankAccountRules,
        })
        rulesRef.current = fresh
        return runImports(classify(scanned, fresh, configRef.current), true)
    }, [queryClient, runImports, classify, scanned])

    /** The bytes of a file in the folder as a File (for the teach screen) */
    const loadFile = useCallback(async (file: ScannedBankFile): Promise<File | null> => {
        const meta = await readBankFile(file.path)
        if (!meta.exists || !meta.bytes) return null
        return new File([new Uint8Array(meta.bytes)], file.name)
    }, [])

    return {
        isDesktop: desktop,
        watchDir: config.watch_dir,
        autoImport: config.auto_import,
        dirExists,
        rules: rules ?? [],
        folderFiles,
        unknownAccounts,
        pendingImports,
        problems,
        isLoadingConfig,
        isScanning,
        isSyncing,
        lastResults,
        setWatchDir,
        setAutoImport,
        scan,
        checkNow,
        afterRuleSwitchedOn,
        loadFile,
    }
}
