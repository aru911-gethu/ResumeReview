type ReviewItem = any;
type Choice = string;
function clean(text: string): string {
  return text.replace(/\[\[|\]\]/g, "").replace(/\{n\}/g, "…")
}

function defaultChoice(item: ReviewItem): Choice {
  if (item.find === null) return "skip"
  if (item.a && item.a !== item.b) return "a"
  return "b"
}

function rawChosen(item: ReviewItem, ch: Choice, custom: string | undefined, ai: string[]): string {
  if (ch === "custom") return custom ?? item.a ?? item.b
  if (ch === "a") return item.a
  if (ch === "b") return item.b
  if (ch === "skip") return ""
  if (ch.startsWith("ai-")) return ai[Number(ch.slice(3))] ?? item.b
  const idx = Number(ch)
  if (!Number.isNaN(idx) && item.alts && item.alts[idx]) return item.alts[idx].t
  return item.b
}

function chosenScore(item: ReviewItem, ch: Choice): number | null {
  if (ch === "a") return item.as
  if (ch === "b") return item.bs
  if (ch === "custom" || ch === "skip") return null
  const idx = Number(ch)
  if (!Number.isNaN(idx) && item.alts && item.alts[idx]) return item.alts[idx].s
  return item.bs
}

function buildPreview(
  base: string,
  items: ReviewItem[],
  choices: Record<number, Choice>,
  custom: Record<number, string>,
  aiAlts: Record<number, string[]>,
): string {
  let text = base
  items.forEach((item, i) => {
    const ch = choices[i] ?? defaultChoice(item)
    const ai = aiAlts[i] ?? []
    if (item.find) {
      if (ch !== "b") text = text.replace(item.find, clean(rawChosen(item, ch, custom[i], ai)))
    } else if (ch !== "skip" && rawChosen(item, ch, custom[i], ai)) {
      const addition = clean(rawChosen(item, ch, custom[i], ai))
      if (item.after && text.includes(item.after)) {
        const at = text.indexOf(item.after)
        const eol = text.indexOf("\n", at)
        const cut = eol === -1 ? text.length : eol
        text = text.slice(0, cut) + "\n" + addition + text.slice(cut)
      } else {
        text = text + "\n" + addition
      }
    }
  })
  return text
}


const item = {find:'Original line.', b:'Original line.', a:'Recommended line.', bs:7, as:8};
const observed = {
  ai_choice_after_reload: rawChosen(item, 'ai-0', undefined, []),
  custom_choice_after_reload: rawChosen(item, 'custom', undefined, []),
  default_choice_before_approval: defaultChoice(item),
  missing_anchor_preview: buildPreview('Unmatched base.', [item], {0:'a'}, {}, {}),
  dollar_replacement_preview: buildPreview('Original line.', [item], {0:'custom'}, {0:'Used $& as literal text.'}, {}),
  ai_choice_score_without_rescore: chosenScore(item, 'ai-0'),
};
console.log(JSON.stringify(observed, null, 2));
