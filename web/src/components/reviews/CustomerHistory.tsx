import { format, type Locale, type Messages } from "@/i18n/messages";
import { formatBRL, formatDateTime, formatNumber, formatRelative } from "@/lib/format";
import type { CaseHistory } from "@/lib/types";
import { TableWrap } from "../TableWrap";

interface Props {
  /** Null when the API could not answer: the case stays usable without it. */
  history: CaseHistory | null;
  now: Date;
  t: Messages;
  locale: Locale;
}

/**
 * What the same customer did before (ADR-0044): earlier decisions from the audit trail, with
 * the verdicts already given. The API sends no customer or device id, only "same device".
 */
export function CustomerHistory({ history, now, t, locale }: Props) {
  const h = t.case.history;
  return (
    <section className="panel" aria-labelledby="history-title" data-tour="history">
      <h2 id="history-title">{h.title}</h2>
      <p className="muted">{h.intro}</p>
      {history === null ? (
        <p className="notice notice--info">{h.unavailable}</p>
      ) : history.items.length === 0 ? (
        <p>{h.empty}</p>
      ) : (
        <>
          <dl className="mini-kpis">
            <div>
              <dt>{h.decisions}</dt>
              <dd>{formatNumber(history.summary.decisions, locale)}</dd>
            </div>
            <div className={history.summary.verdicts.fraud ? "mini-kpis--danger" : undefined}>
              <dt>{h.fraud}</dt>
              <dd>{formatNumber(history.summary.verdicts.fraud ?? 0, locale)}</dd>
            </div>
            <div>
              <dt>{h.devices}</dt>
              <dd>{formatNumber(history.summary.devices, locale)}</dd>
            </div>
          </dl>
          <TableWrap label={h.title}>
            <table className="table table--compact">
              <thead>
                <tr>
                  <th scope="col">{h.when}</th>
                  <th scope="col">{h.operation}</th>
                  <th scope="col" className="num">
                    {h.value}
                  </th>
                  <th scope="col">{h.outcome}</th>
                  <th scope="col" className="num">
                    {h.score}
                  </th>
                  <th scope="col">{h.device}</th>
                  <th scope="col">{h.verdict}</th>
                </tr>
              </thead>
              <tbody>
                {history.items.map((item) => (
                  <tr key={item.event_id}>
                    <td>
                      <time dateTime={item.decided_at} title={formatDateTime(item.decided_at, locale)}>
                        {formatRelative(item.decided_at, now, locale)}
                      </time>
                    </td>
                    <td>
                      {item.use_case} · {item.channel}
                    </td>
                    <td className="num">
                      {item.value_brl === null ? t.case.facts.none : formatBRL(item.value_brl, locale)}
                    </td>
                    <td>
                      <span className={`outcome outcome--${item.outcome}`}>
                        {t.case.outcome[item.outcome as keyof typeof t.case.outcome] ?? item.outcome}
                      </span>
                    </td>
                    <td className="num">{formatNumber(item.score, locale)}</td>
                    <td>{item.same_device ? h.sameDevice : h.otherDevice}</td>
                    <td>
                      {item.verdict ? (
                        <span className={`verdict-tag verdict-tag--${item.verdict}`}>
                          {t.verdict.options[item.verdict]}
                        </span>
                      ) : (
                        t.case.facts.none
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableWrap>
          {history.truncated && (
            <p className="muted">{format(h.truncated, { count: history.items.length })}</p>
          )}
        </>
      )}
    </section>
  );
}
