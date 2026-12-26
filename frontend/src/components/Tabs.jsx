import { useId, useRef, useState } from 'react'

// Every panel stays in the page, only hidden, so a half-typed message is not
// lost by looking at another tab. Arrow keys, Home and End move between tabs.
// `first` is the tab to open at the start, if not the leftmost one.
export default function Tabs({ label, tabs, first }) {
  const id = useId()
  const buttons = useRef({})
  const [chosen, setChosen] = useState(first ?? tabs[0].key)
  const active = tabs.some((tab) => tab.key === chosen) ? chosen : tabs[0].key

  function handleKey(event) {
    const index = tabs.findIndex((tab) => tab.key === active)
    const next = {
      ArrowRight: (index + 1) % tabs.length,
      ArrowLeft: (index - 1 + tabs.length) % tabs.length,
      Home: 0,
      End: tabs.length - 1,
    }[event.key]
    if (next === undefined) return
    event.preventDefault()
    setChosen(tabs[next].key)
    buttons.current[tabs[next].key]?.focus()
  }

  return (
    <div className="tabs">
      <div className="tab-list" role="tablist" aria-label={label} onKeyDown={handleKey}>
        {tabs.map(({ key, title, icon: Icon }) => (
          <button
            key={key}
            ref={(element) => { buttons.current[key] = element }}
            id={`${id}-tab-${key}`}
            type="button"
            role="tab"
            aria-selected={key === active}
            aria-controls={`${id}-panel-${key}`}
            tabIndex={key === active ? 0 : -1}
            onClick={() => setChosen(key)}
          >
            <Icon size={16} aria-hidden="true" /> {title}
          </button>
        ))}
      </div>
      {tabs.map(({ key, content }) => (
        <div
          key={key}
          className="tab-panel"
          id={`${id}-panel-${key}`}
          role="tabpanel"
          aria-labelledby={`${id}-tab-${key}`}
          hidden={key !== active}
        >
          {content}
        </div>
      ))}
    </div>
  )
}
