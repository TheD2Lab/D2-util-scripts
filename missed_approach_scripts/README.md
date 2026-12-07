# Missed Approach (Task 2) scoring scripts

One script per scoring version. Successful = Overall score ≥ 0.60.

| Script | Version | Runs on |
|---|---|---|
| `Raphael_Calculatescript.py` | Raphael's version: the original scoring (Raphael Soliman) with the original tolerances (localizer 1 dot, glideslope ½ dot, heading ±5°, airspeed ±20 kt in segment 3a) | Google Colab |
| `Raphael_ACS_Calculatescript.py` | Raphael's version with the tolerances corrected to the ACS (¾-scale CDI = 1.875 of 2.5, ±10°, ±10 kt); segment rules unchanged | Google Colab |
| `Anthony_Calculatescript.py` | ACS tolerances; segment 3 as one segment; the climb to 3,100 ft may continue into segments 4–5; segment 4 starts once established on CVA R-022 (¾-scale CDI + ground track 202° ±10°); Raphael's holding legs | any Python 3.9+ |
| `Jonathan_Calculatescript.py` | Anthony's version, plus holding legs from heading, position and the CDI (leg D starts at half-scale CDI, ICAO) and the protected airspace check (FAA Order 8260.3G, pattern 12) | any Python 3.9+ |

**Raphael's scripts** are the code cells of his Colab notebooks (`Cacluate_score.ipynb`), exported unchanged. They read
and write Google Drive paths (`/content/drive/...`) and expect the hand-edited data files listed in their notes.

**Anthony's and Jonathan's scripts** run locally (needs `pandas` and `numpy`):

```
python Jonathan_Calculatescript.py --data-dir <folder with P##_T2.csv> \
    --data-output-dir <folder with X-Plane Data Output P##_T2.txt> --out-dir <output folder> [--pilots 1 2 4 ...]
```

They score all 21 pilots by default from the unedited recorder files, and reproduce the scores in the matching
version data folder exactly. Besides the scores, they write a per-pilot report (not graded) with the go-around
timing at the decision altitude, holding-leg durations and turn rates. The two scripts share the same code;
the version is fixed inside each one.

The data for each version (scores, trimmed X-Plane, gaze and EmbracePlus data, DGMs, DEMs) and a README with each
version's full rules are on SharePoint.
