import { useState, useCallback } from "react"
import { useTranslation } from "react-i18next"
import { History, ArrowUpDown, ChevronUp, ChevronDown, Car, FileText, Building2, User, Settings, List, Clock, ChevronLeft, ChevronRight, Bot } from "lucide-react"
import { Button } from "@/components/ui/button"
import {
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
} from "@/components/ui/table"
import {
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
} from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { StickyFooter } from "@/components/StickyFooter"
import { PerPageInput } from "@/components/PerPageInput"
import { PageInput } from "@/components/PageInput"
import { useActivityLogs, useActivityLogUsers, type ActivityLogFilters } from "@/hooks/useActivityLogs"
import { formatActivityLogDetails } from "@/lib/activityLogFormatter"

/**
 * Entity icon component
 */
function EntityIcon({ type }: { type: string }) {
    const className = "h-4 w-4"
    switch (type) {
        case "vehicle":
            return <Car className={className} />
        case "transaction":
            return <FileText className={className} />
        case "legal_entity":
            return <Building2 className={className} />
        case "user":
            return <User className={className} />
        case "business_settings":
            return <Settings className={className} />
        default:
            return <List className={className} />
    }
}

/**
 * Action badge with appropriate color
 */
function ActionBadge({ action, display }: { action: string; display: string }) {
    const { t } = useTranslation()
    const colorMap: Record<string, string> = {
        create: "bg-green-50 text-green-700 dark:bg-green-500/10 dark:text-green-400",
        update: "bg-blue-50 text-blue-700 dark:bg-blue-500/10 dark:text-blue-400",
        delete: "bg-red-50 text-red-700 dark:bg-red-500/10 dark:text-red-400",
        status_change: "bg-yellow-50 text-yellow-700 dark:bg-yellow-500/10 dark:text-yellow-400",
    }

    return (
        <Badge variant="secondary" className={colorMap[action] || ""}>
            {t(`activityLogs.actions.${action}`, display || action)}
        </Badge>
    )
}

/**
 * Format timestamp to readable format
 */
function formatTimestamp(timestamp: string): string {
    const date = new Date(timestamp)
    return date.toLocaleString()
}

/**
 * Activity Logs page - full history of user actions
 */
/** Sort arrow in a column header (27 Nov 2026: moved out of the page so it is not re-created on every render). */
function SortIndicator({ column, sort, order }: { column: string; sort?: string; order?: string }) {
    if (sort !== column) {
        return <ArrowUpDown className="ml-1 h-3 w-3 opacity-40" />
    }
    return order === "asc"
        ? <ChevronUp className="ml-1 h-3 w-3" />
        : <ChevronDown className="ml-1 h-3 w-3" />
}

export function ActivityLogsPage() {
    const { t, i18n } = useTranslation()

    // Filter state
    const [filters, setFilters] = useState<ActivityLogFilters>({
        page: 1,
        per_page: 20,
        sort: "timestamp",
        order: "desc",
    })

    // Fetch activity logs and users for filter
    const { data, isLoading, isFetching } = useActivityLogs(filters)
    const { data: usersData } = useActivityLogUsers()

    // Handle page change
    const handlePageChange = useCallback((page: number) => {
        setFilters((prev) => ({ ...prev, page }))
    }, [])

    const handlePerPageChange = useCallback((per_page: number) => {
        setFilters((prev) => ({ ...prev, per_page, page: 1 }))
    }, [])

    // Handle sort
    const handleSort = useCallback((column: string) => {
        setFilters((prev) => ({
            ...prev,
            sort: column,
            order: prev.sort === column && prev.order === "asc" ? "desc" : "asc",
            page: 1,
        }))
    }, [])

    // Handle filter changes
    const handleUserFilter = useCallback((value: string) => {
        setFilters((prev) => ({
            ...prev,
            user_id: value === "all" ? undefined : value,
            page: 1,
        }))
    }, [])

    const handleActionFilter = useCallback((value: string) => {
        setFilters((prev) => ({
            ...prev,
            action: value === "all" ? undefined : value,
            page: 1,
        }))
    }, [])

    const handleEntityFilter = useCallback((value: string) => {
        setFilters((prev) => ({
            ...prev,
            entity_type: value === "all" ? undefined : value,
            page: 1,
        }))
    }, [])

    // Check if any filters are active
    const hasActiveFilters = Boolean(
        filters.user_id !== undefined ||
        filters.action !== undefined ||
        filters.entity_type !== undefined
    )

    // Sort indicator helper
    return (
        <div className="space-y-3">
                {/* Page Header */}
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-gray-200 dark:border-border pb-2">
                    <div>
                        <h1 className="text-base font-semibold tracking-tight text-gray-900 dark:text-foreground flex items-center gap-1.5">
                            <History className="h-4 w-4" />
                            {t("activityLogs.title", "Activity Logs")}
                        </h1>
                    </div>
                </div>

                {/* Filters */}
                <div className="rounded-lg border border-gray-200 dark:border-border bg-white dark:bg-card p-2.5 shadow-xs">
                    <div className="flex flex-wrap items-center gap-2">
                        {/* User Filter */}
                        <div className="w-[150px]">
                            <Select value={filters.user_id?.toString() || "all"} onValueChange={handleUserFilter}>
                                <SelectTrigger className="h-8 text-xs">
                                    <SelectValue placeholder={t("activityLogs.allUsers", "All Users")} />
                                </SelectTrigger>
                                <SelectContent>
                                    <SelectItem value="all" className="text-xs">{t("activityLogs.allUsers", "All Users")}</SelectItem>
                                    {usersData?.users.map((user) => (
                                        <SelectItem key={user.id} value={user.id.toString()} className="text-xs">
                                            {user.name}
                                        </SelectItem>
                                    ))}
                                </SelectContent>
                            </Select>
                        </div>

                        {/* Action Filter */}
                        <div className="w-[150px]">
                            <Select value={filters.action || "all"} onValueChange={handleActionFilter}>
                                <SelectTrigger className="h-8 text-xs">
                                    <SelectValue placeholder={t("activityLogs.allActions", "All Actions")} />
                                </SelectTrigger>
                                <SelectContent>
                                    <SelectItem value="all" className="text-xs">{t("activityLogs.allActions", "All Actions")}</SelectItem>
                                    <SelectItem value="create" className="text-xs">{t("activityLogs.actions.create", "Create")}</SelectItem>
                                    <SelectItem value="update" className="text-xs">{t("activityLogs.actions.update", "Update")}</SelectItem>
                                    <SelectItem value="delete" className="text-xs">{t("activityLogs.actions.delete", "Delete")}</SelectItem>
                                    <SelectItem value="status_change" className="text-xs">{t("activityLogs.actions.status_change", "Status Change")}</SelectItem>
                                </SelectContent>
                            </Select>
                        </div>

                        {/* Entity Filter */}
                        <div className="w-[160px]">
                            <Select value={filters.entity_type || "all"} onValueChange={handleEntityFilter}>
                                <SelectTrigger className="h-8 text-xs">
                                    <SelectValue placeholder={t("activityLogs.allEntities", "All Entities")} />
                                </SelectTrigger>
                                <SelectContent>
                                    <SelectItem value="all" className="text-xs">{t("activityLogs.allEntities", "All Entities")}</SelectItem>
                                    <SelectItem value="vehicle" className="text-xs">{t("activityLogs.entities.vehicle", "Vehicle")}</SelectItem>
                                    <SelectItem value="transaction" className="text-xs">{t("activityLogs.entities.transaction", "Transaction")}</SelectItem>
                                    <SelectItem value="legal_entity" className="text-xs">{t("activityLogs.entities.legal_entity", "Legal Entity")}</SelectItem>
                                    <SelectItem value="user" className="text-xs">{t("activityLogs.entities.user", "User")}</SelectItem>
                                </SelectContent>
                            </Select>
                        </div>

                        {/* Clear Filters */}
                        {hasActiveFilters && (
                            <Button
                                variant="outline"
                                size="sm"
                                className="h-8 text-xs"
                                onClick={() => setFilters({ page: 1, per_page: 20, sort: "timestamp", order: "desc" })}
                            >
                                {t("common.clear", "Clear")}
                            </Button>
                        )}
                    </div>
                </div>

                {/* Table */}
                <div className="rounded-lg border border-gray-200 dark:border-border bg-white dark:bg-card overflow-hidden shadow-xs">
                    <Table>
                        <TableHeader>
                            <TableRow className="h-7 bg-gray-50/80 dark:bg-secondary hover:bg-gray-50/80 border-b border-gray-200 dark:border-border">
                                <TableHead className="w-[150px] h-7 px-3 py-0.5 text-[11px] font-semibold text-gray-600 dark:text-gray-300 uppercase tracking-wider">
                                    {t("activityLogs.user", "User")}
                                </TableHead>
                                <TableHead className="w-[120px] h-7 px-3 py-0.5 text-[11px] font-semibold text-gray-600 dark:text-gray-300 uppercase tracking-wider">
                                    {t("activityLogs.action", "Action")}
                                </TableHead>
                                <TableHead className="w-[140px] h-7 px-3 py-0.5 text-[11px] font-semibold text-gray-600 dark:text-gray-300 uppercase tracking-wider">
                                    {t("activityLogs.entity", "Entity")}
                                </TableHead>
                                <TableHead className="h-7 px-3 py-0.5 text-[11px] font-semibold text-gray-600 dark:text-gray-300 uppercase tracking-wider">
                                    {t("activityLogs.details", "Details")}
                                </TableHead>
                                <TableHead
                                    className="w-[180px] h-7 px-3 py-0.5 text-[11px] font-semibold text-gray-600 dark:text-gray-300 uppercase tracking-wider cursor-pointer hover:text-foreground"
                                    onClick={() => handleSort("timestamp")}
                                >
                                    <span className="flex items-center">
                                        {t("activityLogs.timestamp", "Timestamp")}
                                        <SortIndicator column="timestamp" sort={filters.sort} order={filters.order} />
                                    </span>
                                </TableHead>
                            </TableRow>
                        </TableHeader>
                        <TableBody>
                            {isLoading ? (
                                <TableRow>
                                    <TableCell colSpan={5} className="text-center py-8 text-muted-foreground">
                                        {t("common.loading", "Loading...")}
                                    </TableCell>
                                </TableRow>
                            ) : data?.items && data.items.length > 0 ? (
                                data.items.map((log) => (
                                    <TableRow key={log.id} className="h-8 hover:bg-gray-50/60 dark:hover:bg-muted/40 transition-colors border-b border-gray-100 dark:border-border last:border-b-0 text-xs">
                                        <TableCell className="px-3 py-1">
                                            {log.is_system || log.user_name === "System" || !log.user_id ? (
                                                <div className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-purple-50 dark:bg-purple-950/40 text-purple-700 dark:text-purple-300 border border-purple-200 dark:border-purple-800 text-[11px] font-medium">
                                                    <Bot className="h-3 w-3 text-purple-600 dark:text-purple-400" />
                                                    <span>{t("activityLogs.system", "System")}</span>
                                                </div>
                                            ) : (
                                                <div className="flex items-center gap-2">
                                                    <div className="flex h-6 w-6 items-center justify-center rounded-full bg-primary/10">
                                                        <User className="h-3 w-3 text-primary" />
                                                    </div>
                                                    <span className="font-medium text-foreground text-xs">
                                                        {log.user_name}
                                                    </span>
                                                </div>
                                            )}
                                        </TableCell>
                                        <TableCell className="px-3 py-1">
                                            <ActionBadge action={log.action} display={log.action_display} />
                                        </TableCell>
                                        <TableCell className="px-3 py-1">
                                            <div className="flex items-center gap-1.5 text-xs">
                                                <EntityIcon type={log.entity_type} />
                                                <span className="font-medium">
                                                    {log.entity_name || t(`activityLogs.entities.${log.entity_type}`, log.entity_type_display || log.entity_type)}
                                                </span>
                                            </div>
                                        </TableCell>
                                        <TableCell className="px-3 py-1 text-muted-foreground text-xs">
                                            {formatActivityLogDetails(log.details, i18n.language)}
                                        </TableCell>
                                        <TableCell className="px-3 py-1">
                                            <div className="flex items-center gap-1 text-muted-foreground text-xs font-mono">
                                                <Clock className="h-3 w-3" />
                                                {formatTimestamp(log.timestamp)}
                                            </div>
                                        </TableCell>
                                    </TableRow>
                                ))
                            ) : (
                                <TableRow>
                                    <TableCell colSpan={5} className="text-center py-8 text-muted-foreground text-xs">
                                        <History className="h-6 w-6 mx-auto mb-1.5 opacity-50" />
                                        {t("activityLogs.noLogs", "No activity logs found.")}
                                    </TableCell>
                                </TableRow>
                            )}
                        </TableBody>
                    </Table>
                </div>

            {/* Padding to prevent sticky footer overlap */}
            <div className="pb-24" />

            {/* Pagination Sticky Footer */}
            {data && (
                <StickyFooter>
                    <div className="flex items-center gap-1.5 text-xs text-muted-foreground font-medium">
                        {t("common.showing", "Showing")}
                        <PerPageInput
                            value={filters.per_page || 20}
                            onChange={handlePerPageChange}
                            total={data?.total}
                            label=""
                        />
                        {t("common.of", "of")} <span className="text-foreground">{data.total}</span> {t("activityLogs.title", "entries")}
                    </div>
                    <div className="flex items-center gap-2">
                        <Button
                            variant="outline"
                            size="sm"
                            className="h-7 text-xs"
                            disabled={data.page <= 1 || isFetching}
                            onClick={() => handlePageChange(data.page - 1)}
                        >
                            <ChevronLeft className="h-3.5 w-3.5 mr-1" />
                            {t("common.previous", "Previous")}
                        </Button>
                        <span className="text-xs text-muted-foreground px-2 font-medium flex items-center gap-1.5">
                            {t("common.page", "Page")}
                            <PageInput
                                currentPage={data.page}
                                totalPages={data.pages || 1}
                                onPageChange={handlePageChange}
                                disabled={isFetching}
                            />
                            {t("common.of", "of")} <span className="text-foreground">{data.pages || 1}</span>
                        </span>
                        <Button
                            variant="outline"
                            size="sm"
                            className="h-7 text-xs"
                            disabled={data.page >= data.pages || isFetching}
                            onClick={() => handlePageChange(data.page + 1)}
                        >
                            {t("common.next", "Next")}
                            <ChevronRight className="h-3.5 w-3.5 ml-1" />
                        </Button>
                    </div>
                </StickyFooter>
            )}

            {/* Loading overlay */}
            {isFetching && !isLoading && (
                <div className="fixed inset-0 z-50 flex items-center justify-center bg-background/50">
                    <div className="text-sm text-muted-foreground">{t("common.updating", "Updating...")}</div>
                </div>
            )}
        </div>
    )
}

export default ActivityLogsPage
