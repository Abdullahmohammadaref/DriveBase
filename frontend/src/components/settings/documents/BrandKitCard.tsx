import { useRef, useState } from "react"
import { useTranslation } from "react-i18next"
import { CheckCircle2, Download, FileUp, Loader2, Palette, Save, Trash2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { useAuth } from "@/lib/auth"
import {
    documentErrorCodes, downloadBrandKitLetterhead, useBrandKit, useDeleteBrandKitLetterhead,
    useUpdateBrandKit, useUploadBrandKitLetterhead,
} from "@/hooks/useDocumentSetup"
import type { BrandKitPayload } from "@/types/documentSetup"
import { ErrorList } from "./shared"
import { inputClass, labelClass } from "./styles"

export default function BrandKitCard() {
    const { t } = useTranslation()
    const { user } = useAuth()
    const canSee = Boolean(user?.is_manager || user?.is_superuser)
    const kitQuery = useBrandKit(canSee)
    const updateKit = useUpdateBrandKit()
    const uploadLetterhead = useUploadBrandKitLetterhead()
    const deleteLetterhead = useDeleteBrandKitLetterhead()

    const [form, setForm] = useState<BrandKitPayload>({
        accent_color: "#1E293B",
        footer_text: "",
        use_physical_stationery: false,
    })
    const [loadedAt, setLoadedAt] = useState<string | null | undefined>(undefined)
    const [errors, setErrors] = useState<string[]>([])
    const [notice, setNotice] = useState<string | null>(null)
    const fileInput = useRef<HTMLInputElement>(null)

    if (!canSee) return null

    const kit = kitQuery.data
    if (kit && loadedAt !== (kit.updated_at ?? "default")) {
        setLoadedAt(kit.updated_at ?? "default")
        setForm({
            accent_color: kit.accent_color || "#1E293B",
            footer_text: kit.footer_text || "",
            use_physical_stationery: Boolean(kit.use_physical_stationery),
        })
    }

    const busy = updateKit.isPending || uploadLetterhead.isPending || deleteLetterhead.isPending

    const run = async (action: () => Promise<unknown>, success: string) => {
        setErrors([])
        setNotice(null)
        try {
            await action()
            setNotice(success)
        } catch (error) {
            setErrors(documentErrorCodes(error))
        }
    }

    const onChooseLetterhead = (file: File | undefined) => {
        if (!file) return
        run(
            () => uploadLetterhead.mutateAsync(file),
            t("documents.brandKit.letterheadUploaded", "Letterhead uploaded."),
        )
        if (fileInput.current) fileInput.current.value = ""
    }

    return (
        <div className="rounded-lg border border-gray-200 dark:border-border bg-white dark:bg-card shadow-xs">
            <div className="flex items-center gap-2 px-4 py-3 border-b border-border">
                <Palette className="h-4 w-4 text-primary" />
                <h2 className="text-sm font-semibold">{t("documents.brandKit.title", "Invoice Brand Kit")}</h2>
            </div>
            <div className="p-4 space-y-4 text-xs">
                <p className="text-muted-foreground">
                    {t("documents.brandKit.intro", "Styles your shared Brand-Kit invoice (colors, footer, and optional letterhead). Tax rates and ZUGFeRD e-invoice data always match automatically.")}
                </p>

                <ErrorList codes={errors} />
                {notice && (
                    <p className="flex items-center gap-1.5 rounded-md border border-emerald-200 bg-emerald-50/60 dark:bg-emerald-950/30 px-3 py-2 text-[#318d6c]">
                        <CheckCircle2 className="h-3.5 w-3.5" /> {notice}
                    </p>
                )}

                {kitQuery.isLoading ? (
                    <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
                ) : (
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                        <div className="space-y-3">
                            <div>
                                <label className={labelClass}>{t("documents.brandKit.accentColor", "Accent color")}</label>
                                <div className="flex items-center gap-2">
                                    <input
                                        type="color"
                                        aria-label={t("documents.brandKit.accentColor", "Accent color")}
                                        value={/^#[0-9A-Fa-f]{6}$/.test(form.accent_color) ? form.accent_color : "#1E293B"}
                                        onChange={(e) => setForm((f) => ({ ...f, accent_color: e.target.value.toUpperCase() }))}
                                        className="h-8 w-12 cursor-pointer rounded border border-border bg-transparent p-0.5"
                                    />
                                    <input
                                        type="text"
                                        maxLength={7}
                                        value={form.accent_color}
                                        onChange={(e) => setForm((f) => ({ ...f, accent_color: e.target.value }))}
                                        className={`${inputClass} max-w-[8rem] font-mono`}
                                    />
                                </div>
                            </div>

                            <div>
                                <label className={labelClass}>{t("documents.brandKit.footerText", "Custom footer lines (optional)")}</label>
                                <textarea
                                    rows={3}
                                    value={form.footer_text}
                                    onChange={(e) => setForm((f) => ({ ...f, footer_text: e.target.value }))}
                                    placeholder={t("documents.brandKit.footerPlaceholder", "Leave empty to use your business address, tax IDs and bank details automatically.")}
                                    className={`${inputClass} h-auto py-1.5`}
                                />
                            </div>

                            <label className="flex items-start gap-2 cursor-pointer">
                                <input
                                    type="checkbox"
                                    checked={form.use_physical_stationery}
                                    onChange={(e) => setForm((f) => ({ ...f, use_physical_stationery: e.target.checked }))}
                                    className="mt-0.5 h-4 w-4 rounded border-border text-primary"
                                />
                                <span>
                                    <span className="font-medium block">
                                        {t("documents.brandKit.physicalStationery", "Printing on physical pre-printed stationery")}
                                    </span>
                                    <span className="text-muted-foreground">
                                        {t("documents.brandKit.physicalStationeryHint", "Hides the header logo and footer on normal invoice prints; ZUGFeRD e-invoices still include full seller details.")}
                                    </span>
                                </span>
                            </label>

                            <Button
                                type="button"
                                size="sm"
                                className="h-7 text-xs gap-1.5"
                                disabled={busy}
                                onClick={() => run(
                                    () => updateKit.mutateAsync(form),
                                    t("documents.setup.saved", "Saved."),
                                )}
                            >
                                <Save className="h-3.5 w-3.5" /> {t("documents.setup.saveSettings", "Save settings")}
                            </Button>
                        </div>

                        <div className="space-y-3">
                            <div>
                                <label className={labelClass}>{t("documents.brandKit.letterhead", "Digital letterhead (PDF, PNG or JPEG, max 5 MB)")}</label>
                                <p className="text-muted-foreground mb-2">
                                    {t("documents.brandKit.letterheadHint", "Used behind your Brand-Kit invoice pages. Image letterheads (PNG/JPEG) also work on strict ZUGFeRD e-invoices.")}
                                </p>
                                {kit?.has_letterhead ? (
                                    <div className="flex flex-wrap items-center gap-2 rounded-md border border-border px-3 py-2 mb-2">
                                        <span className="font-medium truncate max-w-[14rem]">{kit.letterhead_file_name}</span>
                                        <span className="ms-auto flex gap-1">
                                            <Button
                                                type="button"
                                                variant="ghost"
                                                size="sm"
                                                className="h-6 px-2 text-[11px] gap-1"
                                                onClick={() => downloadBrandKitLetterhead(kit.letterhead_file_name)}
                                            >
                                                <Download className="h-3 w-3" /> {t("common.download", "Download")}
                                            </Button>
                                            <Button
                                                type="button"
                                                variant="ghost"
                                                size="sm"
                                                className="h-6 px-2 text-[11px] gap-1 text-destructive"
                                                disabled={busy}
                                                onClick={() => run(
                                                    () => deleteLetterhead.mutateAsync(),
                                                    t("documents.brandKit.letterheadRemoved", "Letterhead removed."),
                                                )}
                                            >
                                                <Trash2 className="h-3 w-3" /> {t("common.delete", "Delete")}
                                            </Button>
                                        </span>
                                    </div>
                                ) : (
                                    <p className="text-muted-foreground mb-2">
                                        {t("documents.brandKit.noLetterhead", "No custom letterhead uploaded.")}
                                    </p>
                                )}
                                <input
                                    ref={fileInput}
                                    type="file"
                                    accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg"
                                    className="hidden"
                                    onChange={(e) => onChooseLetterhead(e.target.files?.[0])}
                                />
                                <Button
                                    type="button"
                                    variant="outline"
                                    size="sm"
                                    className="h-7 text-xs gap-1.5"
                                    disabled={busy}
                                    onClick={() => fileInput.current?.click()}
                                >
                                    {uploadLetterhead.isPending ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <FileUp className="h-3.5 w-3.5" />}
                                    {t("documents.brandKit.uploadLetterhead", "Upload letterhead")}
                                </Button>
                            </div>
                        </div>
                    </div>
                )}
            </div>
        </div>
    )
}
