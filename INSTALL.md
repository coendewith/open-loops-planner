# Install one private planner

The user wants an independent setup. Work through these steps and give them a tested sheet link. The Python scripts work locally. Use the user's approved connectors for Google Sheets and the work sources they choose.

## 1. Prepare a clean folder

- If already in an extracted release, use that folder. Otherwise download [the release ZIP](https://github.com/coendewith/open-loops-planner/releases/latest/download/open-loops-planner.zip) and extract it to a new persistent private folder such as `~/OpenLoops`. Keep it outside shared or tracked folders. Do not initialize a Git remote or push changes. Never overwrite another planner.
- If `loops.json` or `sheet_live.json` exists, this may be a previous installation. Read its workbook identity and inspect its state before resuming. Never reinstall over an existing workbook.
- Check Python 3.10 or later on macOS, Linux or WSL with system time zone data. Read `CLAUDE.md` and inspect the scripts before running them. Run `python3 -m unittest discover` in the folder. These tests use fictional records and temporary files.
- Check for Sheets creation, metadata, row-value reads and native `spreadsheets.batchUpdate` or equivalent. Confirm which work sources are available. Ask the user in one short question which to include and ask for their timezone, role or projects only if unknown. Default to the last 14 days. Use normal connector sign-in, never pasted credentials. If a source is missing, continue with the permitted ones and report the gap. If Sheets writing is unavailable, prepare the folder and identify the specific missing capability. Do not claim a sheet exists.

## 2. Create and verify the blank planner

1. Run `python3 planner.py init --timezone Europe/Amsterdam`, substituting the user's IANA timezone. Fill in the ignored `profile.md` with preferences and approved sources. Add project keys to `loops.json` if known. Keep items, meeting actions, milestones, meetings and parts empty. The example files are for schema reference only.
2. Create a **new, private, native Google spreadsheet** named **Open Loops** in the user's own Drive. Verify ownership and restricted sharing before adding data. Confirm the new spreadsheet contains just one blank grid tab with no values, formulas, tables or other content. Read its numeric tab ID and the spreadsheet ID from metadata. Never use an existing work file. The installer will rename, resize and hide that initial blank tab as Records.
3. Run the following in the planner folder using the returned IDs. A tab ID of 0 is valid.

   ```sh
   python3 planner.py setup "$SPREADSHEET_ID" "$BLANK_TAB_ID"
   ```

4. Load the complete `sheet_setup.json` array directly from disk. Submit it once as the `requests` field of one native Sheets batch update to that exact spreadsheet ID. The array includes the tab creation, formulas, grouping, dropdowns, colors and initial empty reports. Pass it programmatically to the connector. Do not paste it through chat, substitute CSV or replay it on a populated sheet. If the response is uncertain, read metadata before deciding whether any retry is needed.
5. Check that the only visible tabs in order are **Overview**, **Messages**, **Roadmap**, **Meeting actions** and **Completed**. Verify Overview C1 shows zero tasks, C2 prompts for a selection, row 3 ends with Message, Select and JSON, and column F has action validation. Check the editable Messages headers, the three report selectors, and the absence of formula errors. The empty reports should show **No matches**. Check Records is hidden and uses the original blank tab ID. Only after these checks run `python3 planner.py accept`. This saves the local baseline.

## 3. Make the first plan

Follow [the refresh prompt](prompts/refresh.md) for the approved lookback. Use the saved workbook ID. Distinguish commitments, potential actions and work owned by others. Capture separate meeting subtasks by workstream. Keep the original meeting links. Put only the user's verified work in Overview. Use [the task example](loops.example.json) and [the meeting example](meeting_actions.example.json) for structure. Example content stays out of the user's planner.

Run the sync and verification in [the agent guide](CLAUDE.md). Confirm the open count against unique live IDs and verify any draft links, the Roadmap, the meeting action count and completed items. If no sources are connected, leave the planner empty and show how to add a first milestone. Return the private link ending in `/edit#gid=100`, the local folder, coverage dates, missing sources and a short demonstration of selecting a row and copying C2. Never tick a real task as a test.

## 4. Leave the user in control

Leave schedules off. If the user separately asks, their agent can register [refresh](prompts/refresh.md) on weekdays at 17:30 and [morning briefs](prompts/morning.md) on weekdays at 08:30 in the user's timezone. Point each job at this exact private folder and the relevant prompt. Verify its stored schedule. These jobs require access to this folder and the same connectors.

If their agent supports manual tasks, offer **Apply planner changes** with [the manual prompt](prompts/manual.md) and no recurring trigger. Otherwise a direct request to apply checked rows in the planner folder works. Do not set up watchers, edit triggers, a scheduled executor or a webhook. Never send or post a message.

## Recovery

If setup stopped after generating a batch, inspect the recorded workbook. If blank and the IDs match, the pending setup file can still be applied. If installed, verify it before accepting. A failed refresh must keep the last verified snapshot. For a moved computer, transfer the private planner folder securely alongside access to the same workbook. A fresh public ZIP alone has no personal data.
