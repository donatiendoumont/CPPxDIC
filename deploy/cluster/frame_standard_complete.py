#!/usr/bin/env python3
"""
frame_standard_complete.py - build a staged subject_trial CSV (frame indices only) from a source
CSV that lists subjects, trials and the protocol MOVEMENT NUMBERS to track: only movement numbers
(column MovNo of the protocol .tsv), so any protocol can be used. Used by every project since
2026-12-11 (the rolling-only script with named movements, frame_rolling_complete_csv.py, was
removed; rolling: loading = 3, slide = 4, relax = 5, unloading = 6, so slide+relax = 4+5).

SOURCE CSV (never modified). Columns are recognised by their header name, in any order:
    subject, trial, mov, idx_frame_start, idx_frame_end, frame_jump, ref_trial
(aliases of `mov`: mvt, movement, movements; of the others: start / end / jump / reftrial).
ref_trial (optional): reference trial of the row, i.e. the trial whose REF_MASK/REF_SEED files
are matched to this trial; empty = ref_trial_id of dic_params.txt. It is copied as is to the
staged CSV (one value per row, also after the expansion of a trial group).
The former column name `phase` is refused (renamed `mov` on 2026-12-11).
Only subject, trial and (here or in --mov) the movements are required. Without a header line
the order is subject,trial,idx_frame_start,idx_frame_end,frame_jump,ref_trial.

STEP 1 - expand the trial column (one row per trial). The cell may be:
      5            a single trial
      1:3          a range, inclusive            -> 1, 2, 3
      1:2:9        start:step:stop (Matlab-like) -> 1, 3, 5, 7, 9
      [1,2,7,8]    a list (brackets optional)    -> 1, 2, 7, 8
      [1:3,7,9:10] lists and ranges mixed        -> 1, 2, 3, 7, 9, 10
  A list written with commas must be in brackets or quoted when it is not the last field.
  The other cells of the row are copied on every expanded row.

STEP 2 - frame window of each (subject, trial) from the protocol .tsv of the subject.
  The `mov` cell lists the MovNo values to keep:
      4            one movement
      3+4+5        several movements, joined with '+'   (',' or ';' also work inside quotes)
      3:5          a range, inclusive -> 3, 4, 5
  The window runs from the first frame of the earliest movement to the last frame of the latest
  one. Movements that are not adjacent in the video include the ones in between (a warning is
  printed). An empty cell uses --mov (error if there is none).

  How frames are counted (same rule as the Matlab get_protocol_frame_*):
    - the video contains, in protocol order, the movements whose TrigCam = 1;
    - N(mov) = floor(NrOfCycles[mov] * FpsCam / 1e3)   (NrOfCycles = duration in ms,
      FpsCam read on the first row of the trial);
    - frames are consecutive and 1-based: movement k starts after the frames of the previous
      recorded movements. The sum of N is compared with NbFrCam (a warning when far apart).
  A movement with TrigCam != 1 is not in the video: asking for it is an error.

OUTPUT (the staged CSV) contains ONLY the index columns, ready for cppxdic:
    subject,trial,idx_frame_start,idx_frame_end,frame_jump[,ref_trial]
(ref_trial only when the source CSV has that column; cppxdic reads it as column 6).
Frames are 1-based. frame_jump is never computed: it is copied from the `frame_jump` column of
the source CSV (an empty cell = the dic_params.txt value). Cells idx_frame_start/idx_frame_end
already filled in the source are kept as typed; --force overwrites them. The result goes to
<csv>_staged.csv next to the source, or to --output; the source CSV is never modified (unless
--in-place, after a backup). With --expand-only only step 1 is done (no protocol read).
Standard library only. frame_oscillation_complete.py imports this file (from its own folder or from here).

FIRST TRACKED FRAME (--start, one answer for the whole CSV; asked in the terminal when not given):
    --start mov   the first frame of the selected movement(s), from the protocol;
    --start ref   the frame on which the ROI of the reference trial was drawn: the NNNN of
                  REF_MASK/REF_SEED_<ref>_fr<NNNN>_pair<k>.mat in <OUTPUT_DIR>/<subject>/<material>/
                  (<ref> = ref_trial of the row, else ref_trial_id of dic_params.txt). The SAME
                  frame number is used in every trial of the row's reference. The end frame stays
                  the end of the selected movement(s). The REF files of every processed pair must
                  exist and carry the same frame.
Frames typed by hand in the CSV are kept (--force overwrites them).

Protocol folder searched per subject (change with --protocol-dir-template or --protocol-file):
    {data_root}/{subject}/speckles/{material}/protocol/*.tsv     (exactly one .tsv)

CHANGELOG
2026-11-18  created from frame_rolling_complete_csv.py: movement numbers instead of phase names,
            recorded movements = TrigCam 1, shared pipeline reused by the oscillation script
2026-12-11  optional column ref_trial (reference trial per row), copied to the staged CSV
2026-12-11  frame_rolling_complete_csv.py removed: the rolling project uses this script (4+5 =
            slide+relax, same windows)
2026-12-16  --start mov|ref: first tracked frame = start of the movement(s) or the frame of the
            reference ROI (asked once per CSV when not given)
2026-12-11  column `phase` renamed `mov` and option --phase renamed --mov (no "phase" any more);
            a `phase` header or --phase stops with a message saying to rename it
"""

import argparse
import csv
import datetime
import glob
import math
import os
import re
import shutil
import sys

OUT_HEADER = ["subject", "trial", "idx_frame_start", "idx_frame_end", "frame_jump"]

COLUMN_ALIASES = {"subject": "subject", "trial": "trial",
                  "mov": "mov", "mvt": "mov", "movement": "mov", "movements": "mov",
                  "idx_frame_start": "start", "start": "start",
                  "idx_frame_end": "end", "end": "end",
                  "frame_jump": "jump", "jump": "jump",
                  "ref_trial": "ref", "reftrial": "ref"}
POSITIONAL = ["subject", "trial", "start", "end", "jump", "ref"]
RENAMED_COLUMNS = {"phase": "mov", "phases": "mov"}  # old header -> new header (2026-12-11)
BASE_PROTOCOL_COLUMNS = ["TrialNo", "MovNo", "NrOfCycles", "FpsCam", "NbFrCam", "TrigCam"]


# --------------------------------------------------------------------------- step 1: trials
def expand_trials(cell):
    """'1:3' -> [1,2,3]; '[1,2,7,8]' -> [1,2,7,8]; '1:2:9' -> [1,3,5,7,9]; '5' -> [5]."""
    s = cell.strip().strip("\"'").replace("[", " ").replace("]", " ").strip()
    tokens = [t for t in re.split(r"[,;\s]+", s) if t]
    if not tokens:
        raise ValueError("empty trial cell")
    out = []
    for tok in tokens:
        parts = tok.split(":")
        try:
            nums = [int(p) for p in parts]
        except ValueError:
            raise ValueError(f"invalid trial '{tok}' in '{cell}'")
        if len(nums) == 1:
            out.append(nums[0])
        elif len(nums) in (2, 3):
            a, b = nums[0], nums[-1]
            step = nums[1] if len(nums) == 3 else (1 if b >= a else -1)
            if step == 0:
                raise ValueError(f"step 0 in '{tok}'")
            stop = b + (1 if step > 0 else -1)  # inclusive end, like Matlab a:s:b
            seq = list(range(a, stop, step))
            if not seq:
                raise ValueError(f"empty range '{tok}'")
            out.extend(seq)
        else:
            raise ValueError(f"invalid range '{tok}'")
    for t in out:
        if t < 1:
            raise ValueError(f"trial must be >= 1 (got {t} in '{cell}')")
    return out


def expand_rows(rows):
    """One output row per trial of each input row. Returns (new_rows, n_expanded_cells)."""
    new, n_exp = [], 0
    for r in rows:
        trials = expand_trials(r["trial"])
        if len(trials) > 1 or r["trial"].strip() != str(trials[0]):
            n_exp += 1
        for t in trials:
            nr = dict(r)
            nr["trial"] = str(t)
            new.append(nr)
    return new, n_exp


# --------------------------------------------------------------------------- movements
def parse_movs(cell, default=""):
    """'3+4+5' -> [3,4,5]; '3:5' -> [3,4,5]; '4' -> [4]. Empty cell -> default, else error."""
    s = (cell or "").strip().strip("\"'") or (default or "").strip()
    if not s:
        raise ValueError("no movement given (fill the mov cell or use --mov)")
    s = s.replace("[", " ").replace("]", " ")
    tokens = [t for t in re.split(r"[+,;|&/\s]+", s) if t]
    out = set()
    for tok in tokens:
        try:
            nums = [int(p) for p in tok.split(":")]
        except ValueError:
            raise ValueError(f"invalid movement '{tok}' in '{cell}' (use numbers, '+' and ':')")
        if len(nums) == 1:
            out.add(nums[0])
        elif len(nums) == 2 and nums[1] >= nums[0]:
            out.update(range(nums[0], nums[1] + 1))
        else:
            raise ValueError(f"invalid movement range '{tok}'")
    if not out or min(out) < 1:
        raise ValueError(f"movement numbers must be >= 1 (got '{s}')")
    return sorted(out)


# --------------------------------------------------------------------------- step 2: protocol
def find_protocol_file(args, subject):
    if args.protocol_file:
        return args.protocol_file
    pdir = args.protocol_dir_template.format(data_root=args.data_root, subject=subject,
                                             material=args.material)
    files = sorted(glob.glob(os.path.join(pdir, "*.tsv")))
    if len(files) != 1:
        raise RuntimeError(
            f"{len(files)} .tsv file(s) in {pdir} (expected exactly 1; "
            f"use --protocol-file or --protocol-dir-template)")
    return files[0]


def read_protocol(path, need):
    """Return a list of dict rows (tab-separated, header on the first line)."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f, delimiter="\t")
        rows = [{k.strip(): (v or "").strip() for k, v in r.items() if k is not None}
                for r in reader]
        cols = [c.strip() for c in (reader.fieldnames or [])]
    missing = [c for c in need if c not in cols]
    if missing:
        raise RuntimeError(f"column(s) {missing} missing in {path}; available: {cols}")
    return rows


def trial_rows(rows, trial):
    """Protocol rows (movements) of one trial, in file order, with the integer MovNo in '_mov'."""
    tr = [r for r in rows if r["TrialNo"] != "" and int(float(r["TrialNo"])) == trial]
    if not tr:
        raise RuntimeError(f"trial {trial} is not in the protocol")
    seen = set()
    for r in tr:
        r["_mov"] = int(float(r["MovNo"]))
        if r["_mov"] in seen:
            raise RuntimeError(f"trial {trial}: MovNo {r['_mov']} appears twice in the protocol")
        seen.add(r["_mov"])
    return tr


def build_layout(tr, repeat=None):
    """Consecutive frame ranges of the recorded movements (TrigCam = 1) of one trial.
    repeat(row) -> factor applied to NrOfCycles (default 1; the oscillation script uses Nosc)."""
    fps = float(tr[0]["FpsCam"] or 0)
    nfr_vid = int(float(tr[0]["NbFrCam"] or 0))
    if not fps > 0:
        raise RuntimeError(f"invalid FpsCam={tr[0]['FpsCam']!r} on the first row of the trial")
    seq, last = [], 0
    for r in tr:
        if float(r["TrigCam"] or 0) != 1:
            continue
        dur = float(r["NrOfCycles"]) * (repeat(r) if repeat else 1)   # ms
        n = int(math.floor(dur * fps / 1e3))
        seq.append({"mov": r["_mov"], "start": last + 1, "end": last + n, "n": n, "row": r})
        last += n
    if not seq:
        raise RuntimeError("no movement with TrigCam = 1 in this trial")
    return {"seq": seq, "fps": fps, "nfr_vid": nfr_vid, "total": last}


def window_from_movs(layout, movs):
    """Frame window covering the chosen movements: (start, end, gap)."""
    seq = layout["seq"]
    pos = {s["mov"]: i for i, s in enumerate(seq)}
    missing = [m for m in movs if m not in pos]
    if missing:
        raise RuntimeError(f"movement(s) {missing} are not in the video (TrigCam != 1 or absent); "
                           f"recorded movements: {[s['mov'] for s in seq]}")
    idx = sorted(pos[m] for m in movs)
    empty = [seq[i]["mov"] for i in idx if seq[i]["n"] <= 0]
    if empty:
        raise RuntimeError(f"movement(s) {empty} have 0 frames (duration x fps too small)")
    return {"start": seq[idx[0]]["start"], "end": seq[idx[-1]]["end"],
            "gap": idx != list(range(idx[0], idx[-1] + 1))}


def standard_window(proto, trial, row, args):
    movs = parse_movs(row["mov"], args.mov)
    layout = build_layout(trial_rows(proto, trial))
    w = window_from_movs(layout, movs)
    w.update(movs=movs, label="mov " + "+".join(map(str, movs)), layout=layout, warnings=[])
    return w


# --------------------------------------------------------------------------- first frame
START_QUESTION = """
First tracked frame, for ALL the rows of this CSV:
  1) start of the selected movement(s), from the protocol
  2) frame on which the ROI of the reference trial was drawn (fr<NNNN> of the REF files)"""


def choose_start(args, ap):
    """'mov' or 'ref': --start, else ask in the terminal."""
    if args.start:
        return args.start
    if not sys.stdin.isatty():
        ap.error("give --start mov or --start ref (no terminal to ask the question)")
    print(START_QUESTION)
    while True:
        try:
            answer = input("Choice [1/2]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            sys.exit("\nERROR: no choice made; nothing written.")
        if answer in ("1", "mov"):
            return "mov"
        if answer in ("2", "ref"):
            return "ref"
        print("Please type 1 or 2.")


def read_dic_params(path):
    """key = value lines of dic_params.txt ('#' starts a comment)."""
    if not path or not os.path.isfile(path):
        raise RuntimeError(f"dic_params.txt not found ({path!r}): set CONFIG_DIR (source "
                           "project.env) or give --dic-params")
    params = {}
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            line = line.split("#", 1)[0]
            if "=" in line:
                key, value = line.split("=", 1)
                params[key.strip()] = value.strip()
    return params


def processed_pairs(params):
    """Stereopairs that cppxdic will process: mirrored_pairs, else 1..mirrored_num_pair."""
    listed = [int(t) for t in re.split(r"[,;\s\[\]]+", params.get("mirrored_pairs", "")) if t]
    if listed:
        return listed
    num = int(params.get("mirrored_num_pair") or 0)
    if num < 1:
        raise RuntimeError("mirrored_pairs / mirrored_num_pair not found in dic_params.txt")
    return list(range(1, num + 1))


def reference_frame(ref_dir, ref_trial, pairs):
    """Frame NNNN of REF_MASK/REF_SEED_<ref>_fr<NNNN>_pair<k>.mat, the same for every pair."""
    if not os.path.isdir(ref_dir):
        raise RuntimeError(f"REF folder not found: {ref_dir}")
    names = os.listdir(ref_dir)
    frames = {}
    for kind in ("REF_MASK", "REF_SEED"):
        for k in pairs:
            pat = re.compile(rf"^{kind}_{ref_trial:03d}_fr([0-9]+)_pair{k}\.mat$")
            found = [m for m in map(pat.match, names) if m]
            if len(found) != 1:
                raise RuntimeError(f"{len(found)} file(s) {kind}_{ref_trial:03d}_fr*_pair{k}.mat "
                                   f"in {ref_dir} (expected exactly 1)")
            frames[f"{kind} pair{k}"] = int(found[0].group(1))
    if len(set(frames.values())) != 1:
        raise RuntimeError(f"the REF files of trial {ref_trial} carry different frames: "
                           + ", ".join(f"{n}=fr{v:04d}" for n, v in frames.items()))
    return next(iter(frames.values()))


def apply_reference_start(window, row, args, cache):
    """Replace the start of the window by the frame of the reference ROI (--start ref)."""
    if "params" not in cache:
        cache["params"] = read_dic_params(args.dic_params)
    params = cache["params"]
    ref = int(row["ref"] or params.get("ref_trial_id") or 0)
    if ref < 1:
        raise RuntimeError("--start ref needs a reference trial: ref_trial in the CSV or "
                           "ref_trial_id >= 1 in dic_params.txt")
    if not args.output_dir:
        raise RuntimeError("--start ref needs the results folder: set OUTPUT_DIR (source "
                           "project.env) or give --output-dir")
    ref_dir = args.ref_dir_template.format(output_dir=args.output_dir, subject=row["subject"],
                                           material=args.material)
    if (ref_dir, ref) not in cache:
        cache[(ref_dir, ref)] = reference_frame(ref_dir, ref, processed_pairs(params))
    frame = cache[(ref_dir, ref)]
    if frame >= window["end"]:
        raise RuntimeError(f"REF frame {frame} (trial {ref}) is not before the end frame "
                           f"{window['end']} of the selected movement(s)")
    window["mov_start"] = window["start"]
    window["start"] = frame
    window["label"] += f"; start=REF trial {ref} fr{frame:04d} (mov starts at {window['mov_start']})"


# --------------------------------------------------------------------------- csv io
def read_csv(path, extra_cols=()):
    """Read the source CSV. Returns (rows as dicts, set of recognised column names)."""
    aliases = dict(COLUMN_ALIASES)
    aliases.update({c: c for c in extra_cols})
    with open(path, newline="", encoding="utf-8-sig") as f:
        lines = [ln for ln in csv.reader(f)]
    names, rows, unknown = None, [], []
    for ln in lines:
        if not ln or all(not c.strip() for c in ln):
            continue
        if ln[0].strip().startswith("#"):
            continue
        if names is None:
            if ln[0].strip().lower().startswith("subject"):
                raw = [c.strip() for c in ln]
                old = [c for c in raw if c.lower() in RENAMED_COLUMNS]
                if old:
                    sys.exit(f"ERROR: column '{old[0]}' of {path} was renamed "
                             f"'{RENAMED_COLUMNS[old[0].lower()]}': rename it in the header line")
                names = [aliases.get(c.lower()) for c in raw]
                unknown = [c for c, nm in zip(raw, names) if nm is None and c]
                if "subject" not in names or "trial" not in names:
                    sys.exit("ERROR: the header must contain 'subject' and 'trial'")
                continue
            names = list(POSITIONAL)
        # Unquoted bracket list such as DD4_rolling,[1,2,7,8],... was split on its commas:
        # glue the pieces back until the closing bracket.
        ti = names.index("trial")
        if ti < len(ln) and "[" in ln[ti] and "]" not in ln[ti]:
            for j in range(ti + 1, len(ln)):
                if "]" in ln[j]:
                    ln = ln[:ti] + [",".join(ln[ti:j + 1])] + ln[j + 1:]
                    break
        row = {k: "" for k in POSITIONAL + ["mov"] + list(extra_cols)}
        for nm, cell in zip(names, ln):
            if nm:
                row[nm] = cell.strip()
        if not row["subject"] or not row["trial"]:
            sys.exit(f"ERROR: line without subject or trial: {','.join(ln)}")
        rows.append(row)
    if unknown:
        print(f"Note: ignored column(s) of the source CSV: {', '.join(unknown)}")
    return rows, set(n for n in (names or []) if n)


def staged_path(args):
    """Where the result goes: --output, else <name>_staged.csv next to the source CSV.
    The source file is left untouched (unless it is already named *_staged or --in-place)."""
    if args.output:
        return args.output
    if args.in_place:
        return args.csv
    stem, ext = os.path.splitext(args.csv)
    if stem.endswith("_staged"):
        return args.csv
    return f"{stem}_staged{ext or '.csv'}"


def write_csv(args, header, table):
    if args.dry_run:
        print(f"\n--dry-run: nothing written. {staged_path(args)} would contain:")
        for tr in [header] + table:
            print(",".join(tr))
        return
    target = staged_path(args)
    if os.path.abspath(target) == os.path.abspath(args.csv):
        # input is already the *_staged file (or --in-place): keep a backup of it
        bak = f"{args.csv}.bak_{datetime.date.today().isoformat()}"
        if not os.path.exists(bak):
            shutil.copy2(args.csv, bak)
            print(f"Backup: {bak}")
    tmp = target + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        csv.writer(f, lineterminator="\n").writerows([header] + table)
    os.replace(tmp, target)
    print(f"Written: {target}")


# --------------------------------------------------------------------------- main
def check_renamed_options(ap, args):
    """--phase was renamed --mov on 2026-12-11."""
    if getattr(args, "old_phase_option", None) is not None:
        ap.error("--phase was renamed --mov: use --mov " + args.old_phase_option)


def make_parser(description, mov_default=None, mov_help=""):
    ap = argparse.ArgumentParser(description=description)
    ap.add_argument("--csv", required=True, help="source CSV (never modified)")
    ap.add_argument("--data-root", default=os.environ.get("DATA_ROOT", ""),
                    help="root of the raw data (default: $DATA_ROOT)")
    ap.add_argument("--protocol-dir-template",
                    default="{data_root}/{subject}/speckles/{material}/protocol",
                    help="folder holding the protocol .tsv; {data_root}, {subject} and "
                         "{material} are replaced (default: %(default)s)")
    ap.add_argument("--material", default="glass",
                    help="value of {material} in the template (default: %(default)s)")
    ap.add_argument("--protocol-file", help="explicit .tsv, used for every subject")
    ap.add_argument("--mov", default=mov_default,
                    help="movement number(s) for rows whose mov cell is empty or absent"
                         + (" " + mov_help if mov_help else "")
                         + ("" if mov_default is None else " (default: %(default)s)"))
    # renamed --mov on 2026-12-11; kept only to print a clear message
    ap.add_argument("--phase", dest="old_phase_option", help=argparse.SUPPRESS)
    ap.add_argument("--force", action="store_true",
                    help="overwrite idx_frame_start/idx_frame_end cells that are already filled "
                         "(frame_jump is never computed: it is copied from the source CSV)")
    ap.add_argument("--expand-only", action="store_true",
                    help="only expand trial ranges/lists into one row per trial "
                         "(no protocol is read; the mov column is kept)")
    ap.add_argument("--start", choices=["mov", "ref"],
                    help="first tracked frame: 'mov' = start of the movement(s), 'ref' = frame "
                         "of the reference ROI (asked in the terminal when not given)")
    ap.add_argument("--dic-params",
                    default=os.path.join(os.environ.get("CONFIG_DIR", ""), "dic_params.txt")
                    if os.environ.get("CONFIG_DIR") else "",
                    help="dic_params.txt for --start ref (default: $CONFIG_DIR/dic_params.txt)")
    ap.add_argument("--output-dir", default=os.environ.get("OUTPUT_DIR", ""),
                    help="results folder holding the REF files (default: $OUTPUT_DIR)")
    ap.add_argument("--ref-dir-template", default="{output_dir}/{subject}/{material}",
                    help="folder of the REF files (default: %(default)s)")
    ap.add_argument("--output", help="write here (default: <csv>_staged.csv; the source "
                                     "CSV is never modified)")
    ap.add_argument("--in-place", action="store_true",
                    help="rewrite the source CSV itself (after a .bak backup)")
    ap.add_argument("--dry-run", action="store_true", help="print the result, write nothing")
    ap.add_argument("--verbose", action="store_true",
                    help="also print the frames of each recorded movement and the fps")
    return ap


def run_pipeline(args, ap, window_fn, protocol_columns, extra_cols=()):
    """Shared by frame_standard_complete.py and frame_oscillation_complete.py.
    window_fn(proto_rows, trial, csv_row, args) -> dict with start, end, gap, label, layout,
    warnings (list of str)."""
    if not args.expand_only and not args.protocol_file and not args.data_root:
        ap.error("give --data-root (or $DATA_ROOT), or --protocol-file, or use --expand-only")

    rows, cols = read_csv(args.csv, extra_cols)
    if not rows:
        sys.exit(f"ERROR: no data rows in {args.csv}")
    has_mov = "mov" in cols
    has_ref = "ref" in cols
    for r in rows:
        if r["ref"] and not (r["ref"].isdigit() and int(r["ref"]) >= 1):
            sys.exit(f"ERROR: ref_trial must be an integer >= 1 (got '{r['ref']}' for "
                     f"{r['subject']},{r['trial']}); nothing written.")
    ref_head, ref_key = (["ref_trial"], ["ref"]) if has_ref else ([], [])

    # ---- step 1: one row per trial
    try:
        rows, n_exp = expand_rows(rows)
    except ValueError as e:
        sys.exit(f"ERROR: {e}; nothing written.")
    print(f"Step 1: {len(rows)} (subject, trial) row(s) after expansion"
          f" ({n_exp} trial cell(s) expanded).")
    if args.expand_only:
        keep_extra = [c for c in extra_cols if c in cols]
        names = ["subject", "trial"] + (["mov"] if has_mov else []) + keep_extra + \
                ["start", "end", "jump"] + ref_key
        heads = ["subject", "trial"] + (["mov"] if has_mov else []) + keep_extra + \
                ["idx_frame_start", "idx_frame_end", "frame_jump"] + ref_head
        for r in rows:
            print("  " + ",".join(r[k] for k in names[:2 + (1 if has_mov else 0) + len(keep_extra)]))
        write_csv(args, heads, [[r[k] for k in names] for r in rows])
        return

    # ---- step 2: frame window from the protocol
    start_mode = choose_start(args, ap)          # asked once for the whole CSV
    ref_cache = {}
    cache, problems, summary, table = {}, 0, [], []
    for r in rows:
        subject = r["subject"]
        try:
            trial = int(r["trial"])
            if subject not in cache:
                pf = find_protocol_file(args, subject)
                cache[subject] = (pf, read_protocol(pf, protocol_columns))
            pf, proto = cache[subject]
            w = window_fn(proto, trial, r, args)
            if start_mode == "ref":
                apply_reference_start(w, r, args, ref_cache)
        except Exception as e:  # keep going: report every problem at the end
            problems += 1
            summary.append(f"  {subject},{r['trial']}: ERROR {e}")
            continue

        label, lay = w["label"], w["layout"]
        for msg in w.get("warnings", []):
            summary.append(f"  {subject},{trial} [{label}]: WARNING {msg}")
        if w["gap"]:
            summary.append(f"  {subject},{trial} [{label}]: WARNING non-adjacent movements, the "
                           "window also includes the movements in between")
        if w["end"] > lay["nfr_vid"] > 0:
            summary.append(f"  {subject},{trial} [{label}]: WARNING end={w['end']} > "
                           f"NbFrCam={lay['nfr_vid']} (cppxdic truncates to the video length)")
        if lay["nfr_vid"] > 0 and abs(lay["total"] - lay["nfr_vid"]) > max(5, 0.02 * lay["nfr_vid"]):
            summary.append(f"  {subject},{trial} [{label}]: WARNING the recorded movements add "
                           f"up to {lay['total']} frames but NbFrCam={lay['nfr_vid']}: check "
                           "which movements have TrigCam=1")
        new = {"start": str(w["start"]), "end": str(w["end"])}   # jump: from the source CSV
        kept = []
        for key, val in new.items():
            if r[key] == "" or args.force:
                r[key] = val
            elif r[key] != val:
                kept.append(f"{key}={r[key]} (protocol: {val})")
        note = f"  [kept by hand: {', '.join(kept)}]" if kept else ""
        detail = ""
        if args.verbose:
            detail = ("  (frames: " + " ".join(f"mov{s['mov']}={s['n']}" for s in lay["seq"]) +
                      f"; total={lay['total']} NbFrCam={lay['nfr_vid']} fps={lay['fps']:g})")
        summary.append(f"  {subject},{trial} [{label}]: start={r['start']} end={r['end']} "
                       f"jump={r['jump'] or '(dic_params)'}"
                       + (f" ref_trial={r['ref'] or '(dic_params)'}" if has_ref else "")
                       + f"{note}{detail}")
        table.append([subject, str(trial), r["start"], r["end"], r["jump"]]
                     + [r[k] for k in ref_key])

    print(f"Step 2: protocol-based windows for {len(rows)} row(s), first frame = "
          + ("frame of the reference ROI" if start_mode == "ref"
             else "start of the movement(s)") + ":")
    print("\n".join(summary))
    if problems:
        sys.exit(f"ERROR: {problems} row(s) could not be computed; nothing written.")
    write_csv(args, OUT_HEADER + ref_head, table)


def main():
    ap = make_parser(__doc__.split("\n\n")[0])
    args = ap.parse_args()
    check_renamed_options(ap, args)
    if args.mov is not None:
        try:
            parse_movs("", args.mov)
        except ValueError as e:
            ap.error(f"--mov: {e}")
    run_pipeline(args, ap, standard_window, BASE_PROTOCOL_COLUMNS)


if __name__ == "__main__":
    main()
