# Crash reporting

If FS-UAE detects a crash, it opens the **FS-UAE crashed** window the next time you start it. You can use the log to report the problem yourself. If your build supports crash reporting, you can also send the developer a report to help find the cause. By default, FS-UAE asks you first.

## After a crash

When the last line of the previous session’s log describes a crash, FS-UAE shows that line in the window. **Copy** copies it to the clipboard so you can paste it into a bug report or forum post. **Show log** opens the crashed session’s log in your usual text viewer. If FS-UAE found a report without a crash line, the window can still offer to send the report.

You can choose **Close** or press **Escape** to keep using FS-UAE. If the window was asking whether to send a report, FS-UAE keeps it on your computer and asks again at the next start.

## Sending a crash report

FS-UAE saves the report on your computer when it crashes. If you want to see what you would share, choose **Show report** before sending. This opens the main report as a readable JSON file. The two optional attachments are separate files, and both are off by default.

- **Include the log** adds a record of what happened before the crash, including the configuration, hardware and Kickstart ROM you used. It can contain game titles, disk image names and folder paths. Use **Show log** to read the log when available.
- **Include a memory dump of the stacks** adds a snapshot of the values FS-UAE’s threads were working with when it crashed. This can help the developer understand why a function failed. The snapshot can contain pieces of file paths or other data, and FS-UAE sends it unedited if you select it.

If several reports are waiting for your decision, **Show report** opens the newest one. Your choice applies to all the reports the window asks about.

- **Send** sends the report or reports with the attachments you selected. FS-UAE remembers your attachment choices for next time.
- **Always send** also turns on automatic sending for future reports, using your saved attachment choices.
- **Don't send** deletes the reports and keeps any saved logs.

The window shows the result. If the server accepts a report, you’ll see its ID. If you’re offline or the server is temporarily unavailable, FS-UAE keeps the report and tries again at a later start without asking again. If the server rejects the report permanently, FS-UAE deletes it and keeps the log.

## Settings

Open **Settings → Privacy** to check whether your build can send crash reports. Official releases and official development builds can offer this feature when a reporting destination is configured. Standard builds from source, forks and Linux distributions have reporting turned off. If reporting is unavailable, the Privacy page says so. Crash detection through the log works in every build.

Under **Send crash reports**, choose how FS-UAE should handle reports at startup.

- **Ask** (the default) lets you review each new report and decide whether to send it.
- **Always** sends new reports and any unanswered reports automatically. Use the two attachment checkboxes on this page to choose what to include.
- **Never** skips sending and prompting, including for reports already on disk. Once you restart FS-UAE with this setting, it also stops creating new reports. You can still see the crash line and open the log when available.

FS-UAE reads these settings at startup. If you switch to **Never** during a session and FS-UAE crashes before you restart, it may still save a report locally. If you switch back from **Never**, restart FS-UAE to resume capturing reports. Reports already on disk remain subject to the folder’s cleanup limits.

## Privacy

The main report records the time and type of crash, the thread that crashed and, when available, the address of the fault and the processor registers. It includes stack traces showing which functions the threads were running, and paths and build IDs for the program and libraries involved. It also includes your operating system and FS-UAE version and build. If emulation had started, the report includes the Amiga model, CPU, chipset and whether JIT compilation was enabled.

Each report has its own ID. FS-UAE uses the same anonymous user ID for everyone and disables automatic session tracking. It replaces your home directory with `~` in the report text and in the log copy attached to that report. For example, `/home/alex/Games` becomes `~/Games`. File and folder names can still reveal personal details. The optional memory dump covers thread stacks and registers and can include the original paths.

### Where reports go

When you agree to send a report, FS-UAE sends it over HTTPS to the developer’s project on [Sentry](https://sentry.io/). Sentry processes reports on the developer’s behalf under its privacy terms. Only the developer has access to reports in the project and uses them only to diagnose and fix FS-UAE crashes.

Sentry stores reports in the European Union and deletes them after 30 days. The project is configured to discard IP addresses. When Sentry receives a report, it removes data it recognizes as sensitive, such as passwords.

### Asking for a report to be deleted

If you’d like a report deleted before the 30 days are up, send its report ID to the developer. If you’ve closed the crash window, open **Settings → Privacy → Show crash reports folder** and look in `Sent.txt`. It lists the time and ID of the last 100 reports sent from this installation.

## The files in the crash reports folder

In builds with crash reporting, choose **Settings → Privacy → Show crash reports folder** to open the folder. In any build, you can find the `Crash reports` folder in the [logs directory](Directories.md#logs).

FS-UAE names each crash’s files with the date and time and adds the report ID when available. Files with the same name before the extension belong to the same crash.

| File ending | What it contains |
| --- | --- |
| `.log.txt` | The crashed session’s log. If there’s no matching report, this is a copy of the original log and can include your full home directory path. |
| `.json` | The main report in the readable format that **Show report** opens. |
| `.envelope` | The report in the format used for sending. FS-UAE adds the selected attachments at upload time. |
| `.dmp` | The optional memory dump of the stacks, if available. |
| `.send` | The saved attachment choices for a report waiting to be sent. |

Once a report has been sent, or if you choose **Don't send**, FS-UAE removes its report files and keeps the log. You can also delete an unsent report yourself by removing its files from this folder.

At each startup, FS-UAE keeps files for up to 10 crashes and removes crashes older than 30 days. It always keeps the crash it just detected for that startup. The logs directory also holds `FS-UAE-5.log.txt` for the current session and, by default, `FS-UAE-5.previous.log.txt` for the previous one.

## For developers

In `Settings.ini`, `crash_reports` accepts `always` or `never`. Leaving it out selects **Ask**. The attachment settings are `crash_reports_include_log` and `crash_reports_include_memory_dump`, each set to `1` when selected.

For implementation details, build instructions and tests, see [Crash reporting in the development documentation](Development/Crash%20reporting.md).
