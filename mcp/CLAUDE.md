# MCP-server

Ettepanekute serveripool (ADR 0058): `server/CLAUDE.md`.

Eraldi pakett `vutt_mcp` — agentide (Claude Code, Codex, Gemini, Antigravity) read-only
ligipääs korpusele üle avaliku API; ainus kirjutus on ootel ettepanek toimetaja koodiga
(ADR 0058). Stdio-transport. Vt `mcp/README.md`
ja spekk `docs/_archive/superpowers/specs/done/2026-08-15-vutt-mcp-server-design.md`.

Viis asja, mis on juba korra katki läinud:
- **Ei tohi importida `server`-it runtime'is** — pipx-venv on isoleeritud. Testid tohivad.
- **`mcp/tests/` ilma `__init__.py`-ta** — pakett `mcp.tests` varjutab repo `tests` paketi.
- **`mcp` sõltuvus AINULT `requirements-dev.txt`-is** — backend-konteiner ei vaja teda ja
  tootmise lukk (`requirements.lock`) ei tohi MCP SDK tõttu liikuda.
- **Iga tööriist `@mcp.tool(structured_output=False)`** — vaikimisi tuleks kaasa
  `structured_content`, mille klienditugi on ebaühtlane.
- **`VuttError` PEAB olema SDK `ToolError` alamtüüp** — alates `mcp` 2.1.0-st
  jõuab mudelini ainult `ToolError`-i sõnum, muu asendub tekstiga
  „Error executing tool X" ja agent kaotab juhise („kasuta `search_works`").

Indeksiseadete leping: `server/meili_settings.py` (ÜKS allikas, mida kasutavad nii
seed-skript kui `meilisearch_ops`) + `mcp/tests/test_meili_contract.py`.
