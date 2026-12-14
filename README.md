# Open Loops

A private Google Sheets planner for your own work. An AI agent gathers commitments from the tools you choose, organizes deadlines and prepares drafts. You decide which tasks to hand back to an agent.

## Start with one prompt

Copy this into an agent with local file access, Python 3.10+ and Google Sheets editing tools. Use a work account approved for the sources you choose.

```text
Set up my private Google Sheets planner from https://github.com/coendewith/open-loops-planner. Download the latest release ZIP, read INSTALL.md and follow it. Use my own accounts and a new private sheet. Ask which sources to include, then build my first 14-day plan with deadlines, editable drafts and meeting subtasks. Keep schedules off and execution manual. Never send or post anything. Return my sheet link and show me how to hand off one task.
```

[Download the ZIP](https://github.com/coendewith/open-loops-planner/releases/latest/download/open-loops-planner.zip) · [Copy the setup prompt](SETUP_PROMPT.md) · [Agent instructions](INSTALL.md)

The ZIP contains code, guides and fictional examples. Each person gets their own local folder and private sheet. You can start with one source. Supported workflows cover Gmail, Google Calendar, Google Drive, Slack, Granola and other meeting notes your agent can read. The installer uses your agent's existing connections. A chat without tools can still work on copied JSON.

## Plan your day

| Tab | What to do |
| --- | --- |
| **Overview** | Scan tasks in priority order. Pick an action, add instructions or open a draft. |
| **Messages** | Edit the full text in column B. Follow **Task →** to return to the matching task. |
| **Roadmap** | Choose weeks or months, a time window and a project. Switch from **Milestones** to **Major only** or **All deadlines**. Expand the **+** above G–J to add personal dates. |
| **Meeting actions** | Pick a project in A2, then one of its workstreams in E2. Filter by owner or status in C2, or search in D2. Open the linked meeting to check the original discussion. **Detected** means the finding needs review. |
| **Completed** | Search the full completion history in C2 or filter by period and project. Dropped work is excluded. |

## Hand off a task

1. Tick **Select** in Overview column O for the rows you want.
2. Choose one route. Copy **C2** with Ctrl+C or ⌘C into a trusted agent for results in chat. Or ask your installed planner agent to **Apply my checked planner rows** to sync the selected changes.
3. Copying leaves the boxes checked. Untick them before a later run. A successful manual run clears the choices it verified.

Selected JSON can include message text, recipients, source links and task context. Review your selection before copying it. If the selection exceeds the cell limit, split it into smaller groups.

**Sheet edits never start work.** The optional [evening refresh](prompts/refresh.md) and [morning meeting check](prompts/morning.md) only prepare the plan and briefs. The [manual task](prompts/manual.md) has no timer. Messages stay drafts.

## Requirements and privacy

Use a persistent private folder on macOS, Linux or WSL with Python 3.10+, standard time zone data and a Sheets connector that can create a private spreadsheet, read values and submit native batch updates. No Python packages or API keys are bundled. Connect services through your agent's normal sign-in flow. The code creates local files and Sheets request data. The agent runs the connectors.

Keep the installed folder private. It contains working notes and drafts after setup. Never upload that folder, private exports or screenshots to this repository. Share the original ZIP link with colleagues. Run `python3 -m unittest discover` to test the template offline.
