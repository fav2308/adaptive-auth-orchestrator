# Naming: from "Buckyou" to Orla

**Status:** Decided · **Owner:** mobile-designer · **Date:** 2026-12-22

## Decision
**The PM chose Orla on 2026-12-22** (option 1 of the ranking below). The specs, copy drafts and
brand files now say Orla; the mark is `brand/orla-mark.svg` (`brand.md` §2). **A trademark
(INPI, class 36 and 9/42), WIPO/EUIPO/USPTO, domain and app-store search is the PM's
responsibility before any public use** of the name or the mark. The rest of this page is the
proposal as it was presented, kept for the record.

**Context:** Q-B1. Read aloud in English, "Buckyou" can sound like an insult, and the PM agreed
it was a risk. This page proposed replacements.

## What a name must do
- Read well **and** sound clean in pt-BR and in English: no awkward, rude or comic reading in
  either.
- Fit the personality in `brand.md`: clear, calm, respectful, fast, honest, warm. Security
  should be part of the idea, but the name must not sound like an alarm.
- Be short: 2 or 3 syllables, easy to say on a call ("abre o app do ___").
- Not resemble a real bank, fintech, card network or big brand, in finance above all.
- Work with the current visual system (cobalt + pitaya spark, a mark built from a ring and a
  stem), so the rename costs little.

**Collision notes are from the designer's own knowledge only.** They are not a trademark
search. Before any choice, the PM should have a search done: INPI (Brazil, Nice class 36 for
finance and 9/42 for software), WIPO/EUIPO/USPTO, domains and app stores.

## Candidates

| # | Name | Style | pt-BR reading | English reading | Idea | Personality | Collision risk (own knowledge, not a search) |
|---|---|---|---|---|---|---|---|
| 1 | **Orla** | Portuguese-rooted, English-friendly | "ÓR-la": the seafront, the edge of the beach | "OR-la": a soft given-name sound, no other meaning | The edge where land meets sea: a boundary that protects, and the most Brazilian everyday place. Open, sunny, calm | Warm, open, relaxed and confident | Low in finance as far as I know. Orla Kiely is a UK fashion label, in another class. Common word in Brazilian place names. |
| 2 | **Ampara** | Portuguese verb, close to invented | "am-PA-ra": "(it) supports, shelters" (from *amparar*) | "am-PAR-uh": neutral, sounds like a place name | Says the product: the bank holds you up when something goes wrong. Security as care, not suspicion | Caring, protective, human | No bank I know of. **But "Ampara Animal" is a well-known Brazilian animal-protection NGO.** Different field, still a real echo to check. "Amparo" is also a city in São Paulo. |
| 3 | **Lastro** | Portuguese, finance term | "LAS-tro": the backing of money ("lastro em ouro"), also a ship's ballast | "LAS-troh": no meaning, reads cleanly | What stands behind your money: solidity and stability | Solid, grounded, serious, a bit formal | No known bank by this name, but it is a common word in Brazilian finance, so small firms likely use it. Weaker as a trademark (descriptive). |
| 4 | **Arvo** | Invented, English-friendly | "AR-vo": from *árvore* (tree): growth, roots | "AR-voh": Australian slang for "afternoon", harmless and friendly | Short and modern: a tree that grows steadily | Modern, light, growth-minded | Medium. I believe a few startups abroad use "Arvo", possibly in fintech or insurtech. Needs a careful search. |
| 5 | **Tuim** | Portuguese (Tupi), playful | "tu-ÍM": a tiny Brazilian parakeet | Unclear: "TWEEM" or "TOO-im". Not offensive, but pronunciation varies | Small, quick, always in pairs: a friendly guardian. Good for a mascot-free spark | Playful, light, distinctly Brazilian | Low as far as I know. The risk is the unclear English reading, not a collision. |
| 6 | **Selo** | Portuguese, short | "SÊ-lo": seal or stamp, as in a seal of trust | "SEH-loh" or "SEE-loh". Some may hear "sell-o", which is not ideal for a bank | A seal on every operation: checked, closed, safe | Trustworthy, neat, institutional | No bank I know of. A generic word, so a weaker trademark. |
| 7 | **Lume** | Portuguese and Latin, English-friendly | "LU-me": light, glow (literary) | "LOOM": a pleasant sound, no meaning | The bank that shows what it does: transparency, the light in "show the sensors honestly" | Clear, honest, calm | Medium. Lume is a US deodorant brand, and "lume" is a watch-making term. No bank I know of. |
| 8 | **Brisa** | Portuguese, English-friendly | "BRI-za": breeze | "BREE-sa": reads easily, no meaning | Lightness: banking without weight or drama | Light, fresh, calm | Medium. Brisa is a large Portuguese motorway operator with a toll-payment business, and Brisa is also a Turkish tyre brand. Payments-adjacent in Portugal. |

### Discarded on the way (collision or reading)
- **Caju**: Brazilian benefits fintech (Caju). **Oiti**: Brazilian facial-biometrics company,
  right in our domain. **Elo**: Brazilian card network. **Zelo**: sounds like Zelle, the US
  bank payments network. **Cora / Kora**: Brazilian fintech (Cora). **Juno**: Brazilian payments
  fintech. **Rumo**: large Brazilian logistics company. **Ninho**: Nestlé milk brand.
  **Nivo**: I believe a UK fintech uses it. **Vigia** ("watchman"): too much surveillance for
  "security without drama".

## Ranking: top 3

1. **Orla.** The best balance. It reads beautifully and identically in both languages, and has
   no rude or comic reading. It is warm and Brazilian without being a cliché, and its idea (an
   edge that protects) carries the security story quietly. Collision risk in finance seems
   low. The rename is cheap: the mark can become a ring (the "o") with the pitaya spark, the
   palette stays, and the voice ("Seguro sem drama") fits the calm of a seafront.
2. **Ampara.** The strongest meaning: the name is the product promise (support and
   protection), and it fits "never accuse, always show the safe next step". It is a little
   longer, and the known echo with the Ampara Animal NGO must be cleared first. The current mark
   mirrors naturally into a lowercase "a" (ring + stem on the right), so the logo work is
   minimal.
3. **Lastro.** The most "bank" of the list: backing and stability, credible to an operator
   audience next to the dashboard. It is colder than the brief's "best digital bank" warmth, and
   as a common finance word it is weaker as a trademark. A good fallback if the PM wants
   solidity over warmth.

## What changed after the choice (done)
- `brand.md`: name, story, logo concept, wordmark; `brand/buckyou-mark.svg` replaced by
  `brand/orla-mark.svg` (the old one is in git history only).
- Copy: every "Buckyou" in the draft copy keys now reads "Orla" (e.g. `chal.otp.never_share`,
  `onb.bio.body`). The copywriter writes the final pt-BR and en-US together.
- The `SIMULADO` statement in "Sobre" names the new bank as fictitious.
- No token, flow or component changes.
