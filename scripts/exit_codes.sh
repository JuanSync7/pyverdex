#!/bin/sh
# title: exit_codes.sh — the exit codes, and the two ways a shell script ends through them
# summary: Generated from the ExitCode enum of scripts/exit_codes.py by `make exit-codes-sh`; do not edit it, because `make check-exit-codes` fails a copy the enum has moved past. Source it (`. scripts/exit_codes.sh`), then end with `exit "$EXIT_<NAME>"`, with `exit_fail "$EXIT_<NAME>" WHAT ON NEXT` for a failure, or with `exit_passthrough "$status"` for a wrapped tool's status. Sourcing it sets an EXIT trap that prints the script's last stderr line, `<prog>: exit <code> <NAME>: <meaning>`; `exit_fail` puts `WHAT: ON; NEXT` there as the meaning. Inside `$(...)` either function ends only that subshell, where `exit_fail` still prints its line.
# effect: read-only
# shellcheck shell=sh disable=SC2034

# it ran and found nothing wrong, or it skipped and said why -- nothing
EXIT_OK=0

# it ran and the answer is no: a check found something, or the work did not succeed -- read the last stderr line, fix what it names, and run it again
EXIT_FAILED=1

# it refused before judging: wrong usage, bad config, or an input it could not read -- correct the call or the input the last stderr line names, and run it again
EXIT_USAGE=2

# every step it ran passed, and the record it wrote of the run says fail -- read `reasons` in the record the last stderr line names, fix what they name, and run it again
EXIT_RED_RECORD=10

# the backend it was told to use did not answer, so nothing was judged -- start or configure the backend the last stderr line names, and run it again
EXIT_BACKEND_ABSENT=11

# nothing ran: the farm did not start the job within the wait bound and this host had no spare compute -- run it again later, or raise config/project.json launcher.farm.wait_seconds
EXIT_NO_CAPACITY=12

# it ran and found no item to judge, so it cannot answer yes -- give it something to judge, as the last stderr line names, then run it again
EXIT_NOTHING_JUDGED=13

# it refused before judging: a config value is missing or wrong, in config/project.json or a variable it declares -- set or correct each key a `[not set]` or `accepted:` line on stderr names, then run it again
EXIT_CONFIG=14

# it was interrupted before it finished -- run it again; what it had written so far is not a result
EXIT_INTERRUPTED=130

_exit_codes_said=
_exit_codes_wrapped=
_exit_codes_nl='
'

# Print the last line for STATUS, `<prog>: exit <code> <NAME>: <meaning>`, to
# stderr, so stdout stays the script's own. MEANING, when given, replaces the
# status's own.
_exit_codes_say() {
    case "$1" in
    "$EXIT_OK")
        _exit_codes_name=OK
        _exit_codes_text='it ran and found nothing wrong, or it skipped and said why'
        ;;
    "$EXIT_FAILED")
        _exit_codes_name=FAILED
        _exit_codes_text='it ran and the answer is no: a check found something, or the work did not succeed'
        ;;
    "$EXIT_USAGE")
        _exit_codes_name=USAGE
        _exit_codes_text='it refused before judging: wrong usage, bad config, or an input it could not read'
        ;;
    "$EXIT_RED_RECORD")
        _exit_codes_name=RED_RECORD
        _exit_codes_text='every step it ran passed, and the record it wrote of the run says fail'
        ;;
    "$EXIT_BACKEND_ABSENT")
        _exit_codes_name=BACKEND_ABSENT
        _exit_codes_text='the backend it was told to use did not answer, so nothing was judged'
        ;;
    "$EXIT_NO_CAPACITY")
        _exit_codes_name=NO_CAPACITY
        _exit_codes_text='nothing ran: the farm did not start the job within the wait bound and this host had no spare compute'
        ;;
    "$EXIT_NOTHING_JUDGED")
        _exit_codes_name=NOTHING_JUDGED
        _exit_codes_text='it ran and found no item to judge, so it cannot answer yes'
        ;;
    "$EXIT_CONFIG")
        _exit_codes_name=CONFIG
        _exit_codes_text='it refused before judging: a config value is missing or wrong, in config/project.json or a variable it declares'
        ;;
    "$EXIT_INTERRUPTED")
        _exit_codes_name=INTERRUPTED
        _exit_codes_text='it was interrupted before it finished'
        ;;
    *)
        _exit_codes_name=UNLISTED
        _exit_codes_text='this status is not in the exit-code list'
        ;;
    esac
    if [ -n "$_exit_codes_wrapped" ] && [ "$1" != "$EXIT_OK" ]; then
        _exit_codes_name=PASSED_THROUGH
        _exit_codes_text='a tool it ran ended with this status; read what that tool printed above'
    fi
    if [ "$#" -gt 1 ]; then
        _exit_codes_text=$2
    fi
    # A message part may hold a tool's own lines; the last line is one line.
    while :; do
        case "$_exit_codes_text" in
        *"$_exit_codes_nl"*) _exit_codes_text=${_exit_codes_text%%"$_exit_codes_nl"*}' '${_exit_codes_text#*"$_exit_codes_nl"} ;;
        *) break ;;
        esac
    done
    # A stderr nobody reads must not change the status.
    trap '' PIPE
    printf '%s: exit %s %s: %s\n' "${0##*/}" "$1" "$_exit_codes_name" "$_exit_codes_text" >&2 || :
    _exit_codes_said=1
}

# Print the last line for STATUS unless this shell has. The EXIT trap below
# calls it; a script that sets its own EXIT trap starts it with
# `exit_line "$?"`.
exit_line() {
    [ -n "$_exit_codes_said" ] || _exit_codes_say "$1"
}
trap 'exit_line "$?"' EXIT

# Refuse a misuse of this helper: the message on the last line, then EXIT_USAGE.
_exit_codes_refuse() {
    _exit_codes_say "$EXIT_USAGE" "$1"
    exit "$EXIT_USAGE"
}

# End the script with CODE, a member other than OK, and `WHAT: ON; NEXT` as the
# last line's meaning: what failed, on which input, what to do next.
exit_fail() {
    if [ "$#" -ne 4 ]; then
        _exit_codes_refuse "exit_fail: takes four arguments, CODE WHAT ON NEXT, and got $#"
    fi
    case "$1" in
    "$EXIT_FAILED" | "$EXIT_USAGE" | "$EXIT_RED_RECORD" | "$EXIT_BACKEND_ABSENT" | "$EXIT_NO_CAPACITY" | "$EXIT_NOTHING_JUDGED" | "$EXIT_CONFIG" | "$EXIT_INTERRUPTED") ;;
    *) _exit_codes_refuse "exit_fail: $1 is not a failure member; pass \"\$EXIT_<NAME>\" for a member other than OK" ;;
    esac
    for _exit_codes_part in "$2" "$3" "$4"; do
        case "$_exit_codes_part" in
        *[![:space:]]*) ;;
        *) _exit_codes_refuse "exit_fail: a message part is blank; say what failed, on which input and what to do next" ;;
        esac
    done
    # Said here, not by the trap: a subshell such as `$(...)` has no trap.
    _exit_codes_say "$1" "$2: $3; $4"
    exit "$1"
}

# End the script with STATUS, the status a wrapped tool exited with.
exit_passthrough() {
    if [ "$#" -ne 1 ]; then
        _exit_codes_refuse "exit_passthrough: takes one argument, the wrapped tool status, and got $#"
    fi
    # Four digits or more is refused before `[` could overflow on it.
    case "$1" in
    '' | *[!0-9]* | ????*) _exit_codes_refuse "exit_passthrough: $1 is not a status from 0 to 255" ;;
    esac
    if [ "$1" -gt 255 ]; then
        _exit_codes_refuse "exit_passthrough: $1 is not a status from 0 to 255"
    fi
    _exit_codes_wrapped=1
    exit "$1"
}
