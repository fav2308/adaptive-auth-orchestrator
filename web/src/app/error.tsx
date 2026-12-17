"use client";

/** Last-resort boundary: both languages, since the dictionary may be what failed. */
export default function GlobalError({ reset }: { error: Error; reset: () => void }) {
  return (
    <section className="panel panel--error" role="alert">
      <h1>Algo deu errado · Something went wrong</h1>
      <button type="button" className="button" onClick={reset}>
        Tentar de novo · Try again
      </button>
    </section>
  );
}
