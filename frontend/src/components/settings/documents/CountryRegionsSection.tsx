import { useState } from "react"
import { useTranslation } from "react-i18next"
import { ChevronDown, ChevronRight, Globe, Loader2 } from "lucide-react"
import { documentErrorCodes, useCountryRegions, useSetCountryRegion } from "@/hooks/useDocumentSetup"
import type { DocumentRegion } from "@/types/documents"
import { ErrorList } from "./shared"
import { inputClass } from "./styles"

/**
 * Where a car goes when sold to someone from each country (phase 4). The documents window
 * pre-selects this answer from the buyer's country. Without a mark the app guesses from the name.
 */
export function CountryRegionsSection() {
    const { t } = useTranslation()
    const [open, setOpen] = useState(false)
    const [filter, setFilter] = useState("")
    const [errors, setErrors] = useState<string[]>([])
    const countries = useCountryRegions(open)
    const setRegion = useSetCountryRegion()

    const regionName = (region: DocumentRegion | null) =>
        region ? t(`documents.region.${region}`, region) : t("documents.countries.unknown", "unknown")

    const rows = (countries.data ?? []).filter((row) => row.name.toLowerCase().includes(filter.trim().toLowerCase()))

    const change = async (name: string, value: string) => {
        setErrors([])
        try {
            await setRegion.mutateAsync({ name, region: (value || null) as DocumentRegion | null })
        } catch (error) {
            setErrors(documentErrorCodes(error))
        }
    }

    return (
        <div className="border-t border-border pt-3 space-y-2">
            <button type="button" onClick={() => setOpen((v) => !v)}
                className="flex items-center gap-1.5 font-semibold hover:text-primary" aria-expanded={open}>
                {open ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5 rtl:rotate-180" />}
                <Globe className="h-3.5 w-3.5 text-primary" />
                {t("documents.countries.title", "Where the car goes, by country")}
            </button>
            {open && (
                <>
                    <p className="text-muted-foreground">
                        {t("documents.countries.intro", "The documents window suggests the answer from the buyer's country. Countries without a mark are guessed from their name.")}
                    </p>
                    <input className={`${inputClass} max-w-xs`} value={filter} onChange={(e) => setFilter(e.target.value)}
                        placeholder={t("documents.countries.filter", "Find a country…")}
                        aria-label={t("documents.countries.filter", "Find a country…")} />
                    <ErrorList codes={errors} />
                    {countries.isLoading ? (
                        <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
                    ) : (
                        <div className="max-h-72 overflow-y-auto rounded-md border border-border">
                            <table className="w-full">
                                <tbody className="divide-y divide-border">
                                    {rows.map((row) => (
                                        <tr key={row.name}>
                                            <td className="px-3 py-1">{row.name}</td>
                                            <td className="px-3 py-1 w-64">
                                                <select className={inputClass} value={row.region ?? ""}
                                                    aria-label={t("documents.countries.regionFor", "Where the car goes for {{country}}", { country: row.name })}
                                                    onChange={(e) => change(row.name, e.target.value)}>
                                                    <option value="">
                                                        {t("documents.countries.automatic", "Automatic ({{guess}})", { guess: regionName(row.guess) })}
                                                    </option>
                                                    <option value="germany">{t("documents.region.germany", "Germany")}</option>
                                                    <option value="eu">{t("documents.region.eu", "Other EU country")}</option>
                                                    <option value="outside_eu">{t("documents.region.outside_eu", "Outside the EU")}</option>
                                                </select>
                                            </td>
                                        </tr>
                                    ))}
                                    {rows.length === 0 && (
                                        <tr><td className="px-3 py-2 text-muted-foreground">{t("documents.countries.none", "No countries found.")}</td></tr>
                                    )}
                                </tbody>
                            </table>
                        </div>
                    )}
                </>
            )}
        </div>
    )
}
