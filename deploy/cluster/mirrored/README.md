# Mirrored mode: one folder per project

Everything that depends on a project lives in its own folder. `REPORT.md` is the Manneback run report
of the mirrored mode (older, independent of the projects).

| Folder | Project | Raw subjects (`$RAW_DIR`) |
| --- | --- | --- |
| `rolling/` | tractive rolling, sliding | `DD4_rolling`, `NC_rolling` |
| `osc/` | oscillation | `NC_osc` |
| `template/` | starting point for a NEW project: `cp -r template <my_project>`, then edit `project.env` (2 lines) and the CSV | (yours) |

Each project folder contains:

| File | Role |
| --- | --- |
| `project.env` | sets `PROJECT_NAME`, `PROJECT_DIR`, `CONFIG_DIR`, `FRAME_SCRIPT`, `RAW_DIR`, `DATA_DIR`, `OUTPUT_DIR` |
| `configs/` | `dic_params.txt`, `ncorr_params.txt`, `visualization_params.txt` of the project (bind-mounted in the container: no rebuild to change them) |
| `template_<project>.csv` | template of the source CSV: copy it to `subject_trial.csv` then edit |
| `subject_trial.csv` | source CSV (never modified by the scripts); `*_staged.csv` is written next to it |
| `frame_*_complete*.py/.sh` | compute the frame window of each trial from the protocol |

Shared, one level up (`deploy/cluster/`): `frame_standard_complete.py/.sh` (generic, by `MovNo`), `submit_csv.sh`,
`run_subject_trial_array.sbatch`, `cppxdic_mirrored.def`, `monitor_job.sh`, `stage_videos.sh`, `stage_video_mng.sh`, `copy_results_from_cluster.sh`. The folder `deploy/cluster/configs/` is only the
generic default (image defaults, other modes): the parameters actually used are the ones of the project.

## Use

```bash
source ~/CPPxDIC/deploy/cluster/mirrored/osc/project.env      # no default project: choose one in each shell
bash ~/CPPxDIC/deploy/cluster/stage_videos.sh --src-root $RAW_DIR --dst-root $DATA_DIR --subject NC_osc          # dry run
cp $PROJECT_DIR/template_osc.csv $PROJECT_DIR/subject_trial.csv && nano $PROJECT_DIR/subject_trial.csv
source ~/CPPxDIC/deploy/cluster/submit_csv.sh $PROJECT_DIR/subject_trial.csv --run 1   # CSV and run number always given; sets CSV, N, RUN_ID
cd ~/CPPxDIC && sbatch --array=1-${N} --cpus-per-task=8 --mem=16G --time=02:00:00 \
    --export=ALL,SUBJECT_TRIAL_CSV=$CSV,WORKDIR=$CONFIG_DIR,RUN_ID=$RUN_ID deploy/cluster/run_subject_trial_array.sbatch
```

Results: `$OUTPUT_DIR/<subject>/<material>/run<NN>/<trial>/`, all pairs in the same folder (pair files end
in `_pair<k>`: `ncorr<v>_pair<k>.bin`, `check_match_pair<k>.png`; one `dic_info_data.mat` per trial). `submit_csv.sh` keeps a trace of
each run (source CSV, staged CSV, `configs/`) in `run<NN>/` and refuses a `run<NN>` that already holds another
staged CSV. The movements to track are in the CSV column `mov` (called `phase` before 2026-12-11; an old
`phase` header is refused).

Reference files, at material level and shared by all runs: `REF_MASK_<ref trial>_fr<NNNN>_pair<k>.mat` and
`REF_SEED_<ref trial>_fr<NNNN>_pair<k>.mat`, `fr<NNNN>` = frame of the reference trial on which the ROI and seed
were drawn. The reference trial is `ref_trial_id` of `dic_params.txt`, or the optional CSV column `ref_trial` of
the row (one reference trial per row). When the current trial or its first frame differs, the REF image is matched to the first image of the
trial (ncorr) and the ROI/seed are moved; control image `check_match_ref_pair<k>.png`. A failed matching stops
the pair with an error (no silent fallback).

A shell keeps the variables of the last `project.env` it sourced: check with `echo $PROJECT_NAME`.

### Tracking a support (a zone that is not the finger), since 2026-12-22

Same videos (nothing is copied), same CSV rows, same frame window. In MATLAB, `run_prepa_dic(..., 'track_support', true)`
draws the ROI and seed of the support (pairs where it is not visible: skip them) and writes
`REF_MASK_SUPPORT_<ref trial>_fr<NNNN>_pair<k>.mat` / `REF_SEED_SUPPORT_...` next to the finger REF files
(`transfert_references_to_server.m` copies both families). On the server:

```bash
source ~/CPPxDIC/deploy/cluster/submit_csv.sh $PROJECT_DIR/subject_trial.csv --run 3 --target support
# then the same sbatch line as above (it picks up $TARGET from the environment)
```

- Only the pairs that have both support REF files are tracked; the others are skipped with a log line. A pair with
  only one of the two files is an error; no pair at all is an error.
- Results: `run<NN>/<trial>/support/` (same file names as the finger), so finger and support never overwrite each other.
- Parameters: `dic_params_support.txt` and `ncorr_params_support.txt` (same folder as the finger ones) are read on top of
  the finger files, key by key; absent file = finger parameters. They are copied in the run trace like the others.
- `--target finger` (default) is the unchanged behaviour. Same run number as a finger run is fine (separate folders).

### Backward tracking

If `idx_frame_start` is larger than `idx_frame_end` (e.g. 150 and 1), the frames are tracked
in reverse: frame 150 is the reference image (the REF ROI/seed are matched onto it), then
149, ..., 1. Results are indexed in tracking order and `idxframe` in `dic_info_data.mat`
decreases. Displacements and strains are relative to the first tracked frame (150).
`frame_jump` stays positive.
