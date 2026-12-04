#!/usr/bin/env python3
"""user-report.py — produce a simple user report by parsing /etc/passwd
Usage: python3 user-report.py
"""

import os
import pwd

PASSWD_FILE = "/etc/passwd"


def get_users():
    users = []
    getpwall = getattr(pwd, "getpwall", None)
    if callable(getpwall):
        for p in getpwall():
            users.append({
                'name': p.pw_name,
                'uid': p.pw_uid,
                'home': p.pw_dir,
                'shell': p.pw_shell,
            })
        return users

    # Android's pwd module omits getpwall; parse the standard passwd file there.
    with open(PASSWD_FILE, encoding="utf-8") as passwd:
        for line in passwd:
            fields = line.rstrip("\n").split(":")
            if len(fields) != 7:
                continue
            name, _, uid, _, _, home, shell = fields
            try:
                numeric_uid = int(uid)
            except ValueError:
                continue
            users.append({'name': name, 'uid': numeric_uid, 'home': home, 'shell': shell})
    if not users:
        # Some Android environments expose only the current account through pwd.
        getpwuid = getattr(pwd, "getpwuid", None)
        if callable(getpwuid):
            try:
                p = getpwuid(os.getuid())
            except (KeyError, OSError):
                pass
            else:
                users.append({'name': p.pw_name, 'uid': p.pw_uid, 'home': p.pw_dir, 'shell': p.pw_shell})
    return users


if __name__ == '__main__':
    for u in get_users():
        print(f"{u['uid']:5d} {u['name']:20s} {u['home']:30s} {u['shell']}")
