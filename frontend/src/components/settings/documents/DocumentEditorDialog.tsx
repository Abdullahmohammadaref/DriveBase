import { useRef, useState } from "react"
import { useTranslation } from "react-i18next"
import { ArrowLeftRight, CheckCircle2, Download, Eye, FileUp, Loader2, Lock, MousePointerSquareDashed, RotateCcw, Save, Trash2, Power, Zap } from "lucide-react"
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { PdfPreviewModal } from "@/components/common/PdfPreviewModal"
import { resolvePdfUrl, type PdfEntry } from "@/lib/desktop/pdfHandler"
import { useAuth } from "@/lib/auth"
import {
    documentErrorCodes, downloadTemplateFile, templatePreviewPath, useActivateTemplate, useCreateField,
    useDeleteTemplate, useDocumentButtons, useDocumentFields, useDocumentSources, useDocumentTemplates, useRollbackTemplate,
    useSwitchTemplate, useTemplateCheck, useUpdateTemplate, useUploadTemplateFile,
} from "@/hooks/useDocumentSetup"
import type { DocumentRegion, DocumentSide } from "@/types/documents"
import type {
    DocumentTemplateItem, DocumentTemplatePayload, PartyType, TaxCase, TemplatePreviewOptions,
} from "@/types/documentSetup"
import { ErrorList, SourceSelect } from "./shared"
import { formatSize, inputClass, labelClass, notInButton } from "./styles"
import { BoxPlacerDialog } from "./BoxPlacerDialog"

function toPayload(template: DocumentTemplateItem): DocumentTemplatePayload {
    return {
        name: template.name,
        side: template.side,
        kind: template.kind,
        code_key: template.code_key,
        party_type: template.party_type,
        region: template.region,
        tax_case: template.tax_case,
        copies: template.copies,
        copy_labels: template.copy_labels,
        sort_order: template.sort_order,
        is_invoice: template.is_invoice,
        keep_saved_copy: template.keep_saved_copy,
        replaces_id: template.replaces_id,
    }
}

export function StatusBadge({ status }: { status: DocumentTemplateItem["status"] }) {
    const { t } = useTranslation()
    const style = status === "active"
        ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-300"
        : status === "draft"
            ? "bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300"
            : "bg-gray-100 text-gray-600 dark:bg-gray-800 dark:text-gray-400"
    return <Badge variant="outline" className={`border-0 text-[10px] ${style}`}>{t(`documents.status.${status}`, status)}</Badge>
}

/**
 * Editing one document (phase 3): settings and conditions, the uploaded PDF form with its older
 * versions, linking its boxes to app values, a stamped preview with the sample car, and activate,
 * set inactive or delete. "Code" documents can only be changed by the administrator.
 */
export function DocumentEditorDialog({ templateId, onClose }: { templateId: number | null; onClose: () => void }) {
    const { t, i18n } = useTranslation()
    const { user } = useAuth()
    const templatesQuery = useDocumentTemplates(templateId !== null)
    const fieldsQuery = useDocumentFields(templateId !== null)
    const sourcesQuery = useDocumentSources(templateId !== null)
    const buttonsQuery = useDocumentButtons(templateId !== null)
    const template = templatesQuery.data?.find((d) => d.id === templateId) ?? null
    const fields = fieldsQuery.data ?? []
    const sources = sourcesQuery.data ?? []
    const readOnly = template?.kind === "code" && !user?.is_superuser

    const updateTemplate = useUpdateTemplate()
    const uploadFile = useUploadTemplateFile()
    const activate = useActivateTemplate()
    const rollback = useRollbackTemplate()
    const deleteTemplate = useDeleteTemplate()
    const createField = useCreateField()
    const switchTemplate = useSwitchTemplate()
    const [placing, setPlacing] = useState(false)
    const isAdmin = Boolean(user?.is_superuser)
    const isWord = template?.kind === "docx"
    const builtIns = (templatesQuery.data ?? []).filter((d) => d.kind === "code" && d.side === template?.side)

    const [form, setForm] = useState<DocumentTemplatePayload | null>(null)
    const [errors, setErrors] = useState<string[]>([])
    const [notice, setNotice] = useState<string | null>(null)
    const [links, setLinks] = useState<Record<string, string>>({})
    const [preview, setPreview] = useState<TemplatePreviewOptions>({ party: "individual", region: "germany", tax: "normal" })
    const [carNumber, setCarNumber] = useState("")
    const [previewDocs, setPreviewDocs] = useState<PdfEntry[]>([])
    const [confirmDelete, setConfirmDelete] = useState(false)
    const [attested, setAttested] = useState(false)
    const fileInput = useRef<HTMLInputElement>(null)
    const [initializedFor, setInitializedFor] = useState<number | null>(null)

    // Fill the form once per opened document (later refetches must not overwrite typing).
    // Adjusting state while rendering, as React recommends instead of an effect.
    if (templateId === null && initializedFor !== null) {
        setInitializedFor(null)
    } else if (template && initializedFor !== template.id) {
        setInitializedFor(template.id)
        setForm(toPayload(template))
        setErrors([])
        setNotice(null)
        setLinks({})
        setConfirmDelete(false)
        setAttested(Boolean(template.legal_attestation_accepted_at))
        setCarNumber("")
        setPreview({ party: "individual", region: "germany", tax: "normal" })
    }

    const hasFile = Boolean(template?.files.some((f) => f.is_current))
    const check = useTemplateCheck(templateId ?? 0, preview, Boolean(template && template.kind === "pdf_form" && hasFile))

    const formatDate = (iso: string) =>
        new Intl.DateTimeFormat(i18n.language, { dateStyle: "medium", timeStyle: "short" }).format(new Date(iso))

    const run = async (action: () => Promise<unknown>, success?: string) => {
        setErrors([])
        setNotice(null)
        try {
            await action()
            if (success) setNotice(success)
        } catch (error) {
            setErrors(documentErrorCodes(error))
        }
    }

    const busy = updateTemplate.isPending || uploadFile.isPending || activate.isPending || rollback.isPending
        || switchTemplate.isPending
        || deleteTemplate.isPending || createField.isPending

    const update = (patch: Partial<DocumentTemplatePayload>) => setForm((prev) => (prev ? { ...prev, ...patch } : prev))

    const saveSettings = () => form && template && run(
        () => updateTemplate.mutateAsync({ id: template.id, payload: form }),
        t("documents.setup.saved", "Saved."),
    )

    const setInactive = () => form && template && run(
        () => updateTemplate.mutateAsync({ id: template.id, payload: { ...toPayload(template), status: "inactive" } }),
        t("documents.setup.nowInactive", "The document no longer shows on cars."),
    )

    const onFileChosen = (file: File | undefined) => {
        if (!file || !template) return
        run(() => uploadFile.mutateAsync({ id: template.id, file }), t("documents.setup.fileUploaded", "File uploaded. Check the boxes and the preview, then activate."))
        if (fileInput.current) fileInput.current.value = ""
    }

    const linkBox = (box: string) => {
        const source = links[box]
        if (!source) return
        run(() => createField.mutateAsync({ name: box, source, format: "", case_texts: {}, fixed_text: "" }))
    }

    const openPreview = () => {
        if (!template) return
        const vehicle = carNumber.trim() ? Number(carNumber) : null
        setPreviewDocs([{ label: template.name, url: resolvePdfUrl(templatePreviewPath(template.id, preview, vehicle)) }])
    }

    const removeDocument = () => template && run(async () => {
        await deleteTemplate.mutateAsync(template.id)
        onClose()
    })

    const open = templateId !== null && previewDocs.length === 0 && !placing

    return (
        <>
        <Dialog open={open} onOpenChange={(isOpen) => { if (!isOpen) onClose() }}>
            <DialogContent className="sm:max-w-3xl max-h-[92vh] overflow-y-auto">
                <DialogHeader>
                    <DialogTitle className="flex items-center gap-2 text-base">
                        {template?.name ?? t("documents.setup.document", "Document")}
                        {template && <StatusBadge status={template.status} />}
                        {template?.kind === "code" && (
                            <Badge variant="outline" className="text-[10px]">{t("documents.kind.code", "Built-in")}</Badge>
                        )}
                    </DialogTitle>
                </DialogHeader>

                {!template || !form ? (
                    <div className="flex justify-center py-8"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></div>
                ) : (
                    <div className="space-y-4 text-xs">
                        {readOnly && (
                            <p className="flex items-center gap-1.5 rounded-md bg-muted px-3 py-2 text-muted-foreground">
                                <Lock className="h-3.5 w-3.5" />
                                {t("documents.setup.codeReadOnly", "Built-in document: only the administrator can change it. You can preview it with one of your cars.")}
                            </p>
                        )}
                        <ErrorList codes={errors} />
                        {notice && (
                            <p className="flex items-center gap-1.5 rounded-md border border-emerald-200 bg-emerald-50/60 dark:bg-emerald-950/30 px-3 py-2 text-[#318d6c]">
                                <CheckCircle2 className="h-3.5 w-3.5" /> {notice}
                            </p>
                        )}

                        {/* Settings and conditions */}
                        <fieldset disabled={readOnly || busy} className="space-y-3">
                            <h3 className="text-[11px] font-semibold uppercase tracking-wider text-gray-500 border-b border-border pb-1">
                                {t("documents.setup.settings", "Settings")}
                            </h3>
                            <div className="grid grid-cols-1 sm:grid-cols-4 gap-2.5">
                                <div className="sm:col-span-2">
                                    <label className={labelClass}>{t("documents.setup.name", "Name")}</label>
                                    <input aria-label={t("documents.setup.name", "Name")} className={inputClass} value={form.name} maxLength={200}
                                        onChange={(e) => update({ name: e.target.value })} />
                                </div>
                                <div>
                                    <label className={labelClass}>{t("documents.setup.usedOn", "Used on")}</label>
                                    <select aria-label={t("documents.setup.usedOn", "Used on")} className={inputClass} value={form.side}
                                        onChange={(e) => update({ side: e.target.value as DocumentSide, is_invoice: e.target.value === "sale" && form.is_invoice })}>
                                        <option value="buy">{t("documents.side.buy", "Buy")}</option>
                                        <option value="sale">{t("documents.side.sale", "Sale")}</option>
                                    </select>
                                </div>
                                <div>
                                    <label className={labelClass}>{t("documents.setup.order", "Order")}</label>
                                    <input aria-label={t("documents.setup.order", "Order")} type="number" className={inputClass} value={form.sort_order}
                                        onChange={(e) => update({ sort_order: Number(e.target.value) || 0 })} />
                                </div>
                                <div>
                                    <label className={labelClass}>{t("documents.setup.otherSide", "Other side")}</label>
                                    <select aria-label={t("documents.setup.otherSide", "Other side")} className={inputClass} value={form.party_type ?? ""}
                                        onChange={(e) => update({ party_type: (e.target.value || null) as PartyType | null })}>
                                        <option value="">{t("documents.conditions.any", "Any")}</option>
                                        <option value="individual">{t("documents.cases.individual", "Private person")}</option>
                                        <option value="company">{t("documents.cases.company", "Company")}</option>
                                    </select>
                                </div>
                                <div>
                                    <label className={labelClass}>{t("documents.setup.whereCarGoes", "Where the car goes")}</label>
                                    <select aria-label={t("documents.setup.whereCarGoes", "Where the car goes")} className={inputClass} value={form.region ?? ""}
                                        onChange={(e) => update({ region: (e.target.value || null) as DocumentRegion | null })}>
                                        <option value="">{t("documents.conditions.any", "Any")}</option>
                                        <option value="germany">{t("documents.region.germany", "Germany")}</option>
                                        <option value="eu">{t("documents.region.eu", "Other EU country")}</option>
                                        <option value="outside_eu">{t("documents.region.outside_eu", "Outside the EU")}</option>
                                    </select>
                                </div>
                                <div>
                                    <label className={labelClass}>{t("documents.setup.tax", "Tax")}</label>
                                    <select aria-label={t("documents.setup.tax", "Tax")} className={inputClass} value={form.tax_case ?? ""}
                                        onChange={(e) => update({ tax_case: (e.target.value || null) as TaxCase | null })}>
                                        <option value="">{t("documents.conditions.any", "Any")}</option>
                                        <option value="normal">{t("documents.cases.normal", "Normal VAT")}</option>
                                        <option value="margin">{t("documents.cases.margin", "Margin scheme (§ 25a)")}</option>
                                        <option value="none">{t("documents.cases.none", "No VAT")}</option>
                                    </select>
                                </div>
                                <div>
                                    <label className={labelClass}>{t("documents.setup.copies", "Copies")}</label>
                                    <input aria-label={t("documents.setup.copies", "Copies")} type="number" min={1} max={20} className={inputClass} value={form.copies}
                                        onChange={(e) => update({ copies: Math.min(20, Math.max(1, Number(e.target.value) || 1)) })} />
                                </div>
                                <div className="sm:col-span-2">
                                    <label className={labelClass}>{t("documents.setup.copyLabels", "Copy labels (one per line)")}</label>
                                    <textarea aria-label={t("documents.setup.copyLabels", "Copy labels (one per line)")} rows={2} className={`${inputClass} h-auto py-1.5`} value={form.copy_labels}
                                        placeholder={t("documents.setup.copyLabelsPlaceholder", "Exemplar Käufer\nExemplar Verkäufer")}
                                        onChange={(e) => update({ copy_labels: e.target.value })} />
                                </div>
                                <div className="sm:col-span-2 flex flex-col justify-end gap-1.5">
                                    <label className="flex items-center gap-2 cursor-pointer">
                                        <input type="checkbox" checked={form.is_invoice} disabled={form.side !== "sale"}
                                            onChange={(e) => update({ is_invoice: e.target.checked })}
                                            className="h-4 w-4 rounded border-border text-primary" />
                                        <span>{t("documents.setup.isInvoice", "This is the invoice (used for e-invoices)")}</span>
                                    </label>
                                    <label className="flex items-center gap-2 cursor-pointer">
                                        <input type="checkbox" checked={form.keep_saved_copy}
                                            onChange={(e) => update({ keep_saved_copy: e.target.checked })}
                                            className="h-4 w-4 rounded border-border text-primary" />
                                        <span>{t("documents.setup.keepSavedCopy", "Keep the first print as saved original")}</span>
                                    </label>
                                </div>
                            </div>
                            {!readOnly && (
                                <Button type="button" size="sm" className="h-7 text-xs gap-1.5" onClick={saveSettings}
                                    disabled={busy || !form.name.trim()}>
                                    <Save className="h-3.5 w-3.5" /> {t("documents.setup.saveSettings", "Save settings")}
                                </Button>
                            )}
                        </fieldset>

                        {/* The PDF form and its older versions */}
                        {(template.kind === "pdf_form" || isWord) && (
                            <section className="space-y-2">
                                <h3 className="text-[11px] font-semibold uppercase tracking-wider text-gray-500 border-b border-border pb-1">
                                    {isWord ? t("documents.setup.wordFile", "Word file") : t("documents.setup.file", "PDF form")}
                                </h3>
                                <p className="text-muted-foreground">
                                    {isWord
                                        ? t("documents.setup.wordHint", {
                                            defaultValue: "A .docx file, at most 10 MB. Write {{open}}field name{{close}} where a value goes. Paragraphs between a line {{open}}wenn field name{{close}} and a line {{open}}ende{{close}} only show when that field is yes (or not empty); {{open}}sonst{{close}} starts the other case.",
                                            open: "{{", close: "}}",
                                        })
                                        : t("documents.setup.fileHint", "A PDF with named boxes, at most 10 MB. A new file puts the document back to draft until you activate it again.")}
                                </p>
                                <div className="divide-y divide-border rounded-md border border-border">
                                    {template.files.length === 0 && (
                                        <p className="px-3 py-2 text-muted-foreground">{t("documents.setup.noFile", "No file uploaded yet.")}</p>
                                    )}
                                    {template.files.map((file) => (
                                        <div key={file.version} className="flex flex-wrap items-center gap-2 px-3 py-1.5">
                                            <span className="font-medium">{t("documents.setup.version", "Version {{number}}", { number: file.version })}</span>
                                            <span className="truncate max-w-[16rem]">{file.file_name}</span>
                                            <span className="text-muted-foreground">{formatSize(file.size)} · {formatDate(file.uploaded_at)}</span>
                                            {file.is_current && <Badge variant="outline" className="text-[10px]">{t("documents.setup.current", "Current")}</Badge>}
                                            <span className="ms-auto flex gap-1">
                                                <Button type="button" variant="ghost" size="sm" className="h-6 px-2 text-[11px] gap-1"
                                                    onClick={() => run(() => downloadTemplateFile(template.id, file.version, file.file_name))}>
                                                    <Download className="h-3 w-3" /> {t("common.download", "Download")}
                                                </Button>
                                                {!file.is_current && !readOnly && (
                                                    <Button type="button" variant="ghost" size="sm" className="h-6 px-2 text-[11px] gap-1" disabled={busy}
                                                        onClick={() => run(() => rollback.mutateAsync({ id: template.id, version: file.version }),
                                                            t("documents.setup.rolledBack", "Older version is current again. Activate it after checking the preview."))}>
                                                        <RotateCcw className="h-3 w-3" /> {t("documents.setup.useVersion", "Use this version")}
                                                    </Button>
                                                )}
                                            </span>
                                        </div>
                                    ))}
                                </div>
                                {!readOnly && (
                                    <>
                                        <input ref={fileInput} type="file" accept={isWord ? ".docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document" : ".pdf,application/pdf"} className="hidden"
                                            onChange={(e) => onFileChosen(e.target.files?.[0])} />
                                        <Button type="button" variant="outline" size="sm" className="h-7 text-xs gap-1.5" disabled={busy}
                                            onClick={() => fileInput.current?.click()}>
                                            {uploadFile.isPending ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <FileUp className="h-3.5 w-3.5" />}
                                            {isWord ? t("documents.setup.uploadWord", "Upload Word file") : t("documents.setup.uploadFile", "Upload PDF form")}
                                        </Button>
                                        {template.kind === "pdf_form" && hasFile && (
                                            <Button type="button" variant="outline" size="sm" className="h-7 text-xs gap-1.5 ms-2" disabled={busy}
                                                onClick={() => setPlacing(true)}>
                                                <MousePointerSquareDashed className="h-3.5 w-3.5" />
                                                {t("documents.setup.placeBoxes", "Place boxes in the app")}
                                                {template.placed_boxes.length > 0 && ` (${template.placed_boxes.length})`}
                                            </Button>
                                        )}
                                    </>
                                )}
                            </section>
                        )}

                        {/* Boxes and what goes in them */}
                        {(template.kind === "pdf_form" || isWord) && template.boxes.length > 0 && (
                            <section className="space-y-2">
                                <h3 className="text-[11px] font-semibold uppercase tracking-wider text-gray-500 border-b border-border pb-1">
                                    {isWord ? t("documents.setup.placeholders", "Placeholders in the Word file") : t("documents.setup.boxes", "Boxes in the PDF")}
                                </h3>
                                <table className="w-full">
                                    <thead>
                                        <tr className="text-left text-[10px] uppercase text-muted-foreground">
                                            <th className="py-1 pe-2 font-medium">{t("documents.setup.boxName", "Box name")}</th>
                                            <th className="py-1 font-medium">{t("documents.setup.linkedTo", "Linked to")}</th>
                                        </tr>
                                    </thead>
                                    <tbody className="divide-y divide-border">
                                        {template.boxes.map((box) => {
                                            const field = fields.find((f) => f.name === box)
                                            return (
                                                <tr key={box}>
                                                    <td className="py-1 pe-2 font-medium align-middle">{box}</td>
                                                    <td className="py-1">
                                                        {field ? (
                                                            <span className="flex items-center gap-1.5 text-emerald-700 dark:text-emerald-400">
                                                                <CheckCircle2 className="h-3.5 w-3.5" />
                                                                {t(`documents.sources.${field.source}`, field.source)}
                                                            </span>
                                                        ) : (
                                                            <div className="flex gap-1.5">
                                                                <SourceSelect sources={sources} value={links[box] ?? ""}
                                                                    onChange={(value) => setLinks((prev) => ({ ...prev, [box]: value }))}
                                                                    ariaLabel={t("documents.setup.whatGoesIn", "What should go in “{{box}}”?", { box })}
                                                                    placeholder={t("documents.setup.whatGoesIn", "What should go in “{{box}}”?", { box })} />
                                                                <Button type="button" size="sm" className="h-8 text-xs shrink-0"
                                                                    disabled={readOnly || busy || !links[box]} onClick={() => linkBox(box)}>
                                                                    {t("documents.setup.link", "Link")}
                                                                </Button>
                                                            </div>
                                                        )}
                                                    </td>
                                                </tr>
                                            )
                                        })}
                                    </tbody>
                                </table>
                                <p className="text-muted-foreground">
                                    {t("documents.setup.boxesHint", "Box names are matched with your fields. Texts by case and fixed texts are typed in the Fields section.")}
                                </p>
                            </section>
                        )}

                        {/* Preview with the sample car, or one of the business's cars */}
                        <section className="space-y-2">
                            <h3 className="text-[11px] font-semibold uppercase tracking-wider text-gray-500 border-b border-border pb-1">
                                {t("documents.setup.preview", "Preview")}
                            </h3>
                            <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 items-end">
                                <div>
                                    <label className={labelClass}>{t("documents.setup.sampleBuyer", "Sample buyer")}</label>
                                    <select aria-label={t("documents.setup.sampleBuyer", "Sample buyer")} className={inputClass} value={preview.party}
                                        onChange={(e) => setPreview((p) => ({ ...p, party: e.target.value as PartyType }))}>
                                        <option value="individual">{t("documents.cases.individual", "Private person")}</option>
                                        <option value="company">{t("documents.cases.company", "Company")}</option>
                                    </select>
                                </div>
                                <div>
                                    <label className={labelClass}>{t("documents.setup.whereCarGoes", "Where the car goes")}</label>
                                    <select aria-label={t("documents.setup.whereCarGoes", "Where the car goes")} className={inputClass} value={preview.region}
                                        onChange={(e) => setPreview((p) => ({ ...p, region: e.target.value as DocumentRegion }))}>
                                        <option value="germany">{t("documents.region.germany", "Germany")}</option>
                                        <option value="eu">{t("documents.region.eu", "Other EU country")}</option>
                                        <option value="outside_eu">{t("documents.region.outside_eu", "Outside the EU")}</option>
                                    </select>
                                </div>
                                <div>
                                    <label className={labelClass}>{t("documents.setup.tax", "Tax")}</label>
                                    <select aria-label={t("documents.setup.tax", "Tax")} className={inputClass} value={preview.tax}
                                        onChange={(e) => setPreview((p) => ({ ...p, tax: e.target.value as TaxCase }))}>
                                        <option value="normal">{t("documents.cases.normal", "Normal VAT")}</option>
                                        <option value="margin">{t("documents.cases.margin", "Margin scheme (§ 25a)")}</option>
                                        <option value="none">{t("documents.cases.none", "No VAT")}</option>
                                    </select>
                                </div>
                                <div>
                                    <label className={labelClass}>{t("documents.setup.realCar", "Or your car no.")}</label>
                                    <input aria-label={t("documents.setup.realCar", "Or your car no.")} type="number" min={1} className={inputClass} value={carNumber}
                                        placeholder={t("documents.setup.optional", "optional")}
                                        onChange={(e) => setCarNumber(e.target.value)} />
                                </div>
                                <Button type="button" variant="outline" size="sm" className="h-8 text-xs gap-1.5"
                                    disabled={
                                        ((template.kind === "pdf_form" || template.kind === "docx") && !hasFile)
                                        || (template.kind === "code" && !carNumber.trim())
                                    }
                                    onClick={openPreview}>
                                    <Eye className="h-3.5 w-3.5" /> {t("documents.setup.showPreview", "Show preview")}
                                </Button>
                            </div>
                            {template.kind === "code" && (
                                <p className="text-muted-foreground">{t("documents.setup.codePreviewHint", "Built-in documents can only be previewed with one of your cars.")}</p>
                            )}
                            {check.data?.too_long.map((box) => (
                                <p key={box} className="rounded-md bg-amber-500/10 border border-amber-500/20 px-3 py-1.5 text-amber-800 dark:text-amber-300">
                                    {t("documents.setup.tooLong", "In the sample, “{{box}}” is too long for its box. Make the box wider, give it two lines, or let it shrink the text.", { box })}
                                </p>
                            ))}
                        </section>

                        {/* Phase 4: replacing a built-in document (administrator only) */}
                        {isAdmin && template.kind !== "code" && (
                            <section className="space-y-2 border-t border-border pt-3">
                                <h3 className="text-[11px] font-semibold uppercase tracking-wider text-gray-500 border-b border-border pb-1">
                                    {t("documents.switch.title", "Replace a built-in document")}
                                </h3>
                                <label className="block max-w-sm">
                                    <span className={labelClass}>{t("documents.switch.replaces", "This document replaces")}</span>
                                    <select className={inputClass} value={form.replaces_id ?? ""} disabled={busy}
                                        onChange={(e) => update({ replaces_id: e.target.value ? Number(e.target.value) : null })}>
                                        <option value="">{t("documents.switch.nothing", "Nothing")}</option>
                                        {builtIns.map((doc) => <option key={doc.id} value={doc.id}>{doc.name}</option>)}
                                    </select>
                                </label>
                                <p className="text-muted-foreground">
                                    {t("documents.switch.hint", "Save the settings, compare the two side by side (compare_replacement_documents), then switch. The built-in document is kept inactive and can be used again at any time.")}
                                </p>
                                {template.replaces_id && (
                                    <div className="flex gap-2">
                                        <Button type="button" size="sm" className="h-7 text-xs gap-1.5"
                                            disabled={busy || template.status === "active"}
                                            onClick={() => run(() => switchTemplate.mutateAsync({ id: template.id, back: false }),
                                                t("documents.switch.done", "Switched: this document is now used instead of the built-in one."))}>
                                            <ArrowLeftRight className="h-3.5 w-3.5" /> {t("documents.switch.switch", "Switch over")}
                                        </Button>
                                        <Button type="button" variant="outline" size="sm" className="h-7 text-xs gap-1.5"
                                            disabled={busy || template.status !== "active"}
                                            onClick={() => run(() => switchTemplate.mutateAsync({ id: template.id, back: true }),
                                                t("documents.switch.backDone", "The built-in document is used again."))}>
                                            <RotateCcw className="h-3.5 w-3.5" /> {t("documents.switch.back", "Use the built-in one again")}
                                        </Button>
                                    </div>
                                )}
                            </section>
                        )}

                        {/* Status */}
                        {!readOnly && (
                            <section className="space-y-2 border-t border-border pt-3">
                                {notInButton(template, buttonsQuery.data ?? []) && (
                                    <p className="rounded-md bg-amber-500/10 border border-amber-500/20 px-3 py-1.5 text-amber-800 dark:text-amber-300">
                                        {t("documents.setup.notInButtonHint", "This document is in no button, so it does not show in the documents window. Add it to a button.")}
                                    </p>
                                )}
                                {template.status !== "active" && template.problems.length > 0 && (
                                    <div className="space-y-1">
                                        <p className="font-medium">{t("documents.setup.beforeActivating", "Before activating:")}</p>
                                        <ErrorList codes={template.problems} />
                                    </div>
                                )}
                                {template.status !== "active" && (template.kind === "pdf_form" || template.kind === "docx") && (
                                    <label className="flex items-start gap-2 rounded-md border border-border bg-muted/30 p-2.5 cursor-pointer">
                                        <input
                                            type="checkbox"
                                            checked={attested}
                                            onChange={(e) => setAttested(e.target.checked)}
                                            className="mt-0.5 h-4 w-4 rounded border-border text-primary"
                                        />
                                        <span className="text-[11px] leading-relaxed text-muted-foreground">
                                            {t("documents.setup.legalAttestation", "I confirm that this business owns or is licensed to use this template and has verified its legal wording.")}
                                        </span>
                                    </label>
                                )}
                                <div className="flex flex-wrap items-center gap-2">
                                    {template.status !== "active" ? (
                                        <Button type="button" size="sm" className="h-7 text-xs gap-1.5"
                                            disabled={
                                                busy
                                                || template.problems.length > 0
                                                || ((template.kind === "pdf_form" || template.kind === "docx") && !attested)
                                            }
                                            onClick={() => run(
                                                () => activate.mutateAsync({ id: template.id, acceptedLegalAttestation: attested }),
                                                t("documents.setup.activated", "Active: the document now shows on matching cars."),
                                            )}>
                                            <Zap className="h-3.5 w-3.5" /> {t("documents.setup.activate", "Activate")}
                                        </Button>
                                    ) : (
                                        <Button type="button" variant="outline" size="sm" className="h-7 text-xs gap-1.5" disabled={busy} onClick={setInactive}>
                                            <Power className="h-3.5 w-3.5" /> {t("documents.setup.setInactive", "Set inactive")}
                                        </Button>
                                    )}
                                    <span className="ms-auto" />
                                    {template.saved_copies > 0 ? (
                                        <span className="text-muted-foreground">
                                            {t("documents.setup.hasSavedCopies", "{{count}} saved originals: cannot be deleted, set it inactive instead.", { count: template.saved_copies })}
                                        </span>
                                    ) : confirmDelete ? (
                                        <>
                                            <span>{t("documents.setup.confirmDelete", "Delete this document and its files?")}</span>
                                            <Button type="button" variant="destructive" size="sm" className="h-7 text-xs" disabled={busy} onClick={removeDocument}>
                                                {t("documents.setup.yesDelete", "Yes, delete")}
                                            </Button>
                                            <Button type="button" variant="outline" size="sm" className="h-7 text-xs" onClick={() => setConfirmDelete(false)}>
                                                {t("common.cancel", "Cancel")}
                                            </Button>
                                        </>
                                    ) : (
                                        <Button type="button" variant="ghost" size="sm" className="h-7 text-xs gap-1.5 text-destructive" disabled={busy}
                                            onClick={() => setConfirmDelete(true)}>
                                            <Trash2 className="h-3.5 w-3.5" /> {t("common.delete", "Delete")}
                                        </Button>
                                    )}
                                </div>
                            </section>
                        )}
                    </div>
                )}
            </DialogContent>
        </Dialog>

        <BoxPlacerDialog
            template={placing ? template : null}
            fieldNames={fields.map((f) => f.name)}
            onClose={() => setPlacing(false)}
        />

        <PdfPreviewModal
            open={previewDocs.length > 0}
            onOpenChange={(isOpen) => { if (!isOpen) setPreviewDocs([]) }}
            onBack={() => setPreviewDocs([])}
            title={template?.name}
            documents={previewDocs}
        />
        </>
    )
}
