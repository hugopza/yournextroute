import type { Schemas } from '@/api/client'

type Token = Schemas['TextToken']

/** Inline word diff: removed text struck through, added text underlined; the meaning never relies on colour alone. */
export function Tokens({ tokens }: { tokens: Token[] }) {
  return (
    <span>
      {tokens.map((token, index) =>
        token.t === 'del' ? (
          <del key={index} className="rounded-sm bg-tone-negative px-0.5 text-tone-negative-foreground">{token.text}</del>
        ) : token.t === 'ins' ? (
          <ins key={index} className="rounded-sm bg-tone-positive px-0.5 text-tone-positive-foreground">{token.text}</ins>
        ) : (
          <span key={index}>{token.text}</span>
        ),
      )}
    </span>
  )
}

const show = (value: unknown) => (value === null || value === undefined || value === '' ? 'empty' : typeof value === 'string' ? value : JSON.stringify(value))

/** Original vs tailored, section by section. */
export function DiffView({ diff }: { diff: Schemas['ContentDiff'] }) {
  const sections = diff.sections.filter((section) => section.items.length > 0)
  if (diff.changed_items === 0 && diff.basics.length === 0) {
    return <p className="text-sm text-muted-foreground">No differences from the base version.</p>
  }
  return (
    <div aria-label="Changes against the base CV" className="space-y-3">
      {diff.basics.map((change) => (
        <div key={change.field} className="text-sm">
          <span className="font-medium capitalize">{change.field}: </span>
          {change.tokens ? <Tokens tokens={change.tokens} /> : <span>{show(change.before)} → {show(change.after)}</span>}
        </div>
      ))}
      {sections.map((section) => (
        <section key={section.section} aria-label={`Changes in ${section.section}`} className="space-y-1">
          <h5 className="text-meta font-semibold capitalize text-muted-foreground">{section.section}</h5>
          <ul className="space-y-2">
            {section.items.map((item) => (
              <li key={item.item_id} className="space-y-1 rounded-md border border-border p-2 text-sm">
                <p className="font-medium">
                  {item.label} <span className="font-normal text-muted-foreground">({item.changes.join(', ')})</span>
                </p>
                {item.fields.map((field) => (
                  <p key={field.field}>{field.tokens ? <Tokens tokens={field.tokens} /> : <span>{show(field.before)} → {show(field.after)}</span>}</p>
                ))}
                {item.highlights.filter((h) => h.tokens || h.before !== h.after).map((h) => (
                  <p key={h.id} className="pl-3">• {h.tokens ? <Tokens tokens={h.tokens} /> : <span>{show(h.before)} → {show(h.after)}</span>}</p>
                ))}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  )
}
