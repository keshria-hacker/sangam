# SUITE_LEDGER_B2 — Suite B section n–z at db0cbb886 (reconciled)

Lane Suite B2, owner-approved 2026-12-24. Exact HEAD tested:
`db0cbb886fac654081c9402f860093f6b7488eb0` (`development-one`).
Method: isolated runner only, `--cached-embeddings`, unique short
workspace scratch per section, `-v --tb=line -rfEs`. The 1,241
`tests/test_[n-z]*.py` files were split into 77 non-overlapping
sections (48×20-file sections; 15 heavy sections that timed out
at 1,500 s under multi-lane contention or were interrupted by VM
restarts were re-split into 29×10-file sections and rerun whole).
Coverage verified exact: 1,241 unique files = the full n–z glob.
This is a **reconciled** stitched total, never one green full run
(PREOWNER_GATE §8 counting rules). Counts are from runner output.

## Reconciled total (n–z)

- Collected: **10013**
- Passed: **9881**
- Failed: **19**
- Skipped: **106**
- Errored: **7**

Delta vs SUITE_LEDGER_B at `bf49e04f2` (9,527 passed / 324 failed /
106 skipped / 17 errors): failures 324 → 19, errors 17 → 7,
skips unchanged at 106; collected grew with new tests.

## Known-failure ledger (every failing/erroring nodeid)

### Failed (19)

- `tests/test_p23_qa_windows.py::test_relative_to_always_as_posix_in_tests` (section s05)
- `tests/test_p28_perf_stress.py::test_deeply_nested_settings_blob_degrades` (section s07)
- `tests/test_p32_perf_stress.py::test_settings_get_migration_cannot_clobber_concurrent_put` (section s08)
- `tests/test_p36_auto_agent.py::test_evaluate_concurrent_different_keys_one_spends` (section s09)
- `tests/test_p3_11_run_board.py::test_lifecycle_board_derives_stages_from_recorded_steps` (section r11-0)
- `tests/test_p3_11_run_board.py::test_board_endpoint_lifecycle_and_loop` (section r11-0)
- `tests/test_p3_52_agent_skills.py::test_scaffold_install_then_registry_loads_it` (section r13-0)
- `tests/test_p51b106_b.py::test_date_time_unit_twins` (section s21)
- `tests/test_p51b13_b_features.py::test_hinglish_and_lowercase_month_dates` (section s26)
- `tests/test_p51b15_b.py::test_currency_prefix_scale_fraction_only_ordinal_date` (section s27)
- `tests/test_p51b16_b.py::test_currency_context_k_inr_rs_invoice_tail` (section s27)
- `tests/test_p51b16_b.py::test_word_day_and_iso_slash_dates` (section s27)
- `tests/test_p51b17_b.py::test_slash_month_and_sept_dates` (section s27)
- `tests/test_p51b96_b.py::test_convert_into_and_saal_din` (section s50)
- `tests/test_performance_cluster.py::test_ttft_and_stage_timings_on_real_stream_route` (section r54-1)
- `tests/test_requirement_registry.py::test_committed_registry_matches_regeneration` (section r56-1)
- `tests/test_stab10_design_slop.py::test_checker_is_clean_on_the_fixed_tree` (section r59-1)
- `tests/test_stab10_design_slop.py::test_checker_json_output_parses` (section r59-1)
- `tests/test_stab10_ui_finish_gate.py::test_slop_checker_runs_clean` (section r59-1)

### Errored (7, all setup errors in one section)

- `tests/test_ref4_controls.py::test_theme_toggle_cycles_all_five_with_toast` (section r56-1)
- `tests/test_ref4_controls.py::test_theme_toggle_preserves_system_and_high_contrast` (section r56-1)
- `tests/test_ref4_controls.py::test_show_thinking_setting_and_tune_share_one_store` (section r56-1)
- `tests/test_ref4_controls.py::test_library_capability_rows_are_read_only` (section r56-1)
- `tests/test_ref4_controls.py::test_friendly_editor_only_rows_are_gone` (section r56-1)
- `tests/test_ref4_controls.py::test_tune_divergence_indicator_and_reset` (section r56-1)
- `tests/test_ref4_controls.py::test_workspace_memory_lives_in_privacy_not_picker` (section r56-1)

Error cause: Chromium `SingletonSocket` path too long in the
isolated scratch (Playwright launch), not an app assertion.

### Isolated rerun of all 26 nodeids (short scratch `~/workspace/q2`)

17 failed, 9 passed. Passed on rerun (named, not deleted from
the ledger above): the 7 `test_ref4_controls` errors (short
scratch fixes the socket path),
`tests/test_p36_auto_agent.py::test_evaluate_concurrent_different_keys_one_spends`
and `tests/test_performance_cluster.py::test_ttft_and_stage_timings_on_real_stream_route`
(contention-sensitive; both failed only in the parallel run).
The other 17 failures reproduced exactly in isolation and are
the open ledger for fix lanes.

## Skips (106, with reasons)

- 71× Not yet implemented
- 7× OpenAIProvider not yet implemented
- 6× PolicyAdapter not yet implemented
- 4× no SANGAM_MOTION_ENGINE_PYTHON with manim (real-render tests skip)
- 4× build_chat_request not yet implemented
- 4× PolicySelector not yet implemented
- 4× AnthropicProvider not yet implemented
- 2× LLMClient not yet implemented
- 1× structure audit needs the git tree (isolated copy has none)
- 1× ProviderRegistry not yet implemented
- 1× ProviderFactory not yet implemented
- 1× Live-only test; set SANGAM_LIVE_NETWORK=1 to run it

Skip files: `test_policy_integration.py`, `test_policy_module.py`,
`test_provider_adapters.py` (not-yet-implemented placeholders),
`test_p3_41_motion_explainer.py` (no manim engine),
`test_p51b5_e_desktop.py` (needs git tree), `test_websearch.py`
(live-network only). Skipped live legs are untested, not passed.

## Section counts

| Section | Files | Collected | Passed | Failed | Skipped | Error | Range |
|---|---:|---:|---:|---:|---:|---:|---|
| s00 | 20 | 251 | 251 | 0 | 0 | 0 | `tests/test_opt1_code_graph_off_loop.py` .. `tests/test_p11_artwork.py` |
| s01 | 20 | 225 | 225 | 0 | 0 | 0 | `tests/test_p11_auto_agent.py` .. `tests/test_p13_ui_round6.py` |
| s02 | 20 | 171 | 171 | 0 | 0 | 0 | `tests/test_p14_auto_agent.py` .. `tests/test_p16_ref2.py` |
| s03 | 20 | 195 | 195 | 0 | 0 | 0 | `tests/test_p16_ref3_icons.py` .. `tests/test_p19_plan.py` |
| s04 | 20 | 201 | 201 | 0 | 0 | 0 | `tests/test_p19_ui12.py` .. `tests/test_p22_office.py` |
| s05 | 20 | 197 | 196 | 1 | 0 | 0 | `tests/test_p22_perf_stress.py` .. `tests/test_p25_creative_everyday.py` |
| s06 | 20 | 252 | 252 | 0 | 0 | 0 | `tests/test_p25_extract_rag.py` .. `tests/test_p28_extract_rag.py` |
| s07 | 20 | 223 | 222 | 1 | 0 | 0 | `tests/test_p28_office.py` .. `tests/test_p31_creative_everyday.py` |
| s08 | 20 | 261 | 260 | 1 | 0 | 0 | `tests/test_p31_extract_rag.py` .. `tests/test_p34_extract_rag.py` |
| s09 | 20 | 220 | 219 | 1 | 0 | 0 | `tests/test_p34_office.py` .. `tests/test_p37_office.py` |
| s10 | 20 | 183 | 183 | 0 | 0 | 0 | `tests/test_p37_perf_stress.py` .. `tests/test_p39_office.py` |
| r11-0 | 10 | 171 | 169 | 2 | 0 | 0 | `tests/test_p39_perf_stress.py` .. `tests/test_p3_17_browser_judge.py` |
| r11-1 | 10 | 245 | 245 | 0 | 0 | 0 | `tests/test_p3_18_structural_notes.py` .. `tests/test_p3_27_pixel_rag.py` |
| r12-0 | 10 | 129 | 129 | 0 | 0 | 0 | `tests/test_p3_28_notebook_picker_transforms.py` .. `tests/test_p3_35_blind_compare_cookbook.py` |
| r12-1 | 10 | 349 | 345 | 0 | 4 | 0 | `tests/test_p3_36_artifact_recipe.py` .. `tests/test_p3_44_slop_extensions.py` |
| r13-0 | 10 | 177 | 176 | 1 | 0 | 0 | `tests/test_p3_45_setup_presets.py` .. `tests/test_p3_55_render_check_route.py` |
| r13-1 | 10 | 189 | 189 | 0 | 0 | 0 | `tests/test_p3_56_ponytail.py` .. `tests/test_p3_63_f1_turn_outcome.py` |
| r14-0 | 10 | 241 | 241 | 0 | 0 | 0 | `tests/test_p3_63_quality_loop.py` .. `tests/test_p3_71_skill_assertions_versioning_cost.py` |
| r14-1 | 10 | 162 | 162 | 0 | 0 | 0 | `tests/test_p3_72_ambient.py` .. `tests/test_p40_auto_agent.py` |
| s15 | 20 | 198 | 198 | 0 | 0 | 0 | `tests/test_p40_creative_everyday.py` .. `tests/test_p43_auto_agent.py` |
| s16 | 20 | 180 | 180 | 0 | 0 | 0 | `tests/test_p43_creative_everyday.py` .. `tests/test_p46_creative_everyday.py` |
| s17 | 20 | 251 | 251 | 0 | 0 | 0 | `tests/test_p46_extract_rag.py` .. `tests/test_p48_wake.py` |
| s18 | 20 | 183 | 183 | 0 | 0 | 0 | `tests/test_p49_creative_everyday.py` .. `tests/test_p50_auto_agent.py` |
| s19 | 20 | 187 | 187 | 0 | 0 | 0 | `tests/test_p50_creative_everyday.py` .. `tests/test_p51b100_d_desktop.py` |
| s20 | 20 | 134 | 134 | 0 | 0 | 0 | `tests/test_p51b100_f.py` .. `tests/test_p51b106_a.py` |
| s21 | 20 | 138 | 137 | 1 | 0 | 0 | `tests/test_p51b106_b.py` .. `tests/test_p51b10_d_desktop.py` |
| s22 | 20 | 96 | 96 | 0 | 0 | 0 | `tests/test_p51b10_e_backend_security.py` .. `tests/test_p51b114_a.py` |
| s23 | 20 | 122 | 122 | 0 | 0 | 0 | `tests/test_p51b114_b.py` .. `tests/test_p51b118_d_desktop.py` |
| s24 | 20 | 113 | 113 | 0 | 0 | 0 | `tests/test_p51b118_f.py` .. `tests/test_p51b121_d_desktop.py` |
| s25 | 20 | 108 | 108 | 0 | 0 | 0 | `tests/test_p51b121_f.py` .. `tests/test_p51b125_b.py` |
| s26 | 20 | 101 | 100 | 1 | 0 | 0 | `tests/test_p51b125_c_settings.py` .. `tests/test_p51b13_b_features.py` |
| s27 | 20 | 103 | 99 | 4 | 0 | 0 | `tests/test_p51b13_c_ui.py` .. `tests/test_p51b17_e.py` |
| s28 | 20 | 106 | 106 | 0 | 0 | 0 | `tests/test_p51b18_a.py` .. `tests/test_p51b21_e.py` |
| s29 | 20 | 123 | 123 | 0 | 0 | 0 | `tests/test_p51b21_g.py` .. `tests/test_p51b24_d.py` |
| s30 | 20 | 46 | 46 | 0 | 0 | 0 | `tests/test_p51b24_e.py` .. `tests/test_p51b28_f.py` |
| s31 | 20 | 57 | 57 | 0 | 0 | 0 | `tests/test_p51b29_a.py` .. `tests/test_p51b31_c.py` |
| s32 | 20 | 27 | 27 | 0 | 0 | 0 | `tests/test_p51b31_d.py` .. `tests/test_p51b34_e.py` |
| s33 | 20 | 27 | 27 | 0 | 0 | 0 | `tests/test_p51b34_f.py` .. `tests/test_p51b38_a.py` |
| s34 | 20 | 67 | 67 | 0 | 0 | 0 | `tests/test_p51b38_b.py` .. `tests/test_p51b40_d.py` |
| s35 | 20 | 31 | 31 | 0 | 0 | 0 | `tests/test_p51b40_e.py` .. `tests/test_p51b43_f.py` |
| s36 | 20 | 26 | 26 | 0 | 0 | 0 | `tests/test_p51b44_a.py` .. `tests/test_p51b47_b.py` |
| s37 | 20 | 52 | 52 | 0 | 0 | 0 | `tests/test_p51b47_c.py` .. `tests/test_p51b4_d_ui.py` |
| s38 | 20 | 36 | 36 | 0 | 0 | 0 | `tests/test_p51b4_e_desktop.py` .. `tests/test_p51b53_a.py` |
| s39 | 20 | 23 | 23 | 0 | 0 | 0 | `tests/test_p51b53_b.py` .. `tests/test_p51b56_c.py` |
| s40 | 20 | 23 | 23 | 0 | 0 | 0 | `tests/test_p51b56_d.py` .. `tests/test_p51b59_e.py` |
| s41 | 20 | 55 | 54 | 0 | 1 | 0 | `tests/test_p51b59_f.py` .. `tests/test_p51b62_b.py` |
| s42 | 20 | 23 | 23 | 0 | 0 | 0 | `tests/test_p51b62_c.py` .. `tests/test_p51b65_d.py` |
| s43 | 20 | 24 | 24 | 0 | 0 | 0 | `tests/test_p51b65_e.py` .. `tests/test_p51b68_f.py` |
| s44 | 20 | 46 | 46 | 0 | 0 | 0 | `tests/test_p51b69_a.py` .. `tests/test_p51b71_c.py` |
| s45 | 20 | 23 | 23 | 0 | 0 | 0 | `tests/test_p51b71_d.py` .. `tests/test_p51b74_e.py` |
| s46 | 20 | 68 | 68 | 0 | 0 | 0 | `tests/test_p51b74_f.py` .. `tests/test_p51b78_b.py` |
| s47 | 20 | 132 | 132 | 0 | 0 | 0 | `tests/test_p51b78_c.py` .. `tests/test_p51b81_d_desktop.py` |
| s48 | 20 | 139 | 139 | 0 | 0 | 0 | `tests/test_p51b81_f.py` .. `tests/test_p51b87_f.py` |
| s49 | 20 | 100 | 100 | 0 | 0 | 0 | `tests/test_p51b88_c_settings.py` .. `tests/test_p51b93_a.py` |
| s50 | 20 | 125 | 124 | 1 | 0 | 0 | `tests/test_p51b93_b.py` .. `tests/test_p51b98_f.py` |
| s51 | 20 | 166 | 166 | 0 | 0 | 0 | `tests/test_p51b99_a.py` .. `tests/test_p7_11_artifact_kv_notes_prompts.py` |
| r52-0 | 10 | 83 | 83 | 0 | 0 | 0 | `tests/test_p7_11b_preferences.py` .. `tests/test_p7_2_account_security.py` |
| r52-1 | 10 | 95 | 95 | 0 | 0 | 0 | `tests/test_p7_2b_mobile_qr.py` .. `tests/test_p8_agent2_depth.py` |
| r53-0 | 10 | 95 | 95 | 0 | 0 | 0 | `tests/test_p8_big1.py` .. `tests/test_p8_eval2_depth.py` |
| r53-1 | 10 | 90 | 90 | 0 | 0 | 0 | `tests/test_p8_ext1.py` .. `tests/test_p8_ui2_surface.py` |
| r54-0 | 10 | 110 | 110 | 0 | 0 | 0 | `tests/test_p9_agent_live.py` .. `tests/test_p9_ui_round2.py` |
| r54-1 | 10 | 105 | 104 | 1 | 0 | 0 | `tests/test_p9_welcome.py` .. `tests/test_phase2_hybrid_retrieval.py` |
| r55-0 | 10 | 123 | 84 | 0 | 39 | 0 | `tests/test_phase2_remainder.py` .. `tests/test_policy_integration.py` |
| r55-1 | 10 | 281 | 220 | 0 | 61 | 0 | `tests/test_policy_module.py` .. `tests/test_provider_config_validation.py` |
| r56-0 | 10 | 243 | 243 | 0 | 0 | 0 | `tests/test_provider_keys_scoping.py` .. `tests/test_readme_human_2026_12_22.py` |
| r56-1 | 10 | 128 | 120 | 1 | 0 | 7 | `tests/test_ref11_backend_dedup.py` .. `tests/test_resilience.py` |
| r57-0 | 10 | 302 | 302 | 0 | 0 | 0 | `tests/test_resilience_cancel_endpoints.py` .. `tests/test_sb01_effect_kernel.py` |
| r57-1 | 10 | 98 | 98 | 0 | 0 | 0 | `tests/test_sb02_workflow_exec.py` .. `tests/test_schemas.py` |
| r58-0 | 10 | 66 | 66 | 0 | 0 | 0 | `tests/test_security_deployment.py` .. `tests/test_sg0650_sg0657_browser_review_confirm.py` |
| r58-1 | 10 | 96 | 96 | 0 | 0 | 0 | `tests/test_sg0651_browser_structured_extract.py` .. `tests/test_sg0656_browser_early_stop.py` |
| r59-0 | 10 | 83 | 83 | 0 | 0 | 0 | `tests/test_sg0656_browser_handoff.py` .. `tests/test_smoke_route_handlers.py` |
| r59-1 | 10 | 67 | 64 | 3 | 0 | 0 | `tests/test_stab10_design_slop.py` .. `tests/test_stab12_diagram_validation.py` |
| r60-0 | 10 | 105 | 105 | 0 | 0 | 0 | `tests/test_stab12_memory_fusion.py` .. `tests/test_stab8_vendor_libs.py` |
| r60-1 | 10 | 56 | 56 | 0 | 0 | 0 | `tests/test_stab9_dead_code.py` .. `tests/test_swarm_h_docs.py` |
| r61-0 | 10 | 62 | 62 | 0 | 0 | 0 | `tests/test_tabs_refine.py` .. `tests/test_ui_polish2_cluster.py` |
| r61-1 | 10 | 198 | 197 | 0 | 1 | 0 | `tests/test_ui_polish_cluster.py` .. `tests/test_workspace_completeness_cluster.py` |
| r62-0 | 1 | 26 | 26 | 0 | 0 | 0 | `tests/test_workspace_features_cluster.py` .. `tests/test_workspace_features_cluster.py` |

Logs: `test-results/isolated-pytest-suiteb2-{sNN,rNNN,rerun26}.log`
in the Suite B2 worktree (untracked). No code was fixed in this
lane; coordinator dispatches fixes. No push, no ZIP, no merge.
