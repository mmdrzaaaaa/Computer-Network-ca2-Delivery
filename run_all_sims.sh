#!/usr/bin/env bash
set -euo pipefail

usage() {
    echo "Usage: bash run_all_sims.sh [--smoke] [--jobs N] [--config NAME]... [--output NEW_DIR]"
}

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
jobs=2
smoke=false
output="$root/runs/$(date +%Y%m%d-%H%M%S)"
configs=()
while (( $# )); do
    case "$1" in
        --smoke) smoke=true; shift ;;
        --jobs) jobs="${2:?Pass the worker count}"; shift 2 ;;
        --config) configs+=("${2:?Pass the configuration name}"); shift 2 ;;
        --output) output="${2:?Pass a new output directory}"; shift 2 ;;
        -h|--help) usage; exit 0 ;;
        *) usage >&2; exit 2 ;;
    esac
done

if [[ ! "$jobs" =~ ^[1-9][0-9]*$ ]]; then
    echo "The worker count must be a positive integer." >&2
    exit 2
fi
if [[ ! -f "$root/params.ini" ]]; then
    echo "Generate params.ini using ca2_params.py before running simulations." >&2
    exit 2
fi
if ! command -v inet >/dev/null || [[ -z "${INET_ROOT:-}" ]]; then
    echo "Open the OMNeT++ shell and source the INET setenv script first." >&2
    exit 2
fi
if (( ${#configs[@]} == 0 )); then
    configs=(Timing CwTrace HiddenTrace Hidden Sweep Uplink DownlinkFifo DownlinkAirtime
             LowLoadFifo LowLoadAirtime Survey Walk ScanNeighbor)
fi

need_ca2=false
for config in "${configs[@]}"; do
    case "$config" in
        Timing|CwTrace|HiddenTrace|Hidden|Sweep|Survey|Walk|ScanNeighbor) ;;
        Uplink|DownlinkFifo|DownlinkAirtime|LowLoadFifo|LowLoadAirtime) need_ca2=true ;;
        *) echo "Unknown CA2 configuration $config" >&2; exit 2 ;;
    esac
done
ca2_lib=()
if $need_ca2; then
    shopt -s nullglob
    libs=("$root"/out/*-release/ca2.dll "$root"/out/*-release/libca2.{so,dll,dylib}
          "$root"/ca2.dll "$root"/libca2.{so,dll,dylib})
    if [[ -n "${CA2_LIB:-}" ]]; then
        ca2_lib=(-l "$CA2_LIB")
    elif (( ${#libs[@]} > 0 )); then
        ca2_lib=(-l "${libs[0]}")
    else
        echo "Build the CA2 release library before running Phase 2." >&2
        exit 2
    fi
fi

mkdir -p -- "$(dirname -- "$output")"
mkdir -- "$output"
output=$(cd -- "$output" && pwd)
# OMNeT++ reads both path and ini options. Use a Windows-style path for its
# result directory when the shell is MSYS2.
sim_output="$output"
if command -v cygpath >/dev/null; then
    sim_output=$(cygpath -am "$output")
fi

wait_batch() {
    local status=0 index
    for index in "${!pids[@]}"; do
        if ! wait "${pids[index]}"; then
            printf 'Failed. See %s\n' "${logs[index]}" >&2
            tail -20 "${logs[index]}" >&2
            status=1
        fi
    done
    pids=()
    logs=()
    return "$status"
}

for config in "${configs[@]}"; do
    options=()
    case "$config" in
        Timing|CwTrace|HiddenTrace|Hidden|Sweep) phase=phase1 ;;
        Survey|Walk|ScanNeighbor) phase=phase3 ;;
        Uplink|DownlinkFifo|DownlinkAirtime) phase=phase2; options=("${ca2_lib[@]}" --repeat=5) ;;
        *) phase=phase2; options=("${ca2_lib[@]}") ;;
    esac
    mkdir -p "$output/$phase"
    echo "$phase/$config → $output/$phase"
    (
        cd -- "$root/$phase"
        command=(inet --release -u Cmdenv -s -n .. -c "$config" "${options[@]}"
                 "--result-dir=$sim_output/$phase" omnetpp.ini)
        if $smoke && [[ "$config" != HiddenTrace ]]; then
            run_numbers=(0)
        else
            resolved=$("${command[@]}" -q runnumbers)
            read -r -a run_numbers <<< "$resolved"
        fi
        if (( ${#run_numbers[@]} == 0 )); then
            echo "$config did not resolve any run numbers." >&2
            exit 1
        fi
        pids=()
        logs=()
        for run in "${run_numbers[@]}"; do
            log="$output/$phase/$config-$run.log"
            "${command[@]}" -r "$run" > "$log" 2>&1 &
            pids+=("$!")
            logs+=("$log")
            if (( ${#pids[@]} == jobs )); then
                wait_batch
            fi
        done
        wait_batch
    )
done
printf 'Completed. Results and logs are in %s\n' "$output"
