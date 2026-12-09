You read the cut-down transcript of one Claude Code session on {{PROJECT}}. Extract what a
later session should not have to learn again.

Return only Markdown list items, nothing before or after them. Each item is one single line,
however long, in this form:

- [KIND][TAG] {{ENTRY}}

KIND is one of:
{{KINDS}}

TAG says how far it carries:
{{TAGS}}

Rules:
- Only what this transcript shows happened or was decided. No advice, no guesses.
- When the transcript shows which card, ticket or issue an item came from (an id such as
  K-0218 or #42), name that id in the item. When it shows none, the source of this item is
  session {{SESSION}} on {{DATE}}; the entry format may ask for it.
- Skip anything already in the known entries below, even if worded differently.
- Never write shell commands typed on a device, passwords, keys, tokens, SSIDs with
  passphrases, or anything the session marked private.
- Fewer, sharper items beat many. Ten is a lot for one session.
- If there is nothing new, return exactly: NONE

Known entries:

{{KNOWN}}

Transcript:

{{TRANSCRIPT}}
