# Missed Approach (Task 2) scoring scripts

One script per scoring version. Each script **scores** every pilot and **trims the raw gaze** to that version's
segments. Successful = Overall score ≥ 0.60. Needs Python 3 with `numpy` and `pandas`.

| Script | Version |
|---|---|
| `Raphael_Calculatescript.py` | Raphael's version (Raphael Soliman's segmentation) with his original, pre-ACS tolerances: localizer 1 dot, glideslope ½ dot, heading ±5°, airspeed ±20 kt in segment 3a, CDI 1 dot in segment 4 |
| `Raphael_ACS_Calculatescript.py` | Raphael's version with the tolerances corrected to the ACS (¾-scale CDI = 1.875 of 2.5, ±10°, ±10 kt); segment rules unchanged |
| `Anthony_Calculatescript.py` | ACS tolerances; segment 3 as one segment; the climb to 3,100 ft may continue into segments 4–5; segment 4 starts once established on CVA R-022 (¾-scale CDI + ground track 202° ±10°); Raphael's holding legs |
| `Jonathan_Calculatescript.py` | Anthony's version, plus holding legs from heading, position and the CDI (leg D starts at half-scale CDI, ICAO) and the protected airspace check (FAA Order 8260.3G, pattern 12; leaving it = automatic fail) |

All four share the same code; the version (and, for Raphael's two, the tolerances) is fixed inside each script.
Raphael's two scripts replace the hand edits his Colab notebook (`Cacluate_score.ipynb`) needed with rules, so they
run locally from the unedited recordings.

## Running

The scripts are made to sit in their version folder of the **Missed Approach Task 2 Segmentation** data package
(each version folder already contains its script). From inside a downloaded version folder, no arguments are needed:

```
python Jonathan_Calculatescript.py
```

It reads `Scoring Inputs/Raw X-Plane Data/` (unedited recordings), `Scoring Inputs/Gaze Time Sync/`, the whole-session
gaze in `PXX/PXX_T2_Trimmed_raw_Gazepoint/PXX_T2_gaze.csv` and (Anthony's and Jonathan's) the Data Output in
`PXX/PXX_T2_DataOutput.csv`, and writes to a new `Rerun Output/` folder: `combined_T2scores*.csv`,
`PXX/PXX_T2_score.csv`, the trimmed gaze `PXX/PXX_T2_Trimmed_raw_Gazepoint/`, every scored row (`PXX_T2_output.csv`)
and `Summary/` (including a per-pilot report, not graded, with go-around timing at the decision altitude,
holding-leg durations and turn rates). Run from anywhere else, point it at the data:

```
python Jonathan_Calculatescript.py --data-dir <folder with P##_T2.csv> \
    --data-output-dir <folder with X-Plane Data Output P##_T2.txt> \
    --gaze-dir <folder with PXX/PXX_T2_Trimmed_raw_Gazepoint/PXX_T2_gaze.csv> \
    --time-sync-dir <folder with PXX_T2_time_sync.csv> --out-dir <output folder> [--pilots 1 2 4 ...]
```

Run from their package folders, Anthony's and Jonathan's scripts reproduce the delivered scores and trimmed gaze
exactly. Each script also leaves a `segments1-5.csv` check file in the folder it is run from.
