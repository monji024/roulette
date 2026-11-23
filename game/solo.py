import curses
import secrets
import time
from game.art import cylinder_frames
from game.loss import handle_loss
from game.narrator import line
from game.revolver import Revolver
from game.score import GameResult, ScoreManager
from game.sound import toggle_mute
from game.tui import Screen, c_green, c_red, read_nav_key, taunts

stranger_whispers = [
    "Your hand is shaking.",
    "One fewer empty chamber.",
    "Go ahead. Spin it if you need to.",
    "The lamp never blinks.",
    "Still breathing.",
]


def play_solo(win, player_name: str, rule_mode: str = "open", bullets: int = 1):
    screen = Screen(win)
    opp_name = "The Stranger"
    my_wins = 0
    opp_wins = 0

    while True:
        revolver = Revolver(chamber_count=6, bullet_count=bullets)
        my_alive = True
        opp_alive = True
        round_num = 0
        feed = [f"{opp_name} sets the revolver down."]

        def add_log(msg: str):
            feed.append(msg)
            if len(feed) > 20:
                del feed[:-20]

        def render(whisper="", hints=None, flash=None, spin_step=None, modal=None, active_name=None):
            st = revolver.state()
            screen.draw_stage(
                room="the-cellar",
                round_num=round_num,
                rule_mode=rule_mode,
                my_name=player_name,
                opp_name=opp_name,
                chambers=st["chambers"],
                bullets=st["bullets"],
                active_name=active_name,
                feed=feed,
                whisper=whisper,
                hints=hints or [("ESC", "Leave")],
                flash=flash,
                spin_step=spin_step,
                modal=modal,
            )

        starter_is_me = secrets.randbelow(2) == 0
        starter_name = player_name if starter_is_me else opp_name
        screen.animate_coin_toss(starter_name)
        revolver.load(bullets)
        screen.animate_spin(lambda **kw: render(active_name=starter_name, **kw), actor_name=None)
        add_log(f"{starter_name} goes first.")

        turn_is_me = starter_is_me
        aborted = False

        while my_alive and opp_alive:
            if turn_is_me == starter_is_me:
                round_num += 1

            active_name = player_name if turn_is_me else opp_name

            if rule_mode == "spin":
                revolver.spin()
                screen.animate_spin(lambda **kw: render(active_name=active_name, **kw), actor_name=active_name)

            if turn_is_me:
                can_spin = rule_mode == "open"
                hints = [("SPACE/ENTER", "Pull")]
                if can_spin:
                    hints.append(("S", "Spin"))
                hints.extend([("T", "Whisper"), ("R", "Rules")])

                modal = None
                pre_line = line("PRE_TRIGGER")
                action = "pull"

                while True:
                    render(whisper=pre_line, hints=hints, modal=modal, active_name=player_name)
                    key = read_nav_key(win, 180)
                    if key == -1:
                        if modal is None:
                            screen.spin_phase = (screen.spin_phase + 1) % len(cylinder_frames)
                        continue
                    if key == curses.KEY_RESIZE:
                        continue
                    if modal == "rules":
                        if key in (ord("r"), ord("R"), 27, ord(" "), 10, 13):
                            modal = None
                        continue
                    if modal == "taunt":
                        if key in (27, ord("t"), ord("T")):
                            modal = None
                            continue
                        for tk, phrase in taunts:
                            if key == ord(tk):
                                add_log(f'{player_name}: "{phrase}"')
                                modal = None
                                break
                        continue
                    if key in (ord("m"), ord("M")):
                        toggle_mute()
                        continue
                    if key in (ord("q"), ord("Q"), 27):
                        aborted = True
                        break
                    if key in (ord("r"), ord("R")):
                        modal = "rules"
                    elif key in (ord("t"), ord("T")):
                        modal = "taunt"
                    elif key in (10, 13, curses.KEY_ENTER, ord(" "), ord("p"), ord("P")):
                        action = "pull"
                        break
                    elif can_spin and key in (ord("s"), ord("S")):
                        action = "spin_pull"
                        break

                if aborted:
                    return

                if action == "spin_pull":
                    revolver.spin()
                    screen.animate_spin(lambda **kw: render(active_name=player_name, **kw), actor_name=player_name)
                    add_log(f"{player_name} spun the cylinder.")

                if revolver.pull_trigger():
                    my_alive = False
                    screen.animate_pull(lambda **kw: render(active_name=player_name, **kw), player_name, "bang")
                    add_log(f"{player_name} - BANG.")
                else:
                    screen.animate_pull(lambda **kw: render(active_name=player_name, **kw), player_name, "click")
                    add_log(f"{player_name} - click.")
                    if not revolver.is_ready():
                        revolver.load(bullets)
                        screen.animate_spin(lambda **kw: render(active_name=player_name, **kw), actor_name=None)
            else:
                render(whisper=f"{opp_name} studies the cylinder...", hints=[("WAIT", f"{opp_name}'s turn")], active_name=opp_name)
                time.sleep(0.75)

                if secrets.randbelow(3) == 0:
                    w_line = stranger_whispers[secrets.randbelow(len(stranger_whispers))]
                    add_log(f'{opp_name}: "{w_line}"')
                    render(whisper=f'{opp_name}: "{w_line}"', hints=[("WAIT", f"{opp_name}'s turn")], active_name=opp_name)
                    time.sleep(0.55)

                if rule_mode == "open" and revolver.state()["clicks"] >= 3 and secrets.randbelow(2) == 0:
                    revolver.spin()
                    screen.animate_spin(lambda **kw: render(active_name=opp_name, **kw), actor_name=opp_name)
                    add_log(f"{opp_name} spun the cylinder.")

                if revolver.pull_trigger():
                    opp_alive = False
                    screen.animate_pull(lambda **kw: render(active_name=opp_name, **kw), opp_name, "bang")
                    add_log(f"{opp_name} - BANG.")
                else:
                    screen.animate_pull(lambda **kw: render(active_name=opp_name, **kw), opp_name, "click")
                    add_log(f"{opp_name} - click.")
                    if not revolver.is_ready():
                        revolver.load(bullets)
                        screen.animate_spin(lambda **kw: render(active_name=opp_name, **kw), actor_name=None)

            turn_is_me = not turn_is_me

        won = my_alive and not opp_alive
        if won:
            my_wins += 1
        else:
            opp_wins += 1

        result = GameResult(
            won=won,
            rounds_survived=round_num,
            score=0,
            mode="solo",
            player_name=player_name,
            room_name="the-cellar",
            chambers=6,
            opponent_name=opp_name,
            used_last_chance=False,
        )
        ScoreManager().record(result)

        if not won:
            handle_loss(win, result)

        again = screen.prompt_rematch(
            title="YOU WALKED AWAY" if won else "DEAD",
            color=c_green if won else c_red,
            reason=f"{opp_name} drew the live chamber" if won else f"{player_name} drew the live chamber",
            series_text=f"{player_name} {my_wins} - {opp_wins} {opp_name}",
            extra_lines=[],
            died=not won,
        )
        if not again:
            return
