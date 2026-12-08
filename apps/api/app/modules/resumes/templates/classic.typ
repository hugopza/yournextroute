// ATS-friendly single-column CV template ("classic", v1).
// All data arrives as JSON through sys.inputs: strings are inserted as text,
// never evaluated as markup, so CV content cannot inject Typst code.
#let data = json(bytes(sys.inputs.at("data")))

#set document(title: data.title, author: data.author)
#set page(paper: data.paper, margin: (x: 1.8cm, y: 1.5cm))
#set text(font: "Libertinus Serif", size: 10.5pt, lang: data.lang)
#set par(justify: false, leading: 0.55em, spacing: 0.7em)
#set list(indent: 0.6em, body-indent: 0.5em, spacing: 0.45em)
#show link: set text(fill: rgb("#1f4e8c"))

#let section(title) = block(sticky: true, above: 1.1em, below: 0.55em)[
  #text(size: 11.5pt, weight: "bold", title)
  #v(-0.7em)
  #line(length: 100%, stroke: 0.5pt + rgb("#888888"))
]

#let entry(e) = block(width: 100%, above: 0.8em, below: 0.4em)[
  #block(sticky: true, breakable: false, below: 0.45em)[
    #grid(
      columns: (1fr, auto),
      column-gutter: 1em,
      [
        #text(weight: "bold", e.title)
        #if e.subtitle != none [ — #e.subtitle]
      ],
      align(right, text(e.dates)),
    )
    #if e.location != none or e.link != none {
      v(-0.4em)
      let parts = ()
      if e.location != none { parts.push(text(style: "italic", e.location)) }
      if e.link != none { parts.push(link(e.link, e.link)) }
      parts.join(" · ")
    }
  ]
  #if e.summary != none [#e.summary]
  #if e.highlights.len() > 0 { list(..e.highlights) }
  #if e.keywords != none [#text(size: 9.5pt, e.keywords)]
]

// Header
#align(center)[
  #text(size: 20pt, weight: "bold", data.basics.name)
  #if data.basics.label != none [
    #v(-0.6em)
    #text(size: 11.5pt, data.basics.label)
  ]
  #v(-0.4em)
  #data.basics.contacts.map(c => if c.url != none { link(c.url, c.text) } else { text(c.text) }).join(" | ")
]

#if data.basics.summary != none {
  section(data.labels.summary)
  data.basics.summary
}

#for s in data.sections {
  if s.kind == "entries" and s.entries.len() > 0 {
    section(s.title)
    for e in s.entries { entry(e) }
  } else if s.kind == "lines" and s.lines.len() > 0 {
    section(s.title)
    for l in s.lines {
      block(above: 0.45em, below: 0.45em)[
        #if l.label != none [#text(weight: "bold", l.label + ": ")]#l.text
      ]
    }
  }
}
