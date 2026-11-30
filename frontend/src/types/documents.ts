/** Dealer documents (27 Nov 2026): what the server says can be printed for a car. */

export type DocumentSide = "buy" | "sale"
export type DocumentRegion = "germany" | "eu" | "outside_eu"
export type DocumentVersion = "saved" | "new"

/** The first printed copy of a document for this car, and what changed since. */
export interface SavedCopyState {
    first_printed_at: string
    layout_changed: boolean
    data_changed: boolean
}

export interface PromptFieldItem {
    name: string
    source: string
    format: string
}

export interface VehicleDocument {
    /** per-business document id */
    id: number
    /** the dealer's own name for it (not translated) */
    name: string
    kind: "pdf_form" | "code" | "docx" | "brand_kit_invoice"
    copies: number
    is_invoice: boolean
    keep_saved_copy: boolean
    needs_region: boolean
    /** false when the file or the private generator is missing on this server */
    available: boolean
    /** empty app values that stop the document; translated with documents.sources.<key> */
    missing: string[]
    /** empty values that do not stop it (business settings) */
    warnings: string[]
    prompt_fields?: PromptFieldItem[]
    can_generate: boolean
    saved: SavedCopyState | null
}

export interface DocumentButtonGroup {
    id: number | null
    name: string
    documents: VehicleDocument[]
}

export interface VehicleDocumentsResponse {
    side: DocumentSide
    region: DocumentRegion | null
    needs_region: boolean
    region_options: DocumentRegion[]
    /** phase 4: answer pre-selected from the buyer's (or seller's) country, and that country */
    suggested_region: DocumentRegion | null
    suggested_from: string | null
    situation: { party_type: string | null; tax_case: string | null }
    prompt_fields?: PromptFieldItem[]
    buttons: DocumentButtonGroup[]
    documents: VehicleDocument[]
}
