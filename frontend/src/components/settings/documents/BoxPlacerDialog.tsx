import { useEffect, useRef, useState } from "react"
import type { PointerEvent as ReactPointerEvent } from "react"
import { useTranslation } from "react-i18next"
import { ChevronLeft, ChevronRight, Loader2, Save, Trash2 } from "lucide-react"
import * as pdfjs from "pdfjs-dist"
import type { PDFDocumentProxy, PDFPageProxy } from "pdfjs-dist"
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url"
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Button } from "@/components/ui/button"
import { documentErrorCodes, fetchTemplateFile, useSavePlacedBoxes } from "@/hooks/useDocumentSetup"
import type { DocumentTemplateItem, PlacedBox } from "@/types/documentSetup"
import { ErrorList } from "./shared"
import { inputClass, labelClass } from "./styles"

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl

type Viewport = ReturnType<PDFPageProxy["getViewport"]>
type PixelRect = { left: number; top: number; width: number; height: number }

const FONT_SIZES = [0, 8, 9, 10, 11, 12, 14]
const DISPLAY_WIDTH = 760

function toPixels(viewport: Viewport, rect: PlacedBox["rect"]): PixelRect {
    const [x1, y1, x2, y2] = viewport.convertToViewportRectangle(rect)
    return { left: Math.min(x1, x2), top: Math.min(y1, y2), width: Math.abs(x2 - x1), height: Math.abs(y2 - y1) }
}

function toPdf(viewport: Viewport, px: PixelRect): PlacedBox["rect"] {
    const [ax, ay] = viewport.convertToPdfPoint(px.left, px.top)
    const [bx, by] = viewport.convertToPdfPoint(px.left + px.width, px.top + px.height)
    const r = (v: number) => Math.round(v * 100) / 100
    return [r(Math.min(ax, bx)), r(Math.min(ay, by)), r(Math.max(ax, bx)), r(Math.max(ay, by))]
}

/**
 * Placing boxes on a dealer's PDF in the app (phase 4): draw a rectangle with the mouse on the
 * page, then give it a field name (the dealer's own words) and choose text or tick box. Saved
 * boxes are filled exactly like the boxes a PDF editor makes.
 */
export function BoxPlacerDialog({
    template,
    fieldNames,
    onClose,
}: {
    template: DocumentTemplateItem | null
    fieldNames: string[]
    onClose: () => void
}) {
    const { t } = useTranslation()
    const save = useSavePlacedBoxes()
    const canvasRef = useRef<HTMLCanvasElement>(null)
    const [pdf, setPdf] = useState<PDFDocumentProxy | null>(null)
    const [loadFailed, setLoadFailed] = useState(false)
    const [pageIndex, setPageIndex] = useState(0)
    const [viewport, setViewport] = useState<Viewport | null>(null)
    const [boxes, setBoxes] = useState<PlacedBox[]>([])
    const [loadedFor, setLoadedFor] = useState<number | null>(null)
    const [selected, setSelected] = useState<number | null>(null)
    const [drag, setDrag] = useState<{ x: number; y: number; rect: PixelRect } | null>(null)
    const [errors, setErrors] = useState<string[]>([])
    const [saved, setSaved] = useState(false)

    // Load the boxes of the opened document once (adjusted while rendering, not in an effect)
    if (template && loadedFor !== template.id) {
        setLoadedFor(template.id)
        setBoxes(template.placed_boxes.map((b) => ({ ...b })))
        setSelected(null)
        setPageIndex(0)
        setErrors([])
        setSaved(false)
        setPdf(null)
        setLoadFailed(false)
    }
    if (!template && loadedFor !== null) setLoadedFor(null)

    // Open the PDF (once per document, not on every refetch of its settings)
    const templateId = template?.id ?? null
    useEffect(() => {
        if (templateId === null) return
        let cancelled = false
        let document: PDFDocumentProxy | null = null
        fetchTemplateFile(templateId)
            .then((data) => pdfjs.getDocument({ data }).promise)
            .then((loaded) => {
                document = loaded
                if (!cancelled) setPdf(loaded)
            })
            .catch(() => { if (!cancelled) setLoadFailed(true) })
        return () => {
            cancelled = true
            document?.destroy()
        }
    }, [templateId])

    // Draw the current page
    useEffect(() => {
        if (!pdf || !canvasRef.current) return
        let cancelled = false
        let task: ReturnType<PDFPageProxy["render"]> | null = null
        pdf.getPage(pageIndex + 1).then((page) => {
            if (cancelled || !canvasRef.current) return
            const base = page.getViewport({ scale: 1 })
            const view = page.getViewport({ scale: DISPLAY_WIDTH / base.width })
            const canvas = canvasRef.current
            canvas.width = view.width
            canvas.height = view.height
            const context = canvas.getContext("2d")
            if (!context) return
            task = page.render({ canvasContext: context, viewport: view })
            task.promise.then(() => { if (!cancelled) setViewport(view) }).catch(() => undefined)
        })
        return () => {
            cancelled = true
            task?.cancel()
        }
    }, [pdf, pageIndex])

    const pointer = (event: ReactPointerEvent<HTMLDivElement>) => {
        const bounds = event.currentTarget.getBoundingClientRect()
        return { x: event.clientX - bounds.left, y: event.clientY - bounds.top }
    }

    const onDown = (event: ReactPointerEvent<HTMLDivElement>) => {
        if (event.target !== event.currentTarget) return // clicks on a box select it instead
        const { x, y } = pointer(event)
        event.currentTarget.setPointerCapture(event.pointerId)
        setDrag({ x, y, rect: { left: x, top: y, width: 0, height: 0 } })
        setSelected(null)
    }

    const onMove = (event: ReactPointerEvent<HTMLDivElement>) => {
        if (!drag) return
        const { x, y } = pointer(event)
        setDrag({ ...drag, rect: { left: Math.min(x, drag.x), top: Math.min(y, drag.y), width: Math.abs(x - drag.x), height: Math.abs(y - drag.y) } })
    }

    const onUp = () => {
        if (!drag || !viewport) return
        const { rect } = drag
        setDrag(null)
        if (rect.width < 8 || rect.height < 6) return
        const box: PlacedBox = {
            name: "", type: rect.width < 24 && rect.height < 24 ? "checkbox" : "text", page: pageIndex,
            rect: toPdf(viewport, rect), font_size: 0, multiline: rect.height > 30, align: 0,
        }
        setBoxes((list) => [...list, box])
        setSelected(boxes.length)
        setSaved(false)
    }

    const update = (index: number, patch: Partial<PlacedBox>) => {
        setBoxes((list) => list.map((b, i) => (i === index ? { ...b, ...patch } : b)))
        setSaved(false)
    }

    const remove = (index: number) => {
        setBoxes((list) => list.filter((_, i) => i !== index))
        setSelected(null)
        setSaved(false)
    }

    const submit = async () => {
        if (!template) return
        setErrors([])
        if (boxes.some((b) => !b.name.trim())) {
            setErrors(["box_without_name"])
            return
        }
        try {
            await save.mutateAsync({ id: template.id, boxes: boxes.map((b) => ({ ...b, name: b.name.trim() })) })
            setSaved(true)
        } catch (error) {
            setErrors(documentErrorCodes(error))
        }
    }

    const current = selected !== null ? boxes[selected] : null
    const pageCount = pdf?.numPages ?? 0

    return (
        <Dialog open={template !== null} onOpenChange={(isOpen) => { if (!isOpen) onClose() }}>
            <DialogContent className="sm:max-w-[1180px] max-h-[94vh] overflow-y-auto">
                <DialogHeader>
                    <DialogTitle className="text-base">
                        {t("documents.placer.title", "Place boxes")}{template ? ` – ${template.name}` : ""}
                    </DialogTitle>
                </DialogHeader>
                <div className="flex flex-col lg:flex-row gap-4 text-xs">
                    <div className="space-y-2">
                        <p className="text-muted-foreground">
                            {t("documents.placer.howTo", "Draw a box with the mouse where a value should go, then name it on the right. Click a box to change it.")}
                        </p>
                        {pageCount > 1 && (
                            <div className="flex items-center gap-2">
                                <Button type="button" variant="outline" size="icon" className="h-7 w-7" disabled={pageIndex === 0}
                                    onClick={() => { setPageIndex((p) => p - 1); setViewport(null) }} aria-label={t("common.previous", "Previous")}>
                                    <ChevronLeft className="h-4 w-4 rtl:rotate-180" />
                                </Button>
                                <span>{t("documents.placer.page", "Page {{current}} of {{total}}", { current: pageIndex + 1, total: pageCount })}</span>
                                <Button type="button" variant="outline" size="icon" className="h-7 w-7" disabled={pageIndex >= pageCount - 1}
                                    onClick={() => { setPageIndex((p) => p + 1); setViewport(null) }} aria-label={t("common.next", "Next")}>
                                    <ChevronRight className="h-4 w-4 rtl:rotate-180" />
                                </Button>
                            </div>
                        )}
                        <div className="relative border border-border shadow-sm bg-white" style={{ width: DISPLAY_WIDTH }} dir="ltr">
                            {!pdf && !loadFailed && (
                                <div className="flex h-96 items-center justify-center"><Loader2 className="h-6 w-6 animate-spin text-muted-foreground" /></div>
                            )}
                            {loadFailed && <p className="p-4 text-destructive">{t("documents.errors.unreadable", "The PDF cannot be read.")}</p>}
                            <canvas ref={canvasRef} className="block" />
                            {viewport && (
                                <div className="absolute inset-0 cursor-crosshair touch-none"
                                    onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp}>
                                    {boxes.map((box, index) => box.page === pageIndex && (
                                        <button key={index} type="button"
                                            className={`absolute border-2 text-[10px] leading-none text-left px-0.5 overflow-hidden ${index === selected
                                                ? "border-primary bg-primary/20 text-primary" : "border-blue-500 bg-blue-500/10 text-blue-700"}`}
                                            style={toPixels(viewport, box.rect)}
                                            onClick={() => setSelected(index)}
                                            aria-label={box.name || t("documents.placer.unnamed", "Box without a name")}>
                                            {box.name || "?"}
                                        </button>
                                    ))}
                                    {drag && <div className="absolute border-2 border-dashed border-primary bg-primary/10" style={drag.rect} />}
                                </div>
                            )}
                        </div>
                    </div>

                    <div className="flex-1 min-w-[16rem] space-y-3">
                        <ErrorList codes={errors} />
                        {saved && <p className="rounded-md bg-emerald-50/60 border border-emerald-200 px-3 py-2 text-[#318d6c]">
                            {t("documents.placer.saved", "Boxes saved. Link new box names to values, then activate the document again.")}</p>}
                        {current && selected !== null ? (
                            <div className="space-y-2 rounded-md border border-border p-3">
                                <label className="block">
                                    <span className={labelClass}>{t("documents.setup.boxName", "Box name")}</span>
                                    <input className={inputClass} value={current.name} list="placer-field-names" autoFocus maxLength={200}
                                        placeholder={t("documents.placer.namePlaceholder", "e.g. Käufer Name")}
                                        onChange={(e) => update(selected, { name: e.target.value })} />
                                </label>
                                <datalist id="placer-field-names">
                                    {fieldNames.map((name) => <option key={name} value={name} />)}
                                </datalist>
                                <label className="block">
                                    <span className={labelClass}>{t("documents.placer.kind", "Kind")}</span>
                                    <select className={inputClass} value={current.type}
                                        onChange={(e) => update(selected, { type: e.target.value as PlacedBox["type"] })}>
                                        <option value="text">{t("documents.placer.text", "Text")}</option>
                                        <option value="checkbox">{t("documents.placer.tick", "Tick box")}</option>
                                    </select>
                                </label>
                                {current.type === "text" && (
                                    <>
                                        <label className="block">
                                            <span className={labelClass}>{t("documents.placer.fontSize", "Font size")}</span>
                                            <select className={inputClass} value={current.font_size}
                                                onChange={(e) => update(selected, { font_size: Number(e.target.value) })}>
                                                {FONT_SIZES.map((size) => (
                                                    <option key={size} value={size}>
                                                        {size === 0 ? t("documents.placer.auto", "Auto (shrinks to fit)") : `${size} pt`}
                                                    </option>
                                                ))}
                                            </select>
                                        </label>
                                        <label className="block">
                                            <span className={labelClass}>{t("documents.placer.align", "Alignment")}</span>
                                            <select className={inputClass} value={current.align}
                                                onChange={(e) => update(selected, { align: Number(e.target.value) as PlacedBox["align"] })}>
                                                <option value={0}>{t("documents.placer.left", "Left")}</option>
                                                <option value={1}>{t("documents.placer.center", "Centre")}</option>
                                                <option value={2}>{t("documents.placer.right", "Right")}</option>
                                            </select>
                                        </label>
                                        <label className="flex items-center gap-2">
                                            <input type="checkbox" checked={current.multiline} className="h-4 w-4"
                                                onChange={(e) => update(selected, { multiline: e.target.checked })} />
                                            {t("documents.placer.multiline", "Several lines")}
                                        </label>
                                    </>
                                )}
                                <Button type="button" variant="ghost" size="sm" className="h-7 text-xs gap-1.5 text-destructive"
                                    onClick={() => remove(selected)}>
                                    <Trash2 className="h-3.5 w-3.5" /> {t("documents.placer.removeBox", "Remove box")}
                                </Button>
                            </div>
                        ) : (
                            <p className="text-muted-foreground">{t("documents.placer.noneSelected", "No box selected.")}</p>
                        )}
                        <p className="text-muted-foreground">
                            {t("documents.placer.count", "{{count}} boxes placed", { count: boxes.length })}
                        </p>
                        <Button type="button" size="sm" className="h-7 text-xs gap-1.5" onClick={submit} disabled={save.isPending}>
                            {save.isPending ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
                            {t("documents.placer.save", "Save boxes")}
                        </Button>
                    </div>
                </div>
            </DialogContent>
        </Dialog>
    )
}
