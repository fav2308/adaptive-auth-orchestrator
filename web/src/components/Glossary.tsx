import type { Messages } from "@/i18n/messages";

/** Every term the screens use, defined as in the PRD and the ADRs. */
export function Glossary({ t }: { t: Messages }) {
  const terms = Object.entries(t.glossary.terms);
  return (
    <>
      <h1>{t.glossary.title}</h1>
      <p className="muted">{t.glossary.intro}</p>
      <dl className="glossary">
        {terms.map(([id, entry]) => (
          <div key={id} id={id}>
            <dt>{entry.term}</dt>
            <dd>{entry.definition}</dd>
          </div>
        ))}
      </dl>
    </>
  );
}
