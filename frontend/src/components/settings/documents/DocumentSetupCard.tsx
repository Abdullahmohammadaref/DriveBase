import { useState } from "react"
import { useTranslation } from "react-i18next"
import { FileText, Loader2, MousePointerClick, Pencil, Plus } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { useAuth } from "@/lib/auth"
import { documentErrorCodes, useCreateTemplate, useDocumentButtons, useDocumentTemplates } from "@/hooks/useDocumentSetup"
import type { DocumentSide } from "@/types/documents"
import type { DocumentButtonSetupItem, DocumentTemplateItem } from "@/types/documentSetup"
import { DocumentEditorDialog, StatusBadge } from "./DocumentEditorDialog"
import { DocumentButtonDialog } from "./DocumentButtonDialog"
import { CountryRegionsSection } from "./CountryRegionsSection"
import { ErrorList } from "./shared"
import { inputClass, labelClass, notInButton } from "./styles"

/**
 * Documents section of the business settings (dealer documents, phase 3, 27 Nov 2026).
 * Managers see their business's documents and buttons, add new documents from their own PDF
 * forms, and open each one to upload, link boxes, preview and activate.
 */
export default function DocumentSetupCard() {
    const { t } = useTranslation()
    const { user } = useAuth()
    const canSee = Boolean(user?.is_manager || user?.is_superuser)
    const templatesQuery = useDocumentTemplates(canSee)
    const buttonsQuery = useDocumentButtons(canSee)
    const createTemplate = useCreateTemplate()
    const [editingId, setEditingId] = useState<number | null>(null)
    const [buttonDialog, setButtonDialog] = useState<DocumentButtonSetupItem | "new" | null>(null)
    const [creating, setCreating] = useState(false)
    const [newName, setNewName] = useState("")
    const [newSide, setNewSide] = useState<DocumentSide>("sale")
    const [newKind, setNewKind] = useState<"pdf_form" | "docx" | "brand_kit_invoice">("pdf_form")
    const [createErrors, setCreateErrors] = useState<string[]>([])

    if (!canSee) return null

    const templates = templatesQuery.data ?? []
    const buttons = buttonsQuery.data ?? []

    const conditions = (tpl: DocumentTemplateItem) => {
        const parts: string[] = []
        if (tpl.party_type) parts.push(t(`documents.cases.${tpl.party_type}`))
        if (tpl.region) parts.push(t(`documents.region.${tpl.region}`))
        if (tpl.tax_case) parts.push(t(`documents.cases.${tpl.tax_case}`))
        return parts
    }

    const submitNew = async () => {
        setCreateErrors([])
        const isBrandInvoice = newKind === "brand_kit_invoice"
        try {
            const created = await createTemplate.mutateAsync({
                name: newName.trim(),
                side: isBrandInvoice ? "sale" : newSide,
                kind: newKind,
                code_key: null,
                party_type: null,
                region: null,
                tax_case: null,
                copies: 1,
                copy_labels: "",
                sort_order: (templates.length + 1) * 10,
                is_invoice: isBrandInvoice,
                keep_saved_copy: isBrandInvoice,
            })
            setCreating(false)
            setNewName("")
            setEditingId(created.id)
        } catch (error) {
            setCreateErrors(documentErrorCodes(error))
        }
    }

    return (
        <div className="rounded-lg border border-gray-200 dark:border-border bg-white dark:bg-card shadow-xs">
            <div className="flex items-center justify-between gap-2 px-4 py-3 border-b border-border">
                <div className="flex items-center gap-2">
                    <FileText className="h-4 w-4 text-primary" />
                    <h2 className="text-sm font-semibold">{t("documents.setup.title", "Documents")}</h2>
                </div>
                <Button type="button" size="sm" className="h-7 text-xs gap-1.5" onClick={() => { setCreating(true); setCreateErrors([]) }}>
                    <Plus className="h-3.5 w-3.5" /> {t("documents.setup.newDocument", "New document")}
                </Button>
            </div>

            <div className="p-4 space-y-4 text-xs">
                <p className="text-muted-foreground">
                    {t("documents.setup.intro", "Your own contracts and invoices as PDF forms. Each box in the PDF is named with one of your fields; the app fills it in for each car.")}
                </p>

                {templatesQuery.isLoading ? (
                    <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
                ) : templates.length === 0 ? (
                    <p className="text-muted-foreground">{t("contracts.noDocumentsSetUp", "No documents set up yet")}</p>
                ) : (
                    <div className="overflow-x-auto">
                        <table className="w-full">
                            <thead>
                                <tr className="border-b border-border bg-muted/50 text-left text-[10px] uppercase text-muted-foreground">
                                    <th className="px-2 py-1.5 font-medium">{t("documents.setup.name", "Name")}</th>
                                    <th className="px-2 py-1.5 font-medium">{t("documents.setup.usedOn", "Used on")}</th>
                                    <th className="px-2 py-1.5 font-medium">{t("documents.setup.showsWhen", "Shows when")}</th>
                                    <th className="px-2 py-1.5 font-medium">{t("documents.setup.copies", "Copies")}</th>
                                    <th className="px-2 py-1.5 font-medium">{t("documents.setup.status", "Status")}</th>
                                    <th className="px-2 py-1.5" />
                                </tr>
                            </thead>
                            <tbody className="divide-y divide-border">
                                {templates.map((tpl) => {
                                    const parts = conditions(tpl)
                                    return (
                                        <tr key={tpl.id} className="hover:bg-muted/30">
                                            <td className="px-2 py-1.5">
                                                <span className="font-medium">{tpl.name}</span>
                                                <span className="ms-1.5 inline-flex gap-1">
                                                    {tpl.kind !== "pdf_form" && <Badge variant="outline" className="text-[10px]">{t(`documents.kind.${tpl.kind}`, tpl.kind)}</Badge>}
                                                    {tpl.replaces_name && (
                                                        <Badge variant="outline" className="text-[10px]">
                                                            {t("documents.switch.replacesShort", "replaces {{name}}", { name: tpl.replaces_name })}
                                                        </Badge>
                                                    )}
                                                    {tpl.is_invoice && <Badge variant="outline" className="text-[10px]">{t("documents.setup.invoice", "Invoice")}</Badge>}
                                                    {tpl.unlinked.length > 0 && (
                                                        <Badge variant="outline" className="text-[10px] border-amber-400 text-amber-700 dark:text-amber-300">
                                                            {t("documents.setup.unlinkedCount", "{{count}} boxes not linked", { count: tpl.unlinked.length })}
                                                        </Badge>
                                                    )}
                                                    {notInButton(tpl, buttons) && (
                                                        <Badge variant="outline" className="text-[10px] border-amber-400 text-amber-700 dark:text-amber-300"
                                                            title={t("documents.setup.notInButtonHint", "This document is in no button, so it does not show in the documents window. Add it to a button.")}>
                                                            {t("documents.setup.notInButton", "Not in a button")}
                                                        </Badge>
                                                    )}
                                                </span>
                                            </td>
                                            <td className="px-2 py-1.5">{t(`documents.side.${tpl.side}`, tpl.side)}</td>
                                            <td className="px-2 py-1.5">
                                                {parts.length ? parts.join(" · ") : <span className="text-muted-foreground">{t("documents.conditions.always", "Always")}</span>}
                                            </td>
                                            <td className="px-2 py-1.5">{tpl.copies}</td>
                                            <td className="px-2 py-1.5"><StatusBadge status={tpl.status} /></td>
                                            <td className="px-2 py-1.5 text-end">
                                                <Button type="button" variant="ghost" size="sm" className="h-6 px-2 text-[11px] gap-1" onClick={() => setEditingId(tpl.id)}>
                                                    <Pencil className="h-3 w-3" /> {t("common.edit", "Edit")}
                                                </Button>
                                            </td>
                                        </tr>
                                    )
                                })}
                            </tbody>
                        </table>
                    </div>
                )}

                {/* Buttons */}
                <div className="border-t border-border pt-3 space-y-2">
                    <div className="flex items-center justify-between">
                        <h3 className="flex items-center gap-1.5 font-semibold">
                            <MousePointerClick className="h-3.5 w-3.5 text-primary" /> {t("documents.setup.buttons", "Buttons")}
                        </h3>
                        <Button type="button" variant="outline" size="sm" className="h-7 text-xs gap-1.5" onClick={() => setButtonDialog("new")}
                            disabled={templates.length === 0}>
                            <Plus className="h-3.5 w-3.5" /> {t("documents.setup.newButton", "New button")}
                        </Button>
                    </div>
                    <p className="text-muted-foreground">
                        {t("documents.setup.buttonsIntro", "A button prints several documents in one click. Without buttons, each document gets its own button.")}
                    </p>
                    {buttons.length > 0 && (
                        <div className="divide-y divide-border rounded-md border border-border">
                            {buttons.map((button) => (
                                <div key={button.id} className="flex flex-wrap items-center gap-2 px-3 py-1.5">
                                    <span className="font-medium">{button.name}</span>
                                    <Badge variant="outline" className="text-[10px]">{t(`documents.side.${button.side}`, button.side)}</Badge>
                                    <span className="text-muted-foreground truncate">{button.documents.map((d) => d.name).join(" + ")}</span>
                                    <Button type="button" variant="ghost" size="sm" className="h-6 px-2 text-[11px] gap-1 ms-auto"
                                        onClick={() => setButtonDialog(button)}>
                                        <Pencil className="h-3 w-3" /> {t("common.edit", "Edit")}
                                    </Button>
                                </div>
                            ))}
                        </div>
                    )}
                </div>
            </div>

            <div className="px-4 pb-4 text-xs">
                <CountryRegionsSection />
            </div>

            {/* New document */}
            <Dialog open={creating} onOpenChange={setCreating}>
                <DialogContent className="sm:max-w-md">
                    <DialogHeader>
                        <DialogTitle className="text-base">{t("documents.setup.newDocument", "New document")}</DialogTitle>
                    </DialogHeader>
                    <div className="space-y-3 text-xs">
                        <ErrorList codes={createErrors} />
                        <div>
                            <label className={labelClass}>{t("documents.setup.name", "Name")}</label>
                            <input aria-label={t("documents.setup.name", "Name")} className={inputClass} value={newName} maxLength={200} autoFocus
                                placeholder={t("documents.setup.namePlaceholder", "e.g. Kaufvertrag")}
                                onChange={(e) => setNewName(e.target.value)} />
                        </div>
                        <div>
                            <label className={labelClass}>{t("documents.setup.usedOn", "Used on")}</label>
                            <select aria-label={t("documents.setup.usedOn", "Used on")} className={inputClass}
                                value={newKind === "brand_kit_invoice" ? "sale" : newSide}
                                disabled={newKind === "brand_kit_invoice"}
                                onChange={(e) => setNewSide(e.target.value as DocumentSide)}>
                                <option value="buy">{t("documents.side.buy", "Buy")}</option>
                                <option value="sale">{t("documents.side.sale", "Sale")}</option>
                            </select>
                        </div>
                        <div>
                            <label className={labelClass}>{t("documents.setup.kind", "Kind")}</label>
                            <select className={inputClass} value={newKind} aria-label={t("documents.setup.kind", "Kind")}
                                onChange={(e) => setNewKind(e.target.value as "pdf_form" | "docx" | "brand_kit_invoice")}>
                                <option value="pdf_form">{t("documents.kind.pdf_form", "PDF form")} ({t("documents.setup.recommended", "recommended")})</option>
                                <option value="docx">{t("documents.kind.docx", "Word file")}</option>
                                <option value="brand_kit_invoice">{t("documents.kind.brand_kit_invoice", "Brand-Kit invoice")}</option>
                            </select>
                            <p className="mt-1 text-[11px] text-muted-foreground">
                                {t("documents.setup.kindHint", "PDF form is best for your lawyer's contracts (fixed layout). Word is best for text blocks with conditions.")}
                            </p>
                        </div>
                        <Button type="button" size="sm" className="h-7 text-xs gap-1.5" onClick={submitNew}
                            disabled={!newName.trim() || createTemplate.isPending}>
                            <Plus className="h-3.5 w-3.5" /> {t("documents.setup.createAndOpen", "Create and continue")}
                        </Button>
                    </div>
                </DialogContent>
            </Dialog>

            <DocumentEditorDialog templateId={editingId} onClose={() => setEditingId(null)} />
            <DocumentButtonDialog button={buttonDialog} templates={templates} onClose={() => setButtonDialog(null)} />
        </div>
    )
}
