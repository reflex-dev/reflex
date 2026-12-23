---
tags: Platform
description: Attach supported documents and structured data to a thread and give the agent a clear task for each file.
---

# Files

Choose where the file should be available. For visual references, see [Images](/docs/ai/images/).

````md guide-tabs How to attach a file
### In one thread

Open **+ → Upload** or drag a local file into the thread. For a purchase order, try asking the agent to locate a specific value.

```text prompt
Find the promised delivery date in this purchase order. Quote the line that gives the date. If the date is missing, say so.
```

### Across apps

[Upload a project source](/docs/ai/features/data-explorer/#upload-a-reusable-file) to reuse a versioned CSV, TSV, XLSX, or JSON file. In **Threads**, choose **+ → Use project data** and select the source.

An app can read every file in that source. Upload files with different access requirements separately.
````

````md guide-frame
![Upload and Use project data in the prompt menu.](/docs/platform-guides/options.png)

Choose Upload for a local file or Use project data for a saved source.
````

## Supported File Types

- Documents: `.pdf`, `.doc`, `.docx`, `.odt`, and `.rtf`.
- Spreadsheets: `.xls`, `.xlsx`, `.ods`, `.csv`, and `.tsv`.
- Presentations: `.ppt`, `.pptx`, and `.odp`.
- Text and structured data: `.txt`, `.md`, `.markdown`, `.json`, `.xml`, `.yaml`, and `.yml`.

By default, you can attach up to **20 files per message**, including images. Documents and data files can be up to **50 MB each**. [Images](/docs/ai/images/) have a smaller size limit.

## Give the Agent a Clear Task

For a CSV import, specify what to check before saving any rows.

```text prompt
Use the attached CSV as sample data. Build an import preview that maps the
columns, flags malformed dates, and lets the user exclude invalid rows.
```

An attachment is prompt context. If the app must serve or retain the file at runtime, ask the agent to add the appropriate app asset, upload form, database record, or external storage integration.

Only attach production data approved for use in Reflex. Keep credentials out of attachments. Use [Secrets](/docs/ai/features/secrets/) or an integration form for credentials.
