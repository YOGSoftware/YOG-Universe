# YOG Universe

YOG Universe is an open-source study app for K–12 learners. Start as a guest, work offline, and choose whether to connect to a school or exchange lessons by invitation.

[Download the latest ZIP](https://github.com/YOGSoftware/YOG-Universe/archive/refs/heads/main.zip) · [Installation guide](GETTING-STARTED.md) · [Privacy and sharing](https://yogsoftware.com/universe/privacy.html)

## Run the full library

Extract the ZIP, open `YOG-Universe-main`, and use CPython 3.12, 3.13 or 3.14. Run **Start YOG Universe.cmd** on Windows, **Start YOG Universe.command** on macOS or `python3 start.py` on Linux. First launch normally downloads dependencies. The [guide](GETTING-STARTED.md) covers offline setup and updates.

The launcher starts a Python service on your computer at `127.0.0.1`. School opens at [/k12/](http://127.0.0.1:8765/k12/) and includes grade-level lessons and practice. Open the [study studio](http://127.0.0.1:8765/learn/) for learning quests and reflections. Keep the launcher open while studying.

## Run the static study studio on its own

The [studio](frontend/dist/) is plain HTML, CSS and JavaScript. You can use its bundled quests without installing the school service. From the extracted folder, run this command on macOS or Linux. On Windows, use `py -3` in place of `python3`.

```sh
python3 -m http.server 8766 --bind 127.0.0.1 --directory frontend/dist
```

Open [the local studio](http://127.0.0.1:8766/). Press Ctrl+C in the terminal when done. Progress belongs to the browser profile and address you used. The studio and School have different lessons and separate practice records.

## Before connecting

The desktop launcher disables learner registration by default. The household or school operating an installation controls its database and backups. Read the [included privacy notice](frontend/interfaces/learning_shared/privacy.html) before enabling accounts or [sharing materials](backend/docs/COMMUNITY.md).

GitHub issues, pull requests and their attachments are public. Keep student information, passwords, invitation keys, progress files and databases out of them. For privacy questions, contact [YOG Software LLC](mailto:office@yogsoftware.com) without including student records.

## License

YOG Software LLC licenses its original software and accompanying software documentation under the [MIT License](LICENSE). Keep the copyright and permission notices with copies or substantial portions of the software. See [materials and software notices](THIRD-PARTY-NOTICES.md) for the separate treatment of learning content, third-party code and data.
