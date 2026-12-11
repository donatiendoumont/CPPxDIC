"""GENERIC TEMPLATE of the data-processing pipeline diagram (French AND English):
static SVG + interactive HTML with stepped zoom (+ PNG if Edge is found).

This module holds the layout engine and the GENERIC content (blocks 0-8, the same for every project).
Block 9, the post-processing, is PROJECT SPECIFIC: without a project it is drawn as a dashed placeholder;
with a project (a dict, see PROJECT below) it is filled with the project's steps.

Use it from a runner script:
    import diagram_template as t
    t.render(out_dir, "pipeline_data_processing")                    # generic diagram
    t.render(out_dir, "pipeline_rolling", project=PROJECT)           # diagram with the project's block 9
    t.render(out_dir, "pipeline_data_processing", langs=("en",))     # one language only
Runners: ../make_pipeline_diagram.py (generic) and <project>/make_<project>_postprocessing.py.
Writes <out_dir>/<basename>_<fr|en>.svg / .html / .png

PROJECT dict (one per project, in its own folder):
    {"fr": {"svg_title", "page_title", "toolbar_title", "b9_title", "b9_sub", "b9_script", "steps9": [(title, detail), ...]},
     "en": {... same keys ...}}
steps9 is the list of sub-steps drawn inside block 9 (any length; the lane grows with it).

WHERE TO EDIT
  1. SETTINGS      : everything numeric or visual (zoom thresholds, font sizes, sizes, colours, arrow width, ...).
  2. TEXT          : every GENERIC sentence, per language (lane names, block titles, sections, legend, buttons).
  3. NODE_POS      : lane / column / language of each block (same order as TEXT[lang]["nodes"]).
  4. build_world() : the arrows (search "# arrows").
Reading order: rows top to bottom, each row left to right (the return from the cluster to the PC is the long arrow on the lane gap).
Colour = programming language of the block (side legend).
Stepped zoom in the HTML (percentages of the screen-pixel scale shown in the toolbar):
  LOD 0 (zoom <  LOD1) : one big word per lane
  LOD 1 (LOD1 .. LOD2) : boxes, big title + one line, arrows
  LOD 2 (>= LOD2)      : full details
"""
import copy
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from xml.sax.saxutils import escape

# =====================================================================================================================
# 1. SETTINGS (edit freely, then re-run)
# =====================================================================================================================
# --- stepped zoom (HTML) ---
LOD1 = 0.5            # below this zoom (0.5 = 50 %): only the big lane words (level 0)
LOD2 = 0.9            # from this zoom: full details (level 2); between LOD1 and LOD2: titles + one line (level 1)
ZOOM_MIN, ZOOM_MAX = 0.1, 6        # zoom limits of the mouse wheel / buttons
ZOOM_STEP = 1.5                    # factor of the + / - buttons
FIT_MARGIN = 0.96                  # "overview" fills this fraction of the window
GOTO_ZOOM = 1.3                    # zoom reached by the lane buttons (Preparation / Cluster / Post-processing)
GOTO_X = (800, 1500, 1500)         # x (in diagram units) the lane buttons centre on
FADE_S = 0.3                       # fade duration between levels, in seconds

# --- geometry (diagram units; the SVG is 1 unit = 1 px at zoom 100 %) ---
NH, SUBH, GAP = 360, 60, 18                       # node height (lanes 0-1), sub-step box height of block 9, gap between sub-steps
COL_X0, PITCH, NW = 60, 600, 540                  # first column x, column pitch, node width
NODE_DY, LANE_GAP, LANE_PAD = 80, 70, 110         # node top below the lane top, gap between lanes, lane height = node height + pad
W_BASE = 2790                                     # diagram width
LANE_X1 = 2430                                    # right end of the lane bands (the legend sits at the right of it)
LEGEND_W = 290                                    # width of the side legend box
NODE_RX, SUB_RX = 18, 10                          # corner radii

# --- font sizes (diagram units) ---
F_LANE = 30           # lane headers ("PC - PREPARATION", ...)
F_HERO = 150          # LOD 0: big word per lane
HERO_OPACITY = 0.35
F_TITLE1 = 36         # LOD 1: block title (centred)
F_SUB1 = 24           # LOD 1: one-line description
F_TITLE2 = 30         # LOD 2: block title (top left)
F_LANG_TAG = 20       # language tag at the top right of each block
F_SECTION = 16        # LOD 2: INPUTS / PROCESSING / OUTPUTS labels
F_LINE = 21           # LOD 2: normal line
F_MONO = 19           # LOD 2: file name (monospace)
F_STEP_T, F_STEP_D = 21, 19    # block 9 sub-steps: title, description
F_ARROW_LABEL = 22    # labels on arrows
F_LEGEND_T, F_LEGEND = 28, 23  # legend title, legend entries
LINE_DY = 28          # line spacing in LOD 2

# --- strokes ---
ARROW_W = 5
NODE_STROKE = 4

# --- colours ---
LANG = {   # language -> (fill, stroke, title text)
    "Python": ("#dcfce7", "#16a34a", "#14532d"),
    "MATLAB": ("#fef3c7", "#d97706", "#78350f"),
    "C++":    ("#dbeafe", "#2563eb", "#1e3a8a"),
    "Bash":   ("#ede9fe", "#7c3aed", "#4c1d95"),
}
LANG_LABEL = {"Python": "Python", "MATLAB": "MATLAB", "C++": "C++ (CPPxDIC)", "Bash": "Bash / SLURM"}
TXT = "#1e293b"
BG = "#f8fafc"
WARN = "#be123c"
LANE_COLORS = [("#eef2ff", "#4338ca"), ("#eff6ff", "#1d4ed8"), ("#f0fdfa", "#0f766e")]   # (band fill, band stroke) per lane
ARROW_COLOR, CALIB_COLOR = "#334155", "#b45309"
LANE_ANCHOR = ["start", "end", "end"]             # lane header alignment (right-aligned ones keep crossing arrows readable)

# --- PNG export (Edge headless) ---
MAKE_PNG = True
EDGE_CANDIDATES = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                   r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"]

# =====================================================================================================================
# 2. TEXT (per language). A line starting with "§" is a file name (monospace), a line starting with "!" is a warning.
# =====================================================================================================================
TEXT = {
 "fr": {
  "html_lang": "fr",
  "svg_title": "pipeline de traitement de données : flux générique",
  "page_title": "traitement de données - pipeline",
  "toolbar_title": "traitement de données · flux générique",
  "btn_fit": "Vue d'ensemble", "btn_lanes": ["Préparation", "Cluster", "Post-traitement"],
  "hint": "Molette = zoom · Glisser = déplacer · zoom ≥ {lod2} % = détails · boutons = zones",
  "lanes": ["PC · PRÉPARATION", "CLUSTER LEMAITRE4 · SLURM + CPPxDIC (mode mirrored)", "PC · RÉCUPÉRATION ET POST-TRAITEMENT"],
  "heroes": ["PRÉPARATION", "CLUSTER", "POST-TRAITEMENT"],
  "legend": "Langage",
  "sec": ("ENTRÉES", "TRAITEMENT", "SORTIES"),
  "arrow_ref": "REF + config", "arrow_mp4": "mp4", "arrow_calib": "calib/<jeu>",
  "b9_script": "", "steps9": [],      # block 9 content comes from the project (see render())
  # (title, one line for LOD 1, (inputs, processing, outputs)); in a project diagram block 9 holds the project's steps9
  "nodes": [
    ("0 · Vidéos AVI → mp4", "H.264, 1 bit/pixel → compressed_videos/",
        (["§*.avi (8 vues par trial)"],
         ["H.264, 1 bit/pixel, contrôle qualité"],
         ["§compressed_videos/*.mp4", "copie vers le partage (--copy-files)"])),
    ("1 · prepa_dic", "frame de référence, ROI et SEED",
        (["vidéos du trial de référence"],
         ["images à traiter + frame de référence :", "doigt non occlus, avant contact plaque", "ROI + SEED dessinés sur cette frame"],
         ["§REF_MASK/SEED_<ref>_fr<NNNN>_pair<k>", "§mirrored/<projet>/configs/dic_params.txt"])),
    ("2 · prepa_3D", "calibration stéréo → calib/<jeu>/",
        (["images de calibration des caméras"],
         ["calibration de chaque caméra stéréo", "choix du jeu : accord entre deux recon", "stéréo qui se chevauchent"],
         ["§calib/<jeu>/DLTstruct_cam_<N>.mat"])),
    ("3 · Données + job SLURM", "projet → staging → CSV → sbatch",
        (["données brutes + REF_* dans $GLOBALSCRATCH"],
         ["1 · mon projet depuis le template", "2 · project.env, stage_videos.sh", "3 · REF_*, CSV (mov), submit_csv.sh --run → N", "4 · sbatch --array, 8 CPU / 16 GB"],
         ["job SLURM lancé sur le cluster"])),
    ("4 · Tracking DIC (Step D)", "suivi 2D (ncorr) par stéréopaire",
        (["mp4 + REF_* des paires choisies"],
         ["frame REF → 1re frame du trial (ncorr)", "suivi d'image 2D (ncorr) par stéréopaire", "stéréopaires miroir (8 vues) : mirrored_pairs", "paires sans REF : échec voulu"],
         ["résultats par paire (bloc 5)"])),
    ("5 · Résultats (serveur)", "myDIC2DpairResults + dic_info (.mat)",
        (["suivi 2D des stéréopaires (bloc 4)"],
         ["!aucune reconstruction 3D sur le serveur", "check_match(_ref)_pair<k>.png : contrôle ROI et seed"],
         ["§myDIC2DpairResults_C_<a>_C_<b>.mat", "§dic_info_data.mat, ncorr*_pair<k>.bin", "§$OUTPUT_DIR/<sujet>/<mat>/run<NN>/<trial>"])),
    ("6 · Récupération", "copie ciblée des .mat + calib/",
        (["§$OUTPUT_DIR/ sur le cluster"],
         ["copy_results_from_cluster.sh (ssh + tar)", "trials au choix : tous ou une liste", "seulement les 2 types de .mat + calib/"],
         ["même arborescence en local", "§<DEST>/log/copy_<date>_<heure>.log"])),
    ("7 · Reconstruction 3D", "points 3D depuis suivi 2D + calibration",
        (["§myDIC2DpairResults_*, dic_info_*", "§calib/<jeu>/DLTstruct_cam_<N>.mat"],
         ["MultiDIC STEP3 (run_reconstruction_3D.m)", "suivi 2D + calibration DLT → points 3D"],
         ["§DIC3DPPresults_*Pairs_cum_*.mat"])),
    ("8 · Déformations", "stretches et déformations par triangle",
        (["points 3D et triangles de la surface"],
         ["triSurfaceDef_v2 : par triangle, par image"],
         ["stretches et déformations principales", "rapport de volume, aire"])),
    # block 9: GENERIC placeholder (dashed). A project replaces it with its own steps (render(..., project=...)).
    ("9 · Post-traitement", "spécifique au projet : voir son dossier",
        (["résultats des blocs 7 et 8 (3D, déformations)"],
         ["!spécifique au projet", "détaillé dans le dossier du projet", "(un sous-dossier par projet)"],
         ["mesures et figures du projet"])),
  ],
 },
 "en": {
  "html_lang": "en",
  "svg_title": "data-processing pipeline: generic flow",
  "page_title": "data processing - pipeline",
  "toolbar_title": "data processing · generic flow",
  "btn_fit": "Overview", "btn_lanes": ["Preparation", "Cluster", "Post-processing"],
  "hint": "Wheel = zoom · Drag = pan · zoom ≥ {lod2} % = details · buttons = areas",
  "lanes": ["PC · PREPARATION", "LEMAITRE4 CLUSTER · SLURM + CPPxDIC (mirrored mode)", "PC · RETRIEVAL AND POST-PROCESSING"],
  "heroes": ["PREPARATION", "CLUSTER", "POST-PROCESSING"],
  "legend": "Language",
  "sec": ("INPUTS", "PROCESSING", "OUTPUTS"),
  "arrow_ref": "REF + config", "arrow_mp4": "mp4", "arrow_calib": "calib/<set>",
  "b9_script": "", "steps9": [],      # block 9 content comes from the project (see render())
  "nodes": [
    ("0 · AVI videos → mp4", "H.264, 1 bit/pixel → compressed_videos/",
        (["§*.avi (8 views per trial)"],
         ["H.264, 1 bit/pixel, quality check"],
         ["§compressed_videos/*.mp4", "copy to the share (--copy-files)"])),
    ("1 · prepa_dic", "reference frame, ROI and SEED",
        (["videos of the reference trial"],
         ["frames to process + reference frame:", "finger not occluded, before plate contact", "ROI + SEED drawn on that frame"],
         ["§REF_MASK/SEED_<ref>_fr<NNNN>_pair<k>", "§mirrored/<project>/configs/dic_params.txt"])),
    ("2 · prepa_3D", "stereo calibration → calib/<set>/",
        (["camera calibration images"],
         ["calibration of each stereo camera", "set choice: agreement between two", "overlapping stereo reconstructions"],
         ["§calib/<set>/DLTstruct_cam_<N>.mat"])),
    ("3 · Data + SLURM job", "project → staging → CSV → sbatch",
        (["raw data + REF_* in $GLOBALSCRATCH"],
         ["1 · my project from the template", "2 · project.env, stage_videos.sh", "3 · REF_*, CSV (mov), submit_csv.sh --run → N", "4 · sbatch --array, 8 CPU / 16 GB"],
         ["SLURM job started on the cluster"])),
    ("4 · DIC tracking (Step D)", "2D tracking (ncorr) per stereo pair",
        (["mp4 + REF_* of the chosen pairs"],
         ["REF frame → 1st frame of the trial (ncorr)", "2D image tracking (ncorr) per stereo pair", "mirrored stereo pairs (8 views): mirrored_pairs", "pairs without REF: expected failure"],
         ["results per pair (block 5)"])),
    ("5 · Results (server)", "myDIC2DpairResults + dic_info (.mat)",
        (["2D tracking of the stereo pairs (block 4)"],
         ["!no 3D reconstruction on the server", "check_match(_ref)_pair<k>.png: ROI and seed check"],
         ["§myDIC2DpairResults_C_<a>_C_<b>.mat", "§dic_info_data.mat, ncorr*_pair<k>.bin", "§$OUTPUT_DIR/<subject>/<mat>/run<NN>/<trial>"])),
    ("6 · Retrieval", "targeted copy of the .mat files + calib/",
        (["§$OUTPUT_DIR/ on the cluster"],
         ["copy_results_from_cluster.sh (ssh + tar)", "trials of your choice: all or a list", "only the 2 kinds of .mat + calib/"],
         ["same tree locally", "§<DEST>/log/copy_<date>_<time>.log"])),
    ("7 · 3D reconstruction", "3D points from 2D tracking + calibration",
        (["§myDIC2DpairResults_*, dic_info_*", "§calib/<set>/DLTstruct_cam_<N>.mat"],
         ["MultiDIC STEP3 (run_reconstruction_3D.m)", "2D tracking + DLT calibration → 3D points"],
         ["§DIC3DPPresults_*Pairs_cum_*.mat"])),
    ("8 · Deformations", "stretches and strains per triangle",
        (["3D points and surface triangles"],
         ["triSurfaceDef_v2: per triangle, per frame"],
         ["principal stretches and strains", "volume ratio, area"])),
    # block 9: GENERIC placeholder (dashed). A project replaces it with its own steps (render(..., project=...)).
    ("9 · Post-processing", "project specific: see its folder",
        (["results of blocks 7 and 8 (3D, strains)"],
         ["!project specific", "detailed in the project folder", "(one sub-folder per project)"],
         ["project measures and figures"])),
  ],
 },
}

# (lane, column, language) of each block, same order as TEXT[lang]["nodes"]
NODE_POS = [(0, 0, "Python"), (0, 1, "MATLAB"), (0, 2, "MATLAB"),
            (1, 1, "Bash"), (1, 2, "C++"), (1, 3, "C++"),
            (2, 0, "Bash"), (2, 1, "MATLAB"), (2, 2, "MATLAB"), (2, 3, "MATLAB")]

# =====================================================================================================================
# derived geometry (depends only on the number of sub-steps of block 9)
# =====================================================================================================================
N9 = H9 = LH = LT = W = H = None


def _set_geometry(n9):
    """Lane heights / tops and the diagram size for a block 9 holding n9 sub-steps (0 = generic placeholder)."""
    global N9, H9, LH, LT, W, H
    N9 = n9
    H9 = 114 + n9 * SUBH + max(n9 - 1, 0) * GAP + 22      # height of block 9 (tall: it holds the sub-steps)
    LH = [NH + LANE_PAD, NH + LANE_PAD, (H9 if n9 else NH) + LANE_PAD]
    LT = [30]
    for h_ in LH[:-1]:
        LT.append(LT[-1] + h_ + LANE_GAP)
    W, H = W_BASE, LT[-1] + LH[-1] + 30


_set_geometry(0)

MONO = "Consolas, 'Cascadia Mono', 'Courier New', monospace"
FONT = "font-family=\"'Segoe UI', system-ui, Arial, sans-serif\""


def nx(c): return COL_X0 + PITCH * c
def ny(l): return LT[l] + NODE_DY
def mid(l): return ny(l) + NH // 2


def arrow(points, color=ARROW_COLOR, dash=None, label=None, label_at=None):
    d = "M" + " L".join(f"{x},{y}" for x, y in points)
    da = ' stroke-dasharray="%s"' % dash if dash else ""
    s = (f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{ARROW_W}" stroke-linejoin="round"'
         f'{da} marker-end="url(#arr{"2" if dash else ""})"/>')
    if label:
        s += f'<text x="{label_at[0]}" y="{label_at[1]}" font-size="{F_ARROW_LABEL}" font-weight="600" fill="{color}">{escape(label)}</text>'
    return s


def build_world(T, lod=False):
    p = [f'<rect x="0" y="0" width="{W}" height="{H}" fill="{BG}"/>']
    for i, label in enumerate(T["lanes"]):                                 # lane bands + headers
        fill, col = LANE_COLORS[i]
        p.append(f'<rect x="30" y="{LT[i]}" width="{LANE_X1-30}" height="{LH[i]}" rx="22" fill="{fill}" stroke="{col}" stroke-width="2.5"/>')
        anc = LANE_ANCHOR[i]
        hx = 60 if anc == "start" else LANE_X1 - 30
        p.append(f'<text x="{hx}" y="{LT[i]+48}" text-anchor="{anc}" font-size="{F_LANE}" font-weight="800" fill="{col}" letter-spacing="1">{escape(label)}</text>')
    if lod:                                                                # LOD 0: one huge word per lane
        for i, hero in enumerate(T["heroes"]):
            p.append(f'<text class="l0" x="{(LANE_X1+30)//2}" y="{LT[i]+LH[i]//2+50}" text-anchor="middle" font-size="{F_HERO}" '
                     f'font-weight="800" fill="{LANE_COLORS[i][1]}" opacity="{HERO_OPACITY}" letter-spacing="6">{escape(hero)}</text>')

    # arrows (drawn under the nodes)
    A = []
    A.append(arrow([(nx(0)+NW, mid(0)), (nx(1), mid(0))]))                                              # 0 -> 1
    A.append(arrow([(nx(1)+NW//2, ny(0)+NH), (nx(1)+NW//2, ny(1))], label=T["arrow_ref"],
                   label_at=(nx(1)+NW//2+14, ny(0)+NH+62)))                                             # 1 -> 3
    A.append(arrow([(nx(0)+NW//2, ny(0)+NH), (nx(0)+NW//2, mid(1)), (nx(1), mid(1))], label=T["arrow_mp4"],
                   label_at=(nx(0)+NW//2+14, mid(1)-14)))                                               # 0 -> 3
    A.append(arrow([(nx(1)+NW, mid(1)), (nx(2), mid(1))]))                                              # 3 -> 4
    A.append(arrow([(nx(2)+NW, mid(1)), (nx(3), mid(1))]))                                              # 4 -> 5
    y1 = LT[1] + LH[1] + 22                                                                             # return line, in the lane gap
    A.append(arrow([(nx(3)+NW//2, ny(1)+NH), (nx(3)+NW//2, y1), (nx(0)+NW//2, y1), (nx(0)+NW//2, ny(2))]))  # 5 -> 6
    A.append(arrow([(nx(0)+NW, mid(2)), (nx(1), mid(2))]))                                              # 6 -> 7
    A.append(arrow([(nx(1)+NW, mid(2)), (nx(2), mid(2))]))                                              # 7 -> 8
    A.append(arrow([(nx(2)+NW, mid(2)), (nx(3), mid(2))]))                                              # 8 -> 9
    gx, y2 = nx(2) - (PITCH - NW) // 2, LT[2] - 22                                                      # calib corridor
    A.append(arrow([(nx(2), ny(0)+80), (gx, ny(0)+80), (gx, y2), (nx(1)+NW//2, y2), (nx(1)+NW//2, ny(2))],
                   color=CALIB_COLOR, dash="14 9", label=T["arrow_calib"], label_at=(gx+16, LT[0]+LH[0]+42)))
    joined = "\n".join(A)
    p.append('<g class="conn">' + joined + '</g>' if lod else joined)

    for k_node, ((l, c, lang), (title, sub, secs)) in enumerate(zip(NODE_POS, [(n[0], n[1], n[2] if len(n) > 2 else None) for n in T["nodes"]])):
        fill, stroke, tcol = LANG[lang]
        x, y = nx(c), ny(l)
        h = H9 if secs is None else NH
        dash = ' stroke-dasharray="16 10"' if (k_node == 9 and T.get("placeholder9")) else ""   # generic block 9: dashed
        if lod: p.append('<g class="node">')
        p.append(f'<rect x="{x}" y="{y}" width="{NW}" height="{h}" rx="{NODE_RX}" fill="{fill}" stroke="{stroke}" stroke-width="{NODE_STROKE}"{dash}/>')
        p.append(f'<text x="{x+NW-20}" y="{y+36}" text-anchor="end" font-size="{F_LANG_TAG}" font-weight="700" fill="{stroke}">{escape(lang)}</text>')
        if lod:                                                            # LOD 1: big centred title + one line
            p.append('<g class="l1">'
                     f'<text x="{x+NW//2}" y="{y+NH//2-8}" text-anchor="middle" font-size="{F_TITLE1}" font-weight="800" fill="{tcol}">{escape(title)}</text>'
                     f'<text x="{x+NW//2}" y="{y+NH//2+40}" text-anchor="middle" font-size="{F_SUB1}" fill="{TXT}">{escape(sub)}</text></g>')
            p.append('<g class="l2">')                                     # LOD 2: title + sections (or the sub-steps of block 9)
        p.append(f'<text x="{x+24}" y="{y+50}" font-size="{F_TITLE2}" font-weight="800" fill="{tcol}">{escape(title)}</text>')
        p.append(f'<line x1="{x+24}" y1="{y+68}" x2="{x+NW-24}" y2="{y+68}" stroke="{stroke}" stroke-width="2" opacity="0.5"/>')
        if secs is None:
            p.append(f'<text x="{x+24}" y="{y+96}" font-size="{F_MONO}" fill="{TXT}" font-family="{MONO}">{escape(T["b9_script"])}</text>')
            yy = y + 114
            for k, (name, det) in enumerate(T["steps9"]):
                p.append(f'<rect x="{x+24}" y="{yy}" width="{NW-48}" height="{SUBH}" rx="{SUB_RX}" fill="#ffffff" stroke="{stroke}" stroke-width="2.5"/>')
                p.append(f'<text x="{x+40}" y="{yy+25}" font-size="{F_STEP_T}" font-weight="700" fill="{tcol}">{escape(name)}</text>')
                p.append(f'<text x="{x+40}" y="{yy+48}" font-size="{F_STEP_D}" fill="{TXT}">{escape(det)}</text>')
                if k < N9 - 1:
                    p.append(f'<path d="M{x+NW//2},{yy+SUBH} L{x+NW//2},{yy+SUBH+GAP-1}" stroke="{stroke}" stroke-width="3" marker-end="url(#arrs)"/>')
                yy += SUBH + GAP
        else:
            cur = y + 84
            for name, lines in zip(T["sec"], secs):
                p.append(f'<text x="{x+24}" y="{cur+14}" font-size="{F_SECTION}" font-weight="800" letter-spacing="1.6" fill="{stroke}">{escape(name)}</text>')
                cur += 22
                for t in lines:
                    mono, bad = t.startswith("§"), t.startswith("!")
                    face = f' font-family="{MONO}"' if mono else ""
                    p.append(f'<text x="{x+24}" y="{cur+20}" font-size="{F_MONO if mono else F_LINE}" fill="{WARN if bad else TXT}"'
                             f'{face} font-weight="{700 if bad else 400}">{escape(t.lstrip("§!"))}</text>')
                    cur += LINE_DY
                cur += 8
        if lod: p.append('</g></g>')

    lx, ly, lw, lh = LANE_X1 + 40, LT[0], LEGEND_W, 60 + 50 * len(LANG)    # side legend: languages only
    if lod: p.append('<g class="node">')
    p.append(f'<rect x="{lx}" y="{ly}" width="{lw}" height="{lh}" rx="{NODE_RX}" fill="#ffffff" stroke="#94a3b8" stroke-width="3"/>')
    p.append(f'<text x="{lx+24}" y="{ly+44}" font-size="{F_LEGEND_T}" font-weight="800" fill="#0f172a">{escape(T["legend"])}</text>')
    for k, lang in enumerate(LANG):
        fill, stroke, _ = LANG[lang]
        yy = ly + 70 + k * 50
        p.append(f'<rect x="{lx+24}" y="{yy}" width="44" height="32" rx="7" fill="{fill}" stroke="{stroke}" stroke-width="4"/>')
        p.append(f'<text x="{lx+84}" y="{yy+25}" font-size="{F_LEGEND}" fill="{TXT}">{escape(LANG_LABEL[lang])}</text>')
    if lod: p.append('</g>')
    return "\n".join(p)


def _mk(i, c):
    return (f'<marker id="{i}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="4.5" markerHeight="4.5" orient="auto">'
            f'<path d="M1 1L9 5L1 9z" fill="{c}"/></marker>')
DEFS = "<defs>" + _mk("arr", ARROW_COLOR) + _mk("arr2", CALIB_COLOR) + _mk("arrs", "#475569") + "</defs>"


def _text_for(code, project):
    """Text of one language: the generic TEXT, with block 9 filled by the project when there is one."""
    T = copy.deepcopy(TEXT[code])
    if project:
        P = project[code]
        for key in ("svg_title", "page_title", "toolbar_title", "b9_script", "steps9"):
            T[key] = P[key]
        T["nodes"][9] = (P["b9_title"], P["b9_sub"], None)       # None = block 9 holds the sub-steps
        T["placeholder9"] = False
    else:
        T["placeholder9"] = True
    return T


def write_lang(code, out_dir, basename, project=None, make_png=True):
    T = _text_for(code, project)
    _set_geometry(len(T["steps9"]) if project else 0)
    world, world_lod = build_world(T), build_world(T, lod=True)
    svg_path, html_path, png_path = (Path(out_dir) / f"{basename}_{code}{e}" for e in (".svg", ".html", ".png"))
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" {FONT}>'
           f'<title>{escape(T["svg_title"])}</title>{DEFS}{world}</svg>')
    svg_path.write_text(svg, encoding="utf-8")
    hint = T["hint"].format(lod2=round(LOD2 * 100))
    b = T["btn_lanes"]
    html = f'''<!DOCTYPE html>
<html lang="{T["html_lang"]}"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{escape(T["page_title"])}</title>
<style>
html,body{{margin:0;height:100%;overflow:hidden;background:{BG};font-family:'Segoe UI',system-ui,sans-serif}}
svg#main{{width:100vw;height:100vh;cursor:grab}} svg#main:active{{cursor:grabbing}}
#toolbar{{position:fixed;top:14px;left:50%;transform:translateX(-50%);display:flex;gap:8px;align-items:center;
  background:rgba(255,255,255,.96);border:1px solid #cbd5e1;border-radius:12px;padding:8px 16px;z-index:10;
  box-shadow:0 2px 14px rgba(15,23,42,.15)}}
.btn{{background:#fff;border:1px solid #94a3b8;border-radius:7px;padding:6px 14px;cursor:pointer;font-size:16px;color:#0f172a}}
.btn:hover{{background:#e2e8f0}} #zv{{font-size:15px;color:#334155;min-width:54px;text-align:center}}
#ttl{{font-size:16px;font-weight:700;color:#1e3a8a}} .sep{{width:1px;height:24px;background:#cbd5e1}}
#hint{{position:fixed;bottom:12px;left:50%;transform:translateX(-50%);font-size:14px;color:#334155;
  background:rgba(255,255,255,.9);padding:5px 16px;border-radius:20px;border:1px solid #cbd5e1;pointer-events:none}}
/* stepped zoom: LOD0 = one word per lane; LOD1 = titles + one line; LOD2 = full details */
.node,.conn{{opacity:0;transition:opacity {FADE_S}s}} svg.lod1 .node,svg.lod2 .node,svg.lod1 .conn,svg.lod2 .conn{{opacity:1}}
.l0{{transition:opacity {FADE_S}s}} svg.lod1 .l0,svg.lod2 .l0{{opacity:0}}
.l1{{transition:opacity {FADE_S}s}} svg.lod2 .l1{{opacity:0}}
.l2{{opacity:0;transition:opacity {FADE_S}s}} svg.lod2 .l2{{opacity:1}}
</style></head><body>
<div id="toolbar"><span id="ttl">{escape(T["toolbar_title"])}</span><div class="sep"></div>
<button class="btn" id="zi">＋</button><button class="btn" id="zo">－</button><span id="zv">—</span>
<button class="btn" id="fit">{escape(T["btn_fit"])}</button><button class="btn" id="g0">{escape(b[0])}</button><button class="btn" id="g1">{escape(b[1])}</button><button class="btn" id="g2">{escape(b[2])}</button></div>
<div id="hint">{escape(hint)}</div>
<svg id="main" {FONT}>{DEFS}<g id="world">{world_lod}</g></svg>
<script src="https://cdn.jsdelivr.net/npm/d3@7.9.0/dist/d3.min.js"></script>
<script>
const LOD1={LOD1},LOD2={LOD2},W={W},H={H},svg=d3.select('#main'),world=d3.select('#world');
const zoom=d3.zoom().scaleExtent([{ZOOM_MIN},{ZOOM_MAX}]).on('zoom',e=>{{world.attr('transform',e.transform);const k=e.transform.k;
  document.getElementById('zv').textContent=Math.round(k*100)+' %';
  svg.classed('lod0',k<LOD1).classed('lod1',k>=LOD1&&k<LOD2).classed('lod2',k>=LOD2);}});
svg.call(zoom).on('dblclick.zoom',null);
function fit(a){{const vw=innerWidth,vh=innerHeight,s=Math.min(vw/W,(vh-70)/H)*{FIT_MARGIN};
  const t=d3.zoomIdentity.translate((vw-W*s)/2,(vh-H*s)/2+30).scale(s);(a?svg.transition().duration(450):svg).call(zoom.transform,t);}}
fit(false);addEventListener('resize',()=>fit(false));
function goTo(cx,cy,k){{svg.transition().duration(600).call(zoom.transform,d3.zoomIdentity.translate(innerWidth/2-cx*k,innerHeight/2-cy*k+30).scale(k));}}
document.getElementById('fit').onclick=()=>fit(true);
document.getElementById('zi').onclick=()=>svg.transition().duration(250).call(zoom.scaleBy,{ZOOM_STEP});
document.getElementById('zo').onclick=()=>svg.transition().duration(250).call(zoom.scaleBy,1/{ZOOM_STEP});
document.getElementById('g0').onclick=()=>goTo({GOTO_X[0]},{LT[0]+LH[0]//2},{GOTO_ZOOM});
document.getElementById('g1').onclick=()=>goTo({GOTO_X[1]},{LT[1]+LH[1]//2},{GOTO_ZOOM});
document.getElementById('g2').onclick=()=>goTo({GOTO_X[2]},{LT[2]+LH[2]//2},{GOTO_ZOOM});
</script></body></html>'''
    html_path.write_text(html, encoding="utf-8")
    msg = f"[{code}] {svg_path.name}, {html_path.name}"
    if make_png and MAKE_PNG:
        edge = next((e for e in EDGE_CANDIDATES if Path(e).exists()), None) or shutil.which("msedge")
        if edge:
            subprocess.run([edge, "--headless", "--disable-gpu", "--hide-scrollbars", "--user-data-dir=" + tempfile.mkdtemp(), f"--screenshot={png_path}",
                            f"--window-size={W},{H}", svg_path.as_uri()], capture_output=True, timeout=120)
            for _ in range(20):                       # Edge may return before the file is written
                if png_path.exists() and png_path.stat().st_size > 0: break
                time.sleep(0.5)
            msg += f", {png_path.name}" if png_path.exists() else " (PNG failed)"
        else:
            msg += " (no Edge found: PNG skipped)"
    print(msg)


def render(out_dir, basename, project=None, langs=None, make_png=True):
    """Write <out_dir>/<basename>_<lang>.svg/.html/.png for each language (default: all)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for code in (langs or list(TEXT)):
        write_lang(code, out_dir, basename, project=project, make_png=make_png)
