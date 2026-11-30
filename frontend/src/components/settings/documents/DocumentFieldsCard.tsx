import { useState } from "react"
import { useTranslation } from "react-i18next"
import { Loader2, Plus, Save, Tags, Trash2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { useAuth } from "@/lib/auth"
import {
    documentErrorCodes, useCreateField, useDeleteField, useDocumentFields, useDocumentSources, useDocumentTemplates,
    useUpdateField,
} from "@/hooks/useDocumentSetup"
import type { DocumentFieldItem, DocumentFieldPayload, DocumentSource, DocumentTemplateItem } from "@/types/documentSetup"
import { ErrorList, SourceSelect } from "./shared"
import { inputClass } from "./styles"

const EMPTY: DocumentFieldPayload = { name: "", source: "", format: "", case_texts: {}, fixed_text: "" }

function sameField(a: DocumentFieldPayload, b: DocumentFieldPayload) {
    return a.name === b.name && a.source === b.source && a.format === b.format && a.fixed_text === b.fixed_text
        && JSON.stringify(a.case_texts) === JSON.stringify(b.case_texts)
}

/** Format dropdown and texts for one field, depending on what it is linked to. */
function FieldExtras({
    value,
    source,
    onChange,
}: {
    value: DocumentFieldPayload
    source: DocumentSource | undefined
    onChange: (patch: Partial<DocumentFieldPayload>) => void
}) {
    const { t } = useTranslation()
    if (!source) return <span className="text-muted-foreground">—</span>
    if (source.kind === "fixed" || source.kind === "template") {
        return (
            <textarea rows={2} className={`${inputClass} h-auto py-1.5`} value={value.fixed_text}
                placeholder={source.kind === "template"
                    ? t("documents.setup.templatePlaceholder", "e.g. {{dealer.city}}, {{sale.date}}")
                    : t("documents.setup.fixedTextPlaceholder", "e.g. Gerichtsstand ist Berlin.")}
                aria-label={t(`documents.sources.${source.key}`, source.key)}
                onChange={(e) => onChange({ fixed_text: e.target.value })} />
        )
    }
    if (source.kind === "case") {
        return (
            <div className="space-y-1">
                {source.cases.map((caseKey) => (
                    <div key={caseKey} className="grid grid-cols-[7rem_1fr] items-center gap-1.5">
                        <span className="text-[11px] text-muted-foreground">{t(`documents.cases.${caseKey}`, caseKey)}</span>
                        <input className={inputClass} value={value.case_texts[caseKey] ?? ""}
                            aria-label={t(`documents.cases.${caseKey}`, caseKey)}
                            onChange={(e) => onChange({ case_texts: { ...value.case_texts, [caseKey]: e.target.value } })} />
                    </div>
                ))}
            </div>
        )
    }
    if (source.formats.length > 1) {
        return (
            <select className={inputClass} value={value.format || source.formats[0]}
                aria-label={t("documents.setup.format", "Format")}
                onChange={(e) => onChange({ format: e.target.value === source.formats[0] ? "" : e.target.value })}>
                {source.formats.map((format) => (
                    <option key={format} value={format}>{t(`documents.formats.${format}`, format)}</option>
                ))}
            </select>
        )
    }
    return <span className="text-muted-foreground">—</span>
}

function FieldRow({
    field,
    sources,
    usedIn,
}: {
    field: DocumentFieldItem
    sources: DocumentSource[]
    usedIn: string[]
}) {
    const { t } = useTranslation()
    const update = useUpdateField()
    const remove = useDeleteField()
    const saved: DocumentFieldPayload = {
        name: field.name, source: field.source, format: field.format, case_texts: field.case_texts, fixed_text: field.fixed_text,
    }
    const [value, setValue] = useState<DocumentFieldPayload>(saved)
    const [errors, setErrors] = useState<string[]>([])
    const [loadedFrom, setLoadedFrom] = useState(field)

    // After a save the server's version replaces the typed one (adjusted while rendering)
    if (loadedFrom !== field) {
        setLoadedFrom(field)
        setValue(saved)
    }

    const source = sources.find((s) => s.key === value.source)
    const dirty = !sameField(value, saved)

    const run = async (action: () => Promise<unknown>) => {
        setErrors([])
        try {
            await action()
        } catch (error) {
            setErrors(documentErrorCodes(error))
        }
    }

    return (
        <tr className="align-top hover:bg-muted/30">
            <td className="px-2 py-1.5 w-[22%]">
                <input className={inputClass} value={value.name} maxLength={200} aria-label={t("documents.setup.fieldName", "Field name")}
                    onChange={(e) => setValue((v) => ({ ...v, name: e.target.value }))} />
                {errors.length > 0 && <div className="mt-1"><ErrorList codes={errors} /></div>}
            </td>
            <td className="px-2 py-1.5 w-[26%]">
                <SourceSelect sources={sources} value={value.source} ariaLabel={t("documents.setup.linkedTo", "Linked to")}
                    onChange={(next) => setValue((v) => ({ ...v, source: next, format: "", case_texts: {}, fixed_text: (next === "fixed.text" || next === "fixed.template") ? v.fixed_text : "" }))} />
            </td>
            <td className="px-2 py-1.5">
                <FieldExtras value={value} source={source} onChange={(patch) => setValue((v) => ({ ...v, ...patch }))} />
            </td>
            <td className="px-2 py-1.5 w-[16%] text-muted-foreground">
                {usedIn.length ? usedIn.join(", ") : "—"}
            </td>
            <td className="px-2 py-1.5 w-[1%] whitespace-nowrap">
                <div className="flex gap-1">
                    <Button type="button" size="sm" className="h-7 px-2 text-[11px] gap-1"
                        disabled={!dirty || !value.name.trim() || !value.source || update.isPending}
                        onClick={() => run(() => update.mutateAsync({ id: field.id, payload: { ...value, name: value.name.trim() } }))}>
                        <Save className="h-3 w-3" /> {t("common.save", "Save")}
                    </Button>
                    <Button type="button" variant="ghost" size="icon" className="h-7 w-7 text-destructive"
                        disabled={remove.isPending} aria-label={t("common.delete", "Delete")} title={t("common.delete", "Delete")}
                        onClick={() => run(() => remove.mutateAsync(field.id))}>
                        <Trash2 className="h-3.5 w-3.5" />
                    </Button>
                </div>
            </td>
        </tr>
    )
}

/**
 * Fields section of the business settings (dealer documents, phase 3, 27 Nov 2026).
 * Each field is a box name in the dealer's own words, linked to a value from the app's fixed list,
 * like the choices page. Fields with "text by case" or "fixed text" get their texts here.
 */
export default function DocumentFieldsCard() {
    const { t } = useTranslation()
    const { user } = useAuth()
    const canSee = Boolean(user?.is_manager || user?.is_superuser)
    const fieldsQuery = useDocumentFields(canSee)
    const sourcesQuery = useDocumentSources(canSee)
    const templatesQuery = useDocumentTemplates(canSee)
    const create = useCreateField()
    const [draft, setDraft] = useState<DocumentFieldPayload>(EMPTY)
    const [errors, setErrors] = useState<string[]>([])

    if (!canSee) return null

    const fields = fieldsQuery.data ?? []
    const sources = sourcesQuery.data ?? []
    const templates: DocumentTemplateItem[] = templatesQuery.data ?? []
    const usedIn = (name: string) => templates.filter((tpl) => tpl.boxes.includes(name)).map((tpl) => tpl.name)

    const add = async () => {
        setErrors([])
        try {
            await create.mutateAsync({ ...draft, name: draft.name.trim() })
            setDraft(EMPTY)
        } catch (error) {
            setErrors(documentErrorCodes(error))
        }
    }

    return (
        <div className="rounded-lg border border-gray-200 dark:border-border bg-white dark:bg-card shadow-xs">
            <div className="flex items-center gap-2 px-4 py-3 border-b border-border">
                <Tags className="h-4 w-4 text-primary" />
                <h2 className="text-sm font-semibold">{t("documents.setup.fieldsTitle", "Fields")}</h2>
            </div>
            <div className="p-4 space-y-3 text-xs">
                <p className="text-muted-foreground">
                    {t("documents.setup.fieldsIntro", "Name the boxes in your PDF forms with these names, in your own words. Each name is linked to a value from the app, for example “Käufer Name” → Buyer: Name.")}
                </p>
                {fieldsQuery.isLoading ? (
                    <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
                ) : (
                    <div className="overflow-x-auto">
                        <table className="w-full">
                            <thead>
                                <tr className="border-b border-border bg-muted/50 text-left text-[10px] uppercase text-muted-foreground">
                                    <th className="px-2 py-1.5 font-medium">{t("documents.setup.fieldName", "Field name")}</th>
                                    <th className="px-2 py-1.5 font-medium">{t("documents.setup.linkedTo", "Linked to")}</th>
                                    <th className="px-2 py-1.5 font-medium">{t("documents.setup.formatOrTexts", "Format or texts")}</th>
                                    <th className="px-2 py-1.5 font-medium">{t("documents.setup.usedIn", "Used in")}</th>
                                    <th className="px-2 py-1.5" />
                                </tr>
                            </thead>
                            <tbody className="divide-y divide-border">
                                {fields.length === 0 && (
                                    <tr><td colSpan={5} className="px-2 py-3 text-muted-foreground">{t("documents.setup.noFields", "No fields yet.")}</td></tr>
                                )}
                                {fields.map((field) => (
                                    <FieldRow key={field.id} field={field} sources={sources} usedIn={usedIn(field.name)} />
                                ))}
                                {/* New field */}
                                <tr className="align-top bg-muted/20">
                                    <td className="px-2 py-1.5">
                                        <input className={inputClass} value={draft.name} maxLength={200}
                                            placeholder={t("documents.setup.newFieldPlaceholder", "New field, e.g. Käufer Name")}
                                            aria-label={t("documents.setup.fieldName", "Field name")}
                                            onChange={(e) => setDraft((d) => ({ ...d, name: e.target.value }))} />
                                    </td>
                                    <td className="px-2 py-1.5">
                                        <SourceSelect sources={sources} value={draft.source} ariaLabel={t("documents.setup.linkedTo", "Linked to")}
                                            onChange={(next) => setDraft((d) => ({ ...d, source: next, format: "", case_texts: {}, fixed_text: "" }))} />
                                    </td>
                                    <td className="px-2 py-1.5">
                                        <FieldExtras value={draft} source={sources.find((s) => s.key === draft.source)}
                                            onChange={(patch) => setDraft((d) => ({ ...d, ...patch }))} />
                                    </td>
                                    <td className="px-2 py-1.5" />
                                    <td className="px-2 py-1.5">
                                        <Button type="button" size="sm" className="h-7 px-2 text-[11px] gap-1"
                                            disabled={!draft.name.trim() || !draft.source || create.isPending} onClick={add}>
                                            <Plus className="h-3 w-3" /> {t("common.add", "Add")}
                                        </Button>
                                    </td>
                                </tr>
                            </tbody>
                        </table>
                    </div>
                )}
                <ErrorList codes={errors} />
            </div>
        </div>
    )
}
