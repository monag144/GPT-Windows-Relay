# PCE18 checkpoint test failures

Baseline: `python -B -m unittest discover -s tests -p 'test_*.py' -q` from `windows-relay`: 666 tests, 14 failures. The three foreground egress failures below also reproduce in the focused egress and sender-hotfix run.

- `test_command_courier_hud_settings.CourierHudStartupTests.test_gear_and_checkbox_in_existing_window`: expected compact/expanded dimensions literal absent.
- `test_command_courier_hud_settings.CourierHudStartupTests.test_live_engine_remains_ready_for_new_commands_while_old_delivery_held`: expected `CHATGPT OUTBOX HELD`; actual `Delivery paused • operator action required`.
- `test_command_courier_hud_settings.CourierHudStartupTests.test_pending_chat_send_does_not_mislabel_running_engine_stalled`: expected `CHAT SEND PENDING`; actual `Send pending • verified draft`.
- `test_courier_test_fire.TestFireTests.test_hud_debug_controls_in_existing_settings_not_compact_footer`: expected compact/expanded dimensions literal absent.
- `test_foreground_egress.ForegroundResultTests.test_app_neutral_editor_cannot_blindly_press_enter_or_run_code`: expected chained CR/LF replacement literal absent.
- `test_foreground_egress.ForegroundResultTests.test_foreground_target_auto_focus_requires_unique_writable_editor`: expected `function Get-ForegroundEditable {` absent.
- `test_foreground_egress.ForegroundResultTests.test_source_changes_make_output_independent_from_chatgpt_scanner`: expected fixed two-second foreground probe assignment absent.
- `test_no_local_backups_policy.NoLocalBackupsPolicyTests.test_archive_not_tracked_on_current_working_branch`: Git returned 128, `missing config value GIT_CONFIG_VALUE_0` in test environment.
- `test_original_hud_native_reuse.OriginalHUDReuseTests.test_armed_execution_ready_with_held_delivery_not_mislabeled_failed_engine`: expected delivery-blocked condition literal absent.
- `test_original_hud_native_reuse.OriginalHUDReuseTests.test_existing_top_right_layout_retained`: expected compact/expanded dimensions literal absent.
- `test_original_hud_native_reuse.OriginalHUDReuseTests.test_go_does_not_hide_delivery_hold_when_new_commands_are_ready`: expected delivery-blocked condition literal absent.
- `test_original_hud_native_reuse.OriginalHUDReuseTests.test_historical_outbox_failures_do_not_override_running_engine_ready`: expected `CHATGPT OUTBOX HISTORY • ` literal absent.
- `test_original_hud_native_reuse.OriginalHUDReuseTests.test_native_arm_and_big_go_preserve_original_hud_controls`: expected `auto_send_btn.pack(side="right")` literal absent.
- `test_original_hud_native_reuse.OriginalHUDReuseTests.test_native_hud_exposes_blocked_sender_without_new_window`: expected `DELIVERY BLOCKED` literal absent.

Live diagnosis: PAYCOM-20261215-003 reached `CHAT_DRAFT_READ_MISMATCH`, then its outbound record was marked ABORTED by an operator force clear. The enabled draft was therefore not submitted by the exact-frame gate. Current empty composer UIA value and text reads both have length one and trim to empty. The runner was online and armed at diagnosis; no repair or restart was performed for this checkpoint.
