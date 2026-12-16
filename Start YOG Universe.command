#!/bin/sh
cd "$(dirname "$0")" || exit 1
for python in python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 /Library/Frameworks/Python.framework/Versions/Current/bin/python3; do
    if "$python" -c 'import sys; sys.exit(not ((3, 12) <= sys.version_info[:2] <= (3, 14)))' 2>/dev/null; then
        exec "$python" start.py "$@"
    fi
done
echo 'Install Python 3.12, 3.13 or 3.14 from python.org, then reopen this launcher.'
exit 1
