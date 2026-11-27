import type { DocumentButtonSetupItem, DocumentTemplateItem } from "@/types/documentSetup"

/** Same compact inputs as the rest of the business settings page. */
export const inputClass =
    "h-8 w-full rounded-md border border-gray-200 dark:border-border bg-[#F3F3F3] dark:bg-secondary/40 px-2.5 text-xs text-foreground focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary disabled:opacity-60"

export const labelClass = "block text-[11px] font-semibold text-gray-600 dark:text-gray-300 mb-0.5"

/**
 * True when the business has buttons for the document's side but none holds this PDF form, so the
 * documents window does not show it (without any buttons every document gets its own button).
 * Built-in documents are left out: the first dealer's sale contract is meant to have no button.
 */
export function notInButton(template: DocumentTemplateItem, buttons: DocumentButtonSetupItem[]): boolean {
    if (template.kind === "code") return false
    const sideButtons = buttons.filter((b) => b.side === template.side)
    return sideButtons.length > 0 && !sideButtons.some((b) => b.documents.some((d) => d.id === template.id))
}

export function formatSize(bytes: number): string {
    if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
    return `${Math.max(1, Math.round(bytes / 1024))} KB`
}
