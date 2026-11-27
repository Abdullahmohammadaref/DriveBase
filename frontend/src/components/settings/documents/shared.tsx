import { useTranslation } from "react-i18next"
import { AlertCircle } from "lucide-react"
import type { DocumentSource } from "@/types/documentSetup"
import { inputClass } from "./styles"

/** The app's fixed list of values as a dropdown, grouped (dealer, buyer, car, ...). */
export function SourceSelect({
    value,
    onChange,
    sources,
    placeholder,
    className,
    ariaLabel,
}: {
    value: string
    onChange: (value: string) => void
    sources: DocumentSource[]
    placeholder?: string
    className?: string
    ariaLabel?: string
}) {
    const { t } = useTranslation()
    const groups: string[] = []
    for (const source of sources) {
        if (!groups.includes(source.group)) groups.push(source.group)
    }
    return (
        <select
            value={value}
            onChange={(e) => onChange(e.target.value)}
            className={className ?? inputClass}
            aria-label={ariaLabel}
        >
            <option value="">{placeholder ?? t("documents.setup.chooseValue", "Choose a value…")}</option>
            {groups.map((group) => (
                <optgroup key={group} label={t(`documents.groups.${group}`, group)}>
                    {sources.filter((s) => s.group === group).map((s) => (
                        <option key={s.key} value={s.key}>{t(`documents.sources.${s.key}`, s.key)}</option>
                    ))}
                </optgroup>
            ))}
        </select>
    )
}

/** Error codes from the server, in the user's language. */
export function ErrorList({ codes }: { codes: string[] }) {
    const { t } = useTranslation()
    if (codes.length === 0) return null
    return (
        <div className="rounded-md border border-rose-200 dark:border-rose-900 bg-rose-50/60 dark:bg-rose-950/30 px-3 py-2 text-xs text-[#d23a69] dark:text-rose-300 space-y-0.5">
            {codes.map((code) => (
                <p key={code} className="flex items-start gap-1.5">
                    <AlertCircle className="h-3.5 w-3.5 mt-0.5 flex-shrink-0" />
                    <span>{t(`documents.errors.${code}`, t("documents.errors.unknown"))}</span>
                </p>
            ))}
        </div>
    )
}
