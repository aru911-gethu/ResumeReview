// Renders plain résumé text as a formatted, PDF-style document:
// Times New Roman body, navy uppercase section headings, bold entry lines, hanging bullets.
// This is the live preview that updates as review choices change.

const SECTIONS = new Set([
  "PROFESSIONAL SUMMARY",
  "PROFESSIONAL EXPERIENCE",
  "PREVIOUS EXPERIENCE",
  "EXPERIENCE",
  "PROJECTS",
  "SKILLS",
  "EDUCATION",
  "CERTIFICATIONS",
])

function isSection(line: string): boolean {
  const t = line.trim()
  return SECTIONS.has(t) || (t.length > 0 && t.length < 40 && t === t.toUpperCase() && /[A-Z]/.test(t) && !t.startsWith("•"))
}

export function ResumeDoc({ text }: { text: string }) {
  const lines = text.split("\n")
  const nodes: React.ReactNode[] = []
  let seenSection = false
  let headerDone = false

  lines.forEach((raw, i) => {
    const line = raw.trimEnd()
    const t = line.trim()
    if (t === "") {
      nodes.push(<div key={i} className="h-2" />)
      return
    }
    if (i === 0) {
      nodes.push(
        <div key={i} className="text-center text-[19px] font-bold tracking-[0.12em] text-[#0b1f3a]">
          {t}
        </div>,
      )
      return
    }
    if (isSection(line)) {
      seenSection = true
      headerDone = true
      nodes.push(
        <div
          key={i}
          className="mt-3 mb-1 border-b border-[#0b1f3a]/40 pb-0.5 text-[12.5px] font-bold uppercase tracking-[0.08em] text-[#0b1f3a]"
        >
          {t}
        </div>,
      )
      return
    }
    // Header block (before first section): title, subtitle, contact — centered.
    if (!headerDone && !seenSection) {
      nodes.push(
        <div key={i} className="text-center text-[12px] text-neutral-600">
          {t}
        </div>,
      )
      return
    }
    if (t.startsWith("•")) {
      nodes.push(
        <div key={i} className="flex gap-1.5 pl-1 text-[12.5px] leading-snug">
          <span className="text-neutral-500">•</span>
          <span>{t.replace(/^•\s*/, "")}</span>
        </div>,
      )
      return
    }
    // Entry header: "Company | Role | Location dates"
    if (t.includes(" | ")) {
      const [first, ...rest] = t.split(" | ")
      nodes.push(
        <div key={i} className="mt-1.5 text-[12.5px] leading-snug">
          <span className="font-bold">{first}</span>
          {rest.length > 0 && <span className="text-neutral-700"> | {rest.join(" | ")}</span>}
        </div>,
      )
      return
    }
    // Short Title-Case line = sub-header; otherwise a paragraph (e.g. the summary).
    const isSub = t.length < 70 && !/[.!?]$/.test(t) && /^[A-Z]/.test(t)
    nodes.push(
      <div key={i} className={isSub ? "mt-1 text-[12.5px] font-semibold" : "text-[12.5px] leading-snug"}>
        {t}
      </div>,
    )
  })

  return (
    <div
      id="resume-doc"
      className="mx-auto bg-white text-neutral-900 shadow-[0_2px_12px_rgba(0,0,0,0.12)]"
      style={{
        fontFamily: '"Times New Roman", Georgia, serif',
        width: "8.5in",
        maxWidth: "100%",
        minHeight: "11in",
        padding: "0.6in 0.7in",
        fontSize: "11pt",
        lineHeight: 1.35,
      }}
    >
      {nodes}
    </div>
  )
}
