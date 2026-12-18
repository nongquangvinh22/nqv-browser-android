#!/usr/bin/env bash
# Bounded Gradle phase runner with live console output and fail-closed evidence.
set -euo pipefail

if (( $# < 3 )); then
  echo "usage: $0 <phase> <soft-timeout-seconds> <gradle-task> [task ...]" >&2
  exit 64
fi

phase="$1"
soft_timeout="$2"
shift 2
if [[ ! "$phase" =~ ^[a-zA-Z0-9_-]+$ ]] || [[ ! "$soft_timeout" =~ ^[0-9]+$ ]] || (( soft_timeout < 60 || soft_timeout > 900 )) || (( $# == 0 )); then
  echo "::error::Invalid Gradle watchdog arguments."
  exit 64
fi

mkdir -p screenshots
gradle_log="screenshots/gradle-$phase.log"
heartbeat_log="screenshots/gradle-$phase-watchdog.txt"
failure_evidence="screenshots/gradle-$phase-failure-evidence.txt"
thread_dump="screenshots/gradle-$phase-thread-dump.txt"
: > "$gradle_log"
: > "$heartbeat_log"

started_seconds=$SECONDS
last_log_progress_seconds=$SECONDS
last_printed_bytes=0
last_log_bytes=0
thread_dump_written=0
command=(
  ./gradlew
  --no-daemon
  --stacktrace
  --console=plain
  --info
  "$@"
)

{
  printf 'phase=%s\n' "$phase"
  printf 'softTimeoutSeconds=%s\n' "$soft_timeout"
  printf 'javaVersion='
  java -version 2>&1 | sed -n '1,3p'
  printf 'gradleCommand='
  printf '%q ' "\${command[@]}"
  printf '\n'
  printf 'runnerImageOS=%s\n' "\${ImageOS:-unknown}"
  printf 'runnerImageVersion=%s\n' "\${ImageVersion:-unknown}"
  printf 'runnerKernel='
  uname -sr
  printf 'gradleHeap='
  grep -E '^org\.gradle\.jvmargs=' gradle.properties || printf 'not-configured\n'
  printf 'gradleParallel='
  grep -E '^org\.gradle\.parallel=' gradle.properties || printf 'not-configured\n'
  printf 'gradleCache='
  grep -E '^org\.gradle\.caching=' gradle.properties || printf 'not-configured\n'
} | tee -a "$heartbeat_log"

echo "[gradle-watchdog] phase=$phase softTimeoutSeconds=$soft_timeout tasks=$*"

# GNU timeout owns the Gradle process group and preserves the command's real
# status; 124 means this explicit phase deadline expired, not success.
timeout --signal=TERM --kill-after=20s "\${soft_timeout}s" "\${command[@]}" > "$gradle_log" 2>&1 &
monitored_pid=$!

while kill -0 "$monitored_pid" 2>/dev/null; do
  sleep 30
  elapsed=$((SECONDS - started_seconds))
  current_log_bytes="$(wc -c < "$gradle_log")"
  if (( current_log_bytes > last_printed_bytes )); then
    tail -c "+$((last_printed_bytes + 1))" "$gradle_log"
    last_printed_bytes="$current_log_bytes"
  fi
  if (( current_log_bytes > last_log_bytes )); then
    last_log_progress_seconds=$SECONDS
    last_log_bytes="$current_log_bytes"
  fi

  current_task="$(awk '/^> Task / { task=$0 } END { print task }' "$gradle_log")"
  if [[ -z "$current_task" ]]; then
    current_task="task-not-yet-reported"
  fi
  no_output_seconds=$((SECONDS - last_log_progress_seconds))
  heartbeat_line="[gradle-watchdog] heartbeat phase=$phase elapsedSeconds=$elapsed noOutputSeconds=$no_output_seconds pid=$monitored_pid logBytes=$current_log_bytes lastTask=$current_task"
  printf '%s\n' "$heartbeat_line" | tee -a "$heartbeat_log"

  {
    echo "===== heartbeat elapsed=\${elapsed}s ====="
    echo "--- runner load"
    cat /proc/loadavg
    echo "--- runner memory"
    grep -E '^(MemTotal|MemAvailable|SwapTotal|SwapFree):' /proc/meminfo
    echo "--- cgroup memory"
    for metric in /sys/fs/cgroup/memory.current /sys/fs/cgroup/memory.max /sys/fs/cgroup/memory.events /proc/pressure/cpu /proc/pressure/memory; do
      if [[ -r "$metric" ]]; then
        echo "### $metric"
        cat "$metric"
      fi
    done
    echo "--- gradle processes"
    ps -eo pid,ppid,stat,etime,%cpu,%mem,rss,args | awk '/GradleDaemon|GradleWrapperMain|org.gradle.wrapper/ && !/awk/ { print }' | sed -n '1,12p'
  } >> "$heartbeat_log"

  # A silent Gradle phase is not automatically failed: retain a JVM thread
  # dump once after two minutes without log progress, then await the bounded
  # phase deadline. This distinguishes a lock wait from active work/network.
  if (( no_output_seconds >= 120 && thread_dump_written == 0 )); then
    thread_dump_written=1
    daemon_pid="$(ps -eo pid=,args= | awk '/org.gradle.launcher.daemon.bootstrap.GradleDaemon/ && !/awk/ { print $1; exit }')"
    {
      echo "phase=$phase"
      echo "elapsedSeconds=$elapsed"
      echo "noOutputSeconds=$no_output_seconds"
      echo "daemonPid=\${daemon_pid:-not-found}"
      echo "lastTask=$current_task"
      if [[ -n "$daemon_pid" ]] && command -v jcmd >/dev/null 2>&1; then
        echo "threadDumpCommand=jcmd $daemon_pid Thread.print"
      else
        echo "threadDumpUnavailable=Gradle daemon PID or jcmd not found"
      fi
    } > "$thread_dump"
    if [[ -n "$daemon_pid" ]] && command -v jcmd >/dev/null 2>&1; then
      if timeout --signal=TERM --kill-after=2s 15s jcmd "$daemon_pid" Thread.print >> "$thread_dump" 2>&1; then
        echo "[gradle-watchdog] captured JVM thread dump phase=$phase daemonPid=$daemon_pid" | tee -a "$heartbeat_log"
      else
        dump_status=$?
        echo "threadDumpExitCode=$dump_status" >> "$thread_dump"
        echo "[gradle-watchdog] thread dump failed rc=$dump_status phase=$phase" | tee -a "$heartbeat_log"
      fi
    fi
  fi
done

# Drain any final lines written as the Gradle process exited.
final_log_bytes="$(wc -c < "$gradle_log")"
if (( final_log_bytes > last_printed_bytes )); then
  tail -c "+$((last_printed_bytes + 1))" "$gradle_log"
  last_printed_bytes="$final_log_bytes"
fi

set +e
wait "$monitored_pid"
gradle_status=$?
set -e
elapsed=$((SECONDS - started_seconds))

{
  echo "phase=$phase"
  echo "softTimeoutSeconds=$soft_timeout"
  echo "elapsedSeconds=$elapsed"
  echo "gradleExitCode=$gradle_status"
  echo "lastTask=$(awk '/^> Task / { task=$0 } END { print task }' "$gradle_log")"
  echo "logBytes=$(wc -c < "$gradle_log")"
  echo "===== final process inventory ====="
  ps -eo pid,ppid,stat,etime,%cpu,%mem,rss,args | sed -n '1,40p'
  echo "===== final cgroup memory ====="
  for metric in /sys/fs/cgroup/memory.current /sys/fs/cgroup/memory.max /sys/fs/cgroup/memory.events /proc/pressure/cpu /proc/pressure/memory; do
    if [[ -r "$metric" ]]; then
      echo "### $metric"
      cat "$metric"
    fi
  done
} >> "$heartbeat_log"

if (( gradle_status == 0 )); then
  echo "[gradle-watchdog] PASS phase=$phase elapsedSeconds=$elapsed logBytes=$final_log_bytes"
  exit 0
fi

if (( gradle_status == 124 )); then
  classification="GRADLE_PHASE_SOFT_TIMEOUT"
else
  classification="GRADLE_PHASE_FAILED"
fi
{
  echo "classification=$classification"
  echo "phase=$phase"
  echo "gradleExitCode=$gradle_status"
  echo "softTimeoutSeconds=$soft_timeout"
  echo "elapsedSeconds=$elapsed"
  echo "lastTask=$(awk '/^> Task / { task=$0 } END { print task }' "$gradle_log")"
  echo "log=$gradle_log"
  echo "heartbeat=$heartbeat_log"
  if [[ -f "$thread_dump" ]]; then
    echo "threadDump=$thread_dump"
  else
    echo "threadDump=not-captured-before-exit"
  fi
  echo "===== Gradle log tail ====="
  tail -n 100 "$gradle_log"
  echo "===== heartbeat tail ====="
  tail -n 80 "$heartbeat_log"
} > "$failure_evidence"
echo "::error::$classification phase=$phase rc=$gradle_status elapsedSeconds=$elapsed; see $failure_evidence"
exit "$gradle_status"
