import type { Language } from '../lib/types'

interface Props {
  language: Language
  toggleLanguage: () => void
  title: string
  subtitle: string
  navHref: string
  navLabel: string
  accountHref?: string
  accountLabel?: string
}

export function TopBar({
  language,
  toggleLanguage,
  title,
  subtitle,
  navHref,
  navLabel,
  accountHref,
  accountLabel,
}: Props) {
  return (
    <header className="app-topbar">
      <a href="/" className="flex items-center gap-3" aria-label="Mawid home">
        <span className="brand-mark">م</span>
        <span className="brand-copy">
          <span>{title}</span>
          <small>{subtitle}</small>
        </span>
      </a>
      <div className="topbar-actions">
        {accountHref && accountLabel && <a href={accountHref} className="button button-quiet">{accountLabel}</a>}
        <a href={navHref} className="button button-quiet">{navLabel}</a>
        <button className="button button-quiet" onClick={toggleLanguage} type="button">
          {language === 'ar' ? 'EN' : 'ع'}
          <span>{language === 'ar' ? 'English' : 'العربية'}</span>
        </button>
      </div>
    </header>
  )
}
