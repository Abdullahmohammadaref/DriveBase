import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import type { TFunction } from "i18next"
import api, { apiErrorMessage } from "@/lib/api"
import { transactionKeys } from "@/hooks/useTransactions"
import type {
    BankAccountRule,
    BankAccountRuleInput,
    BankFileFormat,
    BankFileImportResult,
    BankFileInspectResult,
    CsvSettings,
    CsvSettingsPreview,
    SkippedBankFile,
} from "@/types/bankFiles"

/** Bank files (plan: .agents/artifacts/bank-file-import/BANK_FILE_IMPORT_PLAN.md): /api/bank-files */

export const bankFileKeys = {
    all: ["bankFiles"] as const,
    formats: () => [...bankFileKeys.all, "formats"] as const,
    accounts: () => [...bankFileKeys.all, "accounts"] as const,
}

const multipart = { headers: { "Content-Type": "multipart/form-data" } }

function fileForm(file: File, fields: Record<string, string | number | boolean | null | undefined> = {}): FormData {
    const form = new FormData()
    form.append("file", file)
    for (const [key, value] of Object.entries(fields)) {
        if (value !== null && value !== undefined) form.append(key, String(value))
    }
    return form
}

/** The server's error code for a bank file that cannot be imported ("unknown_format", "unknown_account", ...) */
export function bankFileErrorCode(error: unknown): string | null {
    const code = (error as { response?: { data?: { code?: unknown } } } | null)?.response?.data?.code
    return typeof code === "string" ? code : null
}

// Codes sent by backend/manager/bank_import_api.py (BankFileErrorResponse); each has a text in bankFiles.errors
const KNOWN_ERROR_CODES = [
    "unreadable_file", "unknown_format", "unknown_account", "unsafe_xml", "zip_too_big", "file_too_big",
    "save_failed", "invalid_settings", "no_rows", "format_exists", "cannot_recognise",
]

/** The user's-language text for a bank file error code, else the server's message */
export function bankFileCodeText(t: TFunction, code: string | null, message: string): string {
    return code && KNOWN_ERROR_CODES.includes(code) ? t(`bankFiles.errors.${code}`) : message
}

/** The user's-language text for a failed bank file request */
export function bankFileErrorText(t: TFunction, error: unknown, fallback: string): string {
    return bankFileCodeText(t, bankFileErrorCode(error), apiErrorMessage(error, fallback))
}

// ---------------------------------------------------------------------------
// Plain calls (also used by the desktop folder sync, outside React Query)
// ---------------------------------------------------------------------------

export async function inspectBankFile(file: File): Promise<BankFileInspectResult> {
    const response = await api.post<BankFileInspectResult>("/bank-files/inspect", fileForm(file), multipart)
    return response.data
}

export interface ImportBankFileParams {
    file: File
    paymentMethodId: number | null
    source?: "upload" | "folder"
    isAutoSync?: boolean
}

export async function importBankFile({
    file,
    paymentMethodId,
    source = "upload",
    isAutoSync = false,
}: ImportBankFileParams): Promise<BankFileImportResult> {
    const form = fileForm(file, { payment_method_id: paymentMethodId, source, is_auto_sync: isAutoSync })
    const response = await api.post<BankFileImportResult>("/bank-files/import", form, multipart)
    return response.data
}

/** Which of these file fingerprints (SHA-256) were imported or skipped already (on any PC) */
export async function handledBankFiles(sha256: string[]): Promise<string[]> {
    if (sha256.length === 0) return []
    const response = await api.post<{ handled: string[] }>("/bank-files/handled", { sha256 })
    return response.data.handled
}

/** Mark files as handled without importing them (the older files of an account switched on for the first time) */
export async function skipBankFiles(files: SkippedBankFile[]): Promise<number> {
    if (files.length === 0) return 0
    const response = await api.post<{ recorded: number }>("/bank-files/skip", { files })
    return response.data.recorded
}

export async function listBankAccountRules(): Promise<BankAccountRule[]> {
    return (await api.get<BankAccountRule[]>("/bank-files/accounts")).data
}

export async function saveBankAccountRule(paymentMethodId: number, rule: BankAccountRuleInput): Promise<BankAccountRule> {
    const response = await api.put<BankAccountRule>(`/bank-files/accounts/${paymentMethodId}`, rule)
    return response.data
}

// ---------------------------------------------------------------------------
// Hooks
// ---------------------------------------------------------------------------

/** What the file is, whose account, what an import would do (saves nothing) */
export function useInspectBankFile() {
    return useMutation({ mutationFn: inspectBankFile })
}

export function useImportBankFile() {
    const queryClient = useQueryClient()
    return useMutation({
        mutationFn: importBankFile,
        onSuccess: () => {
            queryClient.invalidateQueries({ queryKey: transactionKeys.lists() })
            queryClient.invalidateQueries({ queryKey: bankFileKeys.accounts() })
        },
    })
}

export interface PreviewBankFormatParams {
    file: File
    settings: CsvSettings
}

/** The teach screen's live preview */
export function usePreviewBankFormat() {
    return useMutation({
        mutationFn: async ({ file, settings }: PreviewBankFormatParams): Promise<CsvSettingsPreview> => {
            const form = fileForm(file, { settings: JSON.stringify(settings) })
            const response = await api.post<CsvSettingsPreview>("/bank-files/formats/preview", form, multipart)
            return response.data
        },
    })
}

export interface CreateBankFormatParams {
    file: File
    name: string
    settings: CsvSettings
    /** Only for formats without an own-account column: the bank account their files belong to */
    paymentMethodId: number | null
}

export function useCreateBankFormat() {
    const queryClient = useQueryClient()
    return useMutation({
        mutationFn: async ({ file, name, settings, paymentMethodId }: CreateBankFormatParams): Promise<BankFileFormat> => {
            const form = fileForm(file, {
                name,
                settings: JSON.stringify(settings),
                payment_method_id: paymentMethodId,
            })
            const response = await api.post<BankFileFormat>("/bank-files/formats", form, multipart)
            return response.data
        },
        onSuccess: () => {
            queryClient.invalidateQueries({ queryKey: bankFileKeys.formats() })
        },
    })
}

// Rules and formats can be changed on another PC: refresh them after 30 seconds (the app's default is 5 minutes)
const SHARED_STALE_MS = 30 * 1000

/** Saved CSV formats */
export function useBankFormats() {
    return useQuery({
        queryKey: bankFileKeys.formats(),
        queryFn: async (): Promise<BankFileFormat[]> => (await api.get<BankFileFormat[]>("/bank-files/formats")).data,
        staleTime: SHARED_STALE_MS,
    })
}

export interface UpdateBankFormatParams {
    id: number
    name?: string
    /** null removes the format's bank account */
    paymentMethodId?: number | null
}

export function useUpdateBankFormat() {
    const queryClient = useQueryClient()
    return useMutation({
        mutationFn: async ({ id, name, paymentMethodId }: UpdateBankFormatParams): Promise<BankFileFormat> => {
            const body: { name?: string; payment_method_id?: number | null } = {}
            if (name !== undefined) body.name = name
            if (paymentMethodId !== undefined) body.payment_method_id = paymentMethodId
            return (await api.patch<BankFileFormat>(`/bank-files/formats/${id}`, body)).data
        },
        onSuccess: () => {
            queryClient.invalidateQueries({ queryKey: bankFileKeys.formats() })
        },
    })
}

export function useDeleteBankFormat() {
    const queryClient = useQueryClient()
    return useMutation({
        mutationFn: async (id: number): Promise<void> => {
            await api.delete(`/bank-files/formats/${id}`)
        },
        onSuccess: () => {
            queryClient.invalidateQueries({ queryKey: bankFileKeys.formats() })
        },
    })
}

/** Bank account rules, each with its last import */
export function useBankAccountRules() {
    return useQuery({ queryKey: bankFileKeys.accounts(), queryFn: listBankAccountRules, staleTime: SHARED_STALE_MS })
}

export function useSaveBankAccountRule() {
    const queryClient = useQueryClient()
    return useMutation({
        mutationFn: ({ paymentMethodId, rule }: { paymentMethodId: number; rule: BankAccountRuleInput }) =>
            saveBankAccountRule(paymentMethodId, rule),
        onSuccess: () => {
            queryClient.invalidateQueries({ queryKey: bankFileKeys.accounts() })
        },
    })
}

export function useDeleteBankAccountRule() {
    const queryClient = useQueryClient()
    return useMutation({
        mutationFn: async (paymentMethodId: number): Promise<void> => {
            await api.delete(`/bank-files/accounts/${paymentMethodId}`)
        },
        onSuccess: () => {
            queryClient.invalidateQueries({ queryKey: bankFileKeys.accounts() })
        },
    })
}
