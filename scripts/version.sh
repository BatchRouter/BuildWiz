# shellcheck shell=bash
# older_names <command>...: runs the command with each older name and its program, such as findwiz searchwiz.
older_names() {
    local pair
    for pair in $APP_ALIASES; do "$@" "${pair%%=*}" "${pair#*=}"; done
}
# right_version <program> <command>: the command must print the name of one of the app's programs, and the version.
right_version() {
    local says
    says=$("${@:2}" --version)
    if [[ "$says" != *" $APP_VERSION" || " $APP_PROGRAMS " != *" ${says% *} "* ]]; then
        echo "$1 says '$says' and not $APP_VERSION." >&2
        return 1
    fi
}
