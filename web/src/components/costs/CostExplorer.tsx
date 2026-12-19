import { format, type Locale, type Messages } from "@/i18n/messages";
import { formatBRL, formatNumber } from "@/lib/format";
import type {
  CenterSeries,
  CostCategory,
  CostExplorerReport,
  ItemCost,
  Overrun,
} from "@/lib/types";

import {
  formatDay,
  formatShare,
  Sparkline,
  StackedDayBars,
  type StackSeries,
} from "../dashboards/charts";
import { Icon, type IconName } from "../Icon";
import { TableWrap } from "../TableWrap";

/** Categories in the palette's slot order, so each keeps its color month after month. */
export const CATEGORY_SERIES: CostCategory[] = ["factor", "enrichment", "llm"];

const OVERRUN_TONE: Record<Overrun, { tone: string; icon: IconName }> = {
  reached: { tone: "danger", icon: "alert" },
  forecast: { tone: "warning", icon: "clock" },
  within: { tone: "ok", icon: "check" },
  no_budget: { tone: "none", icon: "info" },
};

/** "Estourou em 03/12", "Dentro do orçamento": the overrun said in words, never by color alone. */
export function overrunText(
  center: CenterSeries,
  t: Messages,
  locale: Locale,
): string {
  const text = t.costs.forecast.status[center.overrun];
  return center.overrun_on
    ? format(text, { day: formatDay(center.overrun_on, locale) })
    : text;
}

/** FinOps' cost explorer (ADR-0047): the month by day and category, each cost center's
 * forecast, and the cost of each billed item. */
export function CostExplorer({
  report,
  t,
  locale,
}: {
  report: CostExplorerReport;
  t: Messages;
  locale: Locale;
}) {
  const c = t.costs;
  const series: StackSeries<CostCategory>[] = CATEGORY_SERIES.map((key, i) => ({
    key,
    label: t.showback.category[key],
    className: `series-${i + 1}`,
  }));
  return (
    <section
      className="cost-explorer"
      aria-labelledby="costs-title"
      data-tour="explorer"
    >
      <h2 className="section-title" id="costs-title">
        {c.title}
      </h2>
      <p className="muted">{c.intro}</p>
      <div className="dashboard__grid">
        <section className="panel" aria-labelledby="costs-daily">
          <h3 id="costs-daily">{c.daily.title}</h3>
          <StackedDayBars
            title={c.daily.title}
            series={series}
            totalHeading={c.daily.total}
            days={report.days.map((d) => ({
              day: d.day,
              total: Number(d.total_brl),
              totalLabel: formatBRL(d.total_brl, locale, 4),
              values: {
                factor: Number(d.by_category.factor),
                enrichment: Number(d.by_category.enrichment),
                llm: Number(d.by_category.llm),
              },
              labels: {
                factor: formatBRL(d.by_category.factor, locale, 4),
                enrichment: formatBRL(d.by_category.enrichment, locale, 4),
                llm: formatBRL(d.by_category.llm, locale, 4),
              },
            }))}
            locale={locale}
            t={t}
          />
        </section>
        <Forecast centers={report.cost_centers} t={t} locale={locale} />
      </div>
      <Items items={report.items} t={t} locale={locale} />
    </section>
  );
}

function Forecast({
  centers,
  t,
  locale,
}: {
  centers: CenterSeries[];
  t: Messages;
  locale: Locale;
}) {
  const f = t.costs.forecast;
  return (
    <section className="panel" aria-labelledby="costs-forecast">
      <h3 id="costs-forecast">{f.title}</h3>
      <p className="muted">{f.intro}</p>
      <ul className="forecast">
        {centers.map((center) => {
          const { tone, icon } = OVERRUN_TONE[center.overrun];
          const projected = formatBRL(center.burn.projected_brl, locale);
          return (
            <li
              key={center.cost_center}
              className={`forecast__item forecast__item--${tone}`}
              data-overrun={center.overrun}
            >
              <div className="forecast__head">
                <span className="mono">{center.cost_center}</span>
                <span className="muted">{center.business_unit}</span>
                <span className={`forecast__status forecast__status--${tone}`}>
                  <Icon name={icon} size={13} />
                  {overrunText(center, t, locale)}
                </span>
              </div>
              <div className="forecast__body">
                <Sparkline
                  values={center.days.map((d) => Number(d.spent_brl))}
                  label={format(f.trend, { center: center.cost_center })}
                />
                <p className="forecast__numbers">
                  <span>
                    {format(f.spent, {
                      amount: formatBRL(center.spent_brl, locale),
                    })}
                  </span>
                  <span className="muted">
                    {format(f.perDay, {
                      amount: formatBRL(center.burn.per_day_brl, locale),
                    })}
                  </span>
                  <span>
                    {center.burn.projected_pct === null
                      ? format(f.projected, { amount: projected })
                      : format(f.projectedPct, {
                          amount: projected,
                          pct: formatNumber(
                            center.burn.projected_pct,
                            locale,
                            1,
                          ),
                        })}
                  </span>
                </p>
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function Items({
  items,
  t,
  locale,
}: {
  items: ItemCost[];
  t: Messages;
  locale: Locale;
}) {
  const c = t.costs.items;
  return (
    <section className="panel cost-items" aria-labelledby="costs-items">
      <h3 id="costs-items">{c.title}</h3>
      <p className="muted">{c.intro}</p>
      {items.length === 0 ? (
        <p>{c.empty}</p>
      ) : (
        <TableWrap label={c.title}>
          <table className="table table--compact" aria-labelledby="costs-items">
            <thead>
              <tr>
                <th scope="col">{c.item}</th>
                <th scope="col">{c.category}</th>
                <th scope="col">{c.provider}</th>
                <th scope="col" className="num">
                  {c.events}
                </th>
                <th scope="col" className="num">
                  {c.avg}
                </th>
                <th scope="col" className="num">
                  {c.total}
                </th>
                <th scope="col">{c.share}</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={`${item.category}/${item.item}/${item.provider}`}>
                  <th scope="row" className="mono">
                    {item.item}
                  </th>
                  <td>
                    <span
                      className={`mix__swatch series-${CATEGORY_SERIES.indexOf(item.category) + 1}`}
                      aria-hidden="true"
                    />{" "}
                    {t.showback.category[item.category]}
                  </td>
                  <td className="mono">{item.provider}</td>
                  <td className="num">{formatNumber(item.events, locale)}</td>
                  <td className="num">{formatBRL(item.avg_brl, locale, 4)}</td>
                  <td className="num">
                    {formatBRL(item.total_brl, locale, 4)}
                  </td>
                  <td>
                    <span className="share">
                      <span
                        className="share__bar"
                        style={{ width: `${Number(item.share) * 100}%` }}
                      />
                      <span className="share__text">
                        {formatShare(item.share, locale)}%
                      </span>
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableWrap>
      )}
    </section>
  );
}
