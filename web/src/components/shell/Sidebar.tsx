import { LanguageSwitch } from "@/components/LanguageSwitch";
import { format, type Locale, type Messages } from "@/i18n/messages";
import type { OperatorView } from "@/lib/ops";
import type { Theme } from "@/theme/theme";
import { PaletteButton } from "@/shortcuts/buttons";
import { ThemeSwitch } from "@/theme/ThemeSwitch";

import { Icon } from "../Icon";

import { RoleNav } from "./RoleNav";

interface Props {
  /** Null when the API could not say who the key belongs to: the page explains why. */
  operator: OperatorView | null;
  locale: Locale;
  theme: Theme;
  t: Messages;
}

/** The fixed frame of every screen: product, environment, who is operating, where to go. */
export function Sidebar({ operator, locale, theme, t }: Props) {
  return (
    <aside className="sidebar">
      <div className="brand">
        <span className="brand__mark" aria-hidden="true">
          <Icon name="shield" size={18} />
        </span>
        <div>
          <p className="brand__name">{t.app.title}</p>
          <p className="brand__sub">{t.app.subtitle}</p>
        </div>
      </div>
      <p className="env-badge" title={t.shell.environmentHint}>
        <span className="env-badge__dot" aria-hidden="true" />
        {t.shell.environment}
      </p>
      {operator && (
        <section className="operator" data-tour="identity" aria-label={t.shell.operator}>
          <span className="operator__avatar" aria-hidden="true">
            {operator.operator_id.slice(0, 2).toUpperCase()}
          </span>
          <div>
            <p className="operator__id">{format(t.operator.signedAs, { operator: operator.operator_id })}</p>
            <p className="operator__role">{t.operator.role[operator.role]}</p>
          </div>
        </section>
      )}
      <PaletteButton label={t.palette.open} title={t.palette.openLabel} />
      <RoleNav role={operator?.role ?? null} t={t} />
      <div className="sidebar__foot">
        <div className="sidebar__controls">
          <ThemeSwitch
            key={theme}
            theme={theme}
            labels={{
              label: t.shell.theme.label,
              dark: t.shell.theme.dark,
              light: t.shell.theme.light,
              system: t.shell.theme.system,
            }}
          />
          <LanguageSwitch locale={locale} label={t.language.label} switchTo={t.language.switchTo} />
        </div>
        <p className="sidebar__notice">{t.app.syntheticNotice}</p>
      </div>
    </aside>
  );
}
