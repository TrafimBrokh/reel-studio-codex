# Local task centre

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/studio.py" "project.json" --open
```

Save the edit. Open **Инструменты → Проект → Центр задач**. Pick a [timeline check, caption file or MP4](task_run.md), optionally enter a title, local start time and repeat interval, then add the task. An empty time queues it immediately. Each run takes the most recent version saved by this editor when work starts. Keep referenced media in place.

- **Спрашивать перед каждым запуском** pauses that task for a reply. Click the editor alert to run, postpone for ten minutes, skip one repeat or cancel. Browser notifications are optional, require permission in the open tab and open the same reply panel. Background tabs can delay alerts.
- You can change pending tasks, cancel running work, retry a failed run and download the latest successful result. Removing a finished entry leaves its files in the project's `exports/task-*` directories. Earlier outputs stay there too. Monitor free space for recurring exports.
- The editor server runs one task at a time while the Mac is awake. Closing the tab stops notifications but leaves a running server active. Reopen the same project after stopping the server to resume pending work. A missed series runs once. An interrupted or failed task waits for manual retry. Repeats use fixed 1, 24 or 168 hour intervals, so local times can shift with daylight saving. Starting early or postponing resets the schedule from that time.
- Up to 100 entries per resolved project path live in `~/.local/share/reel-studio/tasks/` on this Mac. Only one editor session can own a project's queue. Moving a project starts a separate queue. No operating-system schedules, remote agents or publishing are involved.
