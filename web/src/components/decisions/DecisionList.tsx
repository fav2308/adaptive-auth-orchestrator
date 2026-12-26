import Link from "next/link";

import { format, type Locale, type Messages } from "@/i18n/messages";
import {
  type DecisionFilters,
  filtersQuery,
  hasFilters,
  ORIGINS,
  OUTCOMES,
  USE_CASES,
  WINDOWS,
} from "@/lib/decision-filters";
import { formatBRL, formatDateTime, formatMs, formatNumber, formatRelative } from "@/lib/format";
import type { DecisionPage } from "@/lib/types";

import { shortId } from "../reviews/ReviewQueue";
import { TableWrap } from "../TableWrap";
import { OriginTag } from "./DemoBadge";

interface Props {
  page: DecisionPage;
  filters: DecisionFilters;
  now: Date;
  t: Messages;
  locale: Locale;
}

/** Search the decisions: filters in one row above, the list below, older pages by link. */
export function DecisionList({ page, filters, now, t, locale }: Props) {
  const d = t.decisions;
  const current: DecisionFilters = { ...filters, before: undefined };
  const older = page.next_before === null ? null : { ...current, before: page.next_before };
  return (
    <>
      <header className="page-head">
        <div>
          <h1>{d.title}</h1>
          <p className="muted">{d.intro}</p>
        </div>
      </header>
      <Filters filters={filters} t={t} />
      {page.items.length === 0 ? (
        <p className="empty">{d.empty}</p>
      ) : (
        <TableWrap label={d.title} tour="decisions">
          <table className="table">
            <caption className="sr-only">{d.title}</caption>
            <thead>
              <tr>
                <th scope="col">{d.columns.decidedAt}</th>
                <th scope="col">{d.columns.event}</th>
                <th scope="col">{d.columns.consumer}</th>
                <th scope="col">{d.columns.useCase}</th>
                <th scope="col" className="num">
                  {d.columns.value}
                </th>
                <th scope="col">{d.columns.outcome}</th>
                <th scope="col" className="num">
                  {d.columns.score}
                </th>
                <th scope="col" className="num">
                  {d.columns.latency}
                </th>
                <th scope="col" className="num">
                  {d.columns.cost}
                </th>
                <th scope="col">{d.columns.flags}</th>
              </tr>
            </thead>
            <tbody>
              {page.items.map((row) => (
                <tr key={row.event_id}>
                  <td>
                    <time dateTime={row.decided_at} title={formatDateTime(row.decided_at, locale)}>
                      {formatRelative(row.decided_at, now, locale)}
                    </time>
                  </td>
                  <th scope="row">
                    <Link
                      href={`/decisions/${row.event_id}`}
                      aria-label={format(d.open, { event: shortId(row.event_id) })}
                      data-row-link
                    >
                      <code>{shortId(row.event_id)}</code>
                    </Link>
                  </th>
                  <td>{row.consumer_id}</td>
                  <td>{row.use_case}</td>
                  <td className="num">
                    {row.value_brl === null ? "—" : formatBRL(row.value_brl, locale)}
                  </td>
                  <td>
                    <span className={`outcome outcome--${row.outcome}`}>
                      {t.case.outcome[row.outcome as keyof typeof t.case.outcome] ?? row.outcome}
                    </span>
                  </td>
                  <td className="num">
                    {row.score === null ? "—" : formatNumber(row.score, locale)}
                  </td>
                  <td className="num">
                    {row.latency_ms === null ? "—" : formatMs(row.latency_ms, locale)}
                  </td>
                  <td className="num">
                    {row.cost_brl === null ? "—" : formatBRL(row.cost_brl, locale, 4)}
                  </td>
                  <td>
                    <ul className="codes">
                      {row.app_source && (
                        <li>
                          <OriginTag source={row.app_source} scenario={row.app_scenario} t={t} />
                        </li>
                      )}
                      {row.degraded && (
                        <li>
                          <span className="tag tag--warning">{d.degraded}</span>
                        </li>
                      )}
                      {row.shadow_diverges && (
                        <li>
                          <span className="tag">{d.shadowDiverges}</span>
                        </li>
                      )}
                    </ul>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableWrap>
      )}
      <nav className="pager" aria-label={d.pager}>
        <span className="muted">{format(d.pageNote, { count: page.items.length })}</span>
        {filters.before !== undefined && (
          <Link className="button button--ghost" href={`/decisions${filtersQuery(current)}`}>
            {d.newest}
          </Link>
        )}
        {older && (
          <Link className="button button--ghost" href={`/decisions${filtersQuery(older)}`}>
            {d.older}
          </Link>
        )}
      </nav>
    </>
  );
}

function Filters({ filters, t }: { filters: DecisionFilters; t: Messages }) {
  const f = t.decisions.filters;
  return (
    <form
      className="filters"
      method="get"
      action="/decisions"
      role="search"
      aria-label={f.label}
      data-tour="filters"
    >
      <label>
        <span>{f.window}</span>
        <select name="window" defaultValue={filters.window ?? ""}>
          <option value="">{f.any}</option>
          {WINDOWS.map((w) => (
            <option key={w} value={w}>
              {f.windows[w]}
            </option>
          ))}
        </select>
      </label>
      <label>
        <span>{f.useCase}</span>
        <select name="use_case" defaultValue={filters.use_case ?? ""}>
          <option value="">{f.any}</option>
          {USE_CASES.map((u) => (
            <option key={u} value={u}>
              {u}
            </option>
          ))}
        </select>
      </label>
      <label>
        <span>{f.outcome}</span>
        <select name="outcome" defaultValue={filters.outcome ?? ""}>
          <option value="">{f.any}</option>
          {OUTCOMES.map((o) => (
            <option key={o} value={o}>
              {t.case.outcome[o]}
            </option>
          ))}
        </select>
      </label>
      <label>
        <span>{f.origin}</span>
        <select name="origin" defaultValue={filters.origin ?? ""}>
          <option value="">{f.any}</option>
          {ORIGINS.map((o) => (
            <option key={o} value={o}>
              {f.origins[o]}
            </option>
          ))}
        </select>
      </label>
      <label>
        <span>{f.consumer}</span>
        <input name="consumer_id" defaultValue={filters.consumer_id ?? ""} size={12} />
      </label>
      <label>
        <span>{f.costCenter}</span>
        <input name="cost_center" defaultValue={filters.cost_center ?? ""} size={9} />
      </label>
      <label>
        <span>{f.reasonCode}</span>
        <input name="reason_code" defaultValue={filters.reason_code ?? ""} size={16} />
      </label>
      <label className="filters__score">
        <span>{f.minScore}</span>
        <input name="min_score" type="number" min={0} max={100} defaultValue={filters.min_score} />
      </label>
      <label className="filters__score">
        <span>{f.maxScore}</span>
        <input name="max_score" type="number" min={0} max={100} defaultValue={filters.max_score} />
      </label>
      <div className="filters__actions">
        <button type="submit" className="button">
          {f.apply}
        </button>
        {hasFilters(filters) && (
          <Link className="button button--ghost" href="/decisions">
            {f.clear}
          </Link>
        )}
      </div>
    </form>
  );
}
