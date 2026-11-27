import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import api from "@/lib/api"
import type { EInvoiceStatus } from "@/types/einvoice"

export const eInvoiceKeys = {
    status: (vehicleInternalId: number) => ["e-invoices", vehicleInternalId] as const,
}

export function useEInvoiceStatus(vehicleInternalId: number) {
    return useQuery({
        queryKey: eInvoiceKeys.status(vehicleInternalId),
        queryFn: async (): Promise<EInvoiceStatus> => {
            const response = await api.get<EInvoiceStatus>(`/vehicles/${vehicleInternalId}/e-invoices`)
            return response.data
        },
    })
}

export function useIssueEInvoice(vehicleInternalId: number) {
    const queryClient = useQueryClient()
    return useMutation({
        mutationFn: async (): Promise<EInvoiceStatus> => {
            const response = await api.post<EInvoiceStatus>(`/vehicles/${vehicleInternalId}/e-invoices`, { confirmed: true })
            return response.data
        },
        onSuccess: (data) => queryClient.setQueryData(eInvoiceKeys.status(vehicleInternalId), data),
    })
}

export function useCancelEInvoice(vehicleInternalId: number) {
    const queryClient = useQueryClient()
    return useMutation({
        mutationFn: async ({ number, reason }: { number: string; reason: string }): Promise<EInvoiceStatus> => {
            const response = await api.post<EInvoiceStatus>(
                `/vehicles/${vehicleInternalId}/e-invoices/${encodeURIComponent(number)}/cancel`,
                { confirmed: true, reason },
            )
            return response.data
        },
        onSuccess: (data) => queryClient.setQueryData(eInvoiceKeys.status(vehicleInternalId), data),
    })
}

/** Problem codes from a failed request (400 with { problems: [...] }), or [] */
export function problemsFromError(error: unknown): string[] {
    if (typeof error === "object" && error !== null && "response" in error) {
        const data = (error as { response?: { data?: { problems?: unknown } } }).response?.data
        if (data && Array.isArray(data.problems)) return data.problems.filter((p): p is string => typeof p === "string")
    }
    return []
}

async function fetchPdf(path: string): Promise<Blob> {
    const response = await api.get(path, { responseType: "blob" })
    return new Blob([response.data], { type: "application/pdf" })
}

/** Opens the draft in a new tab. Throws with the server's problem codes if a draft is not possible. */
export async function openEInvoicePreview(vehicleInternalId: number): Promise<void> {
    try {
        const blob = await fetchPdf(`/vehicles/${vehicleInternalId}/e-invoices/preview`)
        const url = window.URL.createObjectURL(blob)
        window.open(url, "_blank")
        setTimeout(() => window.URL.revokeObjectURL(url), 10000)
    } catch (error) {
        // A blob error body has to be read as text to get the problem codes
        const data = (error as { response?: { data?: Blob } }).response?.data
        if (data instanceof Blob) {
            let parsed: { problems?: string[] } | null = null
            try {
                parsed = JSON.parse(await data.text()) as { problems?: string[] }
            } catch {
                parsed = null
            }
            if (parsed) throw Object.assign(new Error("preview failed"), { response: { data: parsed } })
        }
        throw error
    }
}

/** Downloads the stored file exactly as issued. */
export async function downloadEInvoice(vehicleInternalId: number, number: string, kind: string): Promise<void> {
    const blob = await fetchPdf(`/vehicles/${vehicleInternalId}/e-invoices/${encodeURIComponent(number)}/download`)
    const url = window.URL.createObjectURL(blob)
    const link = document.createElement("a")
    link.href = url
    link.download = `${kind === "cancellation" ? "Stornorechnung" : "E-Rechnung"}_${number}.pdf`
    document.body.appendChild(link)
    link.click()
    link.remove()
    setTimeout(() => window.URL.revokeObjectURL(url), 10000)
}
