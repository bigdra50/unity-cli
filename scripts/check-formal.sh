#!/usr/bin/env bash
# Check formal/relay/RelayLifecycle.tla with TLC. See formal/README.md. Needs Java 11+.
set -euo pipefail

JAR_URL=https://github.com/tlaplus/tlaplus/releases/download/v1.8.0/tla2tools.jar
JAR_SHA256=660e7b331afbf57249801377f8352d12d953c838bf94e1dedd6b4c42bc6766c8
JAR=${TLA2TOOLS_JAR:-${XDG_CACHE_HOME:-$HOME/.cache}/unity-cli/tla2tools-1.8.0.jar}

cd "$(dirname "$0")/../formal/relay"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

if [[ ! -f $JAR ]]; then
  mkdir -p "$(dirname "$JAR")"
  curl -fsSL -o "$work/jar" "$JAR_URL"
  echo "$JAR_SHA256  $work/jar" | sha256sum -c --quiet
  mv "$work/jar" "$JAR"
fi

# tlc <name> <Fixed> <Mutant> [property]: with a property, check only that one
tlc() {
  local cfg="$work/$1.cfg"
  sed -e "s/Fixed = .*/Fixed = $2/" -e "s/Mutant = .*/Mutant = \"$3\"/" RelayLifecycle.cfg >"$cfg"
  if [[ -n ${4:-} ]]; then
    sed -i.bak -E "/^  [A-Z][A-Za-z]+$/{/^  $4$/!d;}" "$cfg"
  fi
  java -XX:+UseParallelGC -cp "$JAR" tlc2.TLC -workers auto -noGenerateSpecTE \
    -metadir "$work/$1" -config "$cfg" RelayLifecycle >"$work/$1.log" 2>&1
}

echo "current code: every property must hold"
if ! tlc current TRUE none; then
  cat "$work/current.log"
  exit 1
fi
grep "distinct states found" "$work/current.log" | tail -1

# A property that cannot fail proves nothing, so each one must catch a broken variant.
failed=0
expect_violation() { # <Fixed> <Mutant> <property>
  local rc=0
  tlc "$3" "$@" || rc=$?
  # TLC exit codes: 12 = invariant violated, 13 = temporal property violated
  if [[ $rc == 12 || $rc == 13 ]]; then
    echo "ok: $3 fails when Fixed=$1 Mutant=$2"
  else
    echo "NG: $3 did not fail when Fixed=$1 Mutant=$2 (TLC exit code $rc)"
    failed=1
  fi
}

echo "broken variants: the named property must fail"
expect_violation FALSE none OnlyPeerOrTimeoutCloses
expect_violation FALSE none DeadIsRemoved
expect_violation FALSE none ExplicitDefaultKept
expect_violation TRUE release_any NewestIsRegistered
expect_violation TRUE no_heartbeat RegisteredIsMonitored
expect_violation TRUE timer_survives NoTimerWhileConnected
expect_violation TRUE no_default DefaultExists
exit $failed
