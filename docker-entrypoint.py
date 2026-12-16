"""Entrypoint do contentor: permissões do volume e drop de privilégios.

O volume /data no Pi tem ficheiros de root (cache.json das versões com
bind-mount). Arrancar como root, acertar o dono e baixar para o
utilizador `app` evita partir esse volume ao passar a não-root.
Se já não formos root, corre o comando diretamente.
"""
import os
import pwd
import sys

DATA_DIR = os.environ.get("OSINT_DATA_DIR", "/data")
APP_USER = "app"


def main():
    if os.getuid() == 0:
        try:
            pw = pwd.getpwnam(APP_USER)
        except KeyError:
            pw = None
        if pw is not None:
            try:
                os.makedirs(DATA_DIR, exist_ok=True)
                for root, dirs, files in os.walk(DATA_DIR):
                    os.chown(root, pw.pw_uid, pw.pw_gid)
                    for name in dirs + files:
                        try:
                            os.chown(os.path.join(root, name), pw.pw_uid, pw.pw_gid)
                        except OSError:
                            pass
            except OSError:
                pass  # volume só de leitura: a app funciona sem persistir
            os.setgroups([])
            os.setgid(pw.pw_gid)
            os.setuid(pw.pw_uid)
    os.execvp(sys.argv[1], sys.argv[1:])


if __name__ == "__main__":
    main()
