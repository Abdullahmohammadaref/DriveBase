import { SUPPORTED_LOCALES, DEFAULT_LOCALE, type SupportedLocale } from "@/lib/i18n"

/**
 * Start page after login, for "/", for login pages while logged in and for unknown paths.
 * 26 Nov 2026: the vehicles page (was the dashboard), because the dealer works there most.
 */
export function getHomePath(businessSlug: string, locale?: string): string {
    const currentLocale = (locale && (SUPPORTED_LOCALES as readonly string[]).includes(locale))
        ? (locale as SupportedLocale)
        : DEFAULT_LOCALE
    return currentLocale === DEFAULT_LOCALE
        ? `/${businessSlug}/vehicles`
        : `/${businessSlug}/${currentLocale}/vehicles`
}
