"use client";

import { useRouter } from "next/navigation";
import { useTransition } from "react";

import { setLocale } from "@/i18n/actions";
import { otherLocale, type Locale } from "@/i18n/messages";

interface Props {
  locale: Locale;
  label: string;
  switchTo: string;
}

/** A two-position switch: PT ⇄ EN. The choice is saved in a cookie and the page re-renders. */
export function LanguageSwitch({ locale, label, switchTo }: Props) {
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  const english = locale === "en-US";

  function toggle() {
    startTransition(async () => {
      await setLocale(otherLocale(locale));
      router.refresh();
    });
  }

  return (
    <div className="lang">
      <span className="lang__label" id="lang-label">
        {label}
      </span>
      <span className={english ? "lang__code" : "lang__code lang__code--on"} aria-hidden="true">
        PT
      </span>
      <button
        type="button"
        role="switch"
        aria-checked={english}
        aria-labelledby="lang-label"
        title={switchTo}
        className="lang__switch"
        disabled={pending}
        onClick={toggle}
        data-tour="language-switch"
      >
        <span className="lang__thumb" />
      </button>
      <span className={english ? "lang__code lang__code--on" : "lang__code"} aria-hidden="true">
        EN
      </span>
    </div>
  );
}
