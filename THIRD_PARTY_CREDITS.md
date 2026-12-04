# Third-party provenance

Existing license and attribution notices remain in [NOTICE](NOTICE) and [LICENSE](LICENSE). The canonical notices file is [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) (2026-12-05, P0 cluster D); the machine-readable composition record is [docs/planning/SBOM.json](docs/planning/SBOM.json). This file records the new research cycle; it is not a completed dependency/license audit.

| Reference | Source | Use in this cycle | License / obligation |
| --- | --- | --- | --- |
| Open WebUI | https://github.com/open-webui/open-webui | Architecture research only; no code/assets copied | Local LICENSE inspected; branding restrictions and exceptions exist. Reuse deferred pending path/version assessment. |
| GitHub Spec Kit | https://github.com/github/spec-kit | General specification/acceptance workflow concept; no templates copied into product | License obligations for future copying still require verification. |
| W3C WAI-ARIA APG | https://www.w3.org/WAI/ARIA/apg/patterns/tabs/ | Keyboard/focus interaction guidance; original Sangam changes | No example source copied. |

The Library loader, section-race, keyboard-focus and render-error repairs are original modifications to Sangam. No new runtime dependency or third-party asset was added. The existing Playwright installation is used for development verification. Reference metadata, including license-file hashes, is in `docs/planning/REFERENCE_INVENTORY.json`; a file hash does not constitute license clearance.
