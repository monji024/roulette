import contextlib
import io
import game.score as score_mod
from game.tui import Screen, c_red, read_nav_key


def handle_loss(win, result):
    screen = Screen(win)
    buf = io.StringIO()
    orig_getpass = score_mod.getpass.getpass

    def curses_getpass(prompt="Enter password : ", stream=None):
        lines = buf.getvalue().strip().splitlines()
        buf.seek(0)
        buf.truncate(0)
        err = lines[-1] if lines else ""
        return screen.prompt_password(prompt_text=prompt, error=err)

    score_mod.getpass.getpass = curses_getpass
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            score_mod.josi(result)
    finally:
        score_mod.getpass.getpass = orig_getpass

    leftover = buf.getvalue().strip().splitlines()
    if leftover:
        screen.draw_notice(
            "DEAD",
            [leftover[-1]],
            color=c_red,
            hints=[("ANY KEY", "Continue")],
            show_skull=True,
        )
        read_nav_key(win, -1)
