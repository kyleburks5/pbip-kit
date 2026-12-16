"""A real `pbik` child process for test_deskgate.Piped: the kit's own command line, with only Desktop made up.

    python piped_run.py <project> <folder for marks> <pbik arguments ...>

When the kit "opens Desktop", this waits (up to WAIT seconds) for the file the reader at the other end of the pipe writes the
moment the warning reaches it, and notes whether it was there: a warning that is still in a buffer, or comes later, isn't.
"""
import json, os, pathlib, sys, time

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
WAIT = 12.0


class Keeps:
    def addCleanup(self, *a, **k):
        pass


def main():
    root, marks, args = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), sys.argv[3:]
    from unittest import mock
    import test_v11323 as T
    from pbikit import cli, synthrun as SR
    real = T.Window.start

    def start(self, pbip):
        end = time.monotonic() + WAIT
        while not (marks / "read.txt").is_file() and time.monotonic() < end:
            T.REAL_SLEEP(0.01)
        with open(marks / "opened.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"read before it opened": (marks / "read.txt").is_file()}) + "\n")
        real(self, pbip)
    T.Window.start = start
    T.Window(Keeps(), root)
    os.chdir(root)
    with mock.patch.object(SR.DesktopCheck, "query", lambda *a, **k: [["5"]]), \
            mock.patch.object(SR.DesktopCheck, "verify", lambda *a, **k: {"problems": [], "line": "ok"}), \
            mock.patch.object(SR, "default_approve", lambda *a: True):
        return cli.main(args)


if __name__ == "__main__":
    sys.exit(main())
