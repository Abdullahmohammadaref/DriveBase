/** Dealer documents setup (27 Nov 2026, phase 3): documents, uploaded PDF forms, fields, buttons. */
import type { DocumentRegion, DocumentSide } from "@/types/documents"

export type DocumentKind = "pdf_form" | "code" | "docx" | "brand_kit_invoice"

export interface BrandKitSettings {
    accent_color: string
    footer_text: string
    use_physical_stationery: boolean
    has_letterhead: boolean
    letterhead_file_name: string
    letterhead_mime: string
    updated_at: string | null
}

export interface BrandKitPayload {
    accent_color: string
    footer_text: string
    use_physical_stationery: boolean
}

/** A box placed in the app on top of a PDF page (phase 4). Coordinates in PDF points. */
export interface PlacedBox {
    name: string
    type: "text" | "checkbox"
    page: number
    /** [x1, y1, x2, y2] from the page's lower left corner */
    rect: [number, number, number, number]
    /** 0 = shrink to fit */
    font_size: number
    multiline: boolean
    align: 0 | 1 | 2
}

export interface CountryRegionRow {
    name: string
    /** the business's own mark, or null = use the guess */
    region: DocumentRegion | null
    guess: DocumentRegion | null
}
export type DocumentStatus = "draft" | "active" | "inactive"
export type PartyType = "individual" | "company"
export type TaxCase = "normal" | "margin" | "none"

export interface DocumentTemplateFile {
    version: number
    file_name: string
    size: number
    uploaded_at: string
    is_current: boolean
}

export interface DocumentTemplateItem {
    /** per-business document id */
    id: number
    name: string
    side: DocumentSide
    kind: DocumentKind
    code_key: string | null
    party_type: PartyType | null
    region: DocumentRegion | null
    tax_case: TaxCase | null
    copies: number
    copy_labels: string
    sort_order: number
    is_invoice: boolean
    keep_saved_copy: boolean
    status: DocumentStatus
    /** box names in the current file */
    boxes: string[]
    /** boxes without a field (block activation) */
    unlinked: string[]
    /** activation problems, translated with documents.errors.<code> */
    problems: string[]
    files: DocumentTemplateFile[]
    saved_copies: number
    /** phase 4: the built-in document this one replaces */
    replaces_id: number | null
    replaces_name: string | null
    legal_attestation_accepted_at: string | null
    placed_boxes: PlacedBox[]
}

export interface DocumentTemplatePayload {
    name: string
    side: DocumentSide
    kind: DocumentKind
    code_key: string | null
    party_type: PartyType | null
    region: DocumentRegion | null
    tax_case: TaxCase | null
    copies: number
    copy_labels: string
    sort_order: number
    is_invoice: boolean
    keep_saved_copy: boolean
    status?: "draft" | "inactive"
    /** administrator only; the server keeps the current value for managers */
    replaces_id?: number | null
}

export interface DocumentFieldItem {
    id: number
    /** the dealer's own box name */
    name: string
    /** key from the app's fixed list of values */
    source: string
    format: string
    case_texts: Record<string, string>
    fixed_text: string
}

export type DocumentFieldPayload = Omit<DocumentFieldItem, "id">

export interface DocumentSource {
    key: string
    group: string
    kind:
        | "text"
        | "money"
        | "date"
        | "number"
        | "rate"
        | "bool"
        | "image"
        | "case"
        | "fixed"
        | "template"
        | "words"
        | "prompt_text"
        | "prompt_date"
        | "prompt_bool"
    formats: string[]
    cases: string[]
}

export interface DocumentButtonSetupItem {
    id: number
    name: string
    side: DocumentSide
    sort_order: number
    documents: { id: number; name: string }[]
}

export interface DocumentButtonPayload {
    name: string
    side: DocumentSide
    sort_order: number
    document_ids: number[]
}

export interface TemplateCheckResult {
    boxes: string[]
    unlinked: string[]
    /** boxes whose sample value does not fit */
    too_long: string[]
    problems: string[]
}

export interface TemplatePreviewOptions {
    party: PartyType
    region: DocumentRegion
    tax: TaxCase
}
