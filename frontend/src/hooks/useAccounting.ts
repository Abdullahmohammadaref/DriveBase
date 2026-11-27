import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import api from "@/lib/api"
import type { CashBook, CashBookSettingsPayload, ExportFormat, Period } from "@/types/accounting"

export const accountingKeys = {
    cashBook: (period: Period) => ["accounting", "cash-book", period] as const,
}

export function useCashBook(period: Period) {
    return useQuery({
        queryKey: accountingKeys.cashBook(period),
        queryFn: async (): Promise<CashBook> => {
            const response = await api.get<CashBook>("/accounting/cash-book", { params: period })
            return response.data
        },
    })
}

export function useUpdateCashBookSettings(period: Period) {
    const queryClient = useQueryClient()
    return useMutation({
        mutationFn: async (payload: CashBookSettingsPayload): Promise<CashBook> => {
            const response = await api.put<CashBook>("/accounting/cash-book/settings", payload, { params: period })
            return response.data
        },
        onSuccess: (data) => {
            queryClient.setQueryData(accountingKeys.cashBook(period), data)
            queryClient.invalidateQueries({ queryKey: ["accounting", "cash-book"] })
        },
    })
}

function filenameFrom(disposition: string | undefined, fallback: string): string {
    const match = disposition?.match(/filename="?([^";]+)"?/)
    return match ? match[1] : fallback
}

/**
 * Fetch an export from /accounting/... : a PDF opens in a new tab, a CSV downloads.
 */
export async function openAccountingExport(
    path: string,
    params: Record<string, string>,
    format: ExportFormat,
): Promise<void> {
    const response = await api.get(`/accounting/${path}`, {
        params: { ...params, format },
        responseType: "blob",
    })
    const type = format === "pdf" ? "application/pdf" : "text/csv"
    const url = window.URL.createObjectURL(new Blob([response.data], { type }))
    if (format === "pdf") {
        window.open(url, "_blank")
    } else {
        const link = document.createElement("a")
        link.href = url
        link.download = filenameFrom(response.headers["content-disposition"] as string | undefined, `${path}.csv`)
        document.body.appendChild(link)
        link.click()
        link.remove()
    }
    // Keep the URL alive long enough for the new tab or the download to read it
    setTimeout(() => window.URL.revokeObjectURL(url), 10000)
}
