# MIL Workbench design

Professional UX R1 is a review candidate under Control Protocol v1. Main at baseline review was `d49c2a73eae441c76f82147a8b991152c5eb41c7`. The UX branch starts at PR #30 head `cd0081347ef386110052c3fd1fafe84c4d72dd1d`, which adds the existing React Router security correction. Open Control foundation PR #29 describes the governance approach. This branch adds no competing governance file or dependency change.

## Visual contract

A persistent ink-blue navigation rail identifies the workbench. Neutral surfaces leave room for prices, timestamps, and research evidence. Teal identifies actions, selected navigation, and price lines. Warm amber identifies fixture context and warning banners. Red is paired with error text. Labels and values remain legible in either system appearance through `prefers-color-scheme`. The pre-existing MIL brand image and system font stack stay local.

| Token | Light | Dark | Role |
| --- | --- | --- | --- |
| Canvas | `#f1f4f6` | `#101922` | Workspace |
| Surface | `#ffffff` | `#17232e` | Panels and controls |
| Text | `#182a38` | `#e9f1f5` | Primary reading |
| Muted | `#4d6070` | `#b1c0cc` | Context and units |
| Accent | `#00665b` | `#82dcc7` | Actions and data marks |
| Focus | `#005a9d` | `#99d4ff` | Keyboard outline |
| Control edge | `#788b9a` | `#8195a4` | Input and button boundaries |
| Navigation | `#142534` | `#142534` | Consistent MIL rail |

The workspace gutter scales from 1rem to 2.75rem. Desktop uses a 232px rail, document-width content and two-column panels where information can be compared. At 900px and below, the rail becomes a locally scrolling navigation strip with a separate disclosure. At 600px and below, forms stack and touched inputs and buttons use a 44px minimum height in the modified workbench. Wide tables stay semantic and scroll within their own regions. Numeric columns use tabular digits and right alignment.

## Interaction contract

- Put a focus-visible skip link first. Use standard links, buttons, native details and native search controls. Keep the disclosure keyboard-operable and return focus to its summary on Escape.
- Show an exact page with `aria-current` and its nearest parent on detail routes. Preserve URL and history behavior. Asset parameters use the URL so a saved link or Back restores the query.
- Give each representative page one h1. Announce loading, show real error text with retry where safe, and distinguish a successful empty result from a failed request.
- Keep the dashboard's source and alert values tied to current endpoints. A failed operations query gives an unavailable message.
- Use restrained controls and typography. Research flow counts come from stored screen results. Fixture notices, simulated-only labels, and existing research limitations remain visible.
- Pair close and volume charts with currency, units, dates, sources, and the matching table. The chart presents stored close values and uses the matching label. Users can expand the table to all plotted bars. Disable decorative motion for users requesting reduced motion.
- Use existing route and workspace guards. A read-only market page may retry a failed query. A failed reference-screen mutation surfaces its error before the user elects to run it again.

## Further work

Dedicated review is still needed for complex pages such as chart-heavy backtests, long operational forms, graph visualizations, advanced research tables, and the auth screen. Shared tokens improve these entry points. Their route-specific interactions still require testing. Verify assistive technology, real-device browsers, and readability in those surfaces before claiming site-wide conformance.
