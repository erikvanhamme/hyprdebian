# ~/.bash_aliases

# Colored prompt. Debian's ~/.bashrc colors it only for TERM xterm-color and *-256color, which
# leaves out kitty (xterm-kitty). The window title that ~/.bashrc sets for xterm and rxvt is kept.
if [ -x /usr/bin/tput ] && tput setaf 1 >&/dev/null; then
    PS1='${debian_chroot:+($debian_chroot)}\[\033[01;32m\]\u@\h\[\033[00m\]:\[\033[01;34m\]\w\[\033[00m\]\$ '

    case "$TERM" in
        xterm*|rxvt*)
            PS1="\[\e]0;${debian_chroot:+($debian_chroot)}\u@\h: \w\a\]$PS1"
            ;;
    esac
fi

alias ls='eza --icons=auto'
alias ll='eza -alg --group-directories-first --icons=auto'
alias y='yazi'

# Converts the .wav files below the current folder to 16-bit 44.1 kHz .wav.flac files and deletes
# the .wav files.
alias wav2flac='find . -type f -name "*.wav" -exec ffmpeg -i {} -af aformat=s16:44100 {}.flac \; -delete'

# fzf history search (Ctrl-R)

__fzf_history__() {
  local selected
  selected=$(history | tac | sed 's/ *[0-9]* *//' | fzf --height 75% --reverse --border --color=dark) || return
  READLINE_LINE="$selected"
  READLINE_POINT=${#READLINE_LINE}
}

bind -x '"\C-r": __fzf_history__'
