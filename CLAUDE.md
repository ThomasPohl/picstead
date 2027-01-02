# Picstead

Private photo library: a nightly run indexes photos, a small service delivers a web app. Read [docs/architecture.md](docs/architecture.md) before larger changes, above all the section “Rules that the code relies on”.

## Languages

- **English only:** code, identifiers, comments, addresses (API and pages), configuration, scripts, log messages, commit messages, documentation, issues and pull requests.
- **The app speaks English and German.** Every text that a user sees needs both languages in the same change:
  - Write it in the code as `t("English text")`, or `rich()` if it contains elements. Values go in braces: `t("Show {trips}", { trips })`.
  - Add the German text to `web/src/de.ts` under the same key. `npm run check` fails without it.
  - Use `LOCALE` from `web/src/i18n.ts` for dates and numbers, never a fixed locale.
  - Prefer whole sentences to parts, because the order of words differs.
- The service sends codes and data, no texts for the page.
- Names of contents, towns and countries are stored in German and are keys in databases. Do not rename them. English names come from `web/src/names.ts`.
- German strings in Python are input to recognize, such as “August 2027 bis …” or folders of Google Takeout. Keep them, and support English next to them.

## Checks

```sh
cd backend && uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run pytest -n auto
cd web && npm ci && npm run build && npm test
shellcheck deploy/install.sh deploy/picstead deploy/test.sh
```

Web tests run in English. Import `./german` first in a test file to test the German texts.

## Rules

- Never commit real photos, private folder names, domains, accounts or credentials. Use `example.org` and the artificial photos of `picstead testdata`.
- Existing installations must survive `git pull`, `deploy/install.sh` and `picstead run`. Migrations are only added, never changed. If somebody has to do something by hand, say so in [docs/raspberry-pi.md](docs/raspberry-pi.md) and in the pull request.
- Check the license of each new dependency, see [docs/licenses.md](docs/licenses.md). No GPL or AGPL in operation.
- Update the documentation in the same change as the code.
