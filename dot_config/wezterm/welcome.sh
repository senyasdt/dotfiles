# Sourced by the initial GUI pane only. The login shell is exec'ed by the caller.
# Keep the display logic in a subshell so it cannot alter the login environment.
(
    [ ! -f "$1/welcome.disabled" ] || exit 0
    art=$1/goldfish.txt
    [ -t 1 ] && [ -r "$art" ] || exit 0
    set -- $(stty size 2>/dev/null)
    [ "${1:-0}" -ge 19 ] && [ "${2:-0}" -ge 68 ] || exit 0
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
    # Print both columns as normal terminal text so the alternate screen
    # restores them together. Fastfetch uses the same $1..$5 colour slots.
    printf '\n'
    {
        # Four empty rows above the nine rows of system information.
        printf '\n\n\n\n'
        printf '\033[36m%s@%s\033[0m\n\n' "$(id -un)" "$(hostname -s)"
        row() { printf '\033[34m%-8s\033[0m%s\n' "$1" "$2"; }
        row OS "$(printf %s "$os" | cut -c1-30)"
        row Kernel "$(uname -r | cut -c1-30)"
        row CPU "$(uname -m)"
        row Shell "${SHELL##*/}"
        row RAM "$memory"
        printf '\n'
        for c in 8 7 6 5 4 3 2 1; do printf '\033[38;5;%sm● ' "$c"; done
        printf '\033[0m\n\n\n'
    } | awk '
        NR == FNR {
            sub(/\r$/, "")
            gsub(/\$1/, "\033[33m")
            gsub(/\$2/, "\033[36m")
            gsub(/\$3/, "\033[34m")
            gsub(/\$4/, "\033[35m")
            gsub(/\$5/, "\033[31m")
            fish[NR] = $0
            next
        }
        { printf "  \033[1m%s\033[0m\033[29G%s\n", fish[FNR], $0 }
        END {
            for (i=FNR+1; i<=16; i++) printf "  \033[1m%s\033[0m\n", fish[i]
        }
    ' "$art" -
    printf '\n'
)
