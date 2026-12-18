import { format, type Locale, type Messages } from "@/i18n/messages";
import { formatBRL } from "@/lib/format";
import {
  bandRows,
  outcomeText,
  ruleChanges,
  ruleText,
  ruleTitle,
  settingChanges,
  labelOfUseCase,
  type SettingChange,
  type UseCaseSetting,
} from "@/lib/policies";
import type {
  BandView,
  PolicyOverview,
  PolicyView,
  RuleView,
  UseCaseView,
} from "@/lib/types";

import { formatShare, OUTCOMES } from "../dashboards/charts";
import { Icon } from "../Icon";
import { TableWrap } from "../TableWrap";

function range(from: number, to: number): string {
  return from === to ? String(from) : `${from}–${to}`;
}

/** One use case's settings (besides the bands) in words. */
export function settingText(
  view: UseCaseView,
  setting: UseCaseSetting,
  t: Messages,
  locale: Locale,
): string {
  const f = t.policies.failSafe;
  switch (setting) {
    case "min_confidence":
      return `${formatShare(view.min_confidence, locale)}%`;
    case "on_degraded":
      return outcomeText(view.on_degraded, t);
    case "high_value_from_brl":
      return view.high_value_from_brl
        ? formatBRL(view.high_value_from_brl, locale)
        : f.none;
    case "high_value_min_assurance":
      return t.case.assurance[view.high_value_min_assurance];
    case "high_value_on_degraded":
      return view.high_value_on_degraded
        ? outcomeText(view.high_value_on_degraded, t)
        : f.none;
  }
}

const SETTING_LABEL: Record<
  UseCaseSetting,
  keyof Messages["policies"]["failSafe"]
> = {
  min_confidence: "minConfidence",
  on_degraded: "onDegraded",
  high_value_from_brl: "highValueFrom",
  high_value_min_assurance: "highValueAssurance",
  high_value_on_degraded: "highValueOnDegraded",
};

/** The policies in force, read-only (ADR-0048): what decides each event and what the shadow
 * version would change. The lifecycle stays in the CLI (product decision B). */
export function PolicyViewer({
  overview,
  t,
  locale,
}: {
  overview: PolicyOverview;
  t: Messages;
  locale: Locale;
}) {
  const p = t.policies;
  const { active, shadow } = overview;
  return (
    <>
      <header className="page-head">
        <div>
          <h1>{p.title}</h1>
          <p className="muted">{p.intro}</p>
        </div>
        <dl className="policy-versions" aria-label={p.versions}>
          <div>
            <dt>{p.active}</dt>
            <dd>
              <code>{active.version}</code>
            </dd>
          </div>
          <div>
            <dt>{p.shadow}</dt>
            <dd>{shadow ? <code>{shadow.version}</code> : p.noShadow}</dd>
          </div>
        </dl>
      </header>
      <p className="notice notice--info">
        <Icon name="info" />
        <span>{p.readOnly}</span>
      </p>
      {shadow && (
        <ShadowChanges
          overview={overview}
          shadow={shadow}
          t={t}
          locale={locale}
        />
      )}
      <section aria-labelledby="policy-use-cases" data-tour="use-cases">
        <h2 className="section-title" id="policy-use-cases">
          {p.useCases}
        </h2>
        <div className="policy-grid">
          {active.use_cases.map((uc) => (
            <UseCasePanel key={uc.use_case} view={uc} t={t} locale={locale} />
          ))}
        </div>
      </section>
      <Rules policy={active} t={t} locale={locale} />
    </>
  );
}

/** The effective bands as one 0–100 ribbon, each range labeled below its segment. */
function BandRibbon({
  bands,
  label,
  t,
}: {
  bands: BandView[];
  label: string;
  t: Messages;
}) {
  return (
    <div className="ribbon" role="img" aria-label={label}>
      {bands.map((b) => (
        <div
          key={b.from_score}
          className="ribbon__band"
          style={{ flexGrow: b.to_score - b.from_score + 1 }}
          title={`${range(b.from_score, b.to_score)} · ${outcomeText(b.spec, t)}`}
        >
          <span className={`ribbon__seg mix__seg--${b.spec.outcome}`} />
          <span className="ribbon__range">
            {range(b.from_score, b.to_score)}
          </span>
          <span className="ribbon__outcome">
            {t.policies.short[b.spec.outcome]}
          </span>
          {b.spec.assurance !== "none" && (
            <span className="ribbon__assurance">
              {t.case.assurance[b.spec.assurance]}
            </span>
          )}
        </div>
      ))}
    </div>
  );
}

function UseCasePanel({
  view,
  t,
  locale,
}: {
  view: UseCaseView;
  t: Messages;
  locale: Locale;
}) {
  const p = t.policies;
  const name = labelOfUseCase(view.use_case, t);
  const id = `policy-${view.use_case}`;
  const rows = bandRows(view.bands, view.effective);
  const present = OUTCOMES.filter((o) =>
    view.effective.some((b) => b.spec.outcome === o),
  );
  return (
    <section
      className="panel policy-uc"
      aria-labelledby={id}
      data-use-case={view.use_case}
    >
      <h3 id={id}>{name}</h3>
      <figure className="mix">
        <figcaption className="daybars__title">{p.bands.title}</figcaption>
        <BandRibbon
          bands={view.effective}
          label={format(p.bands.label, { useCase: name })}
          t={t}
        />
        <ul className="mix__legend">
          {present.map((o) => (
            <li key={o}>
              <span
                className={`mix__swatch mix__seg--${o}`}
                aria-hidden="true"
              />
              <span>{t.case.outcome[o]}</span>
            </li>
          ))}
        </ul>
      </figure>
      <details className="daybars__table">
        <summary>{t.dashboard.table}</summary>
        <table className="table table--compact">
          <caption className="sr-only">
            {format(p.bands.label, { useCase: name })}
          </caption>
          <thead>
            <tr>
              <th scope="col">{p.bands.score}</th>
              <th scope="col">{p.bands.policy}</th>
              <th scope="col">{p.bands.effective}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.from_score}>
                <th scope="row" className="num">
                  {range(r.from_score, r.to_score)}
                </th>
                <td>{outcomeText(r.policy, t)}</td>
                <td>
                  {outcomeText(r.effective, t)}
                  {r.raised && (
                    <span className="tag" title={p.bands.raisedHint}>
                      {p.bands.raised}
                    </span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
      <div className="policy-uc__facts">
        <div>
          <h4>{p.floor.title}</h4>
          <p className="muted kv__hint">{p.floor.hint}</p>
          <dl className="kv">
            <div>
              <dt>{p.floor.minAssurance}</dt>
              <dd>{t.case.assurance[view.floor.min_assurance]}</dd>
            </div>
            <div>
              <dt>{p.floor.denyFrom}</dt>
              <dd>{view.floor.deny_from_score ?? p.floor.never}</dd>
            </div>
            <div>
              <dt>{p.floor.blocks}</dt>
              <dd>
                {view.floor.block_on_reasons.length === 0
                  ? p.floor.noBlocks
                  : `${view.floor.block_on_reasons.join(", ")} → ${t.case.outcome[view.floor.block_outcome]}`}
              </dd>
            </div>
          </dl>
        </div>
        <div>
          <h4>{p.failSafe.title}</h4>
          <dl className="kv">
            {(Object.keys(SETTING_LABEL) as UseCaseSetting[]).map((setting) => (
              <div key={setting}>
                <dt>{p.failSafe[SETTING_LABEL[setting]]}</dt>
                <dd>{settingText(view, setting, t, locale)}</dd>
              </div>
            ))}
          </dl>
        </div>
      </div>
    </section>
  );
}

function Rules({
  policy,
  t,
  locale,
}: {
  policy: PolicyView;
  t: Messages;
  locale: Locale;
}) {
  const r = t.policies.rules;
  return (
    <section
      className="panel policy-rules"
      aria-labelledby="policy-rules"
      data-tour="rules"
    >
      <h2 className="section-title" id="policy-rules">
        {r.title}
      </h2>
      <p className="muted">{r.intro}</p>
      {policy.rules.length === 0 ? (
        <p className="empty">{r.empty}</p>
      ) : (
        <ol className="rule-list">
          {policy.rules.map((rule) => (
            <li key={rule.name} data-rule={rule.name}>
              <strong>{ruleTitle(rule, t)}</strong>
              <span>{ruleText(rule, t, locale)}</span>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

function ShadowChanges({
  overview,
  shadow,
  t,
  locale,
}: {
  overview: PolicyOverview;
  shadow: PolicyView;
  t: Messages;
  locale: Locale;
}) {
  const s = t.policies.shadowChanges;
  const settings = settingChanges(overview.active, shadow);
  const rules = ruleChanges(overview.active.rules, shadow.rules);
  const nothing =
    overview.changes.length === 0 &&
    settings.length === 0 &&
    rules.length === 0;
  return (
    <section
      className="panel policy-shadow"
      aria-labelledby="policy-shadow"
      data-tour="shadow"
    >
      <h2 className="section-title" id="policy-shadow">
        {format(s.title, { version: shadow.version })}
      </h2>
      <p className="muted">{s.intro}</p>
      {nothing ? (
        <p className="notice notice--ok">
          <Icon name="check" />
          <span>{s.none}</span>
        </p>
      ) : (
        <>
          <h3>{s.scores}</h3>
          {overview.changes.length === 0 ? (
            <p className="muted">{s.noScores}</p>
          ) : (
            <TableWrap label={s.scores}>
              <table className="table table--compact">
                <caption className="sr-only">{s.scores}</caption>
                <thead>
                  <tr>
                    <th scope="col">{s.useCase}</th>
                    <th scope="col">{t.policies.bands.score}</th>
                    <th scope="col">{t.policies.active}</th>
                    <th scope="col">{t.policies.shadow}</th>
                  </tr>
                </thead>
                <tbody>
                  {overview.changes.map((c) => (
                    <tr key={`${c.use_case}-${c.from_score}`}>
                      <td>{labelOfUseCase(c.use_case, t)}</td>
                      <td className="num">{range(c.from_score, c.to_score)}</td>
                      <td>{outcomeText(c.active, t)}</td>
                      <td>{outcomeText(c.shadow, t)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableWrap>
          )}
          {settings.length > 0 && (
            <>
              <h3>{s.settings}</h3>
              <ul className="change-list">
                {settings.map((c) => (
                  <SettingLine
                    key={`${c.use_case}-${c.setting}`}
                    change={c}
                    t={t}
                    locale={locale}
                  />
                ))}
              </ul>
            </>
          )}
          {rules.length > 0 && (
            <>
              <h3>{s.rules}</h3>
              <ul className="change-list">
                {rules.map((c) => (
                  <li key={c.name} data-change={c.change}>
                    <span className={`tag tag--${c.change}`}>
                      {s[c.change]}
                    </span>
                    <RuleLine
                      rule={c.change === "removed" ? c.active : c.shadow}
                      t={t}
                      locale={locale}
                    />
                    {c.change === "changed" && (
                      <span className="muted kv__hint">
                        {format(s.from, {
                          text: ruleText(c.active, t, locale),
                        })}
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            </>
          )}
        </>
      )}
    </section>
  );
}

function SettingLine({
  change,
  t,
  locale,
}: {
  change: SettingChange;
  t: Messages;
  locale: Locale;
}) {
  const label = t.policies.failSafe[SETTING_LABEL[change.setting]];
  return (
    <li>
      <strong>
        {labelOfUseCase(change.use_case, t)} · {label}
      </strong>
      <span>
        {settingText(change.active, change.setting, t, locale)} →{" "}
        {settingText(change.shadow, change.setting, t, locale)}
      </span>
    </li>
  );
}

function RuleLine({
  rule,
  t,
  locale,
}: {
  rule: RuleView;
  t: Messages;
  locale: Locale;
}) {
  return (
    <span>
      <strong>{ruleTitle(rule, t)}</strong>: {ruleText(rule, t, locale)}
    </span>
  );
}
