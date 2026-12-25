# shellcheck shell=bash
# older_names <command>...: runs the command with each older name and its program, such as findwiz searchwiz.
older_names() {
    local pair
    for pair in $APP_ALIASES; do "$@" "${pair%%=*}" "${pair#*=}"; done
}
# right_version <program> <command>: the command must print its own name or the app's, and the version.
right_version() {
    local says
    says=$("${@:2}" --version)
    if [[ "$says" != "$1 $APP_VERSION" && "$says" != "$APP_SLUG $APP_VERSION" ]]; then
        echo "$1 says '$says' and not $APP_VERSION." >&2
        return 1
    fi
}
