#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
source "$root/ops/common.sh"

case "${1:-}" in
  stage)
    [[ $# == 1 ]] || fail 'Unexpected stage arguments'
    source "$root/ops/stage.sh"
    ;;
  deploy|rollback)
    [[ ( "$1" == deploy && $# == 4 ) || ( "$1" == rollback && $# == 5 ) ]] || fail 'Owner approval and exact release identity required'
    [[ "$3" == "$release_commit" && "$4" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]{2,100}$ ]] || fail 'Invalid approval binding'
    source "$root/ops/deployment.sh"
    ;;
  *) fail 'Use Invoke-MILRelease.ps1 to validate or select an authorized mode' ;;
esac
