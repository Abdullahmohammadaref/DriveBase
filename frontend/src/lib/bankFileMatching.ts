/**
 * Cheap local checks for the desktop bank files folder (plan, Part F): which kind of file, which account it shows,
 * which bank account rule it belongs to. Only the file name and the first 4 KB are read. The server reads the whole
 * file when it is imported.
 */
import type { BankAccountRule } from "@/types/bankFiles"
import type { ScannedBankFile } from "@/lib/desktop/platform"

export type LocalFileKind = "camt" | "mt940" | "zip" | "csv"

const IBAN = /^[A-Z]{2}\d{2}[A-Z0-9]{10,30}$/
const IBAN_IN_TEXT = /[A-Z]{2}\d{2}[A-Z0-9]{12,30}/
const DIGITS_IN_TEXT = /(?<!\d)\d{6,}(?!\d)/g
const MIN_ACCOUNT_DIGITS = 6

/** IBAN / account number without spaces, upper case */
export function normaliseAccount(value: string): string {
    return (value || "").replace(/\s+/g, "").toUpperCase()
}

function digitsMatch(left: string, right: string): boolean {
    return left.length >= MIN_ACCOUNT_DIGITS && left.replace(/^0+/, "") === right.replace(/^0+/, "")
}

/** Same rules as the server (backend/manager/bank_import/detect.py accounts_match) */
export function accountsMatch(first: string, second: string): boolean {
    const a = normaliseAccount(first)
    const b = normaliseAccount(second)
    if (!a || !b) return false
    if (a === b) return true
    for (const [x, y] of [[a, b], [b, a]]) {
        if (IBAN.test(x) && !IBAN.test(y)) {
            if (y.includes("/")) {
                const [blz, number] = y.split("/")
                return /^\d+$/.test(blz) && /^\d+$/.test(number) && x.endsWith(blz + number.padStart(10, "0"))
            }
            return /^\d+$/.test(y) && y.length >= MIN_ACCOUNT_DIGITS && (x.endsWith(y) || x.endsWith(y.padStart(10, "0")))
        }
    }
    if (a.includes("/") || b.includes("/")) {
        const left = a.split("/").pop() ?? ""
        const right = b.split("/").pop() ?? ""
        const sameBank = !a.includes("/") || !b.includes("/") || a.split("/")[0] === b.split("/")[0]
        return sameBank && /^\d+$/.test(left) && /^\d+$/.test(right) && digitsMatch(left, right)
    }
    return false
}

/** "DE89..." or "0532013000" from a token typed in the old StarMoney settings */
export function looksLikeAccount(token: string): boolean {
    const t = normaliseAccount(token)
    return IBAN.test(t) || /^\d{6,}$/.test(t) || /^\d{8}\/\d{4,12}$/.test(t)
}

function isDate(digits: string): boolean {
    if (digits.length !== 8) return false
    const year = Number(digits.slice(0, 4))
    const month = Number(digits.slice(4, 6))
    const day = Number(digits.slice(6, 8))
    return year >= 1990 && year <= 2100 && month >= 1 && month <= 12 && day >= 1 && day <= 31
}

function accountInFileName(name: string): string {
    const upper = name.toUpperCase()
    const iban = upper.match(IBAN_IN_TEXT)
    if (iban) return iban[0]
    for (const digits of upper.match(DIGITS_IN_TEXT) ?? []) {
        if (!isDate(digits)) return digits
    }
    return ""
}

export interface LocalFileInfo {
    kind: LocalFileKind
    /** The account the file shows ("" when none was found in the name or the first 4 KB) */
    account: string
}

export function localFileInfo(file: ScannedBankFile): LocalFileInfo {
    const lower = file.name.toLowerCase()
    const preview = file.preview ?? ""
    if (lower.endsWith(".zip")) return { kind: "zip", account: accountInFileName(file.name) }
    if (preview.includes("<") && /BkToCstmr|camt\.05[23]/.test(preview)) {
        const acct = preview.match(/<(?:\w+:)?Acct>[\s\S]*?<(?:\w+:)?(?:IBAN|Id)>\s*([A-Za-z0-9 ]{6,40})\s*</)
        return { kind: "camt", account: acct ? normaliseAccount(acct[1]) : accountInFileName(file.name) }
    }
    if (/^:20:/m.test(preview) && /^:25:/m.test(preview)) {
        const line = preview.match(/^:25:(.+)$/m)
        const account = line ? normaliseAccount(line[1]).replace(/(?<=\d)[A-Z]{3}$/, "") : ""
        return { kind: "mt940", account: account || accountInFileName(file.name) }
    }
    const fromName = accountInFileName(file.name)
    const fromPreview = normaliseAccount(preview.replace(/[;,"\t|]/g, " ").split(/\s+/).find((t) => IBAN.test(t.toUpperCase())) ?? "")
    return { kind: "csv", account: fromName || fromPreview }
}

/**
 * The rule a file belongs to: an account number of the rule in the file (or the account the file shows), else a word
 * of the rule in the file name or the first 4 KB (as the StarMoney folder sync did). A rule that names other accounts
 * never wins by a word when the file shows its own account. Several rules fit: none (the user decides).
 */
export function ruleForFile(file: ScannedBankFile, info: LocalFileInfo, rules: BankAccountRule[]): BankAccountRule | null {
    const haystack = normaliseAccount(`${file.name} ${file.preview ?? ""}`)
    const byAccount = rules.filter((r) =>
        r.account_ids.some((id) => (info.account && accountsMatch(info.account, id)) || haystack.includes(normaliseAccount(id))),
    )
    if (byAccount.length === 1) return byAccount[0]
    if (byAccount.length > 1) return null

    const name = file.name.toLowerCase()
    const preview = (file.preview ?? "").toLowerCase()
    const byWord = rules.filter((r) => {
        if (info.account && r.account_ids.length > 0) return false
        return r.name_words.some((w) => w.length >= 2 && (name.includes(w) || preview.includes(w)))
    })
    return byWord.length === 1 ? byWord[0] : null
}

/** A stable id for a file in the folder: a changed file is a new file */
export function fileKey(file: { name: string; size_bytes: number; last_modified: number }): string {
    return `${file.name}|${file.size_bytes}|${file.last_modified}`
}

/** SHA-256 of the file's bytes, as the server stores it */
export async function sha256Hex(bytes: Uint8Array<ArrayBuffer>): Promise<string> {
    const digest = await crypto.subtle.digest("SHA-256", bytes)
    return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("")
}
