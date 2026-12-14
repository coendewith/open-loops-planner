# Refresh the planner

Work in my private Open Loops folder. Read `CLAUDE.md` and follow its run and synchronisation rules. Use this prompt on demand or, if I requested it, on weekdays at 17:30 local time. Update my plan and meeting briefs only. Never run tasks, process sheet edits, clear selections, create external drafts or invoke the manual procedure.

1. Acquire the daily lease. Read `profile.md` and `loops.json`. Take a snapshot and run the protection check.

   ```sh
   python3 handoff.py protect "$RUN/overview.json" "$RUN/messages.json"
   ```

   Leave every returned ID, its parent task and all sibling outputs unchanged, even if a source indicates completion. Do not copy pending edits into the local record.

2. Follow `sweep-brief.md` for enabled sources only. Verify each urgent item, proposed message and closure against the latest source. Preserve existing records when coverage is incomplete. Report gaps and remember the missed dates for the next scan.

3. Merge only independent evidence into `loops.json`. Follow `loops.example.json` for the data format.

   - Keep each ID stable and never reuse it. Give new tasks short lowercase hyphenated IDs. Preserve the first-seen date. Use ISO dates and actual source links. Leave unknown due dates empty using JSON null.
   - Choose a known project and section. Defaults are project `ops` or `other` and section `work`. Estimate the user's effort in minutes. Set `q` to 1 for urgent important work, 2 for important work to plan, 3 for quick urgent work or 4 for later. The build promotes tasks near their due date.
   - Put proposed replies in `outputs` with `head` for the recipient and topic, `text` for the full editable message and optional `link` and `note`. Keep separate deliverables and messages as distinct tasks where appropriate. Preserve the order of multiple outputs.
   - Use `done` for verified completion and `dropped` for verified cancellation, with `closed` and `closed_note`. Retain history. Update `waiting`, project `parts`, `meetings` and dated `milestones` from evidence. Mark major deadlines with `key` set to true and met milestones with `done` set to true. Use the existing project keys. Keep selectors in Roadmap and Completed unchanged.
   - Record the previous successful scan in `meta.previous_sweep` and the current date in `meta.swept_at`. Preserve the workbook identity and other metadata. Avoid advancing the coverage date past a failed scan without recording how to catch up.

4. Merge all verified meeting actions into the separate private `meeting_actions.json` array following `sweep-brief.md`. Keep historical entries and respect protected tasks. This list tracks all owners. Only the user's own verified commitments also belong in Overview.
5. Prepare briefs for the next working day and revisit today's upcoming meetings when circumstances changed. Use the brief format in `prompts/morning.md` without starting another run. Save proposed notes privately. Leave external services read-only apart from the planner and an explicitly configured private briefs document.
6. Follow the refresh branch of **Synchronise a verified change** in `CLAUDE.md`. A fresh check must protect edits added since step 1. Defer any conflicting changes.
7. Append a short summary to `sweeps/<local-date>/summary.md` with coverage, additions, updates, closures and deferrals. Return the sheet link, the brief path or link, the most important next steps and any gaps. Release the lease on every exit.
