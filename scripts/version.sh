# shellcheck shell=bash
# right_version <program> <command>: the command must print its own name or the app's, and the version.
right_version() {
    local says
    says=$("${@:2}" --version)
    if [[ "$says" != "$1 $APP_VERSION" && "$says" != "$APP_SLUG $APP_VERSION" ]]; then
        echo "$1 says '$says' and not $APP_VERSION." >&2
        return 1
    fi
}
