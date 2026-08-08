# pd-fojo-v.4-share shell activation. Idempotent; safe to re-source.
# Usage: source ./activate.sh   (then `deactivate_fojo` to restore)

_fojo_src="${BASH_SOURCE[0]:-${(%):-%N}}"
_fojo_root="$(cd "$(dirname "$_fojo_src")" && pwd)"
unset _fojo_src

if [ "$FOJO_ROOT" = "$_fojo_root" ]; then
    echo "fojo env already active at $_fojo_root"
    unset _fojo_root
    return 0 2>/dev/null || exit 0
fi

_FOJO_OLD_PATH="$PATH"
_FOJO_OLD_PD="${PD:-}"
_FOJO_OLD_PD_ROMFILE="${PD_ROMFILE:-}"
_FOJO_OLD_FOJO_ROOT="${FOJO_ROOT:-}"

for b in "$_fojo_root/docker-caroll/bin" "$_fojo_root/docker-caroll/pdtools/bin"; do
    case ":$PATH:" in
        *":$b:"*) ;;
        *) PATH="$b:$PATH" ;;
    esac
done
export PATH

export FOJO_ROOT="$_fojo_root"
export PD="$_fojo_root/pd-fojo"
export PD_ROMFILE="$_fojo_root/pd-fojo-v.4.0-basedir/pd.ntsc-final.z64"

deactivate_fojo() {
    export PATH="$_FOJO_OLD_PATH"
    if [ -n "$_FOJO_OLD_PD" ]; then export PD="$_FOJO_OLD_PD"; else unset PD; fi
    if [ -n "$_FOJO_OLD_PD_ROMFILE" ]; then export PD_ROMFILE="$_FOJO_OLD_PD_ROMFILE"; else unset PD_ROMFILE; fi
    if [ -n "$_FOJO_OLD_FOJO_ROOT" ]; then export FOJO_ROOT="$_FOJO_OLD_FOJO_ROOT"; else unset FOJO_ROOT; fi
    unset _FOJO_OLD_PATH _FOJO_OLD_PD _FOJO_OLD_PD_ROMFILE _FOJO_OLD_FOJO_ROOT
    unset -f deactivate_fojo
    echo "fojo env deactivated"
}

unset _fojo_root
echo "fojo env active"
echo "  FOJO_ROOT   = $FOJO_ROOT"
echo "  PD          = $PD"
echo "  PD_ROMFILE  = $PD_ROMFILE"
echo "  PATH        = (prepended docker-caroll/bin and docker-caroll/pdtools/bin)"
echo "run  deactivate_fojo  to restore"
