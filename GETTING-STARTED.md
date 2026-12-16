# Run YOG Universe on your computer

1. **[Download](https://github.com/YOGSoftware/YOG-Universe/archive/refs/heads/main.zip) and extract the entire YOG Universe ZIP.** Open the extracted `YOG-Universe-main` folder. Install CPython 3.12, 3.13 or 3.14 if you need it. Linux distributions that package the standard library separately also need their matching Python venv package. [Python downloads](https://www.python.org/downloads/)
2. **Start the app.** On Windows, double-click **Start YOG Universe.cmd**. On macOS, open **Start YOG Universe.command**. On Linux, open a terminal in the folder and run `python3 start.py`. The terminal command also works on macOS. Windows users can run `py -3 start.py` from the extracted folder.
3. **Choose a grade and begin a lesson.** The first launch installs the Python packages over the internet and prepares the included library. Your browser opens the local School app. Later launches use the installed runtime, including when offline. Keep the launcher window open during use. Press Ctrl+C there to quit. [Open School while running](http://127.0.0.1:8765/k12/)

The library includes 52 K–12 guidance units, 156 practice questions, 1,791 NCES course classifications and 51 state and D.C. reference directories. The course references describe classifications. The lessons and practice questions are original starter materials. External source links need internet access.

For the static study studio alone, follow the [standalone instructions](README.md#run-the-static-study-studio-on-its-own). YOG Universe’s original code is open source under the [MIT License](LICENSE).

## Privacy and accounts

YOG Software LLC is the California-registered publisher. It distributes YOG Universe without hosting or accessing student records. Direct requests about school records to the school or administrator running your installation.

Guest practice needs no account. New learner signups are closed by default. An authorized operator who has arranged the appropriate notices, permissions and student-record procedures can start with `python3 start.py --allow-registration` (Windows uses `py -3 start.py --allow-registration`). Restart without the switch to close signup. Existing accounts can still sign in. The software does not verify parental consent. [Privacy and sharing](frontend/interfaces/learning_shared/privacy.html) · [Third-party materials and reuse](THIRD-PARTY-NOTICES.md)

## Learn with someone else

Open **Community** to preview an invitation from someone you know, download their selected materials, and read them on your device. You can study the bundled library without an account.

To host materials, stop the app and restart it with `python3 start.py --create-admin` (Windows uses `py -3 start.py --create-admin`). Choose a new email identifier, display name and password for this installation, then sign in to School with those credentials. Hosting across the internet also requires a reachable HTTPS address that forwards only the material-sharing route. The setup guide covers the gateway, invitations, expiry and revocation. [Community setup](backend/docs/COMMUNITY.md)

## Keep your learning when updating

Close the launcher, extract the new download to a new folder and start it normally. The launcher reuses the operating system profile below, checks the bundled materials and applies database migrations. Before upgrading a recognized schema, it saves a SQLite backup in the same profile. A changed Python installation or dependency list may require downloading packages again.

| Platform | Local profile |
| --- | --- |
| Windows | `%LOCALAPPDATA%\YOG Universe` |
| macOS | `~/Library/Application Support/YOG Universe` |
| Linux | `$XDG_DATA_HOME/yog-universe` or `~/.local/share/yog-universe` |

Signed-in learning and account records live in `learning.sqlite3`. To back it up, stop the app and copy the profile to a private backup location. Guest progress and downloaded community packs live in the browser used to open School. Use the same browser, local address and port to return to them. A second operating system user gets a separate profile.

For an older operator-managed Howgwartz SQLite installation, stop the old server and run this once, substituting your paths. The launcher checks a copy, migrates it and opens it in an unused profile. On later starts, omit `--import-db` and keep the same `--data-dir`. Use your previous port to retain browser-local progress at the original address.

```sh
python3 start.py --import-db "/path/to/howgwartz.db" --data-dir "/path/to/new-profile" --port 8000
```

## Install with the first computer offline

On an internet-connected computer with the same OS, CPU architecture and Python version, run this from the extracted folder. Transfer the resulting `wheels` folder and the extracted download to the offline computer.

```sh
python3 -m pip download --only-binary=:all: -r backend/requirements.lock --dest wheels
python3 start.py --wheelhouse wheels
```

Run the first command on the connected computer and the second on the offline computer. On Windows use `py -3` in place of `python3`.

## Other launch options

Use `--no-browser` to print the address without opening it, `--setup-only` to prepare the installation without starting the server, or `--port 8766` to choose another port if 8765 is occupied. The launcher binds to `127.0.0.1`. If installation stops early, reopen the launcher to retry.
