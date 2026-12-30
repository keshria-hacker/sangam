# Chat visual baselines

The isolated app opens a fixed saved conversation with one unsent draft. It
captures desktop (1280 × 800), tablet (820 × 900) and mobile (390 × 844) in
dark, light and high contrast. The browser uses CSS-pixel scale, reduced motion
and a fixed locale and time zone. Transient notifications and timestamp digits
are excluded from comparison.

Run from the repository root in the application environment with Playwright
1.64.0 and its Chromium build.

```shell
python -X utf8 tests/e2e/verify_app_smoke.py --visual-only
```

References are grouped by operating system because font rasterization differs
across platforms. The check tolerates small RGB shifts and rejects changes
above 0.4% of the screenshot. It writes the current images and highlighted
differences under `test-results/app-smoke/visual`. Pass `--artifact-dir` to
choose a separate output folder for parallel runs.

Review the current screenshot and its difference image before accepting an
intentional design change. Capture the replacement references and rerun the
comparison after reviewing them.

```shell
python -X utf8 tests/e2e/verify_app_smoke.py --update-visual-baselines
python -X utf8 tests/e2e/verify_app_smoke.py --visual-only
```
