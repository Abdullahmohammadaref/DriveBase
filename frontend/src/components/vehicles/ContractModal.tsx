import { useState } from "react"
import { useTranslation } from "react-i18next"
import { useQueryClient } from "@tanstack/react-query"
import {
    FileText, Globe, ArrowLeft, Receipt, ClipboardList, FileSignature, AlertCircle, Loader2, History,
} from "lucide-react"
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Button } from "@/components/ui/button"
import type { VehicleListItem } from "@/types/vehicle"
import type {
    DocumentButtonGroup, DocumentRegion, DocumentSide, DocumentVersion, VehicleDocument, VehicleDocumentsResponse,
} from "@/types/documents"
import { resolvePdfUrl, type PdfEntry } from "@/lib/desktop/pdfHandler"
import { PdfPreviewModal } from "@/components/common/PdfPreviewModal"
import {
    missingOf, needsVersionChoice, useVehicleDocuments, vehicleDocumentKeys, vehicleDocumentPdfPath,
} from "@/hooks/useDocuments"

interface ContractModalProps {
    open: boolean
    onOpenChange: (open: boolean) => void
    vehicle: VehicleListItem | null
}

type ModalStep = "choose-type" | "region" | "buttons" | "version"

// Same look as before for the first dealer's three sale buttons; more buttons repeat the styles
const BUTTON_STYLES = [
    { Icon: FileSignature, icon: "text-green-500", hover: "hover:border-green-500 hover:bg-green-50 dark:hover:bg-green-950" },
    { Icon: Receipt, icon: "text-blue-500", hover: "hover:border-blue-500 hover:bg-blue-50 dark:hover:bg-blue-950" },
    { Icon: ClipboardList, icon: "text-purple-500", hover: "hover:border-purple-500 hover:bg-purple-50 dark:hover:bg-purple-950" },
]

const REGION_STYLES: Record<DocumentRegion, { icon: string; hover: string }> = {
    germany: { icon: "text-emerald-600", hover: "hover:border-emerald-600 hover:bg-emerald-50 dark:hover:bg-emerald-950" },
    eu: { icon: "text-primary", hover: "hover:border-primary hover:bg-primary/5" },
    outside_eu: { icon: "text-orange-500", hover: "hover:border-orange-500 hover:bg-orange-50 dark:hover:bg-orange-950" },
}

interface SideState {
    canStart: boolean
    noDocuments: boolean
    unavailable: boolean
    missing: string[]
    opensDirectly: boolean
}

function sideState(data: VehicleDocumentsResponse | undefined): SideState | null {
    if (!data) return null
    const docs = data.documents
    const canStart = docs.some((d) => d.can_generate) || (docs.length === 0 && data.needs_region)
    return {
        canStart,
        noDocuments: docs.length === 0 && !data.needs_region,
        unavailable: docs.length > 0 && docs.every((d) => !d.available),
        missing: canStart ? [] : missingOf(docs.filter((d) => d.available)),
        opensDirectly: !data.needs_region && data.buttons.length === 1 && !(data.prompt_fields && data.prompt_fields.length > 0),
    }
}

function MissingBox({ keys }: { keys: string[] }) {
    const { t } = useTranslation()
    if (keys.length === 0) return null
    return (
        <div className="mt-1 px-3 py-2 text-[11px] leading-relaxed text-amber-800 dark:text-amber-300 bg-amber-500/10 rounded-md border border-amber-500/20">
            <p className="font-semibold mb-1 flex items-center gap-1">
                <AlertCircle className="h-3.5 w-3.5 text-amber-600 dark:text-amber-400 flex-shrink-0" />
                <span>{t("contracts.toUnlockFillIn", "To unlock, fill in:")}</span>
            </p>
            <div className="space-y-0.5 ml-1 text-muted-foreground dark:text-gray-400">
                {keys.map((key) => (
                    <span key={key} className="block">• {t(`documents.sources.${key}`, key)}</span>
                ))}
            </div>
        </div>
    )
}

/**
 * "Generate Documents" window (dealer documents, phase 2, 27 Nov 2026).
 *
 * The buttons come from the business's own document list on the server
 * (/api/vehicles/{id}/documents). The region question shows only when one of the documents
 * depends on it, the "fill in first" list comes from the values each document uses, and when a
 * saved original exists but the layout or the car's data changed, the dealer chooses which version
 * to print. PDFs open in the same in-app preview window with tabs and the same Print button.
 */
export function ContractModal({
    open,
    onOpenChange,
    vehicle,
}: ContractModalProps) {
    const { t, i18n } = useTranslation()
    const queryClient = useQueryClient()
    const [step, setStep] = useState<ModalStep>("choose-type")
    const [side, setSide] = useState<DocumentSide | null>(null)
    const [region, setRegion] = useState<DocumentRegion | null>(null)
    const [pendingDocs, setPendingDocs] = useState<VehicleDocument[]>([])
    const [choices, setChoices] = useState<Record<number, DocumentVersion>>({})
    const [versionOrigin, setVersionOrigin] = useState<ModalStep>("choose-type")
    const [originStep, setOriginStep] = useState<ModalStep>("choose-type")
    const [promptValues, setPromptValues] = useState<Record<string, string | boolean>>({})
    const [previewOpen, setPreviewOpen] = useState(false)
    const [previewDocs, setPreviewDocs] = useState<PdfEntry[]>([])

    const vehicleId = vehicle?.internal_id ?? null
    const buyQuery = useVehicleDocuments(vehicleId, "buy", null, open)
    const saleQuery = useVehicleDocuments(vehicleId, "sale", null, open)
    const regionQuery = useVehicleDocuments(vehicleId, side ?? "sale", region, open && side !== null && region !== null)
    const baseQuery = side === "buy" ? buyQuery : saleQuery
    const activeQuery = region ? regionQuery : baseQuery
    const regionOptions: DocumentRegion[] = baseQuery.data?.region_options.length
        ? baseQuery.data.region_options
        : ["germany", "eu", "outside_eu"]

    const refreshDocuments = () => {
        if (vehicleId) queryClient.invalidateQueries({ queryKey: vehicleDocumentKeys.all(vehicleId) })
    }

    const resetSteps = () => {
        setStep("choose-type")
        setSide(null)
        setRegion(null)
        setPendingDocs([])
        setChoices({})
        setPromptValues({})
        setOriginStep("choose-type")
    }

    // Reset state when modal closes
    const handleOpenChange = (isOpen: boolean) => {
        if (!isOpen) {
            resetSteps()
            setPreviewOpen(false)
            refreshDocuments()
        }
        onOpenChange(isOpen)
    }

    const formatDate = (iso: string) =>
        new Intl.DateTimeFormat(i18n.language, { day: "2-digit", month: "2-digit", year: "numeric" }).format(new Date(iso))

    const regionLabel = (value: DocumentRegion, forSide: DocumentSide | null) => {
        if (forSide === "buy") return t(`documents.region.${value}`, value)
        if (value === "germany") return t("contracts.saleWithinGermany", "Sale within Germany")
        if (value === "eu") {
            return regionOptions.includes("germany")
                ? t("contracts.saleToOtherEuCountry", "Sale to another EU country")
                : t("contracts.saleToEuCountry", "Sale to EU Country")
        }
        return t("contracts.saleOutsideEu", "Sale Outside EU")
    }

    /** Opens the in-app preview with one tab per document. */
    const openDocuments = (
        docs: VehicleDocument[],
        fromStep: ModalStep,
        chosen: Record<number, DocumentVersion>,
        regionValue: DocumentRegion | null,
    ) => {
        if (!vehicleId) return
        const entries = docs.map((doc) => {
            // A saved original is printed unless "new" was chosen; without one, the first print is made and saved
            const version: DocumentVersion | null = doc.saved ? (chosen[doc.id] ?? "saved") : null
            const relevantPrompts: Record<string, string | boolean> = {}
            for (const pf of doc.prompt_fields ?? []) {
                if (pf.name in promptValues) relevantPrompts[pf.name] = promptValues[pf.name]
            }
            return {
                label: doc.name,
                url: resolvePdfUrl(vehicleDocumentPdfPath(vehicleId, doc.id, regionValue, version, relevantPrompts)),
            }
        })
        setPreviewDocs(entries)
        setOriginStep(fromStep)
        setPreviewOpen(true)
    }

    const pickButton = (button: DocumentButtonGroup, fromStep: ModalStep, regionValue: DocumentRegion | null) => {
        const changed = button.documents.filter(needsVersionChoice)
        if (changed.length > 0) {
            setPendingDocs(button.documents)
            setChoices(Object.fromEntries(changed.map((d) => [d.id, "saved" as DocumentVersion])))
            setVersionOrigin(fromStep)
            setStep("version")
            return
        }
        openDocuments(button.documents, fromStep, {}, regionValue)
    }

    const startSide = (chosenSide: DocumentSide) => {
        const data = chosenSide === "buy" ? buyQuery.data : saleQuery.data
        const state = sideState(data)
        if (!data || !state?.canStart) return
        setSide(chosenSide)
        setRegion(null)
        if (data.needs_region) {
            setStep("region")
        } else if (state.opensDirectly) {
            pickButton(data.buttons[0], "choose-type", null)
        } else {
            setStep("buttons")
        }
    }

    const handleSelectRegion = (value: DocumentRegion) => {
        setRegion(value)
        setStep("buttons")
    }

    const handlePreviewBack = () => {
        setPreviewOpen(false)
        refreshDocuments()
        setStep(originStep)
        if (originStep === "choose-type") resetSteps()
    }

    // Go back one step
    const handleBack = () => {
        if (step === "version") {
            setStep(versionOrigin)
            if (versionOrigin === "choose-type") resetSteps()
        } else if (step === "buttons") {
            if (baseQuery.data?.needs_region) {
                setStep("region")
                setRegion(null)
            } else {
                resetSteps()
            }
        } else if (step === "region") {
            resetSteps()
        }
    }

    if (!vehicle) return null

    const renderSideCard = (cardSide: DocumentSide) => {
        const query = cardSide === "buy" ? buyQuery : saleQuery
        const state = sideState(query.data)
        const isBuy = cardSide === "buy"
        let subtitle = t("contracts.loadingDocuments", "Loading documents…")
        if (query.isError) subtitle = t("contracts.documentsLoadFailed", "Documents could not be loaded")
        else if (state?.noDocuments) subtitle = t("contracts.noDocumentsSetUp", "No documents set up yet")
        else if (state?.unavailable) subtitle = t("contracts.notAvailableOnServer", "Not available on this server")
        else if (state?.canStart) {
            subtitle = state.opensDirectly ? t("contracts.opensPdf", "Opens PDF") : t("contracts.chooseOptions", "Choose options")
        } else if (state) subtitle = t("contracts.notAvailable", "Not available")

        return (
            <div className="flex flex-col gap-2">
                <Button
                    type="button"
                    variant="outline"
                    className={`w-full h-auto flex-col gap-2 p-4 ${isBuy
                        ? "hover:border-blue-500 hover:bg-blue-50 dark:hover:bg-blue-950"
                        : "hover:border-green-500 hover:bg-green-50 dark:hover:bg-green-950"}`}
                    onClick={(e) => {
                        e.preventDefault()
                        e.stopPropagation()
                        startSide(cardSide)
                    }}
                    disabled={!state?.canStart}
                >
                    {query.isLoading
                        ? <Loader2 className="h-8 w-8 animate-spin text-muted-foreground" />
                        : <FileText className={`h-8 w-8 ${isBuy ? "text-blue-500" : "text-green-500"}`} />}
                    <span className="font-medium">
                        {isBuy ? t("contracts.purchaseContract", "Purchase Contract") : t("contracts.saleDocuments", "Sale Documents")}
                    </span>
                    <span className="text-xs text-muted-foreground whitespace-normal">{subtitle}</span>
                </Button>
                {state && !state.canStart && <MissingBox keys={state.missing} />}
            </div>
        )
    }

    const renderButtons = () => {
        if (activeQuery.isLoading) {
            return (
                <div className="flex items-center gap-2 text-sm text-muted-foreground py-6 justify-center">
                    <Loader2 className="h-4 w-4 animate-spin" />
                    {t("contracts.loadingDocuments", "Loading documents…")}
                </div>
            )
        }
        if (activeQuery.isError) {
            return <p className="text-sm text-destructive">{t("contracts.documentsLoadFailed", "Documents could not be loaded")}</p>
        }
        const buttons = activeQuery.data?.buttons ?? []
        const promptFields = activeQuery.data?.prompt_fields ?? []
        if (buttons.length === 0) {
            return <p className="text-sm text-muted-foreground">{t("contracts.noDocumentsForChoice", "No documents for this choice")}</p>
        }
        return (
            <div className="space-y-3">
                {promptFields.length > 0 && (
                    <div className="rounded-md border border-border bg-muted/30 p-3 space-y-2.5">
                        <p className="text-xs font-medium text-foreground">
                            {t("documents.promptFields.heading", "Extra details for these documents (optional)")}
                        </p>
                        {promptFields.map((pf) => (
                            <div key={pf.name} className="space-y-1">
                                {pf.source === "prompt.bool" ? (
                                    <label className="flex items-center gap-2 text-xs cursor-pointer">
                                        <input
                                            type="checkbox"
                                            checked={Boolean(promptValues[pf.name])}
                                            onChange={(e) => setPromptValues((prev) => ({ ...prev, [pf.name]: e.target.checked }))}
                                            className="h-4 w-4 rounded border-border text-primary"
                                        />
                                        <span>{pf.name}</span>
                                    </label>
                                ) : (
                                    <>
                                        <label className="block text-xs font-medium text-muted-foreground">{pf.name}</label>
                                        <input
                                            type={pf.source === "prompt.date" ? "date" : "text"}
                                            value={typeof promptValues[pf.name] === "string" ? (promptValues[pf.name] as string) : ""}
                                            onChange={(e) => setPromptValues((prev) => ({ ...prev, [pf.name]: e.target.value }))}
                                            className="w-full rounded-md border border-border bg-background px-2.5 py-1.5 text-xs"
                                        />
                                    </>
                                )}
                            </div>
                        ))}
                    </div>
                )}
                {buttons.map((button, index) => {
                    const style = BUTTON_STYLES[index % BUTTON_STYLES.length]
                    const usable = button.documents.every((d) => d.can_generate)
                    const unavailable = button.documents.some((d) => !d.available)
                    const Icon = side === "buy" ? FileText : style.Icon
                    return (
                        <div key={`${button.id ?? "doc"}-${button.name}-${index}`} className="flex flex-col gap-1">
                            <Button
                                type="button"
                                variant="outline"
                                className={`w-full justify-start gap-3 h-auto p-3 ${style.hover}`}
                                onClick={(e) => {
                                    e.preventDefault()
                                    e.stopPropagation()
                                    pickButton(button, "buttons", region)
                                }}
                                disabled={!usable}
                            >
                                <Icon className={`h-6 w-6 flex-shrink-0 ${side === "buy" ? "text-blue-500" : style.icon}`} />
                                <div className="text-left">
                                    <span className="font-medium">{button.name}</span>
                                    <p className="text-xs text-muted-foreground">
                                        {usable
                                            ? t("contracts.generatesPdfs", { count: button.documents.length })
                                            : unavailable
                                                ? t("contracts.notAvailableOnServer", "Not available on this server")
                                                : t("contracts.notAvailable", "Not available")}
                                    </p>
                                </div>
                            </Button>
                            {!usable && !unavailable && <MissingBox keys={missingOf(button.documents)} />}
                        </div>
                    )
                })}
            </div>
        )
    }

    const versionMessage = (doc: VehicleDocument) => {
        const saved = doc.saved
        if (!saved) return ""
        const values = { name: doc.name, date: formatDate(saved.first_printed_at) }
        if (saved.layout_changed && saved.data_changed) return t("documents.savedCopy.bothChanged", values)
        if (saved.layout_changed) return t("documents.savedCopy.layoutChanged", values)
        return t("documents.savedCopy.dataChanged", values)
    }

    const newVersionLabel = (doc: VehicleDocument) => {
        if (doc.saved?.layout_changed && doc.saved.data_changed) return t("documents.savedCopy.printNewVersion", "Print new version")
        if (doc.saved?.layout_changed) return t("documents.savedCopy.printNewLayout", "Print with new layout")
        return t("documents.savedCopy.printCurrentData", "Print with current data")
    }

    const renderVersionChoice = () => {
        const changed = pendingDocs.filter(needsVersionChoice)
        const single = changed.length === 1
        const choose = (doc: VehicleDocument, version: DocumentVersion) => {
            const next = { ...choices, [doc.id]: version }
            setChoices(next)
            if (single) openDocuments(pendingDocs, versionOrigin, next, region)
        }
        return (
            <div className="space-y-3">
                <p className="text-sm text-muted-foreground">{t("documents.savedCopy.question", "Which version should be printed?")}</p>
                {changed.map((doc) => {
                    const choice = choices[doc.id] ?? "saved"
                    return (
                        <div key={doc.id} className="rounded-md border border-border p-3 space-y-2">
                            <p className="text-sm flex items-start gap-2">
                                <History className="h-4 w-4 mt-0.5 flex-shrink-0 text-amber-600" />
                                <span>{versionMessage(doc)}</span>
                            </p>
                            {doc.saved?.data_changed && (
                                <p className="text-xs text-amber-800 dark:text-amber-300 bg-amber-500/10 rounded px-2 py-1">
                                    {t("documents.savedCopy.oldDataNote", "The saved original shows the old data.")}
                                </p>
                            )}
                            <div className="grid grid-cols-2 gap-2">
                                <Button
                                    type="button"
                                    size="sm"
                                    variant={single || choice === "saved" ? "default" : "outline"}
                                    className="h-auto whitespace-normal py-2"
                                    onClick={() => choose(doc, "saved")}
                                >
                                    {t("documents.savedCopy.printSaved", "Print saved original")}
                                </Button>
                                <Button
                                    type="button"
                                    size="sm"
                                    variant={!single && choice === "new" ? "default" : "outline"}
                                    className="h-auto whitespace-normal py-2"
                                    onClick={() => choose(doc, "new")}
                                >
                                    {newVersionLabel(doc)}
                                </Button>
                            </div>
                        </div>
                    )
                })}
                {!single && (
                    <Button
                        type="button"
                        className="w-full"
                        onClick={() => openDocuments(pendingDocs, versionOrigin, choices, region)}
                    >
                        {t("documents.savedCopy.openDocuments", "Open documents")}
                    </Button>
                )}
            </div>
        )
    }

    return (
        <>
        <Dialog open={open && !previewOpen} onOpenChange={handleOpenChange}>
            <DialogContent className="sm:max-w-[450px]">
                <DialogHeader>
                    <DialogTitle className="flex items-center gap-2">
                        {step !== "choose-type" && (
                            <Button
                                type="button"
                                variant="ghost"
                                size="icon"
                                className="h-6 w-6 mr-1"
                                onClick={handleBack}
                                aria-label={t("common.back", "Back")}
                                title={t("common.back", "Back")}
                            >
                                <ArrowLeft className="h-4 w-4 rtl:rotate-180" />
                            </Button>
                        )}
                        <FileText className="h-5 w-5" />
                        {t("contracts.generateDocuments", "Generate Documents")}
                    </DialogTitle>
                </DialogHeader>

                <div className="mt-2">
                    {/* Vehicle Info */}
                    <p className="text-sm text-muted-foreground mb-4">
                        {t("contracts.vehicleHeader", "Vehicle: {{make}} {{model}} (ID: {{id}})", {
                            make: vehicle.make_name || "",
                            model: vehicle.model_name || "",
                            id: vehicle.internal_id,
                        })}
                    </p>

                    {/* Step 1: Choose Type (Buy vs Sale) */}
                    {step === "choose-type" && (
                        <div className="space-y-4">
                            <p className="text-sm text-muted-foreground">{t("contracts.selectDocumentType", "Select document type:")}</p>
                            <div className="grid grid-cols-2 gap-4 items-start">
                                {renderSideCard("buy")}
                                {renderSideCard("sale")}
                            </div>
                            {(buyQuery.isError || saleQuery.isError) && (
                                <Button type="button" variant="outline" size="sm" onClick={refreshDocuments}>
                                    {t("common.retry", "Retry")}
                                </Button>
                            )}
                        </div>
                    )}

                    {/* Step 2: Where the car goes (only when a document depends on it) */}
                    {step === "region" && (
                        <div className="space-y-4">
                            <p className="text-sm text-muted-foreground">
                                {side === "buy"
                                    ? t("contracts.selectRegion", "Where does the car go?")
                                    : t("contracts.selectSaleDestination", "Select the sale destination:")}
                            </p>
                            <div className={`grid gap-4 ${regionOptions.length === 3 ? "grid-cols-3" : "grid-cols-2"}`}>
                                {regionOptions.map((value) => {
                                    const suggested = baseQuery.data?.suggested_region === value
                                    return (
                                        <Button
                                            key={value}
                                            type="button"
                                            variant="outline"
                                            className={`h-auto flex-col gap-2 p-4 whitespace-normal ${REGION_STYLES[value].hover} ${suggested ? "border-2 border-primary ring-2 ring-primary/20" : ""}`}
                                            onClick={() => handleSelectRegion(value)}
                                            autoFocus={suggested}
                                        >
                                            <Globe className={`h-8 w-8 ${REGION_STYLES[value].icon}`} />
                                            <span className="font-medium text-center">{regionLabel(value, side)}</span>
                                            {suggested && (
                                                <span className="text-[10px] font-semibold uppercase tracking-wide text-primary">
                                                    {t("contracts.suggested", "Suggested")}
                                                </span>
                                            )}
                                        </Button>
                                    )
                                })}
                            </div>
                            {baseQuery.data?.suggested_region && baseQuery.data.suggested_from && (
                                <p className="text-xs text-muted-foreground">
                                    {t("contracts.suggestedFrom", "Suggested from the country of the buyer or seller: {{country}}. Please check.", {
                                        country: baseQuery.data.suggested_from,
                                    })}
                                </p>
                            )}
                        </div>
                    )}

                    {/* Step 3: The business's own buttons */}
                    {step === "buttons" && (
                        <div className="space-y-4">
                            <p className="text-sm text-muted-foreground">
                                {region ? `${regionLabel(region, side)} - ` : ""}
                                {t("contracts.selectDocumentType", "Select document:")}
                            </p>
                            {renderButtons()}
                        </div>
                    )}

                    {/* Step 4: Saved original or new version */}
                    {step === "version" && renderVersionChoice()}
                </div>
            </DialogContent>
        </Dialog>

        {/* Access-style In-App Document Previewer */}
        <PdfPreviewModal
            open={previewOpen}
            onOpenChange={(isOpen) => {
                setPreviewOpen(isOpen)
                if (!isOpen) {
                    resetSteps()
                    refreshDocuments()
                    onOpenChange(false)
                }
            }}
            onBack={handlePreviewBack}
            title={`${vehicle.make_name || ""} ${vehicle.model_name || ""} (ID: ${vehicle.internal_id})`}
            documents={previewDocs}
        />
        </>
    )
}
