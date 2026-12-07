# Delegated sessions file

`facts` and `write` accept `--delegated-sessions <file>`: a UTF-8 JSON file with the status of
the sessions the host delegated work to. The skill never starts or queries a launcher; whoever
runs the delegation tool writes the file.

```json
{"sessions": [
  {"session_id": "id1", "task": "review the plan", "family": "codex", "model": "model1",
   "effort": "medium", "cli_session_id": "cli1", "state": "running", "alive": true}
]}
```

1. The top level is an object with a `sessions` list; an empty list means no delegated sessions.
2. Each session carries exactly the eight fields above; extra keys are ignored, a missing key
   is an error.
3. The checkpoint stores the list as `delegated_sessions` (see [checkpoint format](checkpoint-format.md)).
4. Without the flag the checkpoint records `{"not_captured": "no --delegated-sessions file"}`.
5. A missing, unreadable or invalid file stops the command with exit code 1 and a message that
   names the flag and the file; nothing is written.
6. A captured session can still be running: check its status again on resume.
