# Sourced by the initial GUI pane only. The login shell is exec'ed by the caller.
# Keep the display logic in a subshell so it cannot alter the login environment.
(
    [ -t 1 ] && [ -r "$1/frieren.png" ] || exit 0
    command -v base64 >/dev/null || exit 0
    art=$1/frieren.png
    set -- $(stty size 2>/dev/null)
    [ "${1:-0}" -ge 15 ] && [ "${2:-0}" -ge 68 ] || exit 0
    os=$(uname -s)
    case "$os" in
        Darwin)
            os="macOS $(sw_vers -productVersion)"
            memory=$(sysctl -n hw.memsize | awk '{printf "%.1f GiB", $1/1073741824}')
            ;;
        Linux)
            if [ -r /etc/os-release ]; then
                os=$(. /etc/os-release; printf %s "${PRETTY_NAME:-Linux}")
            fi
            memory=$(awk '/^MemTotal:/ {printf "%.1f GiB", $2/1048576}' /proc/meminfo)
            ;;
        *) memory='-' ;;
    esac
    image=$(base64 < "$art" | tr -d '\r\n')
    [ -n "$image" ] || exit 0
    printf '\n\0337\033[5G\033]1337;File=inline=1;width=20;height=11;preserveAspectRatio=1:%s\007\0338\n' "$image"
    printf '\033[29G\033[38;2;152;186;187m%s@%s\033[0m\n\n' "$(id -un)" "$(hostname -s)"
    row() { printf '\033[29G\033[38;2;143;174;216m%-8s\033[0m%s\n' "$1" "$2"; }
    row OS "$(printf %s "$os" | cut -c1-30)"
    row Kernel "$(uname -r | cut -c1-30)"
    row CPU "$(uname -m)"
    row Shell "${SHELL##*/}"
    row RAM "$memory"
    printf '\n\033[29G'
    for c in 8 7 6 5 4 3 2 1; do printf '\033[38;5;%sm● ' "$c"; done
    printf '\033[0m\n\n\n'
)
