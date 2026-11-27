import { useState } from "react"
import { useTranslation } from "react-i18next"
import { ArrowDown, ArrowUp, Plus, Save, Trash2, X } from "lucide-react"
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Button } from "@/components/ui/button"
import { documentErrorCodes, useDeleteButton, useSaveButton } from "@/hooks/useDocumentSetup"
import type { DocumentSide } from "@/types/documents"
import type { DocumentButtonSetupItem, DocumentTemplateItem } from "@/types/documentSetup"
import { ErrorList } from "./shared"
import { inputClass, labelClass } from "./styles"

/**
 * A button is a named group of documents that come out in one click. One document can be in
 * several buttons; a button hides itself on a car when none of its documents match.
 */
export function DocumentButtonDialog({
    button,
    templates,
    onClose,
}: {
    /** the button to change, "new" for a new one, null when closed */
    button: DocumentButtonSetupItem | "new" | null
    templates: DocumentTemplateItem[]
    onClose: () => void
}) {
    const { t } = useTranslation()
    const save = useSaveButton()
    const remove = useDeleteButton()
    const [name, setName] = useState("")
    const [side, setSide] = useState<DocumentSide>("sale")
    const [order, setOrder] = useState(0)
    const [documentIds, setDocumentIds] = useState<number[]>([])
    const [adding, setAdding] = useState("")
    const [errors, setErrors] = useState<string[]>([])
    const [loadedFrom, setLoadedFrom] = useState<DocumentButtonSetupItem | "new" | null>(null)

    // Load the form when another button is opened (state adjusted while rendering, not in an effect)
    if (button !== loadedFrom) {
        setLoadedFrom(button)
        if (button !== null) {
            setErrors([])
            setAdding("")
            setName(button === "new" ? "" : button.name)
            setSide(button === "new" ? "sale" : button.side)
            setOrder(button === "new" ? 0 : button.sort_order)
            setDocumentIds(button === "new" ? [] : button.documents.map((d) => d.id))
        }
    }

    const sideTemplates = templates.filter((tpl) => tpl.side === side)
    const nameOf = (id: number) => templates.find((tpl) => tpl.id === id)?.name ?? `#${id}`
    const move = (index: number, delta: number) => setDocumentIds((ids) => {
        const next = [...ids]
        const target = index + delta
        if (target < 0 || target >= next.length) return ids
        ;[next[index], next[target]] = [next[target], next[index]]
        return next
    })

    const submit = async () => {
        setErrors([])
        try {
            await save.mutateAsync({
                id: button === "new" || button === null ? null : button.id,
                payload: { name: name.trim(), side, sort_order: order, document_ids: documentIds },
            })
            onClose()
        } catch (error) {
            setErrors(documentErrorCodes(error))
        }
    }

    const destroy = async () => {
        if (button === null || button === "new") return
        setErrors([])
        try {
            await remove.mutateAsync(button.id)
            onClose()
        } catch (error) {
            setErrors(documentErrorCodes(error))
        }
    }

    return (
        <Dialog open={button !== null} onOpenChange={(isOpen) => { if (!isOpen) onClose() }}>
            <DialogContent className="sm:max-w-lg">
                <DialogHeader>
                    <DialogTitle className="text-base">
                        {button === "new" ? t("documents.setup.newButton", "New button") : t("documents.setup.editButton", "Change button")}
                    </DialogTitle>
                </DialogHeader>
                <div className="space-y-3 text-xs">
                    <ErrorList codes={errors} />
                    <div className="grid grid-cols-4 gap-2.5">
                        <div className="col-span-2">
                            <label className={labelClass}>{t("documents.setup.name", "Name")}</label>
                            <input aria-label={t("documents.setup.name", "Name")} className={inputClass} value={name} maxLength={200} onChange={(e) => setName(e.target.value)} />
                        </div>
                        <div>
                            <label className={labelClass}>{t("documents.setup.usedOn", "Used on")}</label>
                            <select aria-label={t("documents.setup.usedOn", "Used on")} className={inputClass} value={side}
                                onChange={(e) => { setSide(e.target.value as DocumentSide); setDocumentIds([]) }}>
                                <option value="buy">{t("documents.side.buy", "Buy")}</option>
                                <option value="sale">{t("documents.side.sale", "Sale")}</option>
                            </select>
                        </div>
                        <div>
                            <label className={labelClass}>{t("documents.setup.order", "Order")}</label>
                            <input aria-label={t("documents.setup.order", "Order")} type="number" className={inputClass} value={order} onChange={(e) => setOrder(Number(e.target.value) || 0)} />
                        </div>
                    </div>

                    <div className="space-y-1.5">
                        <p className={labelClass}>{t("documents.setup.buttonDocuments", "Documents in this button, in order")}</p>
                        {documentIds.length === 0 && (
                            <p className="text-muted-foreground">{t("documents.setup.noDocumentsInButton", "No documents yet.")}</p>
                        )}
                        {documentIds.map((id, index) => (
                            <div key={id} className="flex items-center gap-1.5 rounded-md border border-border px-2 py-1">
                                <span className="text-muted-foreground w-4">{index + 1}.</span>
                                <span className="flex-1 truncate">{nameOf(id)}</span>
                                <Button type="button" variant="ghost" size="icon" className="h-6 w-6" disabled={index === 0}
                                    onClick={() => move(index, -1)} aria-label={t("documents.setup.moveUp", "Move up")}>
                                    <ArrowUp className="h-3 w-3" />
                                </Button>
                                <Button type="button" variant="ghost" size="icon" className="h-6 w-6" disabled={index === documentIds.length - 1}
                                    onClick={() => move(index, 1)} aria-label={t("documents.setup.moveDown", "Move down")}>
                                    <ArrowDown className="h-3 w-3" />
                                </Button>
                                <Button type="button" variant="ghost" size="icon" className="h-6 w-6"
                                    onClick={() => setDocumentIds((ids) => ids.filter((x) => x !== id))}
                                    aria-label={t("documents.setup.removeFromButton", "Remove from button")}>
                                    <X className="h-3 w-3" />
                                </Button>
                            </div>
                        ))}
                        <div className="flex gap-1.5">
                            <select className={inputClass} value={adding} onChange={(e) => setAdding(e.target.value)}
                                aria-label={t("documents.setup.addDocument", "Add a document")}>
                                <option value="">{t("documents.setup.addDocument", "Add a document")}</option>
                                {sideTemplates.filter((tpl) => !documentIds.includes(tpl.id)).map((tpl) => (
                                    <option key={tpl.id} value={tpl.id}>{tpl.name}</option>
                                ))}
                            </select>
                            <Button type="button" variant="outline" size="sm" className="h-8 text-xs gap-1 shrink-0" disabled={!adding}
                                onClick={() => { setDocumentIds((ids) => [...ids, Number(adding)]); setAdding("") }}>
                                <Plus className="h-3.5 w-3.5" /> {t("common.add", "Add")}
                            </Button>
                        </div>
                    </div>

                    <div className="flex items-center gap-2 pt-1">
                        <Button type="button" size="sm" className="h-7 text-xs gap-1.5" onClick={submit}
                            disabled={save.isPending || !name.trim()}>
                            <Save className="h-3.5 w-3.5" /> {t("common.save", "Save")}
                        </Button>
                        {button !== "new" && button !== null && (
                            <Button type="button" variant="ghost" size="sm" className="h-7 text-xs gap-1.5 text-destructive ms-auto"
                                onClick={destroy} disabled={remove.isPending}>
                                <Trash2 className="h-3.5 w-3.5" /> {t("common.delete", "Delete")}
                            </Button>
                        )}
                    </div>
                </div>
            </DialogContent>
        </Dialog>
    )
}
