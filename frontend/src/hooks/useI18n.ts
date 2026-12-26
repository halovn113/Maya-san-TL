/**
 * i18n — lightweight internationalization for the app UI.
 * Languages: en, vi, zh, ja, ko (extensible via src/locales/*.json)
 */

import { create } from 'zustand'
import en from '../locales/en.json'

const SUPPORTED: Record<string, string> = {
  en: 'English', vi: 'Tiếng Việt', zh: '简体中文', ja: '日本語', ko: '한국어',
}

const localeLoaders: Record<string, () => Promise<Record<string, string>>> = {
  en: async () => en as Record<string, string>,
  vi: async () => (await import('../locales/vi.json')).default,
  zh: async () => (await import('../locales/zh.json')).default,
  ja: async () => (await import('../locales/ja.json')).default,
  ko: async () => (await import('../locales/ko.json')).default,
}

const getSavedLang = (): string => {
  const saved = typeof localStorage !== 'undefined' ? localStorage.getItem('novelflow-lang') : null
  if (saved && saved in localeLoaders) return saved
  const nav = (typeof navigator !== 'undefined' && navigator.language) || 'en'
  const short = nav.split('-')[0]
  return short in localeLoaders ? short : 'en'
}

const savedLang = getSavedLang()

export const useI18n = create<I18nState>((set, get) => ({
  lang: 'en',  // Start with en, async init will switch if needed
  translations: en as Record<string, string>,
  loading: false,

  setLang: async (lang: string) => {
    if (get().loading) return
    if (lang === get().lang && get().translations !== (en as Record<string, string>)) return  // already loaded
    const loader = localeLoaders[lang] || localeLoaders.en
    set({ loading: true })
    try {
      const translations = await loader()
      set({ lang, translations, loading: false })
      localStorage.setItem('novelflow-lang', lang)
    } catch {
      set({ loading: false })
    }
  },

  t: (key: string, fallback?: string) => {
    return get().translations[key] || fallback || key
  },
}))

// Load saved language on startup
if (savedLang !== 'en') {
  useI18n.getState().setLang(savedLang)
}

export { SUPPORTED }

// ─── Types ──────────────────────────────────────────────────

interface I18nState {
  lang: string
  translations: Record<string, string>
  loading: boolean
  setLang: (lang: string) => Promise<void>
  t: (key: string, fallback?: string) => string
}
