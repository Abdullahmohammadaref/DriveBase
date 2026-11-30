import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import api from "@/lib/api"
import type {
    BrandKitPayload,
    BrandKitSettings,
    CountryRegionRow,
    PlacedBox,
    DocumentButtonPayload,
    DocumentButtonSetupItem,
    DocumentFieldItem,
    DocumentFieldPayload,
    DocumentSource,
    DocumentTemplateItem,
    DocumentTemplatePayload,
    TemplateCheckResult,
    TemplatePreviewOptions,
} from "@/types/documentSetup"

export const documentSetupKeys = {
    all: ["document-setup"] as const,
    templates: ["document-setup", "templates"] as const,
    fields: ["document-setup", "fields"] as const,
    buttons: ["document-setup", "buttons"] as const,
    sources: ["document-setup", "sources"] as const,
    brandKit: ["document-setup", "brand-kit"] as const,
    check: (id: number, options: TemplatePreviewOptions) => ["document-setup", "check", id, options] as const,
}

export function useDocumentTemplates(enabled: boolean) {
    return useQuery({
        queryKey: documentSetupKeys.templates,
        queryFn: async (): Promise<DocumentTemplateItem[]> => (await api.get("/document-templates")).data,
        enabled,
    })
}

export function useDocumentFields(enabled: boolean) {
    return useQuery({
        queryKey: documentSetupKeys.fields,
        queryFn: async (): Promise<DocumentFieldItem[]> => (await api.get("/document-fields")).data,
        enabled,
    })
}

export function useDocumentButtons(enabled: boolean) {
    return useQuery({
        queryKey: documentSetupKeys.buttons,
        queryFn: async (): Promise<DocumentButtonSetupItem[]> => (await api.get("/document-buttons")).data,
        enabled,
    })
}

export function useDocumentSources(enabled: boolean) {
    return useQuery({
        queryKey: documentSetupKeys.sources,
        queryFn: async (): Promise<DocumentSource[]> => (await api.get("/document-fields/sources")).data,
        enabled,
        staleTime: Infinity,
    })
}

/** Boxes, unlinked boxes and values too long for their box, with the sample car. */
export function useTemplateCheck(id: number, options: TemplatePreviewOptions, enabled: boolean) {
    return useQuery({
        queryKey: documentSetupKeys.check(id, options),
        queryFn: async (): Promise<TemplateCheckResult> =>
            (await api.get(`/document-templates/${id}/check`, { params: options })).data,
        enabled,
    })
}

/** Every change to the setup can change what the documents window shows, so both are refreshed. */
function useRefresh() {
    const queryClient = useQueryClient()
    return () => {
        queryClient.invalidateQueries({ queryKey: documentSetupKeys.all })
        queryClient.invalidateQueries({ queryKey: ["vehicle-documents"] })
    }
}

export function useCreateTemplate() {
    const refresh = useRefresh()
    return useMutation({
        mutationFn: async (payload: DocumentTemplatePayload): Promise<DocumentTemplateItem> =>
            (await api.post("/document-templates", payload)).data,
        onSuccess: refresh,
    })
}

export function useUpdateTemplate() {
    const refresh = useRefresh()
    return useMutation({
        mutationFn: async ({ id, payload }: { id: number; payload: DocumentTemplatePayload }): Promise<DocumentTemplateItem> =>
            (await api.put(`/document-templates/${id}`, payload)).data,
        onSuccess: refresh,
    })
}

export function useDeleteTemplate() {
    const refresh = useRefresh()
    return useMutation({
        mutationFn: async (id: number) => (await api.delete(`/document-templates/${id}`)).data,
        onSuccess: refresh,
    })
}

export function useUploadTemplateFile() {
    const refresh = useRefresh()
    return useMutation({
        mutationFn: async ({ id, file }: { id: number; file: File }): Promise<DocumentTemplateItem> => {
            const body = new FormData()
            body.append("file", file)
            return (await api.post(`/document-templates/${id}/file`, body, {
                headers: { "Content-Type": "multipart/form-data" },
            })).data
        },
        onSuccess: refresh,
    })
}

export function useActivateTemplate() {
    const refresh = useRefresh()
    return useMutation({
        mutationFn: async ({ id, acceptedLegalAttestation }: { id: number; acceptedLegalAttestation?: boolean }): Promise<DocumentTemplateItem> =>
            (await api.post(
                `/document-templates/${id}/activate`,
                acceptedLegalAttestation ? { accepted_legal_attestation: true } : {},
            )).data,
        onSuccess: refresh,
    })
}

export function useRollbackTemplate() {
    const refresh = useRefresh()
    return useMutation({
        mutationFn: async ({ id, version }: { id: number; version: number }): Promise<DocumentTemplateItem> =>
            (await api.post(`/document-templates/${id}/rollback`, { version })).data,
        onSuccess: refresh,
    })
}

export function useCreateField() {
    const refresh = useRefresh()
    return useMutation({
        mutationFn: async (payload: DocumentFieldPayload): Promise<DocumentFieldItem> =>
            (await api.post("/document-fields", payload)).data,
        onSuccess: refresh,
    })
}

export function useUpdateField() {
    const refresh = useRefresh()
    return useMutation({
        mutationFn: async ({ id, payload }: { id: number; payload: DocumentFieldPayload }): Promise<DocumentFieldItem> =>
            (await api.put(`/document-fields/${id}`, payload)).data,
        onSuccess: refresh,
    })
}

export function useDeleteField() {
    const refresh = useRefresh()
    return useMutation({
        mutationFn: async (id: number) => (await api.delete(`/document-fields/${id}`)).data,
        onSuccess: refresh,
    })
}

export function useSaveButton() {
    const refresh = useRefresh()
    return useMutation({
        mutationFn: async ({ id, payload }: { id: number | null; payload: DocumentButtonPayload }): Promise<DocumentButtonSetupItem> =>
            id === null
                ? (await api.post("/document-buttons", payload)).data
                : (await api.put(`/document-buttons/${id}`, payload)).data,
        onSuccess: refresh,
    })
}

export function useDeleteButton() {
    const refresh = useRefresh()
    return useMutation({
        mutationFn: async (id: number) => (await api.delete(`/document-buttons/${id}`)).data,
        onSuccess: refresh,
    })
}

// Phase 4 ----------------------------------------------------------------------

/** Page sizes of the current PDF, [left, bottom, right, top] per page, for placing boxes. */
export function useTemplatePages(id: number, enabled: boolean) {
    return useQuery({
        queryKey: ["document-setup", "pages", id] as const,
        queryFn: async (): Promise<number[][]> => (await api.get(`/document-templates/${id}/pages`)).data.pages,
        enabled,
    })
}

/** The current PDF's bytes, to draw its pages. */
export async function fetchTemplateFile(id: number): Promise<ArrayBuffer> {
    const response = await api.get(`/document-templates/${id}/file`, { responseType: "arraybuffer" })
    return response.data as ArrayBuffer
}

export function useSavePlacedBoxes() {
    const refresh = useRefresh()
    return useMutation({
        mutationFn: async ({ id, boxes }: { id: number; boxes: PlacedBox[] }): Promise<DocumentTemplateItem> =>
            (await api.put(`/document-templates/${id}/boxes`, { boxes })).data,
        onSuccess: refresh,
    })
}

/** Administrator: the document takes over from the built-in one it replaces, or the reverse. */
export function useSwitchTemplate() {
    const refresh = useRefresh()
    return useMutation({
        mutationFn: async ({ id, back }: { id: number; back: boolean }): Promise<DocumentTemplateItem> =>
            (await api.post(`/document-templates/${id}/${back ? "switch-back" : "switch"}`)).data,
        onSuccess: refresh,
    })
}

export function useCountryRegions(enabled: boolean) {
    return useQuery({
        queryKey: ["document-setup", "countries"] as const,
        queryFn: async (): Promise<CountryRegionRow[]> => (await api.get("/document-countries")).data,
        enabled,
    })
}

export function useSetCountryRegion() {
    const refresh = useRefresh()
    return useMutation({
        mutationFn: async (payload: { name: string; region: CountryRegionRow["region"] }) =>
            (await api.put("/document-countries", payload)).data,
        onSuccess: refresh,
    })
}

export function templatePreviewPath(id: number, options: TemplatePreviewOptions, vehicle: number | null): string {
    const params = new URLSearchParams({ party: options.party, region: options.region, tax: options.tax })
    if (vehicle) params.set("vehicle", String(vehicle))
    return `/document-templates/${id}/preview?${params.toString()}`
}

/** Downloads an uploaded template file (managers only). */
export async function downloadTemplateFile(id: number, version: number, fileName: string): Promise<void> {
    const response = await api.get(`/document-templates/${id}/file`, { params: { version }, responseType: "blob" })
    const url = window.URL.createObjectURL(new Blob([response.data], { type: "application/pdf" }))
    const link = document.createElement("a")
    link.href = url
    link.download = fileName || `document_${id}_v${version}.pdf`
    document.body.appendChild(link)
    link.click()
    link.remove()
    setTimeout(() => window.URL.revokeObjectURL(url), 10000)
}

export function useBrandKit(enabled: boolean) {
    return useQuery({
        queryKey: documentSetupKeys.brandKit,
        queryFn: async (): Promise<BrandKitSettings> => (await api.get("/document-brand-kit")).data,
        enabled,
    })
}

export function useUpdateBrandKit() {
    const refresh = useRefresh()
    return useMutation({
        mutationFn: async (payload: BrandKitPayload): Promise<BrandKitSettings> =>
            (await api.put("/document-brand-kit", payload)).data,
        onSuccess: refresh,
    })
}

export function useUploadBrandKitLetterhead() {
    const refresh = useRefresh()
    return useMutation({
        mutationFn: async (file: File): Promise<BrandKitSettings> => {
            const body = new FormData()
            body.append("file", file)
            return (await api.post("/document-brand-kit/letterhead", body, {
                headers: { "Content-Type": "multipart/form-data" },
            })).data
        },
        onSuccess: refresh,
    })
}

export function useDeleteBrandKitLetterhead() {
    const refresh = useRefresh()
    return useMutation({
        mutationFn: async (): Promise<BrandKitSettings> =>
            (await api.delete("/document-brand-kit/letterhead")).data,
        onSuccess: refresh,
    })
}

export async function downloadBrandKitLetterhead(fileName: string): Promise<void> {
    const response = await api.get("/document-brand-kit/letterhead", { responseType: "blob" })
    const url = window.URL.createObjectURL(new Blob([response.data]))
    const link = document.createElement("a")
    link.href = url
    link.download = fileName || "letterhead"
    document.body.appendChild(link)
    link.click()
    link.remove()
    setTimeout(() => window.URL.revokeObjectURL(url), 10000)
}

/** Error codes from a failed request, translated on screen with documents.errors.<code>. */
export function documentErrorCodes(error: unknown): string[] {
    const response = (error as { response?: { status?: number; data?: unknown } }).response
    if (!response) return ["unknown"]
    if (response.status === 403) return ["forbidden"]
    if (response.status === 422) return ["invalid"]
    const data = response.data as { detail?: unknown; problems?: unknown } | undefined
    if (data && Array.isArray(data.problems) && data.problems.length > 0) {
        return data.problems.filter((p): p is string => typeof p === "string")
    }
    if (data && typeof data.detail === "string") return [data.detail]
    return ["unknown"]
}
