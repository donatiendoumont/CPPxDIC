#!/bin/bash
# =============================================================================
# submit_csv.sh - prepare the trial CSV and give you the two values your sbatch line needs:
#   CSV = absolute path of the staged CSV   (subject,trial,idx_frame_start,idx_frame_end,frame_jump[,ref_trial])
#   N   = number of data rows = number of array tasks
#   RUN_ID = the run number given with --run (exported; the sbatch passes it to cppxdic --run)
# Resources (--cpus-per-task, --mem, --time) stay on YOUR sbatch line.
# Results go to $OUTPUT_DIR/<subject>/<material>/run<NN>/<trial>/. A copy of the source CSV,
# the staged CSV and configs/ is kept, read-only, in each run<NN>/ folder (trace of the frames used).
#
# Steps: ${FRAME_SCRIPT}  <source csv>  ->  <csv>_staged.csv, then N = its rows.
# FRAME_SCRIPT = the script that computes the frame window of each trial. It is set (full path)
# by the project.env of the project (source mirrored/<project>/project.env), so
# there is nothing to choose by hand. It is required: without it the script stops.
# N must be known BEFORE sbatch (the array size is fixed at submission).
#
# Use it with `source` so that CSV and N are set in your shell:
#     source ~/CPPxDIC/deploy/cluster/submit_csv.sh $PROJECT_DIR/subject_trial.csv --run 1
#     sbatch --array=1-${N} --cpus-per-task=8 --mem=16G --time=02:00:00 \
#            --export=ALL,SUBJECT_TRIAL_CSV=$CSV,WORKDIR=$CONFIG_DIR,RUN_ID=$RUN_ID \
#            deploy/cluster/run_subject_trial_array.sbatch
# (Run directly, `./submit_csv.sh ...` prepares the CSV and prints CSV and N, but cannot set
#  them in your shell.)
#
# Arguments: <csv> --run <NN> [options of ${FRAME_SCRIPT}, e.g. --dry-run --force --mov 4+5]
#   The frame script asks which first frame to track (--start mov|ref answers in advance).
#   csv   source CSV (required, no default). The source is never modified.
#   --run run number, 1-99 (required): results in run<NN>/. Refused when run<NN>/ already holds
#         a different staged CSV (pick another number; nothing is overwritten).
#   frame_jump: write it in the `frame_jump` column of the CSV (empty = dic_params.txt).
#
# Needs: the project variables (source mirrored/<project>/project.env first).
# Nothing is deleted. Does not submit anything.
#
# CHANGELOG
# 2026-11-17  created as submit_subject_trial_csv.sh (prepared + submitted)
# 2026-11-17  renamed submit_csv.sh: only the CSV part; resources stay on the sbatch line
# 2026-11-18  FRAME_SCRIPT variable: choose the frame-window script (rolling by default,
#             standard or oscillation)
# 2026-11-18  project folders: no default CSV (it must be given); FRAME_SCRIPT must
#             be set (by the project.env of the project)
# 2026-12-11  --run <NN> (required): RUN_ID exported, trace of CSV + configs in each run<NN>/;
#             --phase renamed --mov (frame scripts)
# 2026-12-16  trace copies in run<NN>/ are read-only
# 2026-12-18  REF_*.mat of the material folder copied (editable) into each run<NN>/
# 2026-12-11  staged CSV may hold a 6th column ref_trial (reference trial per row, read by cppxdic)
# =============================================================================

# Sourced or executed? (no `set -e` here: it must not close the user's shell)
_sc_sourced=0
[[ "${BASH_SOURCE[0]}" != "${0}" ]] && _sc_sourced=1

_sc_main() {
    local here csv staged n frame_script run="" target="" a
    local -a fargs=()
    here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

    # script that computes the frame window of each trial (bare name = next to this script)
    if [[ -z "${FRAME_SCRIPT:-}" ]]; then
        echo "ERROR: FRAME_SCRIPT is not set: source mirrored/<project>/project.env first" >&2; return 1
    fi
    frame_script="${FRAME_SCRIPT}"
    case "${frame_script}" in /*|./*|../*) ;; *) frame_script="${here}/${frame_script}" ;; esac
    if [[ ! -x "${frame_script}" ]]; then
        echo "ERROR: FRAME_SCRIPT not found or not executable: ${frame_script}" >&2; return 1
    fi

    if [[ -z "${CONFIG_DIR:-}" ]]; then echo "ERROR: CONFIG_DIR is not set: source mirrored/<project>/project.env first" >&2; return 1; fi

    # no default CSV: it must be given (e.g. $PROJECT_DIR/subject_trial.csv)
    csv=""
    if [[ $# -gt 0 && "$1" != --* ]]; then csv="$1"; shift; fi
    if [[ -z "${csv}" ]]; then
        echo "ERROR: give the source CSV: source submit_csv.sh <csv> [options]" >&2; return 1
    fi
    if [[ ! -f "${csv}" ]]; then echo "ERROR: CSV not found: ${csv}" >&2; return 1; fi
    csv="$(cd "$(dirname "${csv}")" && pwd)/$(basename "${csv}")"   # absolute: the sbatch does cd WORKDIR

    # --run <NN> (required) is ours; every other option goes to the frame script
    while [[ $# -gt 0 ]]; do
        a="$1"; shift
        case "${a}" in
            --run) run="${1:-}"; shift || true ;;
            --run=*) run="${a#--run=}" ;;
            --target) target="${1:-}"; shift || true ;;
            --target=*) target="${a#--target=}" ;;
            *) fargs+=("${a}") ;;
        esac
    done
    if [[ -z "${target}" ]]; then target="finger"; fi
    if [[ "${target}" != "finger" && "${target}" != "support" ]]; then
        echo "ERROR: --target must be finger or support (got '${target}')" >&2; return 1
    fi
    if [[ -z "${run}" ]]; then
        echo "ERROR: give the run number: source submit_csv.sh <csv> --run <NN>  (1-99; results in run<NN>/)" >&2; return 1
    fi
    if ! [[ "${run}" =~ ^[0-9]+$ ]] || (( 10#${run} < 1 || 10#${run} > 99 )); then
        echo "ERROR: --run must be a number between 1 and 99 (got '${run}')" >&2; return 1
    fi
    run=$((10#${run}))
    local rundir; rundir="$(printf 'run%02d' "${run}")"

    # 1. staged CSV (a failure here stops everything before any job is submitted)
    echo "Frame script: ${frame_script}"
    "${frame_script}" "${csv}" ${fargs[@]+"${fargs[@]}"} || return 1
    if [[ "${csv}" == *_staged.csv ]]; then staged="${csv}"; else staged="${csv%.csv}_staged.csv"; fi
    if [[ " ${fargs[*]-} " == *" --dry-run "* ]]; then
        echo "(--dry-run: nothing written, CSV, N and RUN_ID not set)"; return 0
    fi
    if [[ ! -f "${staged}" ]]; then echo "ERROR: staged CSV not found: ${staged}" >&2; return 1; fi

    # 2. number of tasks = data rows (no header, comment or blank line)
    n=$(grep -vcE '^\s*(#|"?subject"?,|$)' "${staged}")
    if [[ "${n}" -lt 1 ]]; then echo "ERROR: no data row in ${staged}" >&2; return 1; fi

    # 3. run<NN>/ trace per (subject, material): source CSV, staged CSV, configs/. A run<NN>/
    #    that already holds ANOTHER staged CSV is refused (no overwrite); the same CSV is fine
    #    (resubmission of the same run).
    if [[ -z "${OUTPUT_DIR:-}" ]]; then echo "ERROR: OUTPUT_DIR is not set: source mirrored/<project>/project.env first" >&2; return 1; fi
    local params="${CONFIG_DIR}/dic_params.txt" mat_id conds material subj dest
    mat_id=$(awk -F= '/^[[:space:]]*material_id[[:space:]]*=/{gsub(/[[:space:]]/,"",$2); v=$2} END{print v}' "${params}")
    conds=$(awk -F= '/^[[:space:]]*frictional_conditions[[:space:]]*=/{gsub(/[[:space:]]/,"",$2); v=$2} END{print v}' "${params}")
    material=$(echo "${conds}" | cut -d, -f"${mat_id:-0}" 2>/dev/null)
    if [[ -z "${material}" ]]; then
        echo "ERROR: cannot read the material from ${params} (material_id / frictional_conditions)" >&2; return 1
    fi
    local -a subjects=()
    mapfile -t subjects < <(grep -vE '^\s*(#|"?subject"?,|$)' "${staged}" | cut -d, -f1 | tr -d '"' | sort -u)
    for subj in "${subjects[@]}"; do
        dest="${OUTPUT_DIR}/${subj}/${material}/${rundir}"
        if [[ -f "${dest}/subject_trial_staged.csv" ]] && ! cmp -s "${dest}/subject_trial_staged.csv" "${staged}"; then
            echo "ERROR: ${dest} already holds another staged CSV: choose another --run (run folder left unchanged)" >&2; return 1
        fi
    done
    for subj in "${subjects[@]}"; do
        dest="${OUTPUT_DIR}/${subj}/${material}/${rundir}"
        mkdir -p "${dest}/configs" || return 1
        # read-only copies: editing them has no effect on the run (the job reads the originals).
        # cp -f replaces them when the same run is submitted again.
        cp -f "${staged}" "${dest}/subject_trial_staged.csv" && cp -f "${csv}" "${dest}/subject_trial_source.csv" \
            && cp -f "${CONFIG_DIR}"/*.txt "${dest}/configs/" \
            && chmod a-w "${dest}/subject_trial_staged.csv" "${dest}/subject_trial_source.csv" "${dest}"/configs/*.txt || return 1
        # REF files: one editable copy per run (kept if already there, so your edits survive a
        # resubmission). cppxdic reads these first, else those of the material folder.
        local f
        for f in "${OUTPUT_DIR}/${subj}/${material}"/REF_*.mat; do
            [[ -e "${f}" ]] || continue
            [[ -e "${dest}/$(basename "${f}")" ]] || cp "${f}" "${dest}/" || return 1
            chmod u+w "${dest}/$(basename "${f}")"
        done
        echo "Run trace: ${dest}"
    done

    CSV="${staged}"
    N="${n}"
    export RUN_ID="${run}"
    export TARGET="${target}"
    echo "CSV=${CSV}"
    echo "N=${N}"
    echo "RUN_ID=${RUN_ID}  (results in ${rundir}/)"
    echo "TARGET=${TARGET}  (support: REF_*_SUPPORT_* files, results in <trial>/support/)"
    return 0
}

_sc_main "$@"
_sc_rc=$?
unset -f _sc_main
if [[ ${_sc_sourced} -eq 1 ]]; then
    unset _sc_sourced
    return ${_sc_rc}
else
    exit ${_sc_rc}
fi
