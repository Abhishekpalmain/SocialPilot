# Contributing to SocialPilot

## Getting Started

1. Fork the repository
2. Create a feature branch: `git checkout -b feature/your-feature`
3. Make your changes
4. Test thoroughly across light and dark modes
5. Submit a pull request

## Development Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install fastapi uvicorn pydantic python-dotenv
python backend_main_simple.py
# Open index.html in browser
```

## Code Style

- Python: PEP 8, type hints encouraged, no unused imports
- JavaScript: Vanilla ES6+, no external dependencies beyond Chart.js and D3.js
- CSS: CSS custom properties for theming, BEM-ish naming

## Bug Reports

Use `.github/ISSUE_TEMPLATE/bug_report.md` as your template.

## Pull Request Guidelines

- Keep PRs focused on one feature or fix
- Update HOW_TO.md if you add user-facing features
- Update CHANGELOG.md with your changes
- Test in both light and dark mode
