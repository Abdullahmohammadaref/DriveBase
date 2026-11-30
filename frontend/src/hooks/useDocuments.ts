import { useQuery } from "@tanstack/react-query"
import api from "@/lib/api"
import type {
    DocumentRegion,
    DocumentSide,
    DocumentVersion,
    VehicleDocument,
    VehicleDocumentsResponse,
} from "@/types/documents"

export const vehicleDocumentKeys = {
    all: (vehicleInternalId: number) => ["vehicle-documents", vehicleInternalId] as const,
    list: (vehicleInternalId: number, side: DocumentSide, region: DocumentRegion | null) =>
        ["vehicle-documents", vehicleInternalId, side, region ?? ""] as const,
}

/** The buttons and documents that match the car for one side (and the region answer, if given). */
export function useVehicleDocuments(
    vehicleInternalId: number | null | undefined,
    side: DocumentSide,
    region: DocumentRegion | null,
    enabled: boolean,
) {
    return useQuery({
        queryKey: vehicleDocumentKeys.list(vehicleInternalId ?? 0, side, region),
        queryFn: async (): Promise<VehicleDocumentsResponse> => {
            const params: Record<string, string> = { side }
            if (region) params.region = region
            const response = await api.get<VehicleDocumentsResponse>(
                `/vehicles/${vehicleInternalId}/documents`,
                { params },
            )
            return response.data
        },
        enabled: enabled && Boolean(vehicleInternalId),
        // Saved-copy state changes with every first print, so always ask the server again
        staleTime: 0,
        refetchOnMount: "always",
    })
}

/** Address of one document's PDF for the preview window. */
export function vehicleDocumentPdfPath(
    vehicleInternalId: number,
    documentId: number,
    region: DocumentRegion | null,
    version: DocumentVersion | null,
    prompts?: Record<string, string | boolean>,
): string {
    const params = new URLSearchParams()
    if (region) params.set("region", region)
    if (version) params.set("version", version)
    if (prompts && Object.keys(prompts).length > 0) params.set("prompts", JSON.stringify(prompts))
    const query = params.toString()
    return `/vehicles/${vehicleInternalId}/documents/${documentId}/pdf${query ? `?${query}` : ""}`
}

/** True when a saved original exists and the layout or the car's data changed since it was printed. */
export function needsVersionChoice(doc: VehicleDocument): boolean {
    return Boolean(doc.saved && (doc.saved.layout_changed || doc.saved.data_changed))
}

/** Missing values of several documents, each once, in order. */
export function missingOf(documents: VehicleDocument[]): string[] {
    const seen: string[] = []
    for (const doc of documents) {
        for (const key of doc.missing) {
            if (!seen.includes(key)) seen.push(key)
        }
    }
    return seen
}
