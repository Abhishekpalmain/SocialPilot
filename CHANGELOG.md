# Changelog

## v2.0.0 — Current

### Added
- 15 pre-populated contacts (up from 6) with varied health scores and backstories
- Contacts view with search, filter chips, and full card grid
- Contact detail modal with health bar, stats, and quick actions
- Draft modal with per-contact tone selector (Casual / Funny / Sincere)
- Action Center with 11 wired actions all opening correct draft modals
- Settings modal with API base URL configuration
- Quick Actions menu (⌘/) with Export CSV, Export JSON, Settings, Import
- Social battery chart + pending threads panel
- D3 graph redraws on dark/light mode switch
- Pipeline status panel with per-component health
- XSS sanitization on all dynamic innerHTML content
- AbortController timeout on all API calls (prevents infinite loading)
- Named modal overlay click handler (prevents event listener accumulation)
- Chart destroy-before-recreate pattern (prevents Chart.js canvas errors)
- Keyboard shortcut for dark mode toggle (⌘D)
- CSV and JSON export with real file download
- Unified health color thresholds (< 30 danger, < 60 warning, 60+ success)

### Fixed
- Search now works on all 15 contacts across all views
- Charts no longer throw "Canvas already in use" on tab switching
- Action Center buttons now open correct draft modals
- Settings modal correctly saves API base URL
- Export CSV triggers actual file download instead of toast-only feedback
- Dark mode health bars now visible (using explicit color classes, not CSS vars)
- Anomaly banner contrast passes WCAG in both light and dark modes
- Pipeline view no longer overflows container on small viewports
- Duplicate notification container removed

### Changed
- `frontend_index.html` renamed to `index.html` (direct launch from root)
- File structure flattened — all files at project root (no `files/` subdirectory)
- CORS policy tightened in demo backend (explicit localhost origins)

## v1.0.0

- Initial release with 6 contacts
- Dashboard, Contacts, Action Center, Social Graph, Pipeline views
- Demo backend with in-memory data store
- Chart.js sentiment and decay charts
- D3.js force-directed social graph
